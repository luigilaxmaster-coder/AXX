"""Parallel Spaces Challenge. Distinguishes fixture checks from live acceptance."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from spaces_evidence import verify_evidence, verify_cloud_evidence, verify_desktop_cloud

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CRITERIA = (
    'Space persistente', 'Provisionamiento idempotente', 'Asignación de Act',
    'Arrastre nativo', 'Smart Intake', 'Delegación natural', 'Space Gallery',
    'Preview real', 'Viewer funcional', 'Cua Driver real', 'Ejecución en segundo plano',
    'Concurrencia', 'Preservación del foco', 'Cursores auténticos', 'Aislamiento de recursos',
    'Preservación de originales', 'Handoff', 'Team Spaces', 'Hibernación', 'Reanudación',
    'Recuperación tras reinicio', 'Fencing', 'Control humano', 'Cancelación', 'Deduplicación',
    'Ollama Cloud', 'ChatGPT AX Connect', 'Desktop Space real', 'Remote Space real',
    'Companion', 'Configuración global', 'Rendimiento', 'Seguridad', 'Grabaciones verificadas',
)


def write_reports(output, report):
    """Write derived reports beside the receipt without changing prior run directories."""
    output.parent.mkdir(parents=True, exist_ok=True)
    def write_json(name, data):
        (output.parent / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    write_json('capability_matrix.json', report['criteria'])
    write_json('benchmark_spaces.json', report['benchmark'])
    summary = [f"# PROJECT OMEGA IV — {report['verdict']}", '',
               f"Fuente `{report['source_commit']}`", '',
               'Las pruebas de fixtures no acreditan aceptación del binario instalado.', '']
    summary += [f"- {c['id']} {c['name']} — {c['status']} ({c['scope']})" for c in report['criteria']]
    summary += ['', '## Limitaciones', *['- ' + x for x in report['limitations']]]
    (output.parent / 'SUMMARY_SPACES.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
    rows = ''.join('<tr>' + ''.join('<td>' + html.escape(str(c[k])) + '</td>' for k in ('id', 'name', 'status', 'scope')) + '</tr>' for c in report['criteria'])
    page = ('<!doctype html><html lang="es"><meta charset="utf-8"><title>OMEGA IV</title>'
            '<style>body{font:16px system-ui;max-width:1000px;margin:2rem auto}td,th{padding:.4rem;border-bottom:1px solid #ccc;text-align:left}</style>'
            '<h1>PROJECT OMEGA IV — PARTIAL</h1><p>Fuente ' + html.escape(report['source_commit']) +
            '</p><p>Los fixtures no acreditan aceptación del binario instalado.</p>'
            '<table><tr><th>Gate</th><th>Criterio</th><th>Estado</th><th>Alcance</th></tr>' + rows + '</table></html>')
    (output.parent / 'REPORT_SPACES.html').write_text(page, encoding='utf-8')
    names = [output.name, 'capability_matrix.json', 'benchmark_spaces.json', 'SUMMARY_SPACES.md', 'REPORT_SPACES.html']
    hashes = {name: hashlib.sha256((output.parent / name).read_bytes()).hexdigest() for name in names}
    write_json('manifest.json', {'source_commit': report['source_commit'], 'files_sha256': hashes,
                                 'scope': 'source fixtures and verified native/installed receipts; see acceptance.json criteria for per-gate scope'})
    hashes['manifest.json'] = hashlib.sha256((output.parent / 'manifest.json').read_bytes()).hexdigest()
    (output.parent / 'checksums.sha256').write_text(''.join(f'{digest}  {name}\n' for name, digest in hashes.items()), encoding='utf-8')


class FixtureMissions:
    def __init__(self):
        self.rows = {}
        self.lock = threading.Lock()

    def start_mission(self, **kwargs):
        assert kwargs['async_run'] and kwargs['enforce_reserve']
        with self.lock:
            mid = 'fixture-' + str(len(self.rows))
            self.rows[mid] = {'status': 'running', 'events': []}
            return {'mission_id': mid}

    def get_mission(self, mid):
        return self.rows[mid]

    def pause_mission(self, mid):
        return {'paused': True}


def exercise_spaces(root):
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.spaces import SpacesService
    db = root / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, root / 'spaces', leases)
    missions = FixtureMissions()
    service.bind_missions(missions)
    try:
        spaces = service.listing()['spaces']
        assert len(spaces) == 12 and len({s['owner_act_id'] for s in spaces}) == 12
        def run(space):
            return service.run(space['space_id'], {'instruction': 'Prepare a fixture report', 'revision': space['revision']})
        with ThreadPoolExecutor(max_workers=12) as pool:
            runs = list(pool.map(run, spaces))
        assert len(missions.rows) == 12
        assert run(spaces[0])['mission']['mission_id'] == runs[0]['mission']['mission_id']
        sid, mid = spaces[0]['space_id'], runs[0]['mission']['mission_id']
        assert service.control_run(sid, {'mission_id': mid, 'action': 'pause'})['receipt']['paused']
        missions.rows[mid]['status'] = 'completed'
        detail = service.detail(sid)
        assert detail['missions'][0]['status'] == 'COMPLETED'
        project = root / 'project'; project.mkdir()
        (project / 'readme.txt').write_text('fixture', encoding='utf-8')
        (project / '.env').write_text('excluded fixture', encoding='utf-8')
        space, resource = service.intake(sid, str(project))
        space, prepared = service.prepare_resource(sid, {'resource_id': resource['resource_id'], 'revision': space['revision']})
        copied = service.handoff(sid, {'resource_id': prepared['resource_id'], 'revision': space['revision'],
                                      'target_space_id': spaces[1]['space_id']})
        assert (Path(copied['path']) / 'readme.txt').read_text(encoding='utf-8') == 'fixture'
        assert not (Path(copied['path']) / '.env').exists() and (project / '.env').exists()
        assert copied['verified_sha256'] == resource['sha256']
    finally:
        service.close(); leases.close()
    leases = ResourceLeaseManager(db); service = SpacesService(db, root / 'spaces', leases)
    try:
        assert len(service.listing()['spaces']) == 12
        service.bind_missions(missions)
        assert any(m['status'] == 'UNCERTAIN' for m in service.detail(spaces[1]['space_id'])['missions'])
    finally:
        service.close(); leases.close()
    return {'spaces': 12, 'mission_engine': 'fixture', 'deduplication': True, 'project_handoff': True,
            'restart_uncertainty_preserved': True}


def exercise_browser(root):
    import base64
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.browser_sessions import BrowserSessionManager
    from backend.workspaces.space_browser import SpaceBrowserBindings
    from backend.workspaces.spaces import SpacesService
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    db = root / 'browser.db'; leases = ResourceLeaseManager(db)
    manager = BrowserSessionManager(leases, profiles_root=root / 'profiles')
    spaces = SpacesService(db, root / 'browser-spaces', leases)
    bindings = SpaceBrowserBindings(spaces, manager, leases)
    space = spaces.create({'owner_act_id': 'SCOUT', 'space_type': 'BROWSER', 'idempotency_key': 'fixture'})
    sid = space['space_id']
    start = bindings.provision(sid)
    executor = ActionExecutor(db, root / 'artifacts'); executor.runtime_services['spaces_browser_manager'] = manager
    service = CommandService(executor)
    try:
        for operation in ('start', 'observe', 'stop'):
            inputs = start | {'operation': operation} if operation != 'stop' else bindings.operation(sid, 'stop')
            pending = service.prepare('axx.spaces.browser.control', inputs)
            result = service.execute(pending['operation_id'], approved=True)
            if result['state'] != 'succeeded':
                raise RuntimeError('Browser fixture failed at ' + operation)
            if operation == 'start':
                assert base64.b64decode(bindings.preview(sid), validate=True).startswith(bytes.fromhex('ffd8'))
        bindings.release(sid)
    finally:
        bindings.close(); service.close(); executor.close(); spaces.close(); leases.close()
    return 'PASS_NATIVE_FIXTURE'


INSTALLED_PROBE_CHECKS = (
    'dedup_ok', 'team_space_created', 'resource_intake_ok', 'resource_prepare_ok',
    'handoff_verified_ok', 'originals_preserved_ok', 'hibernate_ok', 'resume_ok',
    'persistence_restart_ok', 'resume_after_restart_ok', 'restart_new_instance',
    'seeded_spaces_after_restart_ok', 'lease_exclusive_conflict_rejected',
    'fencing_token_monotonic', 'uia_route_requires_feature_flag', 'unauthenticated_rejected',
    'invalid_space_id_rejected', 'stale_revision_rejected',
)


def verify_installed_probe(path: Path):
    """Validate a spaces probe receipt taken against the installed Axx.exe."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    if receipt.get('result') != 'PASS':
        raise SystemExit(f'Installed probe did not PASS: {path}')
    required = ('created_space_type', 'space_listed_after_create', 'space_detail_retrieved',
                'hibernate_ok', 'resume_ok', 'deleted')
    if not all(receipt.get(k) for k in required) or receipt.get('created_space_type') != 'LIGHT':
        raise SystemExit(f'Installed probe receipt is incomplete: {path}')
    installed_exe = Path(receipt.get('installed_exe', ''))
    sha = receipt.get('installed_exe_sha256', '').lower()
    if len(sha) != 64:
        raise SystemExit(f'Installed probe executable hash missing: {path}')
    if installed_exe.is_file():
        actual = hashlib.sha256(installed_exe.read_bytes()).hexdigest().lower()
        if actual != sha:
            raise SystemExit('Installed probe executable hash differs from the installed Axx.exe')
    probe_version = int(receipt.get('probe_version') or 1)
    checks = {k: receipt.get(k) is True for k in INSTALLED_PROBE_CHECKS}
    if probe_version >= 2:
        if not all(checks.values()):
            failed = sorted(k for k, ok in checks.items() if not ok)
            raise SystemExit(f'Installed probe v2 checks failed: {failed}')
        if receipt.get('background_flag_restored_default') is not True:
            raise SystemExit('Installed probe did not restore the background feature flag')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'probe_version': probe_version,
        'installed_exe': str(installed_exe),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'existing_spaces_count': receipt.get('existing_spaces_count'),
        'data_scope': receipt.get('data_scope'),
        'checks': checks,
        'latency_ms': receipt.get('latency_ms'),
        'scope': receipt.get('scope'),
    }


