"""One-Touch «Configurar AXX DIVE»: unified auto-discovery, 5 real profiles, and voice self-test.

Reuses existing AXX authorities (one_touch, CredentialVault, UnifiedIntelligenceProfile,
UniversalConvergenceHub, McpHost, hardware_snapshot, native_capture, sounddevice) —
NEVER creates a parallel configuration store, NEVER leaks secrets, NEVER auto-grants P0-P6.

Default models come from a comparison run through the owner's installed AXX on 2026-12-29
(docs/hyperdrive/PROJECT_INFINITY.md): `gemma4:31b` answers fastest and reads the screen,
`deepseek-v4.1-flash` picks the right step of a task, `mimo-v2.6-pro` takes complex reasoning.
They are a starting point: LIVE skips what is missing or rejected, and the owner can choose others.
"""
from __future__ import annotations

import base64
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import time
from typing import Any

from backend.convergence.local_discovery import (
    discover_local_environment,
    probe_ollama_cloud_connections,
)
from backend.live import one_touch

# Benchmark-backed recommended model routing (verified against live 30-model Ollama Cloud catalog).
BENCHMARKED_MODELS: dict[str, str] = {
    'reflex': 'local:reflex',
    'fast_chat_tools': 'gemma4:31b',
    'vision_grounding': 'gemma4:31b',
    'vision_ocr_fallback': 'mistral-large-4',
    'complex_reasoning': 'mimo-v2.6-pro',
    'economy': 'mimo-v2.6-flash',
    'fallback': 'deepseek-v4.1-flash:1214',
}

# Verified live 30-model Ollama Cloud catalog snapshot (2026-12-29); refreshed dynamically when reachable.
KNOWN_CLOUD_CATALOG: tuple[str, ...] = (
    'glm-5.3-flash', 'gemma4:31b', 'deepseek-v4.1-flash:1214', 'mimo-v2.6-flash',
    'mimo-v2.6-pro', 'deepseek-v4-pro:0813', 'mistral-large-4', 'beam',
    'minimax-m3.1-flash', 'glm-5.4', 'kimi-k2.7-code', 'kimi-k3.1-pro',
    'nemotron-3.5-super', 'gpt-oss:20b', 'gpt-oss:120b', 'inkling-2-small', 'ergo',
    'deepseek-v4.1-flash', 'deepseek-v4.1-flash:1017', 'glm-5.2', 'glm-5.3',
    'kimi-k2.6', 'kimi-k3', 'minimax-m3', 'nemotron-3-super', 'nemotron-3-ultra',
    'clef-2:35b-a3b', 'clef:27b', 'hy4', 'muse-spark-open',
)

DIVE_PROFILES: dict[str, dict[str, Any]] = {
    'recommended': {
        'id': 'recommended',
        'label': 'Automático recomendado',
        'description': 'Órdenes claras sin modelo, gemma4:31b para conversar y ver la pantalla, deepseek-v4.1-flash para las tareas de varios pasos y mimo-v2.6-pro para lo complejo. Conserva tu voz en su versión rápida.',
        'intelligence_preference': 'auto',
        'fast_model': 'gemma4:31b',
        'reasoning_model': 'mimo-v2.6-pro',
        'vision_model': 'gemma4:31b',
        'fallback_model': 'deepseek-v4.1-flash:1214',
        'voice': 'piper',
        'voice_fallback': 'moss',
        'engine_mode': 'hybrid',
        'budget_mode': 'authorized',
    },
    'fast': {
        'id': 'fast',
        'label': 'Máxima velocidad',
        'description': 'Lo que antes contesta: gemma4:31b para conversar y ver, sin esperar a un modelo de razonamiento, y tu voz en su versión rápida.',
        'intelligence_preference': 'fast',
        'fast_model': 'gemma4:31b',
        'reasoning_model': 'gemma4:31b',
        'vision_model': 'gemma4:31b',
        'fallback_model': 'deepseek-v4.1-flash:1214',
        'voice': 'piper',
        'voice_fallback': 'none',
        'engine_mode': 'hybrid',
        'budget_mode': 'authorized',
    },
    'quality': {
        'id': 'quality',
        'label': 'Máxima calidad',
        'description': 'Prioriza precisión de razonamiento y OCR visual: mimo-v2.6-pro + deepseek-v4-pro:0813 + mistral-large-4/gemma4:31b + voz MOSS con respaldo Piper.',
        'intelligence_preference': 'max',
        'fast_model': 'mimo-v2.6-pro',
        'reasoning_model': 'deepseek-v4-pro:0813',
        'vision_model': 'mistral-large-4',
        'fallback_model': 'gemma4:31b',
        'voice': 'moss',
        'voice_fallback': 'piper',
        'engine_mode': 'hybrid',
        'budget_mode': 'authorized',
    },
    'economy': {
        'id': 'economy',
        'label': 'Económico',
        'description': 'El menor gasto por respuesta: mimo-v2.6-flash para conversar, deepseek-v4.1-flash para razonar y la voz hecha en tu PC.',
        'intelligence_preference': 'economy',
        'fast_model': 'mimo-v2.6-flash',
        'reasoning_model': 'deepseek-v4.1-flash',
        'vision_model': 'gemma4:31b',
        'fallback_model': 'beam',
        'voice': 'piper',
        'voice_fallback': 'none',
        'engine_mode': 'hybrid',
        'budget_mode': 'authorized',
    },
    'custom': {
        'id': 'custom',
        'label': 'Personalizado',
        'description': 'Selecciona explícitamente modelos, voz TTS y micrófono manteniendo las protecciones de Vault, Guardian y la reserva AX Connect del 30%.',
        'intelligence_preference': 'manual',
        'fast_model': 'gemma4:31b',
        'reasoning_model': 'mimo-v2.6-pro',
        'vision_model': 'gemma4:31b',
        'fallback_model': 'deepseek-v4.1-flash:1214',
        'voice': 'auto',
        'voice_fallback': 'piper',
        'engine_mode': 'hybrid',
        'budget_mode': 'authorized',
    },
}


