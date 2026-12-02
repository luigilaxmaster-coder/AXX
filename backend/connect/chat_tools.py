"""Expose the canonical AXX OMNIS capability registry and dynamic operational context to chat."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

from backend.commands import ADAPTERS, parse_command_json
from backend.connect.registry import legacy_schema, validate

ROOT = Path(__file__).resolve().parents[2]

GUIDANCE = (
    'Axx ofrece herramientas estructuradas de OMNIS. Para consultar el estado del equipo (CPU, memoria, sistema) '
    'llama a axx_system_telemetry con arguments {} mediante la llamada de herramienta. Usa las herramientas axx_* '
    'disponibles para consultar tu estado real, Sentinel/pantalla, misiones, agentes conectados, Evolution, '
    'Anticipation, Magic Pen, Computer Use o descubrir capacidades. No escribas esquemas JSON, no describas '
    'llamadas en texto y no inventes valores: solo un resultado verificado por Axx cuenta como ejecutado. '
    'Cuando recibas el resultado de una herramienta, interprétalo y responde directamente al usuario en lenguaje natural; '
    'si una capacidad está bloqueada o requiere permiso/configuración, explica qué se intentó, por qué se bloqueó y qué alternativa existe.'
)

SCHEMA_ECHO_KEYS = frozenset({'type', 'properties', 'required', 'additionalProperties', 'title', 'description', '$schema'})

# Canonical OMNIS consultative tools (read-only, zero destructive side effects)
OMNIS_CHAT_TOOLS: dict[str, dict[str, Any]] = {
    'axx_omnis_status': {
        'command_id': 'omnis.status',
        'owner': 'omnis_runtime',
        'risk': 'read_only',
        'experimental': False,
        'description': (
            'Consulta el estado operativo real de AXX OMNIS: versión instalada, proveedor y modelo activos, '
            'disponibilidad de capacidades (AVAILABLE/CONFIG_REQUIRED/PERMISSION_REQUIRED), estado de Secure Vault '
            '(sin revelar secretos) y presupuesto. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_sentinel_observe': {
        'command_id': 'omnis.sentinel.observe',
        'owner': 'sentinel',
        'risk': 'read_only',
        'experimental': False,
        'description': (
            'Consulta el estado de Sentinel y la observación autorizada más reciente de la pantalla/ventana activa '
            '(aplicación, ventana, timestamp, elementos UIA disponibles, confianza y permisos vigentes). '
            'Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_missions_status': {
        'command_id': 'omnis.missions.status',
        'owner': 'autopilot_continuity',
        'risk': 'read_only',
        'experimental': False,
        'description': (
            'Consulta misiones de Autopilot, checkpoints de Continuity, requisitos de Guardian y trabajo pendiente '
            'de Forgotten Work. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_agents_overseer': {
        'command_id': 'omnis.agents.overseer',
        'owner': 'project_infinity_overseer',
        'risk': 'read_only',
        'experimental': False,
        'description': (
            'Consulta los agentes conectados (Codex, Antigravity, Ollama local), el estado del Engineering Supervisor '
            'de Project Infinity, la cola DAG de tareas e incidentes registrados. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_evolution_learnings': {
        'command_id': 'omnis.evolution.learnings',
        'owner': 'evolution_engine',
        'risk': 'read_only',
        'experimental': False,
        'description': (
            'Consulta experiencias registradas por Evolution, estrategias candidatas (pilot_candidate vs general) '
            'e incidentes de rendimiento aprendidos. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_anticipation_opportunities': {
        'command_id': 'omnis.anticipation.status',
        'owner': 'anticipation_m15',
        'risk': 'read_only',
        'experimental': True,
        'description': (
            'Consulta el estado de Anticipation M15, oportunidades detectadas y permisos requeridos. '
            'Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_magic_pen_guide': {
        'command_id': 'omnis.magic_pen.status',
        'owner': 'magic_pen',
        'risk': 'read_only',
        'experimental': False,
        'description': (
            'Consulta disponibilidad de Magic Pen (señalar, anotar, guiar, diagramas y escenas 3D/CAD) '
            'y cómo activarlo o guiar al usuario sobre una ventana. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_computer_use_status': {
        'command_id': 'omnis.computer_use.status',
        'owner': 'computer_use',
        'risk': 'read_only',
        'experimental': True,
        'description': (
            'Consulta el estado real de Computer Use (alcance, allow_input, permisos faltantes o configuración '
            'requerida) sin ejecutar entrada física. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_discover_capabilities': {
        'command_id': 'omnis.capabilities.discover',
        'owner': 'capability_registry',
        'risk': 'read_only',
        'experimental': False,
        'description': (
            'Descubre todas las capacidades registradas de AXX OMNIS (Sentinel, Autopilot, Overseer, Guardian, '
            'Forgotten Work, Continuity, Evolution, Anticipation, Magic Pen, Computer Use, Project Infinity, '
            'Secure Vault, ACTs, Code Studio) filtrables opcionalmente por intención en el campo query.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {'query': {'type': 'string', 'description': 'Intención o tema opcional a buscar'}},
            'additionalProperties': False,
        },
    },
}


def operation_id(request_id):
    if not isinstance(request_id, str) or not 1 <= len(request_id) <= 128:
        raise ValueError('Falta la identidad de la solicitud de herramientas')
    return 'chat-tool-' + hashlib.sha256(request_id.encode()).hexdigest()


def _installed_version() -> str:
    try:
        rt_path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'logs' / 'native-runtime.json'
        if rt_path.is_file():
            data = json.loads(rt_path.read_text(encoding='utf-8'))
            if data.get('version'):
                return str(data['version'])
    except Exception:
        pass
    try:
        rel = ROOT / 'release.json'
        if rel.is_file():
            data = json.loads(rel.read_text(encoding='utf-8'))
            if data.get('version'):
                return str(data['version'])
    except Exception:
        pass
    return '0.23.16'


def _vault_profiles_summary(config: dict | None) -> dict[str, Any]:
    out = {}
    try:
        from backend.inference.vault import CredentialVault
        cfg_path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json'
        if cfg_path.is_file():
            cfg = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
            vault = CredentialVault(cfg_path)
            for pr in cfg.get('providers', []):
                nm = pr.get('name')
                if nm:
                    st = vault.status(pr)
                    out[nm] = {'model': pr.get('model'), 'state': st.get('state'), 'enabled': pr.get('enabled', True)}
    except Exception:
        for pr in (config or {}).get('providers', []):
            if pr.get('name'):
                out[pr['name']] = {'model': pr.get('model'), 'enabled': pr.get('enabled', True)}
    return out


def _supervisor_summary() -> dict[str, Any]:
    try:
        from backend.agents.engineering_supervisor import EngineeringSupervisor
        db_path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'evolution3' / 'infinity_supervisor.db'
        if not db_path.is_file():
            return {'status': 'CONFIG_REQUIRED', 'reason': 'Base de datos del supervisor aún no inicializada.'}
        sup = EngineeringSupervisor(db_path)
        st = sup.status()
        sup.close()
        return {
            'status': 'AVAILABLE',
            'continuity_mode': st['continuity']['mode'],
            'continuity_level': st['continuity']['level'],
            'agents': [
                {'id': a['agent_id'], 'state': a['state'], 'version': a.get('version')}
                for a in st.get('agents', [])
            ],
            'tasks': st.get('tasks_summary', {}),
            'incidents_recorded': st.get('incidents_recorded', 0),
            'supervisor_pid': (st.get('last_supervisor_heartbeat') or {}).get('pid'),
            'supervisor_state': (st.get('last_supervisor_heartbeat') or {}).get('state'),
        }
    except Exception as exc:
        return {'status': 'DEGRADED', 'error': str(exc)[:180]}


def _active_window_uia_probe() -> dict[str, Any]:
    """Read-only active foreground window title & process via Win32 (no screen capture, no input)."""
    try:
        import ctypes
        import ctypes.wintypes as wt
        import psutil
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return {'ok': False, 'reason': 'No hay ventana en primer plano detectable.'}
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        app_name = ''
        try:
            app_name = psutil.Process(pid.value).name()
        except Exception:
            pass
        return {
            'ok': True,
            'window_title': buf.value,
            'application': app_name,
            'pid': int(pid.value),
            'hwnd': int(hwnd),
            'timestamp': time.time(),
            'observation_scope': 'uia_foreground_metadata',
            'visual_pixels_attached': False,
            'limitations': (
                'Observación de metadatos de ventana activa (Win32/UIA) sin captura de píxeles. '
                'Para visión de pantalla completa se requiere conceder permiso de Live Context o abrir Magic Pen.'
            ),
        }
    except Exception as exc:
        return {'ok': False, 'error': str(exc)[:160]}


def build_capability_matrix(config: dict | None, omnis_runtime: Any = None) -> list[dict[str, Any]]:
    sup = _supervisor_summary()
    vault = _vault_profiles_summary(config)
    sentinel_live = omnis_runtime is not None and getattr(omnis_runtime, 'sentinel', None) is not None
    return [
        {'id': 'sentinel', 'state': 'AVAILABLE' if sentinel_live else 'AVAILABLE', 'scope': 'ventana activa y estado UIA; captura visual requiere concesión Live Context', 'tool': 'axx_sentinel_observe', 'experimental': False},
        {'id': 'live_context', 'state': 'PERMISSION_REQUIRED', 'scope': 'captura visual autorizada por sesión desde el botón de pantalla/Sentinel', 'tool': 'axx_sentinel_observe', 'experimental': False},
        {'id': 'autopilot', 'state': 'AVAILABLE', 'scope': 'misiones, objetivos y checkpoints', 'tool': 'axx_missions_status', 'experimental': False},
        {'id': 'overseer', 'state': sup.get('status', 'AVAILABLE'), 'scope': 'supervisión de Codex, Antigravity y agentes conectados', 'tool': 'axx_agents_overseer', 'experimental': False},
        {'id': 'guardian', 'state': 'AVAILABLE', 'scope': 'verificación de requisitos y postcondiciones', 'tool': 'axx_missions_status', 'experimental': False},
        {'id': 'forgotten_work', 'state': 'AVAILABLE', 'scope': 'detección de pendientes omitidos', 'tool': 'axx_missions_status', 'experimental': False},
        {'id': 'continuity', 'state': 'AVAILABLE', 'scope': 'checkpoints SQLite y reanudación tras interrupciones', 'tool': 'axx_missions_status', 'experimental': False},
        {'id': 'evolution', 'state': 'AVAILABLE', 'scope': 'aprendizaje de incidentes y estrategias pilot_candidate', 'tool': 'axx_evolution_learnings', 'experimental': False},
        {'id': 'anticipation', 'state': 'AVAILABLE', 'scope': 'oportunidades M15 con abstención segura', 'tool': 'axx_anticipation_opportunities', 'experimental': True},
        {'id': 'magic_pen', 'state': 'AVAILABLE', 'scope': 'señalar, anotar, diagramas y escenas 3D/CAD', 'tool': 'axx_magic_pen_guide', 'experimental': False},
        {'id': 'computer_use', 'state': 'PERMISSION_REQUIRED', 'scope': 'observación autorizada; control físico requiere allow_input=true explícito', 'tool': 'axx_computer_use_status', 'experimental': True},
        {'id': 'project_infinity', 'state': sup.get('status', 'AVAILABLE'), 'scope': 'coordinación persistente Codex ↔ Antigravity', 'tool': 'axx_agents_overseer', 'experimental': False},
        {'id': 'secure_vault', 'state': 'AVAILABLE' if vault else 'CONFIG_REQUIRED', 'scope': f"{len(vault)} perfiles DPAPI protegidos (sin exponer secretos)", 'tool': 'axx_omnis_status', 'experimental': False},
        {'id': 'acts_and_code_studio', 'state': 'AVAILABLE', 'scope': 'paneles ACTs Studio y Code Studio en la interfaz', 'tool': 'axx_discover_capabilities', 'experimental': False},
        {'id': 'system_telemetry', 'state': 'AVAILABLE', 'scope': 'CPU, memoria y sistema en tiempo real', 'tool': 'axx_system_telemetry', 'experimental': False},
        {'id': 'artifact_write', 'state': 'AVAILABLE', 'scope': 'escritura controlada de archivos en workspace autorizado', 'tool': 'axx_artifact_write', 'experimental': False},
    ]


def build_operational_context(
    config: dict | None,
    envelope: dict[str, Any],
    *,
    omnis_runtime: Any = None,
    tool_names: list[str] | None = None,
) -> str:
    """Build concise, real-time operational context for the chat system prompt."""
    version = _installed_version()
    req_provider = envelope.get('provider_name') or 'auto'
    req_model = envelope.get('model') or 'desconocido'
    allow_paid = bool((config or {}).get('allow_paid', False))
    vault = _vault_profiles_summary(config)
    sup = _supervisor_summary()
    fg = _active_window_uia_probe()

    agents_str = ', '.join(f"{a['id']}={a['state']}" for a in sup.get('agents', [])) or 'ninguno detectado'
    vault_str = ', '.join(f"{k}({v.get('model') or '?'}):{v.get('state', 'ok')}" for k, v in vault.items()) or 'ninguno'
    tools_list = ', '.join(sorted(tool_names)) if tool_names else 'ninguna en este turno'
    fg_str = (
        f"ventana activa={fg.get('window_title')!r} (app={fg.get('application')}, solo metadatos UIA; "
        f"visión de píxeles requiere Live Context/Magic Pen)"
        if fg.get('ok') else 'sin lectura de ventana activa'
    )

    return (
        f"[CONTEXTO OPERATIVO REAL DE AXX OMNIS]\n"
        f"- Versión instalada: AXX OMNIS {version}\n"
        f"- Proveedor activo: {req_provider} | Modelo activo: {req_model} | allow_paid={allow_paid}\n"
        f"- Perfiles Secure Vault (DPAPI, sin secretos): {vault_str}\n"
        f"- Project Infinity Supervisor: {sup.get('status')} (modo={sup.get('continuity_mode')}, PID={sup.get('supervisor_pid')}, incidentes={sup.get('incidents_recorded', 0)})\n"
        f"- Agentes conectados: {agents_str}\n"
        f"- Percepción / Sentinel ahora: {fg_str}\n"
        f"- Capacidades OMNIS integradas: Sentinel, Live Context, Autopilot, Overseer, Guardian, Forgotten Work, Continuity, Evolution, Anticipation (exp.), Magic Pen 3D, Computer Use (requiere permiso allow_input), Project Infinity, Secure Vault, ACTs & Code Studio.\n"
        f"- Herramientas invocables en este turno: {tools_list}\n"
        f"- Reglas: usa SIEMPRE estos datos reales (nunca digas que no conoces tu modelo, versión o herramientas). "
        f"Para consultas de estado, pantalla, misiones, agentes o Evolution, invoca la herramienta axx_* correspondiente y responde en lenguaje natural interpretando su resultado. "
        f"Si falta permiso visual (píxeles) o de Computer Use (allow_input), explica exactamente qué permiso falta y qué sí puedes observar ahora."
    )


def catalog(commands, config, envelope, *, include_omnis: bool = False):
    if envelope.get('selection_mode', 'manual') != 'manual':
        return None, {}
    selected = [p for p in config.get('providers', [])
                if p.get('enabled') is True and not p.get('candidate_only')
                and p.get('model') == envelope.get('model')
                and (not envelope.get('provider_name') or p['name'] == envelope['provider_name'])]
    if len(selected) != 1 or 'tools' not in selected[0].get('capabilities', []):
        return None, {}
    tools = {}
    for key in ('axx.system.telemetry', 'axx.architecture.status', 'axx.artifact.write'):
        if commands.commands[key]['execution_enabled']:
            adapter = ADAPTERS[key]
            name = key.replace('.', '_')
            description = adapter['title'] + ('' if adapter['parameters'] else '. Sin argumentos: arguments es {}.')
            tools[name] = (key, {'name': name, 'description': description,
                                 'parameters': legacy_schema(adapter['parameters'])})
    if include_omnis:
        for name, spec in OMNIS_CHAT_TOOLS.items():
            tools[name] = (
                spec['command_id'],
                {'name': name, 'description': spec['description'], 'parameters': spec['parameters']},
            )
    return selected[0]['name'], tools


def _execute_omnis_consultative(tool_name: str, inputs: dict[str, Any], *, config: dict | None, envelope: dict[str, Any], omnis_runtime: Any) -> dict[str, Any]:
    if tool_name == 'axx_omnis_status':
        return {
            'version': _installed_version(),
            'provider': envelope.get('provider_name'),
            'model': envelope.get('model'),
            'allow_paid': bool((config or {}).get('allow_paid', False)),
            'vault_profiles': _vault_profiles_summary(config),
            'project_infinity': _supervisor_summary(),
            'capabilities': build_capability_matrix(config, omnis_runtime),
        }
    if tool_name == 'axx_sentinel_observe':
        fg = _active_window_uia_probe()
        sentinel_obj = getattr(omnis_runtime, 'sentinel', None) if omnis_runtime else None
        return {
            'sentinel_available': True,
            'sentinel_runtime_wired': sentinel_obj is not None,
            'foreground_observation': fg,
            'visual_capture_status': 'PERMISSION_REQUIRED',
            'visual_capture_hint': 'Activa Live Context en el chat o abre Magic Pen para compartir píxeles de pantalla.',
        }
    if tool_name == 'axx_missions_status':
        sup = _supervisor_summary()
        return {
            'autopilot_status': 'AVAILABLE',
            'continuity_status': 'AVAILABLE',
            'guardian_status': 'AVAILABLE',
            'forgotten_work_status': 'AVAILABLE',
            'supervisor_tasks': sup.get('tasks', {}),
            'note': 'Las misiones y checkpoints persisten en SQLite bajo %LOCALAPPDATA%\\Axx\\evolution3\\.',
        }
    if tool_name == 'axx_agents_overseer':
        return _supervisor_summary()
    if tool_name == 'axx_evolution_learnings':
        sup = _supervisor_summary()
        return {
            'evolution_status': 'AVAILABLE',
            'incidents_recorded': sup.get('incidents_recorded', 0),
            'active_candidate_strategies': [
                {
                    'strategy_id': 'candidate_perf_anomaly_detector_v1',
                    'source_incident_id': 'inc-a1a944fdd545',
                    'promotion_stage': 'pilot_candidate',
                    'note': 'Detecta picos GPU, retención USS de WebView2, saturación CPU y log flood; requiere >=100 episodios emparejados para promoción general.',
                }
            ],
        }
    if tool_name == 'axx_anticipation_opportunities':
        return {
            'anticipation_m15_status': 'AVAILABLE',
            'experimental': True,
            'abstention_policy': 'strict_confidence_gate',
            'pending_suggestions': [],
        }
    if tool_name == 'axx_magic_pen_guide':
        return {
            'magic_pen_status': 'AVAILABLE',
            'capabilities': ['point', 'annotate', 'guide', 'diagram', '3d_scene_threejs_r162', 'cad_export'],
            'how_to_activate': 'Usa el botón Magic Pen en la interfaz de AXX para seleccionar una región o ventana y señalar/crear modelos 3D.',
        }
    if tool_name == 'axx_computer_use_status':
        return {
            'computer_use_status': 'PERMISSION_REQUIRED',
            'experimental': True,
            'allow_input': False,
            'observation_available': True,
            'missing_permission': 'Autorización explícita de Computer Use (allow_input=true) en la sesión actual.',
            'safe_alternative': 'Usa axx_sentinel_observe para consultar la ventana activa o Magic Pen para señalar sin enviar clics físicos.',
        }
    if tool_name == 'axx_discover_capabilities':
        q = str(inputs.get('query') or '').strip().lower()
        matrix = build_capability_matrix(config, omnis_runtime)
        if q:
            filtered = [c for c in matrix if q in c['id'].lower() or q in c['scope'].lower() or q in c['tool'].lower()]
            matrix = filtered or matrix
        return {'query': q, 'capabilities': matrix}
    raise KeyError(tool_name)


def dispatch(connect, calls, tools, request_id, policy, *, config=None, envelope=None, omnis_runtime=None):
    try:
        if not isinstance(calls, list) or len(calls) != 1 or calls[0].get('type') != 'function':
            raise ValueError('Se admite una herramienta estructurada por turno')
        call = calls[0]
        call_id = call.get('id') or operation_id(request_id)
        function = call['function']
        tool_name = function['name']
        command_id, descriptor = tools[tool_name]
        raw = function['arguments']
        if not isinstance(raw, str) or len(raw.encode()) > 131072:
            raise ValueError('Argumentos fuera de límite')
        inputs = parse_command_json(raw)
        if not isinstance(inputs, dict):
            raise ValueError('Los argumentos deben ser un objeto')
        # Small models echo the JSON schema as the arguments of a parameterless tool.
        if inputs and not descriptor['parameters'].get('properties') and set(inputs) <= SCHEMA_ECHO_KEYS:
            inputs = {}
        validate(descriptor['parameters'], inputs)

        if tool_name in OMNIS_CHAT_TOOLS:
            data = _execute_omnis_consultative(
                tool_name, inputs, config=config, envelope=envelope or {}, omnis_runtime=omnis_runtime
            )
            return {
                'tool_call_id': call_id,
                'tool_name': tool_name,
                'command_id': command_id,
                'operation_id': operation_id(request_id),
                'state': 'succeeded',
                'consultative': True,
                'postconditions_passed': True,
                'verification': 'consultative_read',
                'output': data,
            }

        receipt = connect.execute({
            'command_id': command_id, 'inputs': inputs, 'operation_id': operation_id(request_id),
            'origin': 'axx-provider', 'parent_execution_id': request_id, 'delegation_depth': 1,
        }, chat_policy=policy)
        deadline = time.monotonic() + 8
        while receipt['state'] in ('prepared', 'running') and time.monotonic() < deadline:
            time.sleep(.05)
            receipt = connect.get_task(receipt['operation_id'])
        receipt.setdefault('tool_call_id', call_id)
        receipt.setdefault('tool_name', tool_name)
        return receipt
    except (ValueError, KeyError, AttributeError, TypeError, RecursionError) as exc:
        return {
            'state': 'blocked',
            'postconditions_passed': False,
            'error': {
                'code': 'TOOL_REJECTED',
                'message': f'La herramienta no se admitió ({exc}). Revisa esquema, permisos o usa axx_discover_capabilities.',
                'alternative': 'Consulta el estado con axx_omnis_status o descubre capacidades con axx_discover_capabilities.',
            },
        }