def verify_ax_connect_probe(path: Path):
    """Validate a real AX Connect Spaces probe that respected the 30% reserve."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    quota = receipt.get('quota_snapshot') or {}
    windows = quota.get('windows') or []
    minimum = min((w.get('remaining_percent', 100) for w in windows if isinstance(w, dict)), default=None)
    if (receipt.get('result') != 'BLOCKED_PROVIDER_QUOTA' or receipt.get('inference_called') is not False
            or receipt.get('source_dirty') is not False
            or quota.get('personal_reserve_percent', 0) < 30
            or quota.get('ordinary_usage_allowed') is not False
            or minimum is None or minimum > 30
            or not any(e.get('event_type') == 'provider.quota_blocked'
                       for e in receipt.get('events', []) if isinstance(e, dict))):
        raise SystemExit(f'Invalid AX Connect reserve probe receipt: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'result': receipt['result'],
        'source_commit': receipt.get('source_commit'),
        'provider_status': receipt.get('provider_status'),
        'personal_reserve_percent': quota.get('personal_reserve_percent'),
        'ordinary_usage_allowed': quota.get('ordinary_usage_allowed'),
        'minimum_window_remaining_percent': minimum,
        'inference_called': False,
    }


def verify_installed_recovery_probe(path: Path, expected_sha: str | None):
    """Validate installed-binary recovery of a mission interrupted by a real process kill."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    before = receipt.get('before_kill') or {}
    after = receipt.get('after_restart') or {}
    if (receipt.get('kind') != 'SPACES_INSTALLED_RECOVERY_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or receipt.get('recovery_uncertain_ok') is not True
            or receipt.get('no_automatic_rerun_ok') is not True
            or str(before.get('api_status', '')).upper() != 'RUNNING'
            or str(after.get('api_status', '')).upper() != 'UNCERTAIN'
            or not before.get('mission_id') or before.get('mission_id') != after.get('mission_id')):
        raise SystemExit(f'Invalid installed recovery probe receipt: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'mission_id': before.get('mission_id'),
        'before_kill': before,
        'after_restart': after,
        'recovery_uncertain_ok': True,
        'no_automatic_rerun_ok': True,
    }


def verify_installed_drag_probe(path: Path, expected_sha: str | None):
    """Validate real OS Explorer-to-Notch drag-and-drop on the installed binary."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    observed = receipt.get('drop_observed') or {}
    events = receipt.get('tauri_drag_events') or []
    drop_events = [e for e in events if isinstance(e, dict) and e.get('name') == 'tauri://drag-drop']
    if (receipt.get('kind') != 'SPACES_INSTALLED_NATIVE_DRAG_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or receipt.get('native_drag_delivered') is not True
            or observed.get('has_receipt') is not True or observed.get('has_fixture') is not True
            or not drop_events
            or not any('AXXDragFixture.txt' in item for item in observed.get('shelf_items') or [])):
        raise SystemExit(f'Invalid installed native drag probe receipt: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'input_source': receipt.get('input_source'),
        'receipt_text': observed.get('receipt_text'),
        'shelf_items': observed.get('shelf_items'),
        'drop_events': drop_events[-2:],
        'explorer': receipt.get('explorer'),
    }


def verify_installed_viewer_probe(path: Path, expected_sha: str | None):
    """Validate Browser Space preview/viewer/human-takeover evidence from the installed binary."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    frame = receipt.get('viewer_frame') or {}
    if (receipt.get('kind') != 'SPACES_INSTALLED_VIEWER_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or receipt.get('space_type') != 'BROWSER'):
        raise SystemExit(f'Invalid installed viewer probe receipt: {path}')
    required_true = (
        'browser_started', 'browser_preview_jpeg', 'viewer_opened', 'viewer_frame_ok',
        'human_takeover_ok', 'human_returned_ok', 'agent_control_restored', 'viewer_closed',
        'browser_stopped', 'browser_released',
    )
    if any(receipt.get(k) is not True for k in required_true):
        raise SystemExit(f'Installed viewer probe checks are incomplete: {path}')
    if not ((receipt.get('agent_navigate_while_human') or {}).get('blocked') is True
            and (receipt.get('exclusive_takeover') or {}).get('blocked') is True
            and frame.get('frame_id') == 1 and frame.get('jpeg_magic') is True
            and int(receipt.get('browser_preview_bytes') or 0) > 100):
        raise SystemExit(f'Installed viewer probe evidence is incomplete: {path}')
    foreground = receipt.get('foreground_window') or {}
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'browser_preview_bytes': receipt.get('browser_preview_bytes'),
        'viewer_frame': frame,
        'human_takeover': receipt.get('human_takeover'),
        'agent_navigate_while_human': receipt.get('agent_navigate_while_human'),
        'exclusive_takeover': receipt.get('exclusive_takeover'),
        'human_returned': receipt.get('human_returned'),
        'foreground_window': foreground,
    }


