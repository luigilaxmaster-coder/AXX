"""ONE TOUCH LIVE: guided setup, readiness, mode selection and safe repair.

This module does not create another assistant, memory, permission broker,
executor or credential store.  It prepares the persisted LIVE profile, detects
real capabilities without asking the owner for data AXX can inspect, keeps
AXX LIVE — PERSONAL pending explicit owner acceptance, and provides
conservative diagnostics/reversible repairs within existing permissions.
"""
from __future__ import annotations

import copy
import json
import math
import os
import platform
import re
import time
from typing import Any, Callable

SETUP_VERSION = 1
ENGINE_EXPERIENCE_MODES = ('automatic', 'hybrid', 'native')
SETUP_STEPS = (
    (1, 'inteligencia', 'Inteligencia',
     'Detecta proveedores, modelos y conexiones; Gemini se conecta mediante Vault.'),
    (2, 'voz_percepcion', 'Voz y percepción',
     'Comprueba micrófono, salida, ASR, MOSS/Piper, captura y cancelación de eco.'),
    (3, 'autoridad', 'Autoridad',
     'Muestra qué puede observar y ejecutar; PERSONAL queda pendiente de tu aceptación explícita.'),
)

# Recommended configuration persisted as data only: it grants nothing.
RECOMMENDED_SETUP = {
    'version': SETUP_VERSION, 'completed': False, 'completed_at': None,
    'recommended_profile': 'personal', 'recommended_profile_name': 'AXX LIVE — PERSONAL',
    'language': 'es-DO', 'personality': 'natural_dominican',
    'provider': 'ollama_cloud', 'auto_model': True, 'reflex': True,
    'systemone_mode': 'auto', 'fast_model': 'deepseek-v4.1-flash:1214',
    'reasoning_model': 'mimo-v2.6-pro', 'native_audiovisual': 'optional',
    'asr': 'incremental', 'voice': 'moss', 'voice_fallback': 'piper',
    'input_device': 'auto', 'output_device': 'auto',
    'aec_verified': False, 'mic_verified': False, 'speaker_verified': False,
    'voice_test_passed': False,
    'features': {
        'auto_window': True, 'live_context': True, 'computer_use': 'authorized_only',
        'magic_pen': True, 'adaptive_perception': True, 'full_duplex': True,
        'barge_in': True, 'memory': True, 'nexus': True, 'anticipation': True,
        'acts': True, 'spaces': True, 'moss_voice': True, 'piper_fallback': True,
    },
    'initiative': 'I2', 'authorization_profile': 'personal', 'authorization_preset': 'P6',
    'authorization_status': 'PENDING_OWNER_ACCEPTANCE',
    'privacy': {'screen_share_default': False, 'consent_required': True,
                'native_consent_confirmed': False},
    'completed_steps': [], 'last_test': None,
}

STEP_FIELDS = {
    1: {'provider', 'auto_model', 'reflex', 'systemone_mode', 'fast_model', 'reasoning_model',
        'native_audiovisual', 'native_enabled', 'systemone_enabled'},
    2: {'language', 'voice', 'voice_fallback', 'input_device', 'output_device',
        'aec_available', 'mic_verified', 'speaker_verified', 'voice_test_passed',
        'send_screen', 'consent_confirmed'},
    3: {'accept_personal', 'owner_confirmed', 'acceptance_ref', 'initiative', 'session_minutes',
        'exclusions_ack'},
}
SECRET_KEY_RE = re.compile(r'(^|_)(token|secret|password|api_?key|credential|cookie|auth|private_?key)($|_)', re.I)
SECRET_VALUE_RE = re.compile(r'^(?:AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z_-]{16,}|auth_tokens/[0-9a-f]{32,})$')


class SetupError(ValueError):
    """Bounded setup/readiness failure; never echoes secret values."""


def default_setup() -> dict[str, Any]:
    return copy.deepcopy(RECOMMENDED_SETUP)


