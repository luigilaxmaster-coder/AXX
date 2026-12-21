"""CommandService adapter for the existing Creative Studio artifact service."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import threading
import uuid

from .file_inspection import hash_file


PARAMETERS = {
    'texture_map': {'material', 'size', 'seed', 'base_color_rgb', 'budget_usd', 'allow_paid', 'output_stem'},
    'image_edit': {'source_path', 'operations', 'budget_usd', 'allow_paid', 'output_stem'},
    'storyboard_render': {'panels', 'title', 'columns', 'panel_size', 'budget_usd', 'allow_paid', 'output_stem'},
    'image_generate': {'prompt', 'width', 'height', 'allow_paid', 'provider_authorized',
                       'budget_approved', 'budget_usd', 'preferred_provider', 'dry_run', 'output_stem'},
    'video_generate': {'keyframes', 'storyboard_panels', 'prompt', 'backend', 'fps',
                       'frame_duration_frames', 'width', 'height', 'allow_paid',
                       'provider_authorized', 'budget_approved', 'budget_usd',
                       'preferred_provider', 'dry_run'},
    'video_edit': {'clips', 'narration_path', 'music_path', 'music_gain', 'fps', 'width', 'height', 'output_stem', 'allow_paid'},
}

ADAPTERS = {
    'axx.creative.execute': {
        'title': 'Crear o editar artefactos de Creative Studio',
        'tool': 'creative_studio_action',
        'risk': 'workspace_write',
        'requires_approval': True,
        'aliases': [],
        'description': ('Ejecuta una modalidad existente de Creative Studio tras aprobación explícita; '
                        'registra la operación común y verifica hashes de los artefactos. Los proveedores '
                        'pagados permanecen desactivados por política del proyecto.'),
        'parameters': {
            'action': {'type': 'string', 'required': True, 'enum': list(PARAMETERS)},
            'parameters': {'type': 'object', 'required': True},
        },
    },
}


class CreativeStudioActionTool:
    name = 'creative_studio_action'
    version = '1.1.0'
    description = 'Run an approved Creative Studio modality and independently verify registered artifacts.'

    def verify_preconditions(self, inputs):
        try:
            if not isinstance(inputs, dict) or set(inputs) != {'action', 'parameters'}:
                raise ValueError('Creative command requires action and parameters')
            action, params = inputs['action'], inputs['parameters']
            if action not in PARAMETERS or not isinstance(params, dict):
                raise ValueError('Unsupported Creative Studio action or parameters')
            if set(params) - PARAMETERS[action]:
                raise ValueError('Unexpected Creative Studio parameters')
            if len(json.dumps(inputs, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 65536:
                raise ValueError('Creative Studio request exceeds 64 KiB')
            if any(params.get(k) is True for k in ('allow_paid', 'provider_authorized', 'budget_approved')):
                raise PermissionError('PAID_CREATIVE_DISABLED_BY_PROJECT_POLICY')
            if action == 'video_generate' and str(params.get('backend', '')).lower() == 'cloud':
                raise PermissionError('PAID_CREATIVE_DISABLED_BY_PROJECT_POLICY')
            return True, 'Action and bounded parameters validated; paid provider access disabled'
        except (ValueError, TypeError, PermissionError) as exc:
            return False, str(exc)

    @staticmethod
    def _selected_file(raw, roots, *, max_bytes=40 * 1024 * 1024):
        if not isinstance(raw, str) or not raw or len(raw) > 2048:
            raise ValueError('Creative input path is invalid')
        path = Path(raw)
        resolved = path.resolve(strict=True)
        if path.is_symlink() or resolved != path.absolute() or not resolved.is_file():
            raise PermissionError('Creative input must be one exact regular file, without links')
        if not any(resolved.is_relative_to(root.resolve()) for root in roots):
            raise PermissionError('Creative input is outside approved workspace roots')
        if resolved.stat().st_size > max_bytes:
            raise ValueError(f'Creative input exceeds {max_bytes // (1024 * 1024)} MiB')
        return str(resolved)

    @staticmethod
    def _artifacts(value):
        found = []
        def visit(item):
            if isinstance(item, dict):
                if all(k in item for k in ('artifact_id', 'path', 'sha256', 'byte_count')):
                    found.append({k: item[k] for k in ('artifact_id', 'path', 'sha256', 'byte_count')})
                for child in item.values():
                    visit(child)
            elif isinstance(item, list):
                for child in item[:64]:
                    visit(child)
        visit(value)
        return found[:32]

    def execute_with_runtime(self, inputs, workspace_root, cancelled: threading.Event, runtime):
        from .tools import ToolResult
        valid, reason = self.verify_preconditions(inputs)
        if not valid:
            return ToolResult(False, error=reason)
        if cancelled.is_set():
            return ToolResult(False, error='Creative Studio operation cancelled before dispatch',
                              evidence={'cancelled': True, 'effect_uncertain': False,
                                        'dispatch_status': 'not_attempted'})
        service = getattr(runtime, 'creative_studio', None)
        if service is None:
            return ToolResult(False, error='Creative Studio service unavailable',
                              evidence={'effect_uncertain': False, 'dispatch_status': 'not_attempted'})
        action, params = inputs['action'], dict(inputs['parameters'])
        try:
            roots = [Path(workspace_root).resolve(), service.workspace_root.resolve(), service.artifacts.root_dir.resolve()]
            for key in ('source_path',):
                if params.get(key):
                    params[key] = self._selected_file(params[key], roots)
            if action == 'video_edit':
                clips = params.get('clips')
                if not isinstance(clips, list) or not 1 <= len(clips) <= 32:
                    raise ValueError('Video editing requires 1..32 existing clips')
                params['clips'] = [{**clip, 'path': self._selected_file(clip['path'], roots, max_bytes=512 * 1024 * 1024)}
                                   for clip in clips if isinstance(clip, dict) and 'path' in clip]
                if len(params['clips']) != len(clips):
                    raise ValueError('Each video clip requires an exact source file')
                for key in ('narration_path', 'music_path'):
                    if params.get(key) is not None:
                        params[key] = self._selected_file(params[key], roots, max_bytes=512 * 1024 * 1024)
            for key in ('keyframes',):
                if params.get(key):
                    if not isinstance(params[key], list) or len(params[key]) > 48:
                        raise ValueError('Video keyframes must be a list of at most 48 exact paths')
                    params[key] = [self._selected_file(p, roots) for p in params[key]]
            panels = params.get('panels') or params.get('storyboard_panels')
            if panels is not None:
                if not isinstance(panels, list) or len(panels) > 24:
                    raise ValueError('Creative panels must contain at most 24 entries')
                for panel in panels:
                    if isinstance(panel, dict) and panel.get('image_path'):
                        panel['image_path'] = self._selected_file(panel['image_path'], roots)
        except Exception as exc:
            return ToolResult(False, error=str(exc)[:600],
                              evidence={'effect_uncertain': False, 'dispatch_status': 'not_attempted'})
        operation_id = getattr(runtime, '_active_operation_id', None) or uuid.uuid4().hex
        if not isinstance(operation_id, str) or not operation_id:
            operation_id = uuid.uuid4().hex
        stem = 'axc_' + hashlib.sha256(operation_id.encode()).hexdigest()[:24]
        params['approved'] = True  # reached only after CommandService approval/admission
        params['allow_paid'] = False
        params.pop('provider_authorized', None)
        params.pop('budget_approved', None)
        params.pop('preferred_provider', None)
        params.pop('dry_run', None)
        params.pop('budget_usd', None)
        params['run_id'] = str(operation_id)
        if action in ('texture_map', 'image_edit', 'storyboard_render', 'video_generate', 'video_edit'):
            params['output_stem'] = stem
        try:
            if action == 'texture_map':
                output = service.texture_map(**params)
            elif action == 'image_edit':
                output = service.image_edit(**params, allowed_roots=roots)
            elif action == 'storyboard_render':
                params['export_panel_frames'] = False
                output = service.storyboard_render(**params)
            elif action == 'image_generate':
                return ToolResult(False, error='NO_FREE_IMAGE_GENERATION_PROVIDER',
                                  evidence={'effect_uncertain': False, 'dispatch_status': 'not_attempted',
                                            'paid_provider_allowed': False})
            elif action == 'video_edit':
                output = service.video_edit(**params, cancelled=cancelled)
            else:
                output = service.video_generate(**params)
            artifacts = self._artifacts(output)
            if output.get('status') == 'completed' and not artifacts:
                raise ValueError('Creative output completed without a registered artifact receipt')
            for item in artifacts:
                stored = service.artifacts.get(item['artifact_id'])
                current = hash_file(item['path'], cancelled)
                if (not stored or stored['sha256'] != item['sha256'] or stored['byte_count'] != item['byte_count']
                        or current['sha256'] != item['sha256'] or current['bytes'] != item['byte_count']):
                    raise ValueError('Creative artifact independent readback failed')
            return ToolResult(True, output={'result': output, 'verified_artifacts': artifacts,
                                            'verification_count': len(artifacts)},
                              evidence={'verification': 'creative_artifact_store_independent_sha256_readback',
                                        'artifact_count': len(artifacts), 'paid_provider_allowed': False})
        except Exception as exc:
            return ToolResult(False, error=str(exc)[:600],
                              evidence={'effect_uncertain': True, 'action': action,
                                        'requires_reconciliation': True})

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='Creative Studio must run under ActionExecutor runtime authority')

    def verify_postconditions(self, inputs, result):
        try:
            if not result.success or not isinstance(result.output, dict):
                return False, 'Creative artifact receipt missing'
            artifacts = result.output.get('verified_artifacts')
            if not isinstance(artifacts, list) or not artifacts:
                return False, 'Creative artifact readback missing'
            for item in artifacts:
                path = Path(item['path'])
                if (path.is_symlink() or path.resolve(strict=True) != path.absolute() or not path.is_file()
                        or path.stat().st_size > 512 * 1024 * 1024
                        or path.stat().st_size != item['byte_count']):
                    return False, 'Creative output identity or byte count changed'
                current = hash_file(str(path), threading.Event())
                if current['sha256'] != item['sha256'] or current['bytes'] != item['byte_count']:
                    return False, 'Creative output SHA-256 changed'
            return True, 'Creative artifacts independently reread and hash-verified'
        except (OSError, KeyError, TypeError, ValueError) as exc:
            return False, str(exc)