def verify_installed_portal_probe(path: Path, expected_sha: str | None):
    """Validate installed WebView2 Spaces portal gallery, natural mission dispatch and cursor guard."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    gallery = receipt.get('gallery') or {}
    delegation = receipt.get('natural_delegation') or {}
    cursor = receipt.get('virtual_cursor_guard') or {}
    intake = receipt.get('smart_intake') or {}
    provider = receipt.get('provider_config') or {}
    if (receipt.get('kind') != 'SPACES_INSTALLED_PORTAL_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or provider.get('secret_recorded') is not False
            or receipt.get('renderer_ready') is not True
            or receipt.get('gallery_ok') is not True
            or receipt.get('virtual_cursor_guard_ok') is not True
            or receipt.get('smart_intake_ok') is not True
            or receipt.get('natural_delegation_dispatched') is not True):
        raise SystemExit(f'Invalid installed portal probe receipt: {path}')
    if not (int(gallery.get('option_count') or 0) >= 12
            and int(gallery.get('distinct_space_ids') or 0) >= 12
            and gallery.get('has_forge') is True
            and delegation.get('api_mission_found') is True
            and delegation.get('mission_id') and delegation.get('portal_status_text')
            and intake.get('preview_visible') is True
            and intake.get('backend_resource_registered') is True
            and intake.get('originals_preserved') is True):
        raise SystemExit(f'Installed portal probe evidence is incomplete: {path}')
    if not (cursor.get('available') is True and cursor.get('rejectedUncorrelated') is True
            and cursor.get('rejectedDecorative') is True and cursor.get('acceptedCorrelated') is True):
        raise SystemExit(f'Installed portal cursor guard evidence is incomplete: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'gallery': gallery,
        'smart_intake': intake,
        'natural_delegation': delegation,
        'virtual_cursor_guard': cursor,
    }


def verify_installed_desktop_ui_probe(path: Path, expected_sha: str | None):
    """Validate installed WebView2 portal desktop delegation with UI-approved desktop step."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    context = receipt.get('mission_context') or {}
    step = receipt.get('step_approval') or {}
    cancel = receipt.get('cancel_ui') or {}
    if (receipt.get('kind') != 'SPACES_INSTALLED_DESKTOP_UI_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or receipt.get('desktop_started') is not True
            or receipt.get('desktop_preview_visible') is not True
            or receipt.get('step_approved_in_ui') is not True
            or str(step.get('state')) != 'succeeded'
            or receipt.get('mission_completed_or_cancelled') is not True
            or str(cancel.get('final_status', '')).upper() not in ('COMPLETED', 'CANCELLED')
            or receipt.get('desktop_goal_sent') is not True
            or receipt.get('desktop_stopped') is not True
            or (receipt.get('desktop_stop') or {}).get('ui_stop_ok') is not True
            or context.get('provider') != 'ollama_cloud'
            or context.get('desktop_goal') != {'window_title': 'AXX Space Message'}
            or not (receipt.get('pending_step') or {}).get('operation_id')):
        raise SystemExit(f'Invalid installed desktop UI probe receipt: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'desktop_space': receipt.get('desktop_space'),
        'pending_step': receipt.get('pending_step'),
        'step_approval': step,
        'final_status': str(cancel.get('final_status', '')).upper(),
        'desktop_stop': receipt.get('desktop_stop'),
        'mission_context': context,
    }


def verify_installed_concurrency_probe(path: Path, expected_sha: str | None):
    """Validate three real concurrent Spaces missions and foreground preservation on the installed binary."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    missions = receipt.get('missions') or []
    fg = receipt.get('foreground_window') or {}
    if (receipt.get('kind') != 'SPACES_INSTALLED_CONCURRENCY_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or receipt.get('concurrency_ok') is not True
            or receipt.get('background_execution_ok') is not True
            or receipt.get('all_completed') is not True
            or float(receipt.get('overlap_ms') or 0) <= 0
            or fg.get('preserved') is not True
            or len(missions) != 3
            or int((receipt.get('resources') or {}).get('mission_samples') or 0) <= 0
            or float((receipt.get('resources') or {}).get('peak_rss_mb') or 0) <= 0
            or any(m.get('final_status') != 'COMPLETED' or m.get('db_status') != 'completed' for m in missions)):
        raise SystemExit(f'Invalid installed concurrency probe receipt: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'missions': [{k: m.get(k) for k in ('act', 'space_id', 'mission_id', 'final_status', 'db_status')} for m in missions],
        'overlap_ms': receipt.get('overlap_ms'),
        'common_overlap_ms': receipt.get('common_overlap_ms'),
        'observed_overlap_sec': receipt.get('observed_overlap_sec'),
        'elapsed_sec': receipt.get('elapsed_sec'),
        'foreground_window': fg,
        'resources': {k: v for k, v in (receipt.get('resources') or {}).items() if k != 'series'},
    }


def verify_installed_team_probe(path: Path, expected_sha: str | None):
    """Validate installed WebView2 Team Space created in the portal UI with a collaborative mission."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    space = receipt.get('team_space') or {}
    graph = receipt.get('task_graph') or {}
    context = receipt.get('mission_context') or {}
    dispatch = receipt.get('dispatch') or {}
    members = set(space.get('member_act_ids') or [])
    node_acts = [str(a) for a in (graph.get('node_acts') or [])]
    member_acts = set(graph.get('member_acts_executed') or [])
    if (receipt.get('kind') != 'SPACES_INSTALLED_TEAM_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or receipt.get('team_space_created_in_ui') is not True
            or space.get('display_name') != 'OMEGA4 Team UI'
            or len(members) < 2 or space.get('owner_act_id') not in members
            or receipt.get('mission_completed') is not True
            or receipt.get('context_members_ok') is not True
            or set(context.get('member_act_ids') or []) != members
            or context.get('owner_act_id') != space.get('owner_act_id')
            or receipt.get('collaborative_plan_ok') is not True
            or graph.get('owner_included') is not True
            or graph.get('authorized_acts_only') is not True
            or len(member_acts) < 2 or not member_acts <= members
            or space.get('owner_act_id') not in node_acts
            or receipt.get('portal_shows_mission') is not True
            or receipt.get('portal_team_space_visible') is not True
            or not dispatch.get('mission_id')
            or str(receipt.get('final_status')).upper() != 'COMPLETED'):
        raise SystemExit(f'Invalid installed team probe receipt: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'team_space': space,
        'dispatch': dispatch,
        'final_status': str(receipt.get('final_status')).upper(),
        'activity_acts': receipt.get('activity_acts'),
        'task_graph': graph,
        'mission_context': context,
        'portal_shows_mission': receipt.get('portal_shows_mission'),
        'portal_team_space_visible': receipt.get('portal_team_space_visible'),
    }