def validate_setup(setup: Any) -> dict[str, Any]:
    if not isinstance(setup, dict):
        raise SetupError('La configuración inicial debe ser un objeto.')
    for key in setup:
        if SECRET_KEY_RE.search(str(key)):
            raise SetupError('La configuración inicial no admite secretos; usa Vault.')
    if setup.get('version') != SETUP_VERSION:
        raise SetupError('Versión de configuración inicial no compatible.')
    if type(setup.get('completed')) is not bool:
        raise SetupError('setup.completed debe ser booleano.')
    if setup.get('recommended_profile') != 'personal':
        raise SetupError('AXX LIVE — PERSONAL conserva su identidad recomendada.')
    if setup.get('authorization_preset') != 'P6':
        raise SetupError('El perfil recomendado conserva el preset P6 pendiente de aceptación.')
    if setup.get('initiative') not in ('I0', 'I1', 'I2', 'I3', 'I4'):
        raise SetupError('initiative debe ser I0-I4.')
    if setup.get('systemone_mode') not in ('auto', 'off', 'laya'):
        raise SetupError('systemone_mode inválido.')
    if setup.get('voice') not in ('moss', 'piper', 'auto'):
        raise SetupError('voice inválida.')
    if setup.get('voice_fallback') not in ('piper', 'none', 'auto'):
        raise SetupError('voice_fallback inválido.')
    if setup.get('native_audiovisual') not in ('optional', 'disabled'):
        raise SetupError('native_audiovisual inválido.')
    if not isinstance(setup.get('features'), dict):
        raise SetupError('setup.features debe ser un objeto.')
    if not isinstance(setup.get('privacy'), dict):
        raise SetupError('setup.privacy debe ser un objeto.')
    steps = setup.get('completed_steps')
    if not isinstance(steps, list) or any(s not in (1, 2, 3) for s in steps):
        raise SetupError('completed_steps inválido.')
    for key in ('aec_verified', 'mic_verified', 'speaker_verified', 'voice_test_passed',
                'auto_model', 'reflex'):
        if type(setup.get(key)) is not bool:
            raise SetupError(f'setup.{key} debe ser booleano.')
    if setup.get('reflex') is not True:
        raise SetupError('REFLEX no puede desactivarse en el perfil recomendado.')
    if setup.get('authorization_status') not in ('PENDING_OWNER_ACCEPTANCE', 'ACTIVE', 'SAVED', 'PAUSED'):
        raise SetupError('authorization_status inválido.')
    if len(json.dumps(setup, ensure_ascii=False)) > 16000:
        raise SetupError('Configuración inicial demasiado grande.')
    return setup


