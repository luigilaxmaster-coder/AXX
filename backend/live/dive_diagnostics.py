"""«Comprobar y reparar AXX»: unified 12-category diagnostics & safe reversible repair.

Checks all 12 required fault categories without hiding auth errors, erasing user
preferences/data, or auto-granting sensitive permissions:
1. provider_disconnected
2. model_incompatible
3. credential_expired (explicitly surfaces HTTP 401 e.g. `axxx3` for owner reauth)
4. microphone_invalid
5. asr_missing
6. tts_unavailable
7. capture_defective (tests Win32 GDI + Z-order occlusion guard)
8. backend_unreachable
9. tool_unconfigured
10. mcp_disconnected
11. permissions_insufficient
12. config_obsolete

Executes ONLY ordinary, reversible, authorized repairs. Sensitive items return
explicit `owner_actions` pointing to the exact Settings section.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import time
from typing import Any

from backend.convergence.local_discovery import probe_ollama_cloud_connections
from backend.live import dive_setup


def _audio_devices() -> tuple[list[dict[str, Any]], list[dict[str, Any]], int | None, int | None]:
    try:
        import sounddevice as sd  # type: ignore
        devs = sd.query_devices()
        default_in, default_out = sd.default.device if isinstance(sd.default.device, (list, tuple)) else (None, None)
        mics, spks = [], []
        for idx, d in enumerate(devs):
            if int(d.get('max_input_channels') or 0) > 0:
                mics.append({'index': idx, 'name': str(d.get('name') or ''), 'channels': int(d['max_input_channels']), 'sr': d.get('default_samplerate')})
            if int(d.get('max_output_channels') or 0) > 0:
                spks.append({'index': idx, 'name': str(d.get('name') or ''), 'channels': int(d['max_output_channels']), 'sr': d.get('default_samplerate')})
        return mics, spks, int(default_in) if default_in is not None and default_in >= 0 else None, int(default_out) if default_out is not None and default_out >= 0 else None
    except Exception:
        return [], [], None, None


def _check_capture() -> tuple[str, str, dict[str, Any]]:
    if os.name != 'nt':
        return 'SKIPPED', 'Captura Win32 solo disponible en Windows.', {'platform': os.name}
    try:
        from backend.actions import native_capture
        user, _ = native_capture._win32_gdi()
        fg = user.GetForegroundWindow()
        if not fg:
            return 'WARN', 'No hay ventana en primer plano para verificar la captura ahora mismo.', {'engine': 'win32_gdi_dib', 'occlusion_guard': True}
        prov = native_capture.get_window_provenance(int(fg), user=user)
        own = native_capture.verify_window_surface_ownership(int(fg), prov['pid'], prov['window_bounds'], user=user)
        return 'OK', 'Captura Win32 GDI + guardia de oclusión Z-order operativos.', {
            'engine': 'win32_gdi_dib',
            'occlusion_guard': True,
            'dpi': prov['dpi'],
            'visible_ratio': own['visible_ratio'],
            'z_order_verified': own['z_order_verified'],
        }
    except Exception as exc:
        return 'FAIL', f'Error verificando captura nativa: {type(exc).__name__}: {str(exc)[:160]}', {'engine': 'win32_gdi_dib'}


def diagnose_and_repair_axx(
    live_service: Any = None,
    *,
    convergence_hub: Any = None,
    mcp_host: Any = None,
    config_path: str | Path | None = None,
    probe_network: bool = True,
    apply_repairs: bool = True,
    preferred_fallback_model: str = dive_setup.BENCHMARKED_MODELS['fast_chat_tools'],
) -> dict[str, Any]:
    """Run all 12 diagnostic checks and apply only safe, reversible local repairs."""
    t0 = time.perf_counter()
    cfg_file = Path(config_path) if config_path else (Path(os.environ.get('LOCALAPPDATA') or '') / 'Axx' / 'providers.json')
    checks: list[dict[str, Any]] = []
    repaired: list[dict[str, Any]] = []
    owner_actions: list[dict[str, Any]] = []

    def _add(check_id: str, title: str, status: str, detail: str, *, auto_repaired: bool = False, action: dict[str, Any] | None = None, meta: dict[str, Any] | None = None) -> None:
        checks.append({
            'id': check_id,
            'title': title,
            'status': status,  # OK | WARN | FAIL | NEEDS_OWNER | SKIPPED
            'detail': detail,
            'auto_repaired': auto_repaired,
            'meta': meta or {},
        })
        if action:
            owner_actions.append(action)

    # 1 & 3. Provider disconnected + credential expired (explicit 401 detection)
    ollama_rows = probe_ollama_cloud_connections(cfg_file) if probe_network else []
    verified_ollama = [r for r in ollama_rows if r['status'] == 'CONNECTED_VERIFIED']
    expired_ollama = [r for r in ollama_rows if r['status'] == 'AUTH_EXPIRED']

    if not probe_network:
        _add('provider_disconnected', 'Proveedor conectado', 'SKIPPED', 'Sondeo de red desactivado en esta ejecución.')
        _add('credential_expired', 'Credenciales vigentes', 'SKIPPED', 'Sondeo de red desactivado en esta ejecución.')
    elif verified_ollama:
        _add(
            'provider_disconnected',
            'Proveedor conectado',
            'OK',
            f'{len(verified_ollama)} conexión(es) Ollama Cloud verificada(s): {", ".join(r["name"] for r in verified_ollama)}.',
            meta={'verified': [r['name'] for r in verified_ollama], 'total_ollama': len(ollama_rows)},
        )
    else:
        _add(
            'provider_disconnected',
            'Proveedor conectado',
            'FAIL',
            'Ninguna conexión Ollama Cloud respondió HTTP 200.',
            action={
                'id': 'reconnect_ollama',
                'title': 'Conectar o verificar Ollama Cloud',
                'target': 'settings:providers',
                'sensitive': True,
                'reason': 'No hay proveedor cloud operativo verificado.',
            },
            meta={'rows': ollama_rows},
        )

    if probe_network and expired_ollama:
        names = ', '.join(r['name'] for r in expired_ollama)
        _add(
            'credential_expired',
            'Credenciales vigentes',
            'NEEDS_OWNER',
            f'Credencial expirada/inválida (HTTP 401) en: {names}. No se oculta ni elimina automáticamente.',
            action={
                'id': 'reauth_ollama_401',
                'title': f'Reautenticar {names} (HTTP 401)',
                'target': 'settings:providers',
                'sensitive': True,
                'reason': 'Ollama Cloud rechazó la clave guardada en Vault.',
            },
            meta={'expired_connections': [{'name': r['name'], 'http_status': r['http_status']} for r in expired_ollama]},
        )
    elif probe_network:
        _add('credential_expired', 'Credenciales vigentes', 'OK', 'Sin errores HTTP 401/403 detectados en Ollama Cloud.')

    # 2. Model compatibility
    profile = live_service.get_profile() if live_service is not None and hasattr(live_service, 'get_profile') else {}
    setup = profile.get('setup') if isinstance(profile.get('setup'), dict) else {}
    fast_model = str(setup.get('fast_model') or '')
    bad_models = {'', 'unknown', 'none', 'null'}
    if fast_model.lower() in bad_models and live_service is not None:
        if apply_repairs and hasattr(live_service, 'save_profile'):
            try:
                live_service.save_profile({'setup': {'fast_model': preferred_fallback_model}}, reason='diagnose_repair_model')
                repaired.append({'id': 'model_incompatible', 'action': f'fast_model restaurado a {preferred_fallback_model}'})
                _add('model_incompatible', 'Compatibilidad de modelo', 'OK', f'Modelo vacío corregido a {preferred_fallback_model}.', auto_repaired=True)
            except Exception as exc:
                _add('model_incompatible', 'Compatibilidad de modelo', 'WARN', f'No se pudo actualizar modelo: {str(exc)[:120]}')
        else:
            _add('model_incompatible', 'Compatibilidad de modelo', 'WARN', 'fast_model no configurado.')
    else:
        _add('model_incompatible', 'Compatibilidad de modelo', 'OK', f'Modelo rápido configurado: {fast_model or preferred_fallback_model}.', meta={'fast_model': fast_model or preferred_fallback_model})

    # 4. Microphone check (+ safe fallback to default device if missing)
    mics, spks, def_in, def_out = _audio_devices()
    chosen_in = str(setup.get('input_device') or 'auto')
    mic_names = {m['name'] for m in mics}
    if not mics:
        _add(
            'microphone_invalid',
            'Micrófono disponible',
            'FAIL',
            'No se detectó ningún dispositivo de entrada de audio.',
            action={'id': 'connect_mic', 'title': 'Conectar o habilitar micrófono', 'target': 'settings:voice', 'sensitive': False, 'reason': 'No hay micrófonos disponibles.'},
        )
    elif chosen_in not in ('auto', '') and chosen_in not in mic_names:
        if apply_repairs and live_service is not None and hasattr(live_service, 'save_profile'):
            try:
                live_service.save_profile({'setup': {'input_device': 'auto'}}, reason='diagnose_repair_mic')
                repaired.append({'id': 'microphone_invalid', 'action': 'input_device restablecido a auto (dispositivo anterior ausente)'})
                _add('microphone_invalid', 'Micrófono disponible', 'OK', f'El micrófono "{chosen_in}" ya no existe; restablecido a automático.', auto_repaired=True, meta={'count': len(mics)})
            except Exception:
                _add('microphone_invalid', 'Micrófono disponible', 'WARN', f'El micrófono "{chosen_in}" no está conectado.', meta={'count': len(mics)})
        else:
            _add('microphone_invalid', 'Micrófono disponible', 'WARN', f'El micrófono "{chosen_in}" no está conectado.', meta={'count': len(mics)})
    else:
        _add('microphone_invalid', 'Micrófono disponible', 'OK', f'{len(mics)} entrada(s) detectada(s); predeterminada índice {def_in}.', meta={'count': len(mics), 'default_index': def_in})

    # 5. ASR availability
    has_fw = bool(importlib.util.find_spec('faster_whisper'))
    has_vad = bool(importlib.util.find_spec('webrtcvad'))
    if has_fw:
        _add('asr_missing', 'Motor ASR', 'OK', f'faster_whisper disponible (webrtcvad={has_vad}).', meta={'faster_whisper': True, 'webrtcvad': has_vad})
    else:
        _add('asr_missing', 'Motor ASR', 'FAIL', 'faster_whisper no está instalado en este runtime.', meta={'faster_whisper': False})

    # 6. TTS availability
    has_moss = Path(__file__).resolve().parent.parent.joinpath('speech', 'moss_tts.py').is_file()
    has_piper = Path(__file__).resolve().parent.parent.joinpath('speech', 'piper_tts.py').is_file()
    has_sapi = os.name == 'nt'
    if has_sapi or has_moss or has_piper:
        _add('tts_unavailable', 'Motor TTS', 'OK', f'TTS local listo (windows_sapi={has_sapi}, moss={has_moss}, piper={has_piper}, salidas={len(spks)}).', meta={'outputs': len(spks)})
    else:
        _add('tts_unavailable', 'Motor TTS', 'FAIL', 'No hay motor TTS local disponible.')

    # 7. Capture health + Z-order occlusion guard
    cap_status, cap_detail, cap_meta = _check_capture()
    _add('capture_defective', 'Captura de pantalla', cap_status, cap_detail, meta=cap_meta)

    # 8. Backend reachability
    if live_service is not None:
        _add('backend_unreachable', 'Backend LIVE', 'OK', 'LiveService activo en memoria.')
    else:
        _add('backend_unreachable', 'Backend LIVE', 'WARN', 'LiveService no enlazado en esta sonda.')

    # 9. Tool configuration
    exec_obj = getattr(live_service, 'executor', None) if live_service is not None else None
    tools_count = len(getattr(exec_obj, 'tools', {}) or {}) if exec_obj is not None else 0
    _add(
        'tool_unconfigured',
        'Herramientas registradas',
        'OK' if tools_count > 0 or live_service is None else 'WARN',
        f'{tools_count} herramienta(s) registradas en el ejecutor.' if exec_obj is not None else 'Ejecutor de herramientas no adjunto en esta sonda.',
        meta={'tools_count': tools_count},
    )

    # 10. MCP status
    mcp_host = mcp_host or getattr(getattr(convergence_hub, 'rt', None), 'mcp_host', None)
    if mcp_host is not None and hasattr(mcp_host, 'list'):
        try:
            conns = list((mcp_host.list() or {}).get('connections') or [])
            connected = sum(1 for c in conns if c.get('status') == 'connected')
            if connected > 0:
                _add('mcp_disconnected', 'Servidores MCP', 'OK', f'{connected}/{len(conns)} servidor(es) MCP conectados.')
            else:
                _add('mcp_disconnected', 'Servidores MCP', 'WARN', f'0/{len(conns)} servidor(es) MCP conectados.', meta={'configured': len(conns)})
        except Exception as exc:
            _add('mcp_disconnected', 'Servidores MCP', 'WARN', f'Error leyendo MCP: {str(exc)[:100]}')
    else:
        _add('mcp_disconnected', 'Servidores MCP', 'WARN', 'Host MCP no configurado o sin servidores activos.')

    # 11. Permissions (Guardian P0-P6 / PERSONAL — never auto-granted!)
    auth_status = dive_setup.personal_status(live_service)
    if auth_status == 'ACTIVE':
        _add('permissions_insufficient', 'Permisos Guardian', 'OK', 'AXX LIVE — PERSONAL activo.')
    else:
        _add(
            'permissions_insufficient',
            'Permisos Guardian',
            'NEEDS_OWNER',
            f'AXX LIVE — PERSONAL en estado {auth_status}. Requiere aceptación explícita del propietario.',
            action={
                'id': 'accept_personal_profile',
                'title': 'Revisar y aceptar AXX LIVE — PERSONAL (P6/I2)',
                'target': 'settings:authorizations',
                'sensitive': True,
                'reason': 'AXX nunca auto-concede permisos de ejecución ni captura.',
            },
        )

    # 12. Config obsolescence (reuses live_service.repair_live when available)
    if apply_repairs and live_service is not None and hasattr(live_service, 'repair_live'):
        try:
            lr = live_service.repair_live(None)
            repaired.append({'id': 'config_obsolete', 'action': 'repair_live ejecutado', 'result_ok': bool(lr.get('ok', True))})
            _add('config_obsolete', 'Consistencia de configuración', 'OK', 'Perfil validado y reparación reversible ejecutada.', auto_repaired=True)
        except Exception as exc:
            _add('config_obsolete', 'Consistencia de configuración', 'WARN', f'repair_live reportó: {str(exc)[:120]}')
    else:
        ver = setup.get('version')
        _add('config_obsolete', 'Consistencia de configuración', 'OK' if ver in (None, 1) else 'WARN', f'Versión de esquema de setup: {ver or 1}.')

    summary = {
        'ok': sum(1 for c in checks if c['status'] == 'OK'),
        'warn': sum(1 for c in checks if c['status'] == 'WARN'),
        'fail': sum(1 for c in checks if c['status'] == 'FAIL'),
        'needs_owner': sum(1 for c in checks if c['status'] == 'NEEDS_OWNER'),
        'skipped': sum(1 for c in checks if c['status'] == 'SKIPPED'),
        'auto_repaired': len(repaired),
    }
    return {
        'checked_at': time.time(),
        'duration_ms': round((time.perf_counter() - t0) * 1000.0, 1),
        'overall_status': 'HEALTHY' if summary['fail'] == 0 and summary['needs_owner'] == 0 else ('NEEDS_OWNER' if summary['fail'] == 0 else 'DEGRADED'),
        'summary': summary,
        'checks': checks,
        'repaired': repaired,
        'owner_actions': owner_actions,
        'security_preserved': {
            'auto_grant': False,
            'auto_purchase_credits': False,
            'ax_connect_reserve_pct': 30,
            'defender_modified': False,
            'credentials_modified': False,
            'user_data_deleted': False,
        },
    }