def verify_installed_cursors_fencing_probe(path: Path, expected_sha: str | None):
    """Validate real installed-binary cursor telemetry + DOM overlay + fencing without feature flags."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    frames = receipt.get('cursor_frames') or []
    node = next((n for n in (receipt.get('dom_nodes') or []) if n.get('agentId') == 'CUA'), None)
    if (receipt.get('kind') != 'SPACES_INSTALLED_CURSORS_FENCING_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or receipt.get('cursors_end_to_end_ok') is not True
            or receipt.get('fencing_ok') is not True
            or receipt.get('no_flags_toggled') is not True
            or receipt.get('background_flag_before') is not False
            or receipt.get('background_flag_after') is not False
            or receipt.get('action_confirmed') is not True
            or receipt.get('cursor_frame_ok') is not True
            or receipt.get('dom_node_ok') is not True
            or not frames or not node
            or receipt.get('lease_conflict_rejected') is not True
            or receipt.get('stale_fencing_rejected') is not True
            or (receipt.get('lease_generation') or {}).get('monotonic') is not True
            or receipt.get('emergency_revocation_ok') is not True
            or receipt.get('uncertain_detected') is not True
            or receipt.get('uncertain_no_duplicate_cursor') is not True
            or receipt.get('uncertain_retry_no_replay') is not True
            or receipt.get('restart_new_instance') is not True
            or receipt.get('restart_stale_rejected') is not True):
        raise SystemExit(f'Invalid installed cursors/fencing probe receipt: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'window': receipt.get('window'),
        'lease_initial': receipt.get('lease_initial'),
        'cursor_frames': frames,
        'dom_node': node,
        'lease_generation': receipt.get('lease_generation'),
        'stale_result': receipt.get('stale_result'),
        'uncertain_result': {k: (receipt.get('uncertain_result') or {}).get(k) for k in ('state', 'output', 'evidence')},
        'restart_new_instance': receipt.get('restart_new_instance'),
        'restart_stale_rejected': receipt.get('restart_stale_rejected'),
        'background_flag_before': receipt.get('background_flag_before'),
        'background_flag_after': receipt.get('background_flag_after'),
    }


def verify_cua_real_app_probe(path: Path):
    """Validate pinned Cua driver control of a real third-party Windows app (Calculator)."""
    import runpy
    receipt = json.loads(path.read_text(encoding='utf-8'))
    pins = runpy.run_path(str(ROOT / 'scripts/setup-spaces-cua.py'))
    window = receipt.get('window') or {}
    reset = receipt.get('reset_result') or {}
    action = receipt.get('action_result') or {}
    action_out = action.get('output') or {}
    reset_out = reset.get('output') or {}
    if (receipt.get('kind') != 'SPACES_CUA_REAL_APP_PROBE' or receipt.get('result') != 'PASS'
            or str(receipt.get('driver_sha256', '')).lower() != str(pins['EXE_SHA256']).lower()
            or receipt.get('driver_version') != pins['VERSION']
            or window.get('is_system_calculator') is not True
            or receipt.get('reset_ok') is not True
            or receipt.get('action_confirmed') is not True
            or str(reset.get('state')) != 'succeeded' or reset_out.get('verified') is not True
            or str(action.get('state')) != 'succeeded' or action_out.get('verified') is not True
            or action_out.get('executed') is not True or action_out.get('status') != 'confirmed'):
        raise SystemExit(f'Invalid Cua real-app probe receipt: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'driver_version': receipt.get('driver_version'),
        'driver_sha256': receipt.get('driver_sha256'),
        'target_app': receipt.get('target_app'),
        'window': window,
        'reset_result': reset,
        'action_result': action,
    }


def verify_recording_receipt(path: Path, expected_sha: str | None):
    """Validate a real installed-binary recording against ffprobe, manifest and checksums."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    checks = receipt.get('checks') or {}
    executable = receipt.get('manifest_executable') or {}
    executable_sha = str(executable.get('sha256', '')).lower()
    if (receipt.get('kind') != 'INSTALLED_RECORDING_VERIFICATION' or receipt.get('result') != 'PASS'
            or not checks or any(v is not True for v in checks.values())
            or len(executable_sha) != 64
            or receipt.get('manifest_version') != '0.33.0'
            or receipt.get('codec') != 'h264' or receipt.get('width') != 1920 or receipt.get('height') != 1080
            or int(receipt.get('frames') or 0) <= 0 or float(receipt.get('duration_sec') or 0) <= 0
            or not isinstance(receipt.get('recording_sha256'), str) or len(receipt['recording_sha256']) != 64):
        raise SystemExit(f'Invalid recording verification receipt: {path}')
    prior_build = bool(expected_sha and executable_sha != expected_sha.lower())
    return {
        'recorded_on_prior_0_33_0_build': prior_build,
        'recorded_executable_sha256': executable_sha,
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'recording_sha256': receipt.get('recording_sha256'),
        'bytes': receipt.get('bytes'),
        'duration_sec': receipt.get('duration_sec'),
        'frames': receipt.get('frames'),
        'codec': receipt.get('codec'),
        'width': receipt.get('width'),
        'height': receipt.get('height'),
        'manifest_source_commit': receipt.get('manifest_source_commit'),
        'manifest_version': receipt.get('manifest_version'),
        'manifest_executable': executable,
        'scope': receipt.get('scope'),
    }