def _clean_text(value: Any, limit: int, name: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise SetupError(f'{name} inválido.')
    clean = value.strip()
    if SECRET_VALUE_RE.match(clean):
        raise SetupError(f'No pegues credenciales en {name}; usa la conexión protegida por Vault.')
    return clean


def apply_setup_step(step: int, body: dict[str, Any] | None, profile: dict[str, Any]) -> dict[str, Any]:
    """Validate one wizard step and return a profile patch (no secrets, no grants)."""
    if step not in (1, 2, 3):
        raise SetupError('Paso de configuración inválido (1-3).')
    body = body if isinstance(body, dict) else {}
    unknown = set(body) - STEP_FIELDS[step]
    if unknown:
        raise SetupError('Campos no admitidos en el paso: ' + ', '.join(sorted(unknown)))
    for key in body:
        if SECRET_KEY_RE.search(str(key)):
            raise SetupError('No envíes credenciales en la configuración inicial; usa Vault.')
    current = copy.deepcopy(profile.get('setup') if isinstance(profile.get('setup'), dict) else default_setup())
    setup_patch: dict[str, Any] = {}
    profile_patch: dict[str, Any] = {}
    accepted: list[str] = []
    warnings: list[str] = []

    if step == 1:
        if 'provider' in body:
            if body['provider'] not in ('ollama_cloud',):
                raise SetupError('El motor operativo principal es Ollama Cloud.')
            setup_patch['provider'] = 'ollama_cloud'
            accepted.append('provider')
        for key in ('auto_model', 'reflex'):
            if key in body:
                if key == 'reflex' and body[key] is not True:
                    raise SetupError('REFLEX debe permanecer activado.')
                if type(body[key]) is not bool:
                    raise SetupError(f'{key} debe ser booleano.')
                setup_patch[key] = body[key]
                accepted.append(key)
        if 'systemone_mode' in body:
            if body['systemone_mode'] not in ('auto', 'off', 'laya'):
                raise SetupError('systemone_mode inválido.')
            setup_patch['systemone_mode'] = body['systemone_mode']
            accepted.append('systemone_mode')
        for key, limit in (('fast_model', 120), ('reasoning_model', 120)):
            if key in body:
                setup_patch[key] = _clean_text(body[key], limit, key)
                accepted.append(key)
        if 'native_audiovisual' in body:
            if body['native_audiovisual'] not in ('optional', 'disabled'):
                raise SetupError('native_audiovisual inválido.')
            setup_patch['native_audiovisual'] = body['native_audiovisual']
            accepted.append('native_audiovisual')
        systemone_enabled = body.get('systemone_enabled')
        if systemone_enabled is not None:
            if type(systemone_enabled) is not bool:
                raise SetupError('systemone_enabled debe ser booleano.')
            setup_patch['systemone_mode'] = 'laya' if systemone_enabled else 'off'
            profile_patch.setdefault('systemone', {})['enabled'] = systemone_enabled
            accepted.append('systemone_enabled')
            if systemone_enabled:
                warnings.append('Laya queda opcional: si /v1/systemone no responde, REFLEX y el gobernador continúan.')
        native_enabled = body.get('native_enabled')
        if native_enabled is not None:
            if type(native_enabled) is not bool:
                raise SetupError('native_enabled debe ser booleano.')
            profile_patch.setdefault('native_live', {})['enabled'] = native_enabled
            accepted.append('native_enabled')
            if native_enabled:
                warnings.append('Native Live seguirá bloqueado hasta verificar créditos/presupuesto, consentimiento y credencial Vault.')

    elif step == 2:
        if 'language' in body:
            setup_patch['language'] = _clean_text(body['language'], 16, 'language')
            accepted.append('language')
        if 'voice' in body:
            if body['voice'] not in ('moss', 'piper', 'auto'):
                raise SetupError('voice inválida.')
            setup_patch['voice'] = body['voice']
            profile_patch.setdefault('tts', {})['voice'] = body['voice']
            accepted.append('voice')
        if 'voice_fallback' in body:
            if body['voice_fallback'] not in ('piper', 'none', 'auto'):
                raise SetupError('voice_fallback inválido.')
            setup_patch['voice_fallback'] = body['voice_fallback']
            profile_patch.setdefault('tts', {})['fallback_voice'] = body['voice_fallback']
            accepted.append('voice_fallback')
        for key in ('input_device', 'output_device'):
            if key in body:
                setup_patch[key] = _clean_text(body[key], 160, key)
                accepted.append(key)
                if key == 'input_device':
                    profile_patch.setdefault('native_live', {}).setdefault('device', {})['input'] = setup_patch[key]
                else:
                    profile_patch.setdefault('native_live', {}).setdefault('device', {})['output'] = setup_patch[key]
        for key in ('aec_available', 'mic_verified', 'speaker_verified', 'voice_test_passed'):
            if key in body:
                if type(body[key]) is not bool:
                    raise SetupError(f'{key} debe ser booleano.')
                setup_patch[key] = body[key]
                if key == 'aec_available':
                    setup_patch['aec_verified'] = body[key]
                accepted.append(key)
        if 'send_screen' in body:
            if type(body['send_screen']) is not bool:
                raise SetupError('send_screen debe ser booleano.')
            privacy = profile_patch.setdefault('native_live', {}).setdefault('privacy', {})
            privacy['send_screen'] = body['send_screen']
            if body['send_screen']:
                privacy['consent_confirmed'] = True
                profile_patch['native_live'].setdefault('vision', {})['enabled'] = True
                setup_patch['privacy'] = {'screen_share_default': True, 'consent_required': True,
                                          'native_consent_confirmed': True}
            else:
                profile_patch['native_live'].setdefault('vision', {})['enabled'] = False
                setup_patch.setdefault('privacy', {})['screen_share_default'] = False
            accepted.append('send_screen')
            warnings.append('Compartir pantalla solo se usará con consentimiento vigente y captura autorizada.')
        if 'consent_confirmed' in body:
            if type(body['consent_confirmed']) is not bool:
                raise SetupError('consent_confirmed debe ser booleano.')
            profile_patch.setdefault('native_live', {}).setdefault('privacy', {})['consent_confirmed'] = body['consent_confirmed']
            setup_patch.setdefault('privacy', {})['native_consent_confirmed'] = body['consent_confirmed']
            accepted.append('consent_confirmed')

    else:
        if 'accept_personal' in body and type(body['accept_personal']) is not bool:
            raise SetupError('accept_personal debe ser booleano.')
        if 'owner_confirmed' in body and type(body['owner_confirmed']) is not bool:
            raise SetupError('owner_confirmed debe ser booleano.')
        if 'exclusions_ack' in body and type(body['exclusions_ack']) is not bool:
            raise SetupError('exclusions_ack debe ser booleano.')
        if 'initiative' in body:
            if body['initiative'] not in ('I0', 'I1', 'I2', 'I3', 'I4'):
                raise SetupError('initiative debe ser I0-I4.')
            setup_patch['initiative'] = body['initiative']
            profile_patch.setdefault('presence', {})['initiative_level'] = body['initiative']
            accepted.append('initiative')
        if 'session_minutes' in body:
            value = body['session_minutes']
            if type(value) not in (int, float) or not 1 <= float(value) <= 60:
                raise SetupError('session_minutes fuera de rango 1-60.')
            profile_patch.setdefault('native_live', {}).setdefault('budget', {})['max_session_minutes'] = value
            accepted.append('session_minutes')
        if 'acceptance_ref' in body:
            setup_patch['acceptance_ref'] = _clean_text(body['acceptance_ref'], 160, 'acceptance_ref')
            accepted.append('acceptance_ref')
        if body.get('accept_personal') is True or body.get('owner_confirmed') is True:
            if not str(body.get('acceptance_ref') or '').strip():
                raise SetupError('Aceptar PERSONAL requiere acceptance_ref explícita.')
            if body.get('exclusions_ack') is not True:
                raise SetupError('Confirma que revisaste las exclusiones de PERSONAL.')
            # The broker accepts the profile explicitly through its own endpoint.
            # The wizard only records that the owner reviewed it; it never grants
            # permissions or changes the broker profile status by itself.
            setup_patch['authorization_reviewed'] = True
            setup_patch['authorization_status'] = 'PENDING_OWNER_ACCEPTANCE'
            accepted.append('authority_reviewed')
            warnings.append('Revisión registrada. La activación de AXX LIVE — PERSONAL se completa en Autorizaciones con tu aceptación explícita.')
        if 'exclusions_ack' in body:
            setup_patch['exclusions_ack'] = body['exclusions_ack']
            accepted.append('exclusions_ack')

    completed = sorted(set(int(x) for x in (current.get('completed_steps') or []) if x in (1, 2, 3)) | {step})
    setup_patch['completed_steps'] = completed
    # Step 2 requires the client to report real microphone/speaker checks; step 3
    # only completes when the owner reviewed authority (never auto-granted).
    if step == 3 and (current.get('authorization_reviewed') or setup_patch.get('authorization_reviewed')):
        setup_patch['completed'] = True
        setup_patch['completed_at'] = time.time()
    merged = {**current, **setup_patch}
    profile_patch['setup'] = merged
    # Validate final setup snapshot and ensure no secrets leaked into patch text.
    candidate_profile = copy.deepcopy(profile)
    for key, value in profile_patch.items():
        if isinstance(value, dict) and isinstance(candidate_profile.get(key), dict):
            candidate_profile[key].update(copy.deepcopy(value))
        else:
            candidate_profile[key] = copy.deepcopy(value)
    validate_setup(candidate_profile.get('setup'))
    encoded = json.dumps(profile_patch, ensure_ascii=False)
    if SECRET_VALUE_RE.search(encoded):
        raise SetupError('La configuración contiene un valor con forma de credencial; usa Vault.')
    return {'step': step, 'accepted': accepted, 'patch': profile_patch,
            'warnings': warnings, 'setup': candidate_profile['setup']}


def effective_engine_mode(profile: dict[str, Any]) -> str:
    """Resolve Automático / Hybrid / Native Live into a technical mode.

    Native Live in Automático requires explicit owner opt-in and an enabled
    Native profile; otherwise the economical Hybrid path is selected.
    """
    engine = profile.get('engine') if isinstance(profile.get('engine'), dict) else {}
    native = profile.get('native_live') if isinstance(profile.get('native_live'), dict) else {}
    experience = engine.get('experience_mode', 'automatic')
    if experience == 'hybrid':
        return 'hybrid'
    if experience == 'native':
        if engine.get('duplex_experimental') is True or native.get('model') == 'gemini-live-duplex-1':
            return 'duplex_experimental'
        return 'native'
    if experience != 'automatic':
        return 'hybrid'
    if engine.get('auto_native_opt_in') is True and native.get('enabled') is True:
        if native.get('model') == 'gemini-live-duplex-1' and native.get('duplex_experimental_ack') is True:
            return 'duplex_experimental'
        if native.get('model') == 'gemini-live-1':
            return 'native'
    return 'hybrid'


def mode_profiles() -> list[dict[str, Any]]:
    return [
        {'id': 'automatic', 'label': 'Automático', 'status': 'default',
         'description': 'AXX elige la ruta según capacidades, preferencias, presupuesto y contexto. Hybrid por defecto; Native Live solo con opt-in explícito.'},
        {'id': 'hybrid', 'label': 'Hybrid', 'status': 'economical',
         'description': 'Ollama Cloud + ASR local + MOSS/Piper + REFLEX + percepción adaptativa.'},
        {'id': 'native', 'label': 'Native Live', 'status': 'on_demand',
         'description': 'Interfaz audiovisual Gemini Live con audio, visión, herramientas e interrupciones; Ollama Cloud conserva el razonamiento.'},
    ]


def hardware_snapshot(governor: Any = None) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        'platform': platform.system(), 'machine': platform.machine(),
        'cpu_percent': None, 'ram_percent': None, 'ram_available_mb': None,
        'gpu': {'state': 'UNKNOWN', 'detail': 'No se consultó hardware GPU adicional.'},
        'hardware_profile': None, 'resource_profile': None,
        'source': 'psutil_or_governor_telemetry',
    }
    try:
        import psutil  # type: ignore
        snapshot['cpu_percent'] = round(float(psutil.cpu_percent(interval=None)), 1)
        memory = psutil.virtual_memory()
        snapshot['ram_percent'] = round(float(memory.percent), 1)
        snapshot['ram_available_mb'] = int(memory.available / (1024 * 1024))
    except Exception:
        pass
    if governor is not None:
        try:
            snapshot['hardware_profile'] = getattr(governor, 'hardware_profile', None)
            snapshot['resource_profile'] = getattr(governor, 'profile_name', None)
            telemetry = getattr(governor, 'telemetry', None)
            if isinstance(telemetry, dict):
                if snapshot['cpu_percent'] is None and telemetry.get('cpu_percent') is not None:
                    snapshot['cpu_percent'] = telemetry.get('cpu_percent')
                if snapshot['ram_percent'] is None and telemetry.get('ram_percent') is not None:
                    snapshot['ram_percent'] = telemetry.get('ram_percent')
        except Exception:
            pass
    try:
        from backend.agents.resource_governor import HARDWARE_PROFILES
        hw_name = snapshot.get('hardware_profile') or 'igpu_8gb'
        hw = HARDWARE_PROFILES.get(hw_name) or {}
        if hw:
            snapshot['hardware_profile'] = hw_name
            snapshot['gpu'] = {
                'state': 'CUDA_AVAILABLE' if hw.get('cuda_available') else 'IGPU_OR_CPU',
                'vram_budget_mb': hw.get('vram_budget_mb'),
                'detail': hw.get('description') or 'Perfil de hardware existente de ResourceGovernor.',
            }
    except Exception:
        pass
    return snapshot