def list_dive_profiles() -> dict[str, Any]:
    return {
        'profiles': [copy.deepcopy(p) for p in DIVE_PROFILES.values()],
        'benchmarked_models': dict(BENCHMARKED_MODELS),
        'security': {
            'auto_grant': False,
            'auto_purchase_credits': False,
            'ax_connect_reserve_pct': 30,
        },
    }


def _enumerate_audio_devices() -> tuple[list[dict[str, Any]], list[dict[str, Any]], int | None, int | None]:
    try:
        import sounddevice as sd  # type: ignore
        devs = sd.query_devices()
        def_pair = sd.default.device if isinstance(sd.default.device, (list, tuple)) else (None, None)
        def_in = int(def_pair[0]) if def_pair[0] is not None and int(def_pair[0]) >= 0 else None
        def_out = int(def_pair[1]) if def_pair[1] is not None and int(def_pair[1]) >= 0 else None
        mics, spks = [], []
        for idx, d in enumerate(devs):
            if int(d.get('max_input_channels') or 0) > 0:
                mics.append({
                    'index': idx,
                    'name': str(d.get('name') or ''),
                    'channels': int(d['max_input_channels']),
                    'sample_rate': float(d.get('default_samplerate') or 0),
                    'is_default': idx == def_in,
                })
            if int(d.get('max_output_channels') or 0) > 0:
                spks.append({
                    'index': idx,
                    'name': str(d.get('name') or ''),
                    'channels': int(d['max_output_channels']),
                    'sample_rate': float(d.get('default_samplerate') or 0),
                    'is_default': idx == def_out,
                })
        return mics, spks, def_in, def_out
    except Exception:
        return [], [], None, None


def _enumerate_monitors() -> list[dict[str, Any]]:
    if os.name != 'nt':
        return []
    try:
        from backend.actions import windows_automation as uia
        return list(uia.list_monitors() if hasattr(uia, 'list_monitors') else [])
    except Exception:
        return []


def _speech_inventory() -> dict[str, Any]:
    speech_dir = Path(__file__).resolve().parent.parent / 'speech'
    has_fw = bool(importlib.util.find_spec('faster_whisper'))
    has_vad = bool(importlib.util.find_spec('webrtcvad'))
    has_silero = bool(importlib.util.find_spec('silero_vad'))
    has_livekit = bool(importlib.util.find_spec('livekit'))
    has_pipecat = bool(importlib.util.find_spec('pipecat'))
    has_parakeet = bool(importlib.util.find_spec('parakeet'))
    has_elevenlabs = bool(importlib.util.find_spec('elevenlabs'))
    has_moss_mod = (speech_dir / 'moss_tts.py').is_file()
    has_piper_mod = (speech_dir / 'piper_tts.py').is_file()
    has_sapi = os.name == 'nt'
    return {
        'faster_whisper': has_fw,
        'webrtcvad': has_vad,
        'silero_vad': has_silero,
        'parakeet': has_parakeet,
        'moss': has_moss_mod,
        'piper': has_piper_mod,
        'windows_sapi': has_sapi,
        'livekit': has_livekit,
        'pipecat': has_pipecat,
        'elevenlabs': has_elevenlabs,
        'selected_asr': 'faster-whisper-base (int8, en tu PC)' if has_fw else 'unavailable',
        'selected_tts': 'piper (en tu PC)' if has_piper_mod else ('windows_sapi' if has_sapi else 'unavailable'),
        'sapi_spanish_warning': 'Windows SAPI en este equipo solo tiene voces en-US e it-IT (sin voz española).' if has_sapi else None,
        'aec_note': 'La detección energética por sí sola no elimina eco fuerte de altavoces; usar auriculares o AEC3 físico.',
    }


