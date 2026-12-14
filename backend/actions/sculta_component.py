"""Admitted Sculta scene edits through the shared ActionExecutor journal."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from backend.spatial.sculta_adapter import ScultaCancelled, ScultaUnavailable, compile_component


class ScultaComponentTool:
    name = 'sculta_component'
    version = '1.0.0'
    description = 'Construct one optional Sculta component in a revisioned Magic Pen scene.'

    def verify_preconditions(self, inputs):
        try:
            compile_component(inputs['spec'])
            return True, 'Bounded declarative geometry'
        except (KeyError, TypeError, ValueError):
            return False, 'Invalid Sculta component specification'

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='Sculta requires an admitted ActionExecutor operation')

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        from .tools import ToolResult
        provider = executor.runtime_services.get('magic_pen_provider')
        service = provider() if provider else None
        if service is None or cancelled.is_set():
            return ToolResult(False, error='Magic Pen unavailable or operation cancelled')
        try:
            result = service.build_sculta_component_v2(**inputs, operation_id=operation_id, cancelled=cancelled)
            if cancelled.is_set():
                return ToolResult(False, error='Operation cancelled after scene update',
                                  evidence={'effect_uncertain': True, 'operation_id': operation_id})
            return ToolResult(True, output={'document_id': inputs['document_id'],
                'revision': result['document']['revision'], 'document_sha256': result['document_sha256'],
                'object_id': inputs['object_id'], 'asset_sha256': result['component']['sha256']},
                evidence={'operation_id': operation_id, 'visual_quality_verified': False})
        except ScultaCancelled as exc:
            return ToolResult(False, error=str(exc), evidence={'operation_id': operation_id, 'cancelled': True})
        except ScultaUnavailable as exc:
            return ToolResult(False, error=str(exc), evidence={'operation_id': operation_id})
        except Exception as exc:
            # An interrupted call can have committed a scene revision. Do not replay it.
            return ToolResult(False, error=type(exc).__name__ + ': Sculta component unavailable',
                              evidence={'effect_uncertain': True, 'operation_id': operation_id})

    def verify_admitted(self, inputs, result, executor, operation_id):
        if not result.success:
            return False, 'Sculta component not completed'
        try:
            service = executor.runtime_services['magic_pen_provider']()
            receipt = result.output
            if receipt['revision'] != inputs['base_revision'] + 1:
                return False, 'Unexpected scene revision'
            scene = service.scenes_v2.get_document(inputs['document_id'], revision=receipt['revision'])
            if service.scenes_v2._doc_hash(scene) != receipt['document_sha256']:
                return False, 'Scene revision hash mismatch'
            obj = next(o for o in scene['objects'] if o['id'] == inputs['object_id'])
            if obj['name'] != inputs['name'].strip() or obj.get('properties', {}).get('sculta_spec') != inputs['spec']:
                return False, 'Scene component does not match approved inputs'
            asset = service.asset_registry.get_asset(obj['geometry_asset_id'])
            path = Path(asset['storage_path'])
            matched = (asset['sha256'] == receipt['asset_sha256'] and path.is_file()
                       and hashlib.sha256(path.read_bytes()).hexdigest() == asset['sha256'])
            return matched, 'Scene revision and asset bytes read back'
        except (KeyError, ValueError, OSError, StopIteration, TypeError):
            return False, 'Scene or asset receipt unavailable'

    def verify_postconditions(self, inputs, result):
        return False, 'Sculta requires admitted scene and asset readback'

    def recover_admitted(self, inputs, executor, operation_id):
        """Recover an already committed revision; never execute the worker again."""
        from .tools import ToolResult
        try:
            service = executor.runtime_services['magic_pen_provider']()
            with service.scenes_v2.lock, service.scenes_v2._connect() as db:
                row = db.execute('SELECT kind, request_json, response_json FROM spatial_scene_operations '
                                 'WHERE document_id=? AND operation_id=?',
                                 (inputs['document_id'], operation_id)).fetchone()
            if not row or row['kind'] != 'patch':
                return None
            request, response = json.loads(row['request_json']), json.loads(row['response_json'])
            if (request.get('base_revision') != inputs['base_revision'] or
                    request.get('target_object_ids') != [inputs['object_id']]):
                return None
            expected = 'object.update' if inputs.get('replace', False) else 'object.add'
            changes = request.get('changes', [])
            if len(changes) != 2 or changes[0].get('op') != 'asset.register' or changes[1].get('op') != expected:
                return None
            item = changes[1].get('object', {}) if expected == 'object.add' else changes[1]
            if item.get('id' if expected == 'object.add' else 'object_id') != inputs['object_id']:
                return None
            obj = next(o for o in response['document']['objects'] if o['id'] == inputs['object_id'])
            asset = service.asset_registry.get_asset(obj['geometry_asset_id'])
            output = {'document_id': inputs['document_id'], 'revision': response['revision'],
                      'document_sha256': response['document_sha256'], 'object_id': inputs['object_id'],
                      'asset_sha256': asset['sha256']}
            result = ToolResult(True, output=output, evidence={'operation_id': operation_id})
            verified, _ = self.verify_admitted(inputs, result, executor, operation_id)
            return output if verified else None
        except (KeyError, TypeError, ValueError, OSError, StopIteration, sqlite3.Error):
            return None