def connect_gemini_vault(adapter: Any, config_path: Any, body: dict[str, Any], *,
                         provider_settings_module: Any = None) -> dict[str, Any]:
    """Store a Gemini API key only in the existing DPAPI Vault and return public state."""
    if adapter is None or not config_path:
        raise SetupError('El gestor de conexiones no está disponible.')
    if not isinstance(body, dict):
        raise SetupError('Solicitud inválida.')
    allowed = {'api_key', 'model', 'name', 'base_url'}
    extra = set(body) - allowed
    if extra:
        raise SetupError('Campos no admitidos: ' + ', '.join(sorted(extra)))
    api_key = body.get('api_key')
    if not isinstance(api_key, str) or not 8 <= len(api_key.strip()) <= 8192 or any(ord(c) < 32 for c in api_key):
        raise SetupError('API Key inválida.')
    model = body.get('model')
    if not isinstance(model, str) or not 1 <= len(model.strip()) <= 200:
        raise SetupError('Indica el modelo de Gemini detectado o disponible.')
    name = body.get('name') if isinstance(body.get('name'), str) and body.get('name').strip() else 'gemini'
    if not re.fullmatch(r'[\w .-]{1,80}', name):
        raise SetupError('Nombre de conexión inválido.')
    settings = provider_settings_module
    if settings is None:
        from backend.inference import provider_settings as settings
    payload = {'provider': 'gemini', 'name': name, 'model': model.strip().strip('/'),
               'api_key': api_key.strip()}
    if isinstance(body.get('base_url'), str) and body['base_url'].strip():
        payload['base_url'] = body['base_url'].strip()
    saved = settings.save(payload, adapter, config_path)
    return {'ok': bool(saved.get('ok', True)), 'connection': name,
            'provider': 'gemini', 'model': model.strip(), 'storage': 'vault_dpapi',
            'verified': False, 'billing_verified': False,
            'note': ('Credencial guardada cifrada por DPAPI. No se consumieron créditos ni se '
                     'verificó facturación; la elegibilidad GDP se confirma en AI Studio/Cloud Billing.')}
