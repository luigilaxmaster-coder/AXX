"""Structured Action Executor for Axx.
Enforces:
  1. Tool existence in registry
  2. Precondition verification
  3. Short transaction recording operation_id as 'prepared'
  4. Execution with error capture and Esc cancellation checking
  5. Postcondition verification on real results
  6. Final state recording ('succeeded' | 'failed' | 'unknown')
"""
from __future__ import annotations

from collections.abc import Callable
import datetime as dt
import json
import logging
from pathlib import Path
import sqlite3
import time
import threading
import uuid

from .tools import artifact_path_error, get_tool, ToolResult
from .execution_contract import resolve_mode
from .windows_system import ADAPTERS as SYSTEM_ADAPTERS

LOG = logging.getLogger('axx.executor')
_ANY_OPERATION_OWNER = object()
PARALLEL_READ_TOOLS = frozenset({'file_inspection', 'system_telemetry', 'process_state_inspector',
                                'desktop_list_apps', 'desktop_list_windows', 'desktop_cli_anything_scan', 'architecture_status'})

class ActionExecutionError(Exception):
    pass

class ActionExecutor:
    """Executes actions with atomic state tracking and result verification."""
    def __init__(self, db_path: str | Path = 'state.db', workspace_root: str | Path | None = None):
        self.db_path = Path(db_path)
        self.workspace_root = Path(workspace_root or self.db_path.resolve().parent).resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.input_control = None
        self.result_filter = None
        self.dynamic_tools = {}
        self.runtime_services = {}
        self.native_bridge = None
        self.capture_service = None
        self.reads_done = threading.Condition(self.lock)
        self.parallel_reads = 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False, cached_statements=0)
        if str(self.db_path) != ':memory:':
            try:
                self.db.execute('PRAGMA journal_mode=WAL')
            except sqlite3.DatabaseError:
                pass
        self.db.execute('PRAGMA busy_timeout=30000')
        self._init_schema()
        # A crash leaves the effect unknown; never replay it automatically.
        with self.db:
            self.db.execute("UPDATE operations SET state='unknown' WHERE state IN ('prepared','running')")

    def _init_schema(self):
        with self.db:
            self.db.execute('''
                CREATE TABLE IF NOT EXISTS operations (
                    operation_id TEXT PRIMARY KEY,
                    tool_name TEXT,
                    state TEXT,
                    inputs_json TEXT,
                    result_json TEXT,
                    evidence_json TEXT,
                    duration_ms REAL,
                    created_at TEXT,
                    updated_at TEXT
                )
            ''')
            self.db.execute('BEGIN IMMEDIATE')
            columns = {row[1] for row in self.db.execute('PRAGMA table_info(operations)')}
            if 'delivery_mode' not in columns:
                self.db.execute('ALTER TABLE operations ADD COLUMN delivery_mode TEXT')
            if 'task_owner' not in columns:
                self.db.execute('ALTER TABLE operations ADD COLUMN task_owner TEXT')

    def close(self):
        with self.lock:
            self.wait_for_reads()
            if hasattr(self, 'db') and self.db:
                try:
                    self.db.close()
                except Exception:
                    pass
                self.db = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def wait_for_reads(self):
        with self.reads_done:
            while self.parallel_reads:
                self.reads_done.wait()

    def invoke_primitive(self, tool, inputs, cancelled, operation_id=None):
        previous = getattr(self, '_active_operation_id', None)
        self._active_operation_id = operation_id
        try:
            if hasattr(tool, 'execute_with_runtime'):
                return tool.execute_with_runtime(inputs, self.workspace_root, cancelled, self)
            if hasattr(tool, 'execute_with_control'):
                return tool.execute_with_control(inputs, self.workspace_root, cancelled, self.input_control)
            return tool.execute_cancellable(inputs, self.workspace_root, cancelled)
        finally:
            self._active_operation_id = previous

    def execute_action(self, tool_name: str, inputs: dict, operation_id: str | None = None, cancel_event=None,
                       *, allow_parallel_read=False, delivery_mode=None, _expected_artifact: tuple[str, str] | None = None,
                       _expected_contract: tuple[str, str, str] | None = None,
                       _task_owner: str | None = None,
                       _validate_admission: Callable[[sqlite3.Connection], None] | None = None) -> dict:
        try:
            mode = resolve_mode(tool_name, delivery_mode)
        except (ValueError, TypeError) as exc:
            raise ActionExecutionError(str(exc)) from exc
        if type(allow_parallel_read) is not bool or (allow_parallel_read and (not isinstance(tool_name, str) or tool_name not in PARALLEL_READ_TOOLS)):
            raise ValueError('Parallel execution requires an explicitly supported read tool')
        if _validate_admission is not None and (allow_parallel_read or _task_owner is None):
            raise ValueError('Scoped dispatch admission requires an owned, serialized task')
        with self.lock:
            if not allow_parallel_read:
                self.wait_for_reads()
                pin = {'_expected_artifact': _expected_artifact} if _expected_artifact is not None else {}
                if _expected_contract is not None:
                    pin['_expected_contract'] = _expected_contract
                if _task_owner is not None:
                    pin['_task_owner'] = _task_owner
                if _validate_admission is not None:
                    pin['_validate_admission'] = _validate_admission
                return self._execute_action(tool_name, inputs, operation_id, cancel_event, delivery_mode=mode,
                                            **pin)
            if self.parallel_reads >= 2:
                raise ValueError('BUSY: two independent reads are already running')
            self.parallel_reads += 1
            try:
                return self._execute_action(tool_name, inputs, operation_id, cancel_event, allow_parallel_read=True, delivery_mode=mode)
            finally:
                self.parallel_reads -= 1
                self.reads_done.notify_all()

    def list_operations(self, limit: int = 20) -> list[dict]:
        with self.lock:
            rows = self.db.execute('SELECT operation_id FROM operations ORDER BY created_at DESC LIMIT ?', (max(1, min(limit, 100)),)).fetchall()
            return [self.get_operation(row[0]) for row in rows]

    def get_operation(self, operation_id: str) -> dict | None:
        if not isinstance(operation_id, str):
            return None
        with self.lock:
            return self._read_operation(self.db, operation_id)

    def get_owned_operation(self, operation_id: str, owner: str | None, *,
                            transaction: sqlite3.Connection | None = None) -> dict | None:
        """Match the exact TaskGraph attempt, or an ordinary command if its owner is NULL."""
        if transaction is not None:
            return self._read_operation(transaction, operation_id, owner=owner)
        with self.lock:
            return self._read_operation(self.db, operation_id, owner=owner)

    @staticmethod
    def _read_operation(db: sqlite3.Connection, operation_id: str, *, owner: object = _ANY_OPERATION_OWNER) -> dict | None:
        row = db.execute('''SELECT operation_id,tool_name,state,inputs_json,result_json,evidence_json,duration_ms,
                            delivery_mode,task_owner FROM operations WHERE operation_id=?''', (operation_id,)).fetchone()
        if not row:
            return None
        if owner is not _ANY_OPERATION_OWNER and row[8] != owner:
            return None
        result = json.loads(row[4]) if row[4] else {}
        if isinstance(result, dict) and result.get('operation_id') == operation_id:
            # The durable state wins over a receipt left behind by an interrupted update.
            if result.get('state') != row[2]:
                result.update(state=row[2], postconditions_passed=False, effect_status='unknown', dispatch_status='unknown')
            return dict(result, inputs=json.loads(row[3]), delivery_mode=row[7])
        return {'operation_id': row[0], 'tool_name': row[1], 'state': row[2],
                'inputs': json.loads(row[3]), 'output': result, 'postconditions_passed': False,
                'evidence': json.loads(row[5]) if row[5] else {}, 'duration_ms': row[6], 'delivery_mode': row[7],
                'effect_status': 'unknown', 'dispatch_status': 'unknown'}

    @staticmethod
    def _observed_control_point(inputs: dict) -> tuple[float, float] | None:
        """Where typing, keys and checkboxes land: the control seen in the observation the action is bound to, or nowhere."""
        try:
            from . import windows_automation as uia
            from .smart_pointing import _center_from_bounds
            seen = uia.get_observation(inputs['observation_id'], inputs['window_id'], inputs['pid'])
            control_id = inputs.get('control_id') or seen.get('focused_control_id')
            row = next((c for c in seen.get('controls') or [] if control_id and c.get('control_id') == control_id), None)
            point = None if row is None or row.get('offscreen') else _center_from_bounds(row.get('bounds'))
            return (float(point['x']), float(point['y'])) if point else None
        except Exception:  # Telemetry never breaks an action.
            return None

    def _record_cursor_telemetry(self, tool_name: str, inputs: dict, result: dict, op_id: str, *, pending: bool = False) -> None:
        """Connect cursor-bearing actions to the event-correlated virtual cursor service.

        ``pending`` marks the admitted action as it is dispatched (event ``tool.progress``) so a viewer can move the
        cursor to the real target while it runs; the verified frame (``tool.dispatched``) follows only on success."""
        telemetry = self.runtime_services.get('cursor_telemetry') if hasattr(self, 'runtime_services') else None
        if telemetry is None or tool_name == 'spaces_cua_invoke' or (not pending and result.get('state') != 'succeeded'):
            return
        output = result.get('output') if isinstance(result.get('output'), dict) else {}
        params = inputs.get('parameters') if isinstance(inputs.get('parameters'), dict) else {}
        coords = None
        for source in (output, inputs, params):
            if isinstance(source.get('x'), (int, float)) and isinstance(source.get('y'), (int, float)) \
                    and not isinstance(source.get('x'), bool) and not isinstance(source.get('y'), bool):
                coords = (float(source['x']), float(source['y']))
                break
        if coords is None and tool_name in ('computer_input', 'computer_state'):
            coords = self._observed_control_point(inputs)
        if coords is None:
            return
        surface = ('browser' if 'browser' in tool_name else
                   'desktop' if ('desktop' in tool_name or tool_name.startswith(('computer_', 'axx_computer'))) else
                   'window' if ('window' in tool_name or 'uia' in tool_name) else 'application')
        agent_id = str(inputs.get('act_id') or output.get('act_id') or 'AXX')[:120]
        run_id = str(inputs.get('owner_run_id') or inputs.get('session_id') or inputs.get('conversation_id') or op_id)[:200]
        fencing = inputs.get('fencing_token')
        fencing_token = int(fencing) if type(fencing) is int and fencing >= 0 else 0
        lease_id = inputs.get('window_key') or inputs.get('session_id') or inputs.get('observation_id') or inputs.get('path')
        observation_id = inputs.get('observation_id') or output.get('observation_id')
        workspace_id = str(inputs.get('conversation_id') or inputs.get('workspace_id') or 'local')[:200]
        size = {}
        if tool_name == 'desktop_space_control':
            # A Space desktop click lands on its 1024x768 guest frame; bind it to that Space and observed frame.
            desktops = self.runtime_services.get('spaces_desktop_manager')
            bound = desktops.cursor_binding(
                inputs.get('session_id'), owner_run_id=inputs.get('owner_run_id'), fencing_token=fencing_token
            ) if desktops is not None else None
            if bound is None:
                return
            workspace_id, agent_id = 'space:' + bound['space_id'], str(bound['act_id'])[:120]
            observation_id = params.get('frame_sha256') or observation_id
            size = {'surface_width': 1024, 'surface_height': 768}
        event_id = 'exec:' + str(op_id)[:200] + (':pending' if pending else '')
        try:
            telemetry.register_real_tool_event(
                event_id=event_id, event_type='tool.progress' if pending else 'tool.dispatched', run_id=run_id, agent_id=agent_id,
                workspace_id=workspace_id,
                fencing_token=fencing_token, lease_id=str(lease_id) if lease_id is not None else None,
                observation_id=str(observation_id) if observation_id is not None else None)
            telemetry.emit_cursor_frame(
                cursor_id=str(agent_id).lower().replace(' ', '-')[:32] + '-' + str(op_id)[:12],
                correlating_event_id=event_id, surface_type=surface, x=coords[0], y=coords[1],
                action_state=str(inputs.get('action') or inputs.get('operation') or 'dispatched')[:80], **size)
        except Exception:
            return

    def _filter_result(self, op_id, result):
        if self.result_filter:
            try:
                result['output'], result['evidence'], result['error'] = self.result_filter(
                    op_id, result.get('output'), result.get('evidence', {}), result.get('error'))
            except Exception as exc:
                LOG.error('Result retention filter failed (%s); raw output was discarded', type(exc).__name__)
                result.update(state='unknown', postconditions_passed=False, output={}, evidence={'privacy_redacted': True},
                              error='PRIVACY_FILTER_FAILED: resultado retenido sin contenido; requiere reconciliación.', effect_status='unknown')
        return result

    def _claim_owned_dispatch(self, op_id, tool_name, inputs, now_iso, delivery_mode, owner, validate):
        """Authorize and claim a journaled dispatch, keeping refused inputs out of the journal."""
        receipt = None
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            row_factory = self.db.row_factory
            self.db.row_factory = sqlite3.Row
            try:
                validate(self.db)
            except json.JSONDecodeError:
                raise
            except (PermissionError, ValueError):
                receipt = {
                    'operation_id': op_id, 'tool_name': tool_name, 'state': 'failed',
                    'preconditions_passed': True, 'postconditions_passed': False,
                    'dispatch_status': 'not_attempted', 'effect_status': 'not_observed',
                    'delivery_mode': delivery_mode, 'duration_ms': 0,
                    'error': 'La autorización cambió antes del despacho.',
                    'evidence': {'admission_denied': True},
                }
            finally:
                self.db.row_factory = row_factory
            self.db.execute(
                """INSERT INTO operations(operation_id, tool_name, state, inputs_json, result_json, evidence_json,
                   duration_ms, created_at, updated_at, delivery_mode, task_owner) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (op_id, tool_name, 'failed' if receipt else 'running', json.dumps({} if receipt else inputs),
                 json.dumps(receipt) if receipt else None, json.dumps(receipt['evidence']) if receipt else None,
                 0 if receipt else None, now_iso, now_iso, delivery_mode, owner),
            )
        return receipt

    def _execute_action(self, tool_name: str, inputs: dict, operation_id: str | None = None, cancel_event=None,
                        *, allow_parallel_read=False, delivery_mode=None,
                        _expected_artifact: tuple[str, str] | None = None,
                        _expected_contract: tuple[str, str, str] | None = None,
                        _task_owner: str | None = None,
                        _validate_admission: Callable[[sqlite3.Connection], None] | None = None) -> dict:
        """Executes a registered tool with full pre- and post-condition verification."""
        if not isinstance(tool_name, str) or not isinstance(inputs, dict):
            raise ActionExecutionError('tool_name must be a string and inputs an object')
        if operation_id is not None and (not isinstance(operation_id, str) or not 1 <= len(operation_id) <= 128):
            raise ActionExecutionError('Invalid operation_id')
        tool = self.dynamic_tools.get(tool_name) or get_tool(tool_name)
        if not tool:
            raise ActionExecutionError(f"Tool '{tool_name}' not registered in capability catalogue")

        op_id = operation_id or str(uuid.uuid4())
        inputs = dict(inputs)
        permitted = {'file_artifact_writer': {'path', 'content', 'document'}, 'system_telemetry': set(), 'process_state_inspector': {'pid'},
                     'artifact_quarantine': {'source_operation_id', 'source_receipt_hash', 'expected_revision'},
                     'artifact_restore': {'source_operation_id', 'source_receipt_hash', 'expected_revision'},
                     'blender_render_fixture': {'filename'}, 'desktop_open_url': {'url'}, 'desktop_open_app': {'app'},
                     'desktop_search': {'query', 'engine'}, 'desktop_powershell': {'script'}, 'desktop_cmd': {'script'},
                     'desktop_installed_app': {'app_id'}, 'desktop_list_apps': set(),
                     'desktop_list_windows': set(),
                     'desktop_close_window': {'window_id', 'pid', 'expected_title', 'expected_process_started'},
                     'desktop_inspect_window': {'window_id', 'pid'},
                     'desktop_cli_anything_scan': {'window_id', 'pid'},
                     'desktop_read_window': {'window_id', 'pid', 'expected_title'},
                     'desktop_focus_window': {'window_id', 'pid', 'expected_process_started'},
                     'desktop_media_key': {'key', 'repeat'},
                     **{row['tool']: set(row['parameters']) for row in SYSTEM_ADAPTERS.values()},
                     'desktop_move_pointer': {'x', 'y'},
                     'desktop_first_video_pointer': {'window_id', 'pid', 'expected_title'},
                     'desktop_spotify_play': {'liked'},
                     'desktop_set_window_value': {'window_id', 'pid', 'control_id', 'value', 'expected_title'},
                     'desktop_invoke_window_button': {'window_id', 'pid', 'control_id', 'expected_title', 'expected_name'},
                     'desktop_notepad_text': {'window_title', 'value'}, 'desktop_explorer_folder': {'path'},
                     'file_inspection': {'path', 'other_path'}, 'architecture_status': set(),
                     'creative_studio_action': {'action', 'parameters'},
                     'desktop_find_control': {'window_id', 'pid', 'name'}}
        from .computer_tools import ADAPTERS as COMPUTER_ADAPTERS
        permitted['local_reminder_create'] = {'reminder_id', 'title', 'due_iso', 'timezone'}
        permitted['local_reminder_cancel'] = {'reminder_id'}
        permitted['correspondence_analyze'] = {'files', 'reply_brief'}
        permitted['data_reconcile'] = {'path', 'expected_total', 'currency'}
        permitted['time_machine_snapshot'] = {'source_path', 'label'}
        permitted['knowledge_entity_upsert'] = {'entity_id', 'kind', 'canonical_name', 'aliases', 'scope', 'source_ref', 'attributes', 'confidence'}
        permitted['knowledge_document_index'] = {'doc_id', 'source_kind', 'source_ref', 'content', 'project_id', 'scope', 'title'}
        permitted['skill_forge_candidate'] = {'name', 'parameters_schema', 'steps', 'source_ref', 'holdout_inputs'}
        permitted['routine_register'] = {'routine_id', 'agent_id', 'conversation_id', 'schedule_spec', 'requested_capabilities', 'enabled', 'requires_approval', 'prompt_text', 'max_retries', 'budget_usd', 'team_id'}
        permitted['connector_execute'] = {'connector_id', 'operation', 'params'}
        permitted['sculta_component'] = {'document_id', 'base_revision', 'object_id', 'name', 'spec', 'replace'}
        permitted['mobile_transfer_queue'] = {'transfer_id', 'device_id', 'artifact_path'}
        permitted['spaces_cua_invoke'] = {'owner_run_id', 'fencing_token', 'window_key', 'hwnd', 'pid', 'control_id', 'postcondition'}
        permitted['browser_space_control'] = {'session_id', 'owner_run_id', 'fencing_token', 'operation', 'url', 'selector', 'value', 'expect'}
        permitted['desktop_space_control'] = {'session_id', 'owner_run_id', 'fencing_token', 'operation', 'parameters'}
        permitted['space_members_add'] = {'act', 'space'}
        permitted.update({adapter['tool']: set(adapter['parameters']) for adapter in COMPUTER_ADAPTERS.values()})
        from .application_tools import ADAPTERS as APPLICATION_ADAPTERS
        permitted.update({adapter['tool']: set(adapter['parameters']) for adapter in APPLICATION_ADAPTERS.values()})
        from ..computer_use import ADAPTERS as COMPUTER_USE_ADAPTERS
        permitted.update({adapter['tool']: set(adapter['parameters']) for adapter in COMPUTER_USE_ADAPTERS.values()})
        if tool_name in self.dynamic_tools:
            permitted[tool_name] = tool.parameter_names
        if tool_name not in self.dynamic_tools and set(inputs) - permitted.get(tool_name, set()):
            raise ActionExecutionError('Unexpected action inputs')
        if _expected_contract is not None and (
                tool is not get_tool(tool_name)
                or (tool_name, getattr(tool, 'version', '1.0.0'),
                    json.dumps(inputs, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False))
                != _expected_contract):
            return {'operation_id': op_id, 'tool_name': tool_name, 'state': 'failed',
                    'preconditions_passed': False, 'postconditions_passed': False, 'dispatch_status': 'not_attempted',
                    'effect_status': 'not_observed', 'error': 'El contrato o adaptador revisado cambió al despachar.',
                    'duration_ms': 0, 'evidence': {}}
        if tool_name == 'file_artifact_writer' and isinstance(inputs.get('path'), str):
            candidate = Path(inputs['path'])
            candidate = (self.workspace_root / candidate) if not candidate.is_absolute() else candidate
            path_error = artifact_path_error(str(candidate))
            if path_error:
                return {'operation_id': op_id, 'tool_name': tool_name, 'state': 'failed',
                        'preconditions_passed': False, 'postconditions_passed': False,
                        'error': path_error, 'duration_ms': 0, 'evidence': {}}
            candidate = candidate.resolve()
            if not candidate.is_relative_to(self.workspace_root):
                return {'operation_id': op_id, 'tool_name': tool_name, 'state': 'failed',
                        'preconditions_passed': False, 'postconditions_passed': False,
                        'error': 'Target path is outside the authorized workspace or in a restricted system directory',
                        'duration_ms': 0, 'evidence': {}}
            inputs['path'] = str(candidate)
            if 'document' in inputs:
                if 'content' in inputs:
                    raise ActionExecutionError('Document and raw text content are mutually exclusive')
                from .document_spec import validate_document_spec
                try:
                    inputs['document'] = validate_document_spec(inputs['document'])
                except ValueError as exc:
                    raise ActionExecutionError(str(exc)) from exc
            elif not isinstance(inputs.get('content'), str) or len(inputs['content'].encode('utf-8')) > 1024 * 1024:
                raise ActionExecutionError('File content must be UTF-8 text within 1 MiB')
        if _expected_artifact is not None and (tool_name != 'file_artifact_writer' or tool is not get_tool(tool_name)
                or (inputs.get('path'), getattr(tool, 'version', None)) != _expected_artifact):
            return {'operation_id': op_id, 'tool_name': tool_name, 'state': 'failed',
                    'preconditions_passed': False, 'postconditions_passed': False, 'dispatch_status': 'not_attempted',
                    'effect_status': 'not_observed', 'error': 'El destino o adaptador revisado cambió al despachar.',
                    'duration_ms': 0, 'evidence': {}}
        with self.lock:
            existing = self._read_operation(self.db, op_id)
            if existing and self.db.execute('SELECT task_owner FROM operations WHERE operation_id=?',
                                            (op_id,)).fetchone()[0] != _task_owner:
                raise ActionExecutionError('Operation already belongs to another task or command')
        if existing:
            if existing['tool_name'] != tool_name or existing['inputs'] != inputs:
                raise ActionExecutionError('operation_id already belongs to different inputs')
            if existing.get('delivery_mode') not in (None, delivery_mode):
                raise ActionExecutionError('operation_id already belongs to a different delivery mode')
            return dict(existing, replayed=True)
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()

        # 1. Verify Preconditions
        pre_ok, pre_msg = tool.verify_preconditions(inputs)
        if not pre_ok:
            return self._filter_result(op_id, {
                'operation_id': op_id,
                'tool_name': tool_name,
                'state': 'failed',
                'preconditions_passed': False,
                'postconditions_passed': False,
                'error': f"Precondition failed: {pre_msg}",
                'duration_ms': 0.0,
                'evidence': {}
            })

        start_time = time.monotonic()
        if _validate_admission is not None:
            refusal = self._claim_owned_dispatch(
                op_id, tool_name, inputs, now_iso, delivery_mode, _task_owner, _validate_admission,
            )
            if refusal is not None:
                return refusal
        else:
            # Legacy commands retain their separate prepare and dispatch commits.
            with self.db:
                self.db.execute(
                    '''INSERT INTO operations(operation_id, tool_name, state, inputs_json, created_at, updated_at, delivery_mode, task_owner)
                       VALUES(?, ?, 'prepared', ?, ?, ?, ?, ?)''',
                    (op_id, tool_name, json.dumps(inputs), now_iso, now_iso, delivery_mode, _task_owner)
                )
            start_time = time.monotonic()
            with self.db:
                self.db.execute(
                    '''UPDATE operations SET state='running', updated_at=? WHERE operation_id=?''',
                    (dt.datetime.now(dt.timezone.utc).isoformat(), op_id)
                )

        # 4. Execute tool
        try:
            if cancel_event is not None and cancel_event.is_set():
                result = {'operation_id': op_id, 'tool_name': tool_name, 'state': 'cancelled',
                          'preconditions_passed': True, 'postconditions_passed': False,
                          'dispatch_status': 'not_attempted', 'effect_status': 'not_observed',
                          'delivery_mode': delivery_mode, 'error': 'Cancelado antes del despacho.',
                          'evidence': {'cancelled': True}, 'duration_ms': 0}
                with self.db:
                    self.db.execute("UPDATE operations SET state='cancelled',result_json=? WHERE operation_id=?", (json.dumps(result), op_id))
                return result
            # Only the allowlisted read body may overlap; all ledger access stays serialized.
            if allow_parallel_read:
                self.lock.release()
            self._record_cursor_telemetry(tool_name, inputs, {}, op_id, pending=True)
            try:
                if self.native_bridge is not None and tool_name in self.native_bridge.tools:
                    cancelled = cancel_event or threading.Event()
                    tool_res = self.native_bridge.execute(tool_name,
                        lambda: self.invoke_primitive(tool, inputs, cancelled, op_id), cancelled, op_id)
                elif hasattr(tool, 'execute_admitted'):
                    tool_res = tool.execute_admitted(inputs, self.workspace_root, cancel_event or threading.Event(), self, op_id)
                else:
                    tool_res = self.invoke_primitive(tool, inputs, cancel_event or threading.Event(), op_id)
            finally:
                if allow_parallel_read:
                    self.lock.acquire()
        except Exception as exc:
            duration_ms = (time.monotonic() - start_time) * 1000.0
            result = {
                'operation_id': op_id, 'tool_name': tool_name, 'state': 'unknown',
                'preconditions_passed': True, 'postconditions_passed': False,
                'error': f'Tool execution interrupted; inspect the possible effect before retrying: {exc}',
                'duration_ms': round(duration_ms, 2), 'evidence': {}
            }
            result.update(delivery_mode=delivery_mode, dispatch_status='unknown', effect_status='unknown')
            result = self._filter_result(op_id, result)
            with self.db:
                self.db.execute(
                    '''UPDATE operations SET state='unknown', result_json=?, duration_ms=?, updated_at=?
                       WHERE operation_id=?''',
                    (json.dumps(result), duration_ms, dt.datetime.now(dt.timezone.utc).isoformat(), op_id)
                )
            return result

        # 5. Verify Postconditions
        verification_unknown = False
        try:
            if hasattr(tool, 'verify_admitted'):
                post_ok, post_msg = tool.verify_admitted(inputs, tool_res, self, op_id)
            else:
                post_ok, post_msg = tool.verify_postconditions(inputs, tool_res)
        except Exception as exc:
            post_ok = False
            post_msg = f'Cannot verify the possible effect; inspect it before retrying: {exc}'
            verification_unknown = True
        duration_ms = (time.monotonic() - start_time) * 1000.0
        acknowledged_only = tool_res.evidence.get('verification') == 'uia_invoke_acknowledged'
        if acknowledged_only:
            post_ok = False
            tool_res.evidence.update(reconciliation_required=True, effect_uncertain=True)
            post_msg = 'La pulsación fue entregada; el resultado de la aplicación necesita verificación. No se repetirá automáticamente.'
        final_state = ('unknown' if verification_unknown or tool_res.evidence.get('effect_uncertain') else
                       'cancelled' if tool_res.evidence.get('cancelled') is True else
                       'succeeded' if (tool_res.success and post_ok) else 'failed')
        err_msg = None if final_state == 'succeeded' else (tool_res.error or post_msg)

        result = {
            'operation_id': op_id,
            'tool_name': tool_name,
            'state': final_state,
            'preconditions_passed': True,
            'postconditions_passed': post_ok,
            'output': tool_res.output,
            'error': err_msg,
            'duration_ms': round(duration_ms, 2),
            'evidence': tool_res.evidence,
            'delivery_mode': delivery_mode,
            'dispatch_status': ('delivered' if tool_res.success or acknowledged_only or tool_res.evidence.get('dispatch_status') == 'delivered' or tool_res.evidence.get('verification') == 'process_exit'
                                else 'unknown' if final_state == 'unknown' else 'rejected'),
            'effect_status': 'confirmed' if final_state == 'succeeded' else 'partial' if tool_res.evidence.get('partial_effect') else 'unknown' if final_state == 'unknown' else 'not_observed',
        }
        result = self._filter_result(op_id, result)
        final_state = result['state']
        if final_state == 'succeeded':
            self._record_cursor_telemetry(tool_name, inputs, result, op_id)
        elif acknowledged_only and final_state == 'unknown':
            # The press reached the control but its effect is unconfirmed: show it as still in progress, never as done.
            self._record_cursor_telemetry(tool_name, inputs, result, op_id, pending=True)
        # State and complete receipt must commit together, including across a power loss.
        with self.db:
            self.db.execute('''UPDATE operations SET state=?,result_json=?,evidence_json=?,duration_ms=?,updated_at=?
                               WHERE operation_id=?''',
                            (final_state, json.dumps(result), json.dumps(result['evidence'] or {}), duration_ms,
                             dt.datetime.now(dt.timezone.utc).isoformat(), op_id))
        return result