def verify_installed_missions_probe(path: Path, expected_sha: str | None):
    """Validate real Ollama Cloud missions run by the installed Spaces engine in an isolated profile."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    cancel = receipt.get('cancel_probe') or {}
    completion = receipt.get('global_config_probe') or {}
    provider = receipt.get('provider_config') or {}
    events = completion.get('model_events') or []
    sha = str(receipt.get('installed_exe_sha256', '')).lower()
    if (receipt.get('kind') != 'SPACES_INSTALLED_MISSIONS_PROBE' or receipt.get('result') != 'PASS'
            or receipt.get('data_scope') != 'isolated-temp-profile'
            or (expected_sha and sha != expected_sha.lower())
            or provider.get('secret_recorded') is not False
            or provider.get('credential_injected_via_env') is not True):
        raise SystemExit(f'Invalid installed missions probe receipt: {path}')
    if (cancel.get('cancel_ok') is not True or str(cancel.get('final_status', '')).upper() != 'CANCELLED'
            or cancel.get('control_request_observed') != 'cancel' or cancel.get('db_status') != 'cancelled'
            or cancel.get('model_calls') != 0):
        raise SystemExit(f'Installed cancellation probe did not pass: {path}')
    if (completion.get('global_config_ok') is not True
            or str(completion.get('final_status', '')).upper() != 'COMPLETED'
            or completion.get('db_status') != 'completed'
            or not events
            or any(e.get('provider') != 'ollama_cloud' or e.get('verification_status') != 'CONFIRMED'
                   or not e.get('model_id') for e in events)):
        raise SystemExit(f'Installed global-config mission probe did not pass: {path}')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'provider_config': provider,
        'cancel': {
            'mission_id': cancel.get('mission_id'),
            'total_ms': cancel.get('cancel_total_ms'),
            'final_status': cancel.get('final_status'),
            'db_status': cancel.get('db_status'),
            'model_calls': cancel.get('model_calls'),
            'estimated_usd': cancel.get('estimated_usd'),
        },
        'global_config': {
            'mission_id': completion.get('mission_id'),
            'total_ms': completion.get('total_ms'),
            'final_status': completion.get('final_status'),
            'db_status': completion.get('db_status'),
            'estimated_usd': completion.get('estimated_usd'),
            'model_events': events,
        },
    }


def verify_performance_receipt(path: Path, expected_sha: str | None):
    receipt = json.loads(path.read_text(encoding='utf-8'))
    if (receipt.get('result') != 'PASS' or receipt.get('kind') != 'INSTALLED_PERFORMANCE'
            or (expected_sha and str(receipt.get('installed_exe_sha256', '')).lower() != expected_sha.lower())):
        raise SystemExit(f'Invalid installed performance receipt: {path}')
    ui = ((receipt.get('measurements') or {}).get('ui_open_ms') or {})
    backend = (receipt.get('measurements') or {}).get('backend_status_ms') or {}
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe_sha256': receipt.get('installed_exe_sha256'),
        'ui_open_p95_ms': {k: (v or {}).get('p95') for k, v in ui.items() if isinstance(v, dict)},
        'backend_status_p95_ms': backend.get('p95'),
        'process_tree': receipt.get('process_tree'),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--driver', type=Path)
    parser.add_argument('--browser', action='store_true')
    parser.add_argument('--desktop-receipt', type=Path)
    parser.add_argument('--remote-receipt', type=Path)
    parser.add_argument('--desktop-mission-receipt', type=Path)
    parser.add_argument('--desktop-cloud-receipt', type=Path)
    parser.add_argument('--installed-probe', type=Path)
    parser.add_argument('--ax-connect-receipt', type=Path)
    parser.add_argument('--installed-missions-receipt', type=Path)
    parser.add_argument('--installed-viewer-receipt', type=Path)
    parser.add_argument('--installed-drag-receipt', type=Path)
    parser.add_argument('--installed-recovery-receipt', type=Path)
    parser.add_argument('--installed-portal-receipt', type=Path)
    parser.add_argument('--installed-concurrency-receipt', type=Path)
    parser.add_argument('--installed-desktop-ui-receipt', type=Path)
    parser.add_argument('--installed-team-receipt', type=Path)
    parser.add_argument('--cua-real-app-receipt', type=Path)
    parser.add_argument('--installed-cursors-receipt', type=Path)
    parser.add_argument('--isolation-audit-receipt', type=Path)
    parser.add_argument('--recording-receipt', type=Path)
    parser.add_argument('--performance-receipt', type=Path)
    parser.add_argument('--companion-receipt', type=Path)
    parser.add_argument('--cloud-evidence', nargs=2, action='append', default=[], metavar=('RECEIPT','VERIFICATION'))
    args = parser.parse_args()
    if args.output.exists() or any((args.output.parent / name).exists() for name in
            ('manifest.json', 'checksums.sha256', 'REPORT_SPACES.html', 'SUMMARY_SPACES.md')):
        parser.error('Use a new run directory to preserve existing evidence')
    import atexit
    from backend.workspaces.coordination import OperationLock
    acceptance_lock = OperationLock(ROOT, 'acceptance', revision=None)
    acceptance_lock.acquire()
    atexit.register(acceptance_lock.release)
    started = time.perf_counter()
    cloud_evidence = {}
    for receipt, verification in args.cloud_evidence:
        cloud_evidence.update(verify_cloud_evidence(receipt, verification))
    installed_probe = verify_installed_probe(args.installed_probe) if args.installed_probe else None
    installed_missions = (verify_installed_missions_probe(
        args.installed_missions_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_missions_receipt else None)
    installed_viewer = (verify_installed_viewer_probe(
        args.installed_viewer_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_viewer_receipt else None)
    installed_drag = (verify_installed_drag_probe(
        args.installed_drag_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_drag_receipt else None)
    installed_recovery = (verify_installed_recovery_probe(
        args.installed_recovery_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_recovery_receipt else None)
    installed_portal = (verify_installed_portal_probe(
        args.installed_portal_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_portal_receipt else None)
    installed_concurrency = (verify_installed_concurrency_probe(
        args.installed_concurrency_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_concurrency_receipt else None)
    installed_desktop_ui = (verify_installed_desktop_ui_probe(
        args.installed_desktop_ui_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_desktop_ui_receipt else None)
    installed_team = (verify_installed_team_probe(
        args.installed_team_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_team_receipt else None)
    cua_real_app = verify_cua_real_app_probe(args.cua_real_app_receipt) if args.cua_real_app_receipt else None
    installed_cursors = (verify_installed_cursors_fencing_probe(
        args.installed_cursors_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.installed_cursors_receipt else None)
    isolation_audit = None
    if args.isolation_audit_receipt:
        isolation_audit = json.loads(args.isolation_audit_receipt.read_text(encoding='utf-8'))
        if isolation_audit.get('kind') != 'SPACES_ISOLATION_AUDIT' or isolation_audit.get('result') != 'PASS':
            raise SystemExit(f'Invalid isolation audit receipt: {args.isolation_audit_receipt}')
        isolation_audit = {'receipt_sha256': hashlib.sha256(args.isolation_audit_receipt.read_bytes()).hexdigest(),
                           'classification': isolation_audit.get('classification'),
                           'surfaces': isolation_audit.get('surfaces'), 'fixes': isolation_audit.get('fixes')}
    recording = (verify_recording_receipt(
        args.recording_receipt,
        installed_probe['installed_exe_sha256'] if installed_probe else None)
        if args.recording_receipt else None)
    ax_connect_probe = verify_ax_connect_probe(args.ax_connect_receipt) if args.ax_connect_receipt else None
    performance = (verify_performance_receipt(args.performance_receipt,
                    installed_probe['installed_exe_sha256'] if installed_probe else None)
                   if args.performance_receipt else None)
    companion = None
    if args.companion_receipt:
        from scripts.companion_contract import validate_receipt
        try:
            companion_receipt = validate_receipt(ROOT, args.companion_receipt)
        except Exception as exc:
            raise SystemExit(f'Invalid companion receipt: {exc}')
        companion = {'receipt_sha256': hashlib.sha256(args.companion_receipt.read_bytes()).hexdigest(),
                     'result': companion_receipt.get('result'),
                     'versions': companion_receipt.get('versions')}
    native_evidence = {}
    for label, path, scope in (
        ('desktop',args.desktop_receipt,'native WSL X11 via CommandService and ActionExecutor'),
        ('remote',args.remote_receipt,'pinned SSH loopback, paired authority and WSL X11'),
        ('desktop_mission',args.desktop_mission_receipt,'native WSL, deterministic planner and test approval'),
        ('desktop_cloud',args.desktop_cloud_receipt,'source runtime, real Ollama vision, synthetic WSL editor workflow')):
        if path:
            receipt = verify_desktop_cloud(path) if label == 'desktop_cloud' else verify_evidence(path,scope)
            native_evidence[label] = {'source_commit':receipt['source']['commit'],
                'receipt_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'scope':scope}
            if label == 'remote':
                native_evidence[label]['external_host_verified'] = receipt.get('external_host_verified') is True
    started_utc = datetime.now(timezone.utc).isoformat()
    gates = {f'SPC-{n:02}': 'NOT_VERIFIED' for n in range(1, 35)}
    if 'desktop' in native_evidence: gates['SPC-28'] = 'PASS_NATIVE_DESKTOP_FIXTURE'
    if 'remote' in native_evidence: gates['SPC-29'] = 'PASS_SSH_LOOPBACK_FIXTURE'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp); spaces = exercise_spaces(root)
        for n in (1, 2, 3, 12, 15, 16, 17, 21, 25):
            gates[f'SPC-{n:02}'] = 'PASS_SOURCE_FIXTURE'
        fixture_ms = round((time.perf_counter() - started) * 1000, 2)
        browser = exercise_browser(root) if args.browser else 'NOT_RUN'
        if browser == 'PASS_NATIVE_FIXTURE':
            gates['SPC-08'] = gates['SPC-09'] = 'PASS_NATIVE_BROWSER_FIXTURE'
        cua = 'NOT_RUN'
        if args.driver:
            receipt = root / 'cua.json'
            proc = subprocess.run([sys.executable, str(ROOT / 'scripts/test-spaces-cua-native.py'),
                                   '--driver', str(args.driver.resolve()), '--output', str(receipt)], capture_output=True, text=True)
            cua = json.loads(receipt.read_text(encoding='utf-8')) if receipt.is_file() else {'result': 'FAIL', 'exit_code': proc.returncode}
            if cua.get('result') == 'PASS': gates['SPC-10'] = 'PASS_NATIVE_FIXTURE'
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    installed_checks = (installed_probe or {}).get('checks') or {}
    probe_v2 = bool(installed_probe and int(installed_probe.get('probe_version') or 1) >= 2)
    criteria = []
    for n, name in enumerate(CRITERIA, 1):
        key = f'SPC-{n:02}'
        status = gates[key]
        scope = 'Sin prueba de aceptación'
        if status == 'PASS_SOURCE_FIXTURE':
            scope, status = 'Fixture de fuente', 'PARTIAL'
        elif status == 'PASS_NATIVE_FIXTURE':
            scope, status = 'Cua nativo en ventana de prueba', 'PARTIAL'
        elif status == 'PASS_NATIVE_BROWSER_FIXTURE':
            scope, status = 'Captura real de Chromium aislado en prueba', 'PARTIAL'

        if installed_probe:
            if n == 1:
                if probe_v2 and installed_checks.get('persistence_restart_ok'):
                    status, scope = 'PASS', 'Binario instalado: 12 Spaces personales, crear/listar/detalle y persistencia real tras reinicio'
                else:
                    status, scope = 'PARTIAL', 'API Spaces del binario instalado: crear/listar/detalle; sin prueba de reinicio en este recibo'
            elif n == 2 and probe_v2 and installed_checks.get('dedup_ok'):
                status, scope = 'PASS', 'Binario instalado: creación idempotente devuelve el mismo space_id sin duplicar'
            elif n == 3 and probe_v2 and installed_checks.get('team_space_created'):
                status, scope = 'PASS', 'Binario instalado: 12 Spaces con 12 Acts propietarios distintos y Team Space con miembros'
            elif n == 5 and probe_v2 and installed_checks.get('resource_intake_ok') and installed_checks.get('resource_prepare_ok'):
                status, scope = 'PARTIAL', 'Binario instalado: intake y preparación aislada con exclusión .env; arrastre nativo no verificado'
            elif not probe_v2 and n in (19, 20):
                status, scope = 'PARTIAL', {
                    19: 'API Spaces del binario instalado: transición SUSPENDED',
                    20: 'API Spaces del binario instalado: transición READY',
                }[n] + '; sin persistencia tras reinicio ni UI nativa en este recibo'
            elif n == 15 and probe_v2 and installed_checks.get('lease_exclusive_conflict_rejected') and installed_checks.get('fencing_token_monotonic'):
                status, scope = 'PARTIAL', 'Binario instalado: lease exclusivo rechaza conflicto y fencing monotónico; aislamiento del sistema operativo no auditado aquí'
            elif n == 16 and probe_v2 and installed_checks.get('originals_preserved_ok'):
                status, scope = 'PASS', 'Binario instalado: originales preservados y copia preparada excluye .env'
            elif n == 17 and probe_v2 and installed_checks.get('handoff_verified_ok'):
                status, scope = 'PASS', 'Binario instalado: handoff entre Spaces con SHA-256 verificado y exclusión .env'
            elif n == 18 and probe_v2 and installed_checks.get('team_space_created'):
                status, scope = 'PARTIAL', 'Binario instalado: Team Space con team_id y miembros; sin misión colaborativa ni UI verificadas en este recibo'
            elif n == 19 and probe_v2 and installed_checks.get('hibernate_ok'):
                status, scope = 'PASS', 'Binario instalado: transición SUSPENDED persistida tras reinicio real'
            elif n == 20 and probe_v2 and installed_checks.get('resume_after_restart_ok'):
                status, scope = 'PASS', 'Binario instalado: reanudación READY tras reinicio real'
            elif n == 21 and probe_v2 and installed_checks.get('persistence_restart_ok'):
                status, scope = 'PARTIAL', 'Binario instalado: Spaces, estado SUSPENDED y recursos persisten tras reinicio; misión en curso no verificada'
            elif n == 22 and probe_v2 and installed_checks.get('fencing_token_monotonic') and installed_checks.get('lease_exclusive_conflict_rejected'):
                status, scope = 'PARTIAL', 'Binario instalado en perfil aislado sin togglear flags: lease exclusivo rechazado y fencing monotónico; operación obsoleta/revocación en probe dedicado de fencing'
            elif n == 25 and probe_v2 and installed_checks.get('dedup_ok'):
                status, scope = 'PASS', 'Binario instalado: idempotencia devuelve el mismo space_id sin duplicar'
            elif n == 33 and probe_v2 and all(installed_checks.get(k) for k in (
                    'unauthenticated_rejected', 'invalid_space_id_rejected', 'stale_revision_rejected',
                    'originals_preserved_ok', 'uia_route_requires_feature_flag')):
                status, scope = 'PARTIAL', 'Binario instalado sin togglear flags: 401 sin token, ID inválido y revisión obsoleta rechazados, ruta UIA bloqueada por feature flag por defecto, .env excluido y originales preservados; sandbox del sistema no auditado'

        if cua_real_app and n == 10:
            status = 'PASS'
            w = cua_real_app.get('window') or {}
            scope = ('Cua Driver fijado '
                     f"({cua_real_app.get('driver_version')}, SHA-256 {str(cua_real_app.get('driver_sha256'))[:12]}…) controlando una "
                     f"aplicación real de Windows ({cua_real_app.get('target_app')}): ventana {w.get('process_name')} "
                     f"«{w.get('title')}» (clase {w.get('class_name')}) con clearButton → CalculatorResults=0 y "
                     'num1Button confirmado en segundo plano con CalculatorResults=«La pantalla muestra 1» '
                     '(estado succeeded, executed=true, verified=true)')

        if installed_drag and n == 4:
            status = 'PASS'
            scope = ('Binario instalado en perfil aislado: arrastre nativo real Explorer→Notch con SendInput; '
                     f"evento tauri://drag-drop recibido, recibo «{installed_drag.get('receipt_text')}» y "
                     f"Shelf con {', '.join(installed_drag.get('shelf_items') or [])[:180]}")
        if installed_recovery and n == 21:
            status = 'PASS'
            scope = ('Binario instalado en perfil aislado: misión Spaces RUNNING interrumpida por kill real del proceso; '
                     f"tras reinicio la misma misión {installed_recovery.get('mission_id')} queda UNCERTAIN, sin re-ejecución "
                     'automática y sin finished_at; estado conservado en API y SQLite')

        if installed_portal and n == 5:
            status = 'PASS'
            scope = ('Binario instalado: Smart Intake desde el portal WebView2 con el archivo soltado; preview visible, '
                     'recurso registrado en backend con SHA-256 coincidente y original preservado; base probe verifica '
                     'intake/preparación aislada con exclusión .env y handoff')
        if installed_concurrency:
            if n == 11:
                status = 'PASS'
                scope = ('Binario instalado en perfil aislado: 3 misiones Spaces concurrentes (FORGE/PRISM/SCOUT) '
                         f"completadas en segundo plano mientras otra app mantuvo el primer plano (HWND "
                         f"{(installed_concurrency.get('foreground_window') or {}).get('before')}); sin inyección de foco")
            elif n == 12:
                status = 'PASS'
                scope = (f"Binario instalado: 3 misiones reales concurrentes completadas; solapamiento "
                         f"{installed_concurrency.get('overlap_ms')} ms (común {installed_concurrency.get('common_overlap_ms')} ms, "
                         f"observado {installed_concurrency.get('observed_overlap_sec')} s)")
            elif n == 13:
                status = 'PASS'
                scope = ('Binario instalado: la ventana de otra app permaneció en primer plano antes, durante y después de '
                         f"3 misiones concurrentes (HWND {(installed_concurrency.get('foreground_window') or {}).get('before')}); "
                         'sin robo de foco')

        if installed_desktop_ui:
            if n == 6:
                status = 'PASS'
                scope = ('Binario instalado WebView2 en perfil aislado: DESKTOP Space arrancado en WSL X11 con preview, '
                         'delegación natural marcada en el portal con desktop_goal window_title=AXX Space Message; paso del Act '
                         f"revisado y aprobado en la UI (operación {(installed_desktop_ui.get('step_approval') or {}).get('operation_id')} "
                         f"succeeded) y misión finalizada {installed_desktop_ui.get('final_status')} con objetivo verificado")
            elif n == 28:
                status = 'PASS'
                scope = ('Binario instalado WebView2 + WSL X11 real: Desktop Space con viewer/preview, delegación natural '
                         'con aprobación explícita de paso en UI, visión Ollama Cloud y objetivo de ventana verificado '
                         f"({installed_desktop_ui.get('final_status')}); limpieza del escritorio verificada")

        if installed_team and n == 18:
            status = 'PASS'
            space = installed_team.get('team_space') or {}
            graph = installed_team.get('task_graph') or {}
            scope = ('Binario instalado WebView2 en perfil aislado: Team Space creado desde el portal UI con '
                     f"owner {space.get('owner_act_id')} y miembros {', '.join(space.get('member_act_ids') or [])}; "
                     'misión colaborativa real despachada desde el portal y completada con TaskGraph ATLAS '
                     f"limitado a Acts autorizados ({', '.join(graph.get('node_acts') or [])}); "
                     f"misión {installed_team.get('dispatch', {}).get('mission_id')} y actividad visible en el portal "
                     'tras relanzar la app')

        if installed_portal:
            if n == 6 and not installed_desktop_ui:
                status = 'PARTIAL'
                scope = ('Binario instalado WebView2: el portal despacha una misión por instrucción natural a FORGE '
                         f"({installed_portal['natural_delegation'].get('portal_status_text')}) y la API la registra "
                         f"{(installed_portal['natural_delegation'].get('api_run_status') or 'desconocido')}; "
                         'delegación de escritorio con aprobación de pasos no verificada en UI instalada')
            elif n == 7:
                status = 'PASS'
                scope = (f"Binario instalado WebView2: portal de producción Spaces · Galería muestra "
                         f"{installed_portal['gallery'].get('option_count')} Spaces con "
                         f"{installed_portal['gallery'].get('distinct_space_ids')} IDs distintos y FORGE presente")
            elif n == 14:
                status = 'PARTIAL'
                scope = ('Binario instalado: VirtualCursorOverlay rechaza frames sin evento real y decorativos, y acepta '
                         f"tool.dispatched; {installed_portal['virtual_cursor_guard'].get('overlayNodes', 0)} nodos de "
                         'overlay visual conectados en Spaces')
        if isolation_audit:
            if n == 15:
                status = 'PARTIAL'
                scope = ('Auditoría de fronteras: Browser = perfil dedicado aislado y leases/fencing (separación lógica, sin sandbox OS); '
                         'Window/Cua = política UIA exacta por pid/ventana y solo background; Desktop WSL = usuario no-root + '
                         'unshare user/mount namespace con tmpfs sobre /mnt y /home y O_NOFOLLOW; Remote = SSH fijado sin host físico. '
                         'No se declara aislamiento OS completo.')
            elif n == 33:
                status = 'PARTIAL'
                scope = ('Binario instalado sin togglear flags: 401 sin token, ID inválido, revisión obsoleta, .env excluido y '
                         'originales preservados; auditoría de fronteras con symlinks/junctions rechazados y política Cua exacta; '
                         'sandbox OS del sistema no auditado.')

        if installed_cursors:
            if n == 14:
                frame = (installed_cursors.get('cursor_frames') or [{}])[-1]
                node = installed_cursors.get('dom_node') or {}
                status = 'PASS'
                scope = ('Binario instalado + Cua real en Calculadora: frame auténtico del backend '
                         f"(seq {frame.get('seq')}, {frame.get('agent_id')} · {frame.get('action_state')}, obs {frame.get('observation_id')}, "
                         f"lease {str(frame.get('lease_id'))[:40]}…, fencing {frame.get('fencing_token')}) "
                         f"renderizado en DOM ({node.get('cursorId')} · «{node.get('tag')}» · transform {node.get('transform')}); "
                         'ack backpressure verificado y sin nodos para frames rechazados')
            elif n == 22:
                status = 'PASS'
                scope = ('Binario instalado en perfil aislado sin togglear flags (computer_background_v1 false antes/después): '
                         'lease exclusivo rechaza conflicto, token obsoleto rechazado tras liberar y readquirir, '
                         'generación monotónica, revocación de emergencia, efecto incierto queda unknown sin replay ni cursor, '
                         'y tras reinicio real el token obsoleto sigue rechazado')

        if recording and n == 34:
            status = 'PASS'
            build_note = ('grabada en build 0.33.0 previa 43a370, verificada contra manifiesto/checksums; '
                          if recording.get('recorded_on_prior_0_33_0_build') else '')
            scope = (f"Grabación real del binario instalado verificada: {build_note}MP4 H.264 1920x1080, "
                     f"{recording.get('duration_sec')} s, {recording.get('frames')} frames, SHA-256 "
                     f"{str(recording.get('recording_sha256'))[:16]}… coincide con el manifiesto/checksums de la grabación; "
                     'no es una grabación exclusiva de Spaces')

        if installed_viewer:
            if n == 8:
                status = 'PASS'
                scope = (f"Binario instalado en perfil aislado: Browser Space real con Chromium y preview JPEG de "
                         f"{installed_viewer['browser_preview_bytes']} bytes")
            elif n == 9:
                status = 'PASS'
                scope = ('Binario instalado en perfil aislado: viewer abrió sesión, capturó frame JPEG '
                         f"(frame_id {installed_viewer['viewer_frame'].get('frame_id')}, "
                         f"{installed_viewer['viewer_frame'].get('bytes')} bytes) y cerró la sesión")
            elif n == 23:
                status = 'PASS'
                scope = ('Binario instalado en perfil aislado: takeover humano exclusivo con token, navegación del agente '
                         'bloqueada 403 HUMAN_TAKEOVER_ACTIVE y control devuelto al agente en generación 2')
            elif n == 11 and not installed_concurrency:
                status = 'PARTIAL'
                scope = ('Binario instalado: Browser Space headless iniciado con delivery_mode=background sin robar foco; '
                         'misión en segundo plano con humano activo no verificada')
            elif n == 13 and not installed_concurrency and (installed_viewer.get('foreground_window') or {}).get('preserved') is True:
                status = 'PARTIAL'
                hwnd = (installed_viewer.get('foreground_window') or {}).get('before')
                scope = (f"Binario instalado: inicio y cierre de Browser Space en segundo plano no cambiaron la ventana "
                         f"en primer plano (HWND {hwnd}); sin usuario interactuando en primer plano")

        if installed_missions:
            if n == 24:
                status = 'PASS'
                scope = (f"Binario instalado en perfil aislado: misión Spaces real cancelada en "
                         f"{installed_missions['cancel']['total_ms']} ms, estado CANCELLED y control_request=cancel; "
                         f"{installed_missions['cancel']['model_calls']} llamadas a modelo")
            elif n == 31:
                models = ', '.join(sorted({e.get('model_id') for e in installed_missions['global_config']['model_events']}))
                status = 'PASS'
                scope = (f"Binario instalado en perfil aislado: misión Spaces completada con el proveedor global "
                         f"Ollama Cloud configurado ({len(installed_missions['global_config']['model_events'])} llamadas "
                         f"CONFIRMED: {models}); credencial solo en entorno y ausente del recibo")

        if n == 26:
            if installed_missions and cloud_evidence:
                status = 'PASS'
                scope = ('Binario instalado: misión Spaces real con Ollama Cloud completada '
                         f"({len(installed_missions['global_config']['model_events'])} llamadas CONFIRMED) y "
                         'artefactos FORGE/PRISM/SCOUT con hashes verificados')
            elif cloud_evidence:
                status, scope = 'PARTIAL', 'Misiones reales Ollama Cloud con artefactos y hashes verificados sin inferencia nueva'
            else:
                status, scope = 'BLOCKED', 'Inferencia real no ejecutada en Spaces'
        elif n == 27:
            status, scope = 'BLOCKED', 'Inferencia real no ejecutada en Spaces'
            if ax_connect_probe:
                scope = ('Reserva 30 % respetada: runtime codex 0.160.0 persistido y autenticado; ventana semanal con '
                         f"{ax_connect_probe['minimum_window_remaining_percent']} % restante; misión Spaces bloqueada antes de inferencia (BLOCKED_PROVIDER_QUOTA)")
        elif n in (28, 29) and not (n == 28 and installed_desktop_ui):
            label = 'desktop' if n == 28 else 'remote'
            if label in native_evidence:
                if label == 'remote':
                    external = native_evidence[label].get('external_host_verified') is True
                    status = 'PARTIAL' if external else 'BLOCKED'
                    scope = ('SSH fijado en host externo autorizado' if external else
                             'Remote físico BLOCKED: solo SSH loopback fixture, no acredita computadora remota independiente')
                else:
                    status, scope = 'PARTIAL', 'WSL X11 nativo con aprobación'
                    if 'desktop_mission' in native_evidence:
                        scope += '; misión nativa determinista con aprobaciones'
                    if 'desktop_cloud' in native_evidence:
                        scope += '. Editor con visión Ollama y exportación verificadas en runtime de fuente'
            else:
                status, scope = 'NOT_VERIFIED', 'Sin recibo nativo coincidente'
        elif n == 30 and companion:
            status, scope = 'PARTIAL', 'validate_companion PASS sobre fuente final; sin dispositivo físico Companion'
        elif n == 32 and performance:
            ui = performance.get('ui_open_p95_ms') or {}
            p95 = '/'.join(f"{k}:{v}" for k, v in ui.items() if v is not None)
            if installed_concurrency:
                status = 'PASS'
                res = installed_concurrency.get('resources') or {}
                scope = (f"Binario instalado: UI p95 {p95} ms, /axx-api/status p95 "
                         f"{performance.get('backend_status_p95_ms')} ms; además 3 misiones Spaces concurrentes reales "
                         f"completadas en {installed_concurrency.get('elapsed_sec')} s con solapamiento "
                         f"{installed_concurrency.get('overlap_ms')} ms (común {installed_concurrency.get('common_overlap_ms')} ms) "
                         f"y foco de otra app preservado; recursos durante las misiones: RSS pico {res.get('peak_rss_mb')} MiB "
                         f"(medio {res.get('avg_rss_mb')} MiB), CPU árbol pico {res.get('peak_tree_cpu_percent')} % "
                         f"(medio {res.get('avg_tree_cpu_percent')} %), {res.get('mission_samples')} muestras")
            else:
                status, scope = 'PARTIAL', (f"Binario instalado: UI p95 {p95} ms, /axx-api/status p95 "
                                            f"{performance.get('backend_status_p95_ms')} ms; latencia Spaces API en probe; "
                                            'sin benchmark de misiones concurrentes')
        criteria.append({'id': key, 'name': name, 'status': status, 'scope': scope})
    report = {'challenge': 'PROJECT OMEGA IV', 'verdict': 'PARTIAL', 'source_commit': commit,
              'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'spaces_fixture': spaces, 'browser': browser, 'cua': cua, 'gates': gates,
              'native_evidence':native_evidence,
              'installed_runtime_probe': installed_probe,
              'installed_viewer_probe': installed_viewer,
              'installed_drag_probe': installed_drag,
              'installed_recovery_probe': installed_recovery,
              'installed_portal_probe': installed_portal,
              'installed_concurrency_probe': installed_concurrency,
              'installed_desktop_ui_probe': installed_desktop_ui,
              'installed_team_probe': installed_team,
              'cua_real_app_probe': cua_real_app,
              'installed_cursors_probe': installed_cursors,
              'isolation_audit': isolation_audit,
              'recording_verification': recording,
              'installed_missions_probe': installed_missions,
              'ax_connect_probe': ax_connect_probe,
              'installed_performance': performance,
              'companion': companion,
              'historical_cloud_evidence':cloud_evidence,
              'criteria': criteria,
              'benchmark': {'started_utc': started_utc, 'source_fixture_ms': fixture_ms,
                            'total_ms': round((time.perf_counter() - started) * 1000, 2),
                            'measurement_scope': 'Evaluator elapsed time, not application performance'},
              'limitations': [
                  'Los recibos cloud se verifican como artefactos históricos de runtime y hashes actuales; el evaluador no ejecuta inferencia nueva.',
                  'El probe instalado v2 cubre API Spaces y workspaces en perfil aislado; el probe de misiones cubre cancelación real y configuración global con Ollama Cloud; el probe de viewer cubre Browser Space, preview JPEG, frame de viewer y takeover humano exclusivo; el probe de portal WebView2 cubre Spaces · Galería, Smart Intake con preview, despacho de misión natural y guard de VirtualCursorOverlay; el probe de arrastre cubre Explorer→Notch real; el probe de recuperación cubre kill real y estado UNCERTAIN; el probe de concurrencia cubre 3 misiones reales solapadas con foco preservado; el probe de escritorio UI cubre Desktop Space WSL X11, delegación natural y aprobación explícita de paso en la UI; el probe de Team Spaces cubre creación de equipo en el portal, misión colaborativa ATLAS y visualización de resultados tras relanzar; el probe Cua real-app cubre la app de sistema Calculadora Windows con controles UIA reales en segundo plano. Overlay visual de cursores conectado a eventos sigue sin verificar. La grabación verificada corresponde a la aceptación instalada de OMEGA V sobre la build previa 0.33.0, no a una grabación exclusiva de Spaces.',
                  'El recibo de visión Ollama en escritorio WSL no se regeneró en esta ejecución; los recibos nativos WSL X11 y de misión determinista sí coinciden con la fuente actual.' if 'desktop_cloud' not in native_evidence else 'Desktop cloud vision receipt verificado sobre la fuente actual.',
                  'Remote físico y Android físico permanecen BLOCKED sin host/dispositivo autorizado; el recibo SSH loopback no acredita una computadora remota independiente.',
                  'AX Connect conserva la reserva del 30 %: la ventana semanal agotada bloquea la inferencia real en Spaces sin saltar la reserva.']}
    write_reports(args.output, report)
    print(json.dumps({'verdict': report['verdict'], 'output': str(args.output), 'browser': browser, 'cua': cua if isinstance(cua, str) else cua.get('result')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