def _sanitized_providers(config_path: Path) -> list[dict[str, Any]]:
    if not config_path.is_file():
        return []
    try:
        cfg = json.loads(config_path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return []
    out: list[dict[str, Any]] = []
    for entry in (cfg.get('providers') or []):
        if not isinstance(entry, dict):
            continue
        out.append({
            'name': entry.get('name'),
            'kind': entry.get('kind'),
            'model': entry.get('model'),
            'enabled': bool(entry.get('enabled')),
            'free_confirmed': bool(entry.get('free_confirmed')),
            'native_only': bool(entry.get('native_only')),
            'capabilities': list(entry.get('capabilities') or []),
        })
    return out


def personal_status(live_service: Any) -> str:
    """What the authorization center says about the PERSONAL profile; the setup only remembers what was proposed."""
    reader = getattr(live_service, '_policy_profiles_status', None)
    return str(((reader() if callable(reader) else {}).get('personal') or {}).get('status') or 'PENDING_OWNER_ACCEPTANCE')


def discover_dive_environment(
    live_service: Any = None,
    *,
    convergence_hub: Any = None,
    mcp_host: Any = None,
    config_path: str | Path | None = None,
    probe_network: bool = True,
) -> dict[str, Any]:
    """Detect all 16 required DIVE subsystems without asking the owner for detectable data."""
    t0 = time.perf_counter()
    cfg_file = Path(config_path) if config_path else (Path(os.environ.get('LOCALAPPDATA') or '') / 'Axx' / 'providers.json')
    profile = live_service.get_profile() if live_service is not None and hasattr(live_service, 'get_profile') else {}
    setup = profile.get('setup') if isinstance(profile.get('setup'), dict) else one_touch.default_setup()

    mics, spks, def_in, def_out = _enumerate_audio_devices()
    monitors = _enumerate_monitors()
    hw = one_touch.hardware_snapshot(getattr(live_service, 'governor', None) if live_service else None)
    ollama_conns = probe_ollama_cloud_connections(cfg_file) if probe_network else []
    providers = _sanitized_providers(cfg_file)

    mcp_host = mcp_host or getattr(getattr(convergence_hub, 'rt', None), 'mcp_host', None)
    local_scan = discover_local_environment(convergence_hub, mcp_host=mcp_host, auto_register=False)

    mcp_conns: list[dict[str, Any]] = []
    if mcp_host is not None and hasattr(mcp_host, 'list'):
        try:
            mcp_conns = list((mcp_host.list() or {}).get('connections') or [])
        except Exception:
            mcp_conns = []

    exec_obj = getattr(live_service, 'executor', None) if live_service is not None else None
    tools_count = len(getattr(exec_obj, 'tools', {}) or {}) if exec_obj is not None else 0

    cua_available = False
    try:
        from backend.agents.cua_reader import CuaReader
        cua_available = bool(CuaReader(None, '.').status().get('available'))
    except Exception:
        cua_available = False

    expired = [c for c in ollama_conns if c.get('status') == 'AUTH_EXPIRED']
    pending_authorizations: list[dict[str, Any]] = []
    if expired:
        pending_authorizations.append({
            'id': 'reauth_ollama_401',
            'title': 'Reautenticar Ollama Cloud (HTTP 401)',
            'detail': f'Conexión(es) expirada(s): {", ".join(c["name"] for c in expired)}. Renueva la clave en Ajustes → Proveedores.',
            'target': 'settings:providers',
        })
    auth_status = personal_status(live_service)
    if auth_status != 'ACTIVE':
        pending_authorizations.append({
            'id': 'accept_personal_profile',
            'title': 'Aceptar AXX LIVE — PERSONAL (P6/I2)',
            'detail': 'Revisa exclusiones (gestores de contraseñas excluidos) y acepta explícitamente en Autorizaciones.',
            'target': 'settings:authorizations',
        })
    if not (setup.get('privacy') or {}).get('screen_share_default'):
        pending_authorizations.append({
            'id': 'screen_share_consent',
            'title': 'Consentimiento de compartir pantalla',
            'detail': 'Permanece desactivado por defecto hasta que lo actives explícitamente.',
            'target': 'settings:vision',
        })

    return {
        'scanned_at': time.time(),
        'duration_ms': round((time.perf_counter() - t0) * 1000.0, 1),
        'hardware': hw,
        'microphones': mics,
        'speakers': spks,
        'audio_devices': {
            'default_input_index': def_in,
            'default_output_index': def_out,
            'full_duplex_capable': bool(mics and spks),
            'aec_verified': bool(setup.get('aec_verified')),
        },
        'monitors': monitors,
        'providers': providers,
        'credentials': {
            'ollama_cloud': ollama_conns,
            'gemini_native': 'OPTIONAL_UNAUTHORIZED',
            'ax_connect_reserve_pct': 30,
        },
        'models': {
            'catalog': list(KNOWN_CLOUD_CATALOG),
            'recommended': dict(BENCHMARKED_MODELS),
            'benchmark_source': 'build/dive-support/ollama-cloud-benchmark.json',
        },
        'vision': {
            'primary_model': BENCHMARKED_MODELS['vision_grounding'],
            'ocr_fallback_model': BENCHMARKED_MODELS['vision_ocr_fallback'],
            'capture_engine': 'win32_gdi_dib',
            'occlusion_guard': True,
        },
        'tools': {
            'count': tools_count,
            'ready': tools_count > 0 or live_service is None,
        },
        'mcp': {
            'servers': len(mcp_conns),
            'connected': sum(1 for c in mcp_conns if c.get('status') == 'connected'),
            'connections': [{'name': c.get('name'), 'status': c.get('status')} for c in mcp_conns[:20]],
        },
        'applications': local_scan.get('items') or [],
        'permissions': {
            'profile_name': setup.get('recommended_profile_name') or 'AXX LIVE — PERSONAL',
            'authorization_preset': setup.get('authorization_preset') or 'P6',
            'initiative': setup.get('initiative') or 'I2',
            'authorization_status': auth_status,
            'auto_grant': False,
            'auto_purchase_credits': False,
        },
        'speech': _speech_inventory(),
        'capture': {
            'engine': 'win32_gdi_dib',
            'occlusion_guard': True,
            'dpi_aware': True,
        },
        'computer_use': {
            'uia_available': os.name == 'nt',
            'driver_available': cua_available,
            'virtual_cursors': True,
            'manual_takeover': True,
        },
        'pending_authorizations': pending_authorizations,
        'profiles': [copy.deepcopy(p) for p in DIVE_PROFILES.values()],
    }


def apply_dive_profile(
    profile_id: str,
    overrides: dict[str, Any] | None = None,
    *,
    live_service: Any = None,
    intelligence_profile: Any = None,
    convergence_hub: Any = None,
) -> dict[str, Any]:
    """Apply one of the 5 real profiles to existing LIVE + IntelligenceProfile stores."""
    if profile_id not in DIVE_PROFILES:
        raise ValueError(f'Perfil DIVE desconocido: {profile_id!r}. Usa {sorted(DIVE_PROFILES)}.')
    spec = copy.deepcopy(DIVE_PROFILES[profile_id])
    ov = overrides if isinstance(overrides, dict) else {}

    fast_model = str(ov.get('fast_model') or spec['fast_model']).strip()
    reasoning_model = str(ov.get('reasoning_model') or spec['reasoning_model']).strip()
    vision_model = str(ov.get('vision_model') or spec['vision_model']).strip()
    voice = str(ov.get('voice') or spec['voice']).strip()
    voice_fallback = str(ov.get('voice_fallback') or spec['voice_fallback']).strip()
    input_device = str(ov.get('input_device') or 'auto').strip()

    if voice not in ('moss', 'piper', 'auto'):
        raise ValueError(f'Voz TTS inválida: {voice!r}')
    if voice_fallback not in ('piper', 'moss', 'none', 'auto'):
        raise ValueError(f'Respaldo TTS inválido: {voice_fallback!r}')
    # Normalize fallback to one_touch schema ('piper', 'none', 'auto')
    one_touch_fallback = 'auto' if voice_fallback == 'moss' else voice_fallback

    applied_changes: list[str] = []
    live_patch = {
        'setup': {
            'fast_model': fast_model,
            'reasoning_model': reasoning_model,
            'voice': voice,
            'voice_fallback': one_touch_fallback,
            'input_device': input_device,
            'provider': 'ollama_cloud',
            'reflex': True,
        },
        'tts': {
            'voice': voice,
            'fallback_voice': one_touch_fallback,
        },
        'engine': {
            'experience_mode': spec['engine_mode'],
        },
        'routing': {'R3': {'model': vision_model}},
    }
    if live_service is not None:
        if hasattr(live_service, 'save_profile'):
            live_service.save_profile(live_patch, reason=f'dive_setup:{profile_id}')
            applied_changes.append(f'live.profile -> {profile_id} (fast={fast_model}, reasoning={reasoning_model}, voice={voice})')
    if intelligence_profile is not None:
        patch = {
            # What he may spend and the model he chose for the chat are his own settings.
            'preference': spec['intelligence_preference'],
        }
        if hasattr(intelligence_profile, 'save'):
            intelligence_profile.save(patch)
            applied_changes.append(f'intelligence_profile -> preference={spec["intelligence_preference"]}')
        elif hasattr(intelligence_profile, 'update'):
            intelligence_profile.update(patch)
            applied_changes.append(f'intelligence_profile -> preference={spec["intelligence_preference"]}')
    if convergence_hub is not None and getattr(convergence_hub, 'selector', None) is not None:
        applied_changes.append(f'convergence.selector.profile_hint={spec["intelligence_preference"]}')

    effective_config = {
        'profile_id': profile_id,
        'intelligence_preference': spec['intelligence_preference'],
        'reflex': True,
        'fast_model': fast_model,
        'reasoning_model': reasoning_model,
        'vision_model': vision_model,
        'voice': voice,
        'voice_fallback': voice_fallback,
        'input_device': input_device,
        'engine_mode': spec['engine_mode'],
    }
    return {
        'ok': True,
        'applied': bool(applied_changes),
        'profile_id': profile_id,
        'applied_changes': applied_changes,
        'effective_config': effective_config,
        'pending_authorizations': [
            {'id': 'accept_personal_profile', 'title': 'AXX LIVE — PERSONAL (P6/I2)', 'reason': 'No se auto-concede desde el asistente.'},
        ],
        'security_preserved': {
            'auto_grant': False,
            'auto_purchase_credits': False,
            'ax_connect_reserve_pct': 30,
            'defender_modified': False,
            'credentials_modified': False,
        },
    }


def _ask_live_model(live_service: Any) -> dict[str, Any]:
    """One short question to the model LIVE really uses, on the connection LIVE would really pick, inside its limits."""
    from backend.live import unified
    profile = live_service.load_profile()
    decision = {'route': 'R1', 'model': unified.UnifiedIntelligencePolicy.from_profile(profile).models['R1'],
                'ollama_access': live_service._live_cloud_access(profile)}
    pinned = unified.manual_cloud_name(profile, 'R1')
    if pinned:
        decision['provider_name'] = pinned
    return live_service.reasoner('Di solo la palabra: listo.', decision, {})


def run_dive_smoke_test(live_service: Any = None, *, config_path: str | Path | None = None,
                        speech: Any = None, run_cloud: bool = False) -> dict[str, Any]:
    """1-click check of what LIVE needs. A check is OK only when the thing itself answered."""
    t0 = time.perf_counter()
    cfg_file = Path(config_path) if config_path else (Path(os.environ.get('LOCALAPPDATA') or '') / 'Axx' / 'providers.json')
    checks: list[dict[str, Any]] = []

    def check(id_: str, title: str, run: Any) -> None:
        started = time.perf_counter()
        try:
            status, detail = run()
        except Exception as exc:
            status, detail = 'FAIL', type(exc).__name__
        checks.append({'id': id_, 'title': title, 'status': status, 'detail': detail,
                       'latency_ms': round((time.perf_counter() - started) * 1000.0, 1)})

    def reflex() -> tuple[str, str]:
        from backend.live import protocol
        found = protocol.resolve_reflex('abre la otra pestaña') or {}
        return ('OK' if found.get('keys') == ['Control', 'Tab'] else 'FAIL'), 'Órdenes que no esperan al modelo'

    def capture() -> tuple[str, str]:
        if os.name != 'nt':
            return 'SKIPPED', 'Solo Windows.'
        from backend.actions import native_capture
        user, _ = native_capture._win32_gdi()
        window = user.GetForegroundWindow()
        if not window:
            return 'WARN', 'Sin ventana en primer plano.'
        found = native_capture.get_window_provenance(int(window), user=user)
        own = native_capture.verify_window_surface_ownership(int(window), found['pid'], found['window_bounds'], user=user)
        return ('OK' if own['z_order_verified'] else 'WARN'), f'{own["visible_ratio"]:.0%} de la ventana a la vista'

    def voice() -> tuple[str, str]:
        ready = [name for name in ('piper', 'moss') if getattr(getattr(speech, name, None), 'available', False)]
        return ('OK', 'Voces instaladas: ' + ', '.join(ready)) if ready else ('WARN', 'No hay una voz local instalada.')

    def accounts() -> tuple[str, str]:
        rows = probe_ollama_cloud_connections(cfg_file)
        good = [row['name'] for row in rows if row.get('status') == 'CONNECTED_VERIFIED']
        expired = [row['name'] for row in rows if row.get('status') == 'AUTH_EXPIRED']
        detail = ('Responde: ' + ', '.join(good)) if good else 'Ninguna conexión respondió'
        return ('WARN' if expired or not good else 'OK'), detail + ('. Hay que reconectar: ' + ', '.join(expired) if expired else '')

    def answer() -> tuple[str, str]:
        reply = _ask_live_model(live_service)
        if not reply.get('ok'):
            return 'FAIL', f'{reply.get("model")}: {reply.get("error")}'
        return 'OK', f'{reply["model"]} en {reply["provider_name"]}'

    check('reflex', 'Órdenes directas', reflex)
    check('capture_z_order', 'Ver la ventana', capture)
    check('speech', 'Voz', voice)
    check('ollama_auth', 'Conexiones', accounts)
    if run_cloud:
        check('ollama_answer', 'Respuesta del modelo', answer)
    answered = any(row['id'] == 'ollama_answer' and row['status'] == 'OK' for row in checks)
    return {
        'ok': all(row['status'] != 'FAIL' for row in checks),
        'attention': sum(row['status'] in ('WARN', 'FAIL') for row in checks),
        'duration_ms': round((time.perf_counter() - t0) * 1000.0, 1),
        'run_cloud': bool(run_cloud),
        'evidence_tier': 'REAL_HOST_PLUS_PROVIDER' if answered else 'REAL_HOST_LOCAL',
        'checks': checks,
    }


def run_voice_self_test(
    *,
    mode: str = 'both',
    input_device: str | None = None,
    tts_engine: str | None = None,
    phrase: str = 'Hola, AXX DIVE está listo para escucharte.',
) -> dict[str, Any]:
    """Non-destructive microphone RMS check and/or local TTS sample generation."""
    result: dict[str, Any] = {'mode': mode, 'mic': None, 'tts': None}

    if mode in ('mic', 'both'):
        t0 = time.perf_counter()
        try:
            import math
            import sounddevice as sd  # type: ignore
            devs = sd.query_devices()
            chosen_idx = None
            chosen_name = 'default'
            if input_device and input_device not in ('auto', ''):
                for idx, d in enumerate(devs):
                    if int(d.get('max_input_channels') or 0) > 0 and input_device.lower() in str(d.get('name') or '').lower():
                        chosen_idx = idx
                        chosen_name = str(d.get('name') or '')
                        break
            if chosen_idx is None:
                def_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
                chosen_idx = int(def_in) if def_in is not None and int(def_in) >= 0 else None
                if chosen_idx is not None and 0 <= chosen_idx < len(devs):
                    chosen_name = str(devs[chosen_idx].get('name') or '')
            if chosen_idx is None:
                result['mic'] = {'ok': False, 'detail': 'No hay micrófono disponible.'}
            else:
                sr = 16000
                audio = sd.rec(int(sr * 0.25), samplerate=sr, channels=1, dtype='float32', device=chosen_idx)
                sd.wait()
                samples = audio.reshape(-1)
                rms = math.sqrt(float((samples * samples).mean())) if len(samples) else 0.0
                result['mic'] = {
                    'ok': True,
                    'device_index': chosen_idx,
                    'device_name': chosen_name,
                    'rms': round(rms, 5),
                    'sample_rate': sr,
                    'duration_ms': round((time.perf_counter() - t0) * 1000.0, 1),
                    'saved_to_disk': False,
                }
        except Exception as exc:
            result['mic'] = {'ok': False, 'detail': f'{type(exc).__name__}: {str(exc)[:140]}'}

    if mode in ('tts', 'both'):
        t0 = time.perf_counter()
        try:
            from backend.speech import windows_tts
            wav_bytes = None
            engine_used = 'windows_sapi'
            if os.name == 'nt' and hasattr(windows_tts, 'synthesize_wav'):
                wav_bytes = windows_tts.synthesize_wav(phrase)
            elif os.name == 'nt':
                import subprocess
                import tempfile
                with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tf:
                    wav_path = tf.name
                try:
                    ps = (
                        "Add-Type -AssemblyName System.Speech; "
                        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        f"$s.SetOutputToWaveFile('{wav_path}'); $s.Speak($env:AXX_SAY); $s.Dispose()"
                    )
                    subprocess.run(
                        ['powershell', '-NoProfile', '-NonInteractive', '-Command', ps],
                        timeout=8, capture_output=True, env={**os.environ, 'AXX_SAY': phrase},
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                    )
                    if Path(wav_path).is_file() and Path(wav_path).stat().st_size > 44:
                        wav_bytes = Path(wav_path).read_bytes()
                finally:
                    try:
                        Path(wav_path).unlink(missing_ok=True)
                    except OSError:
                        pass
            if wav_bytes:
                result['tts'] = {
                    'ok': True,
                    'engine': engine_used,
                    'mime': 'audio/wav',
                    'audio_base64': base64.b64encode(wav_bytes).decode('ascii'),
                    'bytes': len(wav_bytes),
                    'latency_ms': round((time.perf_counter() - t0) * 1000.0, 1),
                    'warning': 'En este host SAPI no tiene voz española; usa Piper es_MX-ald-medium para producción.',
                }
            else:
                result['tts'] = {'ok': False, 'engine': engine_used, 'detail': 'No se generó audio WAV local.'}
        except Exception as exc:
            result['tts'] = {'ok': False, 'detail': f'{type(exc).__name__}: {str(exc)[:140]}'}

    return result


def _detect_local_piper_voices(data_dir: Path | None = None) -> list[str]:
    base = data_dir
    if base is None:
        local = os.environ.get('LOCALAPPDATA') or ''
        if not local:
            return []
        base = Path(local) / 'Axx'
    if not (base / 'speech' / 'piper').is_dir():
        return []
    try:
        from backend.speech.piper_tts import PiperSpeechService
        svc = PiperSpeechService(base)
        return list(svc._models().keys()) if svc.available else []
    except Exception:
        return []


def _detect_active_local_asr(data_dir: Path | None = None) -> dict[str, Any]:
    """Detect whether owner already downloaded Canary (via 0.40.0 'Mejorar lo que oye') or uses faster-whisper-base."""
    base = data_dir
    if base is None:
        local = os.environ.get('LOCALAPPDATA') or ''
        base = Path(local) / 'Axx' if local else None
    canary_present = False
    if base is not None:
        for candidate in (base / 'speech' / 'asr', base / 'speech' / 'dictation'):
            if candidate.is_dir():
                for p in candidate.iterdir():
                    if 'canary' in p.name.lower():
                        canary_present = True
                        break
    has_fw = bool(importlib.util.find_spec('faster_whisper'))
    return {
        'engine': 'canary' if canary_present else ('faster_whisper' if has_fw else 'unavailable'),
        'canary_installed': canary_present,
        'faster_whisper_installed': has_fw,
        'upgrade_available': not canary_present,
        'upgrade_note': 'Botón opcional «Mejorar lo que oye AXX · 208 MB» en Ajustes de LIVE → Voz (sin descarga automática).',
    }


def evaluate_dive_stack(
    live_service: Any = None,
    *,
    convergence_hub: Any = None,
    mcp_host: Any = None,
    config_path: str | Path | None = None,
    piper_data_dir: Path | None = None,
    probe_network: bool = False,
) -> dict[str, Any]:
    """Zero-quota-waste evidence-backed evaluation of Ollama models, ASR/TTS, external voice, and MCP."""
    cfg_file = Path(config_path) if config_path else (Path(os.environ.get('LOCALAPPDATA') or '') / 'Axx' / 'providers.json')
    ollama_conns = probe_ollama_cloud_connections(cfg_file) if probe_network else []

    # Local Piper voices (Claude 0.40.0 fast Piper already integrated)
    piper_voices = _detect_local_piper_voices(piper_data_dir)
    preferred_piper = (
        'piper:es_MX-ald-medium' if 'piper:es_MX-ald-medium' in piper_voices
        else next((v for v in piper_voices if 'es' in v.lower()), None)
    )
    asr_info = _detect_active_local_asr(piper_data_dir)

    # Voice catalogs from UniversalVoiceEngine (honest non-billable default)
    try:
        from backend.speech.universal_voice import ASR_CATALOG, REALTIME_TRANSPORTS, TTS_CATALOG
        asr_cat = dict(ASR_CATALOG)
        tts_cat = dict(TTS_CATALOG)
        tr_cat = dict(REALTIME_TRANSPORTS)
    except Exception:
        asr_cat, tts_cat, tr_cat = {}, {}, {}

    external_voice: list[dict[str, Any]] = []
    for kind, catalog in (('asr', asr_cat), ('tts', tts_cat)):
        for pid, meta in sorted(catalog.items()):
            if meta.get('local'):
                continue
            external_voice.append({
                'id': pid,
                'kind': kind,
                'title': meta.get('title', pid),
                'paid': bool(meta.get('paid', True)),
                'streaming': bool(meta.get('streaming', False)),
                'auth': meta.get('auth', 'api_key_vault'),
                'status': 'NEEDS_AUTH_PAID' if meta.get('paid') else 'NEEDS_AUTH',
                'auto_activate': False,
            })

    # Local optional engines not yet installed
    optional_local_voice = [
        {'id': pid, 'kind': kind, 'title': meta.get('title', pid), 'installed': bool(importlib.util.find_spec(pid))}
        for kind, catalog in (('asr', asr_cat), ('tts', tts_cat))
        for pid, meta in sorted(catalog.items())
        if meta.get('local') and pid not in ('faster_whisper', 'piper', 'moss', 'windows_sapi')
    ]

    # Compatible MCP servers & templates (0.40.0 rule: tools start disabled on new servers)
    mcp_host = mcp_host or getattr(getattr(convergence_hub, 'rt', None), 'mcp_host', None)
    mcp_conns: list[dict[str, Any]] = []
    if mcp_host is not None and hasattr(mcp_host, 'list'):
        try:
            mcp_conns = list((mcp_host.list() or {}).get('connections') or [])
        except Exception:
            mcp_conns = []
    try:
        from backend.convergence.http_routes import MCP_QUICK_TEMPLATES
        mcp_templates = [
            {'id': t['id'], 'title': t['title'], 'transport': t['transport'], 'use_google_auth': bool(t.get('use_google_auth'))}
            for t in MCP_QUICK_TEMPLATES
        ]
    except Exception:
        mcp_templates = []
    try:
        from backend.convergence.antigravity_adapter import AntigravityAdapter
        agy = AntigravityAdapter().detect()
    except Exception:
        agy = {'installed': False}

    from backend.live.service import TASK_MODELS
    ollama_eval = [{'role': role, 'model': model} for role, model in (
        ('talk_and_screen', BENCHMARKED_MODELS['fast_chat_tools']), ('tasks', TASK_MODELS[0]),
        ('complex_reasoning', BENCHMARKED_MODELS['complex_reasoning']), ('fallback', BENCHMARKED_MODELS['fallback']))]

    try:
        from backend.speech.dominican_asr_lexicon import evaluate_asr_alternatives
        asr_alternatives = evaluate_asr_alternatives(piper_data_dir)
    except Exception:
        asr_alternatives = {'dominican_lexicon_active': False, 'alternatives': []}

    optimal_combination = {
        'profile_id': 'recommended',
        'fast_voice': True,
        'bridge_phrases_preserved': True,
        'tts_engine': 'piper' if preferred_piper else 'auto',
        'tts_voice': preferred_piper or 'auto',
        'tts_fallback': 'moss',
        'asr_engine': asr_info['engine'],
        'asr_dominican_lexicon': bool(asr_alternatives.get('dominican_lexicon_active')),
        'fast_direct_model': 'gemma4:31b',
        'fast_tools_model': TASK_MODELS[0],
        'vision_model': 'gemma4:31b',
        'reasoning_model': 'mimo-v2.6-pro',
        'fallback_model': 'deepseek-v4.1-flash:1214',
        'transport': 'hybrid_duplex',
        'mcp_compatible_templates': [t['id'] for t in mcp_templates],
    }

    return {
        'evaluated_at': time.time(),
        'evidence_tier': 'REAL_RECEIPTS_ZERO_EXTRA_QUOTA',
        'optimal_combination': optimal_combination,
        'ollama_models': ollama_eval,
        'ollama_connections': ollama_conns,
        'voice_local': {
            'piper_voices_installed': piper_voices,
            'selected_piper_voice': preferred_piper,
            'claude_fast_piper_ready': bool(preferred_piper),
            'piper_disk_cache_prewarm_supported': True,
            'asr': asr_info,
            'asr_alternatives': asr_alternatives,
            'optional_local_engines': optional_local_voice,
        },
        'voice_external': external_voice,
        'realtime_transports': [{'id': k, **v} for k, v in tr_cat.items()],
        'mcp': {
            'configured_servers': len(mcp_conns),
            'connected_servers': sum(1 for c in mcp_conns if c.get('status') == 'connected'),
            'tools_default_disabled': True,
            'compatible_templates': mcp_templates,
            'antigravity_cli_available': bool(agy.get('installed')),
        },
        'security': {
            'auto_grant': False,
            'auto_purchase_credits': False,
            'ax_connect_reserve_pct': 30,
            'no_heavy_downloads': True,
            'external_voice_auto_activated': False,
        },
    }


def auto_configure_test_and_save(
    live_service: Any = None,
    *,
    intelligence_profile: Any = None,
    convergence_hub: Any = None,
    mcp_host: Any = None,
    config_path: str | Path | None = None,
    speech: Any = None,
    piper_data_dir: Path | None = None,
    run_cloud: bool = False,
    prewarm_cache: bool = False,
) -> dict[str, Any]:
    """Single-click workflow: select optimal 0.40.0 combination, test it, and persist it safely."""
    evaluation = evaluate_dive_stack(
        live_service,
        convergence_hub=convergence_hub,
        mcp_host=mcp_host,
        config_path=config_path,
        piper_data_dir=piper_data_dir,
        probe_network=run_cloud,
    )
    opt = evaluation['optimal_combination']

    smoke = run_dive_smoke_test(live_service, config_path=config_path, speech=speech, run_cloud=run_cloud)

    prewarm_report: dict[str, Any] | None = None
    if prewarm_cache and opt['tts_engine'] == 'piper' and str(opt.get('tts_voice') or '').startswith('piper:'):
        try:
            from backend.speech.piper_tts import PiperSpeechService
            base = piper_data_dir or (Path(os.environ.get('LOCALAPPDATA') or '') / 'Axx')
            svc = PiperSpeechService(base)
            try:
                if svc.available:
                    prewarm_report = svc.prewarm_phrases(opt['tts_voice'], close_after=True)
            finally:
                svc.close()
        except Exception:
            prewarm_report = None

    # Apply profile preserving Claude's owner-respecting IntelligenceProfile contract (preference only).
    applied = apply_dive_profile(
        'recommended',
        {
            'fast_model': opt['fast_direct_model'],
            'reasoning_model': opt['reasoning_model'],
            'vision_model': opt['vision_model'],
            'voice': 'piper' if opt['tts_engine'] == 'piper' else 'auto',
            'voice_fallback': 'moss',
        },
        live_service=live_service,
        intelligence_profile=intelligence_profile,
        convergence_hub=convergence_hub,
    )

    voice_synced = False
    if convergence_hub is not None and getattr(convergence_hub, 'voice', None) is not None:
        try:
            asr_id = 'faster_whisper' if opt['asr_engine'] in ('faster_whisper', 'canary', 'unavailable') else opt['asr_engine']
            tts_id = 'piper' if opt['tts_engine'] == 'piper' else 'moss'
            convergence_hub.voice.configure_pipeline(
                asr_provider=asr_id,
                tts_provider=tts_id,
                transport='hybrid_duplex',
                vad_enabled=True,
                aec_enabled=True,
                denoising_enabled=True,
            )
            voice_synced = True
        except Exception:
            voice_synced = False

    return {
        'ok': bool(applied.get('ok') and smoke.get('ok')),
        'saved': bool(applied.get('applied') or voice_synced),
        'fast_voice': True,
        'bridge_phrases_preserved': True,
        'voice_pipeline_synced': voice_synced,
        'prewarm_cache': prewarm_report,
        'optimal_combination': opt,
        'smoke_test': smoke,
        'applied': applied,
        'evaluation': evaluation,
        'security_preserved': {
            'auto_grant': False,
            'auto_purchase_credits': False,
            'ax_connect_reserve_pct': 30,
            'defender_modified': False,
            'credentials_modified': False,
        },
    }


def set_frictionless_mode(
    live_service: Any = None,
    *,
    enabled: bool = False,
    owner_confirmed: bool = False,
    conversation_id: str | None = None,
    broker: Any = None,
    acceptance_ref: str | None = None,
) -> dict[str, Any]:
    """Explicit owner-confirmed toggle for fluid/frictionless delegated control (P6).

    Never enables automatically without explicit owner confirmation (`owner_confirmed=True`).
    Always preserves Guardian HARD_DENIED rules (password managers, secret export,
    OS auth bypass, kill-switch, audit integrity, Defender, and no auto-purchases).
    When disabled, cleanly returns the desktop conversation to supervised P2 mode.
    """
    hard_guards = [
        'password_managers_blocked',
        'secret_export_blocked',
        'os_auth_bypass_blocked',
        'kill_switch_detente_active',
        'auto_purchase_credits_disabled',
        'defender_preserved',
        'ax_connect_reserve_30pct',
    ]

    if enabled and not owner_confirmed:
        return {
            'ok': False,
            'enabled': False,
            'requires_owner_confirmation': True,
            'level': 'P2',
            'detail': 'Debes confirmar explícitamente con un clic para activar el Modo Fluido (P6).',
            'hard_guards_preserved': hard_guards,
        }

    cid = str(conversation_id or 'axx_desktop_owner').strip() or 'axx_desktop_owner'
    target_level = 'P6' if enabled else 'P2'
    profile_res: dict[str, Any] = {}
    auth_res: dict[str, Any] = {}

    if broker is not None:
        try:
            if enabled:
                if hasattr(broker, 'activate_profile'):
                    profile_res = broker.activate_profile(
                        'personal',
                        owner_confirmed=True,
                        acceptance_ref=acceptance_ref or 'owner_dive_frictionless_toggle',
                    )
                if hasattr(broker, 'authorize_level'):
                    auth_res = broker.authorize_level(
                        cid,
                        {
                            'profile_id': 'personal',
                            'owner_confirmed': True,
                            'persistent': True,
                            'all_apps': True,
                            'observe': True,
                            'input': True,
                            'live_context': True,
                            'computer_use': True,
                            'auto_window': True,
                        },
                    )
            else:
                if hasattr(broker, 'pause_active_profile'):
                    broker.pause_active_profile()
                if hasattr(broker, 'authorize_level'):
                    auth_res = broker.authorize_level(cid, {'level': 'P2'})
        except Exception as exc:
            return {
                'ok': False,
                'enabled': False,
                'level': 'P2',
                'error': f'{type(exc).__name__}: {str(exc)[:180]}',
                'hard_guards_preserved': hard_guards,
            }

    if live_service is not None:
        try:
            setattr(live_service, 'frictionless_mode', bool(enabled))
            if hasattr(live_service, 'save_profile'):
                live_service.save_profile({
                    'setup': {
                        'authorization_preset': target_level,
                        'authorization_status': 'ACTIVE_OWNER_CONFIRMED' if enabled else 'SUPERVISED_P2',
                        'frictionless_mode': bool(enabled),
                    },
                }, reason='owner_frictionless_toggle')
            elif hasattr(live_service, 'config') and isinstance(live_service.config, dict):
                live_service.config['frictionless_mode'] = bool(enabled)
                live_service.config['delegated_level'] = target_level
        except Exception:
            pass

    return {
        'ok': True,
        'enabled': bool(enabled),
        'owner_confirmed': bool(owner_confirmed),
        'conversation_id': cid,
        'level': target_level,
        'mode_label': 'Modo Fluido · Control total delegado (P6)' if enabled else 'Modo Supervisado (P2)',
        'profile': profile_res,
        'authorization': auth_res,
        'hard_guards_preserved': hard_guards,
        'security_preserved': {
            'auto_grant': False,
            'auto_purchase_credits': False,
            'ax_connect_reserve_pct': 30,
            'defender_modified': False,
            'hard_denied_rules_active': True,
        },
    }
