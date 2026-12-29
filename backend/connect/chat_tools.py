"""Expose the canonical AXX OMNIS capability registry, executable discovery, multi-step dispatch, and dynamic operational context."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import time
from typing import Any

from backend.commands import ADAPTERS, parse_command_json
from backend.connect.registry import legacy_schema, validate

ROOT = Path(__file__).resolve().parents[2]
MAX_TOOL_ROUNDS = 4
MAX_TOOL_CALLS_PER_TURN = 8
TOOL_BATCH_STOP_STATES = frozenset({'unknown', 'awaiting_approval', 'cancelled', 'prepared', 'running'})

GUIDANCE = (
    'Axx ofrece herramientas estructuradas de OMNIS (consultivas y ejecutivas). Para consultar el estado del equipo '
    '(CPU, memoria, sistema) llama a axx_system_telemetry con arguments {} mediante la llamada de herramienta. '
    'REGLA CRÍTICA DE EJECUCIÓN: si el usuario pide una acción sobre el escritorio, una ventana o una aplicación '
    '(abrir, cerrar, enfocar, minimizar, maximizar, señalar, mover el cursor, teclear, reproducir, etc.), DEBES '
    'ejecutar la acción con una herramienta ejecutiva (axx_desktop_action o axx_execute_capability). Nunca sustituyas '
    'una orden de acción por una consulta de estado: no respondas llamando solo a axx_computer_use_status, '
    'axx_sentinel_observe, axx_magic_pen_guide ni axx_omnis_status, ni devuelvas el estado de autorización como si '
    'fuera el resultado de la acción. Las herramientas consultivas son únicamente para preguntas de disponibilidad o estado. '
    'Usa axx_desktop_action con la orden natural exacta del usuario para abrir/cerrar/enfocar aplicaciones, identificar '
    'la aplicación activa o señalar un elemento; el backend resuelve la acción por CommandService/Auto Window con '
    'permisos y postcondiciones. Si la aplicación ya está abierta, no la abras otra vez: ponla al frente. También puedes usar axx_discover_capabilities para descubrir cualquier comando '
    'ejecutable del registro real de AXX y axx_execute_capability para invocar un comando ejecutable descubierto. '
    'Usa axx_autopilot_mission para crear/pausar/reanudar misiones reales en Autopilot (distinto de axx_missions_status que solo consulta). '
    'No escribas esquemas JSON, no describas llamadas en texto y no inventes valores: solo un resultado verificado por Axx cuenta como ejecutado. '
    'Puedes encadenar varias herramientas paso a paso hasta completar el objetivo. Cuando recibas el resultado, interprétalo en lenguaje natural; '
    'si una capacidad está bloqueada o requiere permiso/configuración, explica qué se intentó, por qué se bloqueó y qué alternativa existe. '
    'Si una acción devuelve awaiting_approval o permiso pendiente, informa que la solicitud quedó pendiente y no digas que se ejecutó.'
)

SCHEMA_ECHO_KEYS = frozenset({'type', 'properties', 'required', 'additionalProperties', 'title', 'description', '$schema'})

# Canonical OMNIS chat tools: clearly differentiated between consultative ('read'/'observe') and executive ('write'/'execute')
OMNIS_CHAT_TOOLS: dict[str, dict[str, Any]] = {
    'axx_omnis_status': {
        'command_id': 'omnis.status',
        'owner': 'omnis_runtime',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[LECTURA] Consulta el estado operativo real de AXX OMNIS: versión instalada, proveedor y modelo activos, '
            'disponibilidad de capacidades (AVAILABLE/CONFIG_REQUIRED/PERMISSION_REQUIRED), estado de Secure Vault '
            '(sin revelar secretos) y presupuesto. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_sentinel_observe': {
        'command_id': 'omnis.sentinel.observe',
        'owner': 'sentinel',
        'effect_class': 'observe',
        'experimental': False,
        'description': (
            '[OBSERVACIÓN] Consulta el estado real de Sentinel (grants activos por conversación) y la observación '
            'autorizada de la ventana activa (aplicación, título, timestamp, alcance UIA vs píxeles y permisos). '
            'Solo consulta: no ejecuta ni sustituye una acción solicitada. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_missions_status': {
        'command_id': 'omnis.missions.status',
        'owner': 'autopilot_continuity',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[LECTURA] Consulta misiones existentes de Autopilot, checkpoints de Continuity, Guardian y Forgotten Work. '
            'No crea ni modifica misiones. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_autopilot_mission': {
        'command_id': 'omnis.autopilot.mission',
        'owner': 'autopilot',
        'effect_class': 'write',
        'experimental': False,
        'description': (
            '[EJECUTIVA] Crea, pausa, reanuda o lista misiones reales en el motor Autopilot de AXX OMNIS '
            '(action: create|pause|resume|list; title/goal para create; mission_id para pause/resume). La misión la ejecuta un equipo '
            'de Acts en un Space nuevo, en segundo plano: crearla no significa que haya terminado.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['create', 'pause', 'resume', 'list']},
                'title': {'type': 'string'},
                'goal': {'type': 'string'},
                'mission_id': {'type': 'string'},
            },
            'required': ['action'],
            'additionalProperties': False,
        },
    },
    'axx_agents_overseer': {
        'command_id': 'omnis.agents.overseer',
        'owner': 'project_infinity_overseer',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[LECTURA] Consulta los agentes conectados (Codex, Antigravity, Ollama local), el estado del Engineering Supervisor '
            'de Project Infinity, la cola DAG de tareas e incidentes registrados. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_evolution_learnings': {
        'command_id': 'omnis.evolution.learnings',
        'owner': 'evolution_engine',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[LECTURA] Consulta experiencias registradas por Evolution, estrategias candidatas (pilot_candidate vs general) '
            'e incidentes de rendimiento aprendidos. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_anticipation_opportunities': {
        'command_id': 'omnis.anticipation.status',
        'owner': 'anticipation_m15',
        'effect_class': 'read',
        'experimental': True,
        'description': (
            '[LECTURA·EXP] Consulta el estado de Anticipation M15, oportunidades detectadas y permisos requeridos. '
            'Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_magic_pen_guide': {
        'command_id': 'omnis.magic_pen.status',
        'owner': 'magic_pen',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[LECTURA] Consulta disponibilidad de Magic Pen (señalar, anotar, guiar, diagramas y escenas 3D/CAD) '
            'y cómo activarlo o guiar al usuario sobre una ventana. Solo consulta: para señalar o anotar una orden '
            'del usuario usa axx_desktop_action. Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_computer_use_status': {
        'command_id': 'omnis.computer_use.status',
        'owner': 'computer_use',
        'effect_class': 'read',
        'experimental': True,
        'description': (
            '[LECTURA·EXP] Consulta el estado real de Computer Use (alcance, allow_input, permisos faltantes o configuración '
            'requerida) sin ejecutar entrada física. Solo consulta de estado: NUNCA sustituye ni responde por una acción '
            'solicitada (para ejecutar usa axx_desktop_action o axx_execute_capability). Sin argumentos: arguments es {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_discover_capabilities': {
        'command_id': 'omnis.capabilities.discover',
        'owner': 'capability_registry',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[DESCUBRIMIENTO] Descubre capacidades ejecutables reales del CommandService y subsistemas OMNIS '
            '(devuelve command_id ejecutables, schemas de entrada, permisos y disponibilidad), filtrable por intención en query.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {'query': {'type': 'string', 'description': 'Intención o tema opcional a buscar'}},
            'additionalProperties': False,
        },
    },
    'axx_execute_capability': {
        'command_id': 'omnis.capabilities.execute',
        'owner': 'command_service',
        'effect_class': 'execute',
        'experimental': False,
        'description': (
            '[EJECUTIVA] Ejecuta un command_id ejecutable descubierto mediante axx_discover_capabilities a través del '
            'CommandService/ActionExecutor oficial con validación de schema, permisos, journal y postcondiciones.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'command_id': {'type': 'string', 'description': 'ID canónico exacto devuelto por axx_discover_capabilities'},
                'inputs': {'type': 'object', 'description': 'Argumentos tipados según el input_schema del comando'},
            },
            'required': ['command_id'],
            'additionalProperties': False,
        },
    },
    'axx_desktop_action': {
        'command_id': 'omnis.desktop.action',
        'owner': 'command_service',
        'effect_class': 'execute',
        'experimental': False,
        'description': (
            '[EJECUTIVA] Ejecuta una orden natural de escritorio o aplicación (abrir, cerrar, enfocar, cambiar de ventana, '
            'identificar la aplicación que se está utilizando, señalar un elemento, desplazar, minimizar, maximizar o '
            'restaurar) mediante CommandService/Auto Window con permisos, alcance y postcondiciones verificadas. '
            'Pasa en instruction la orden exacta del usuario. Úsala para órdenes de acción; nunca respondas una orden '
            'de acción con una consulta de estado.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'instruction': {'type': 'string', 'description': 'Orden natural exacta del usuario, p. ej. «Abre Chrome» o «Cierra esa ventana».'},
            },
            'required': ['instruction'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_plan_and_run': {
        'command_id': 'nexus.plan.execute',
        'owner': 'nexus_runtime',
        'effect_class': 'execute',
        'experimental': False,
        'description': (
            '[COGNITIVO·EJECUTIVO] Compila y ejecuta un plan dinámico de AXX Nexus combinando memoria/Chronos, '
            'Búsqueda Universal, Document Studio, Data Intelligence, Research, Magic Pen, Time Machine y Maturity '
            'desde una instrucción natural. Las mutaciones sensibles quedan detenidas en waiting_approval salvo aprobación.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'instruction': {'type': 'string', 'description': 'Instrucción natural a planificar/ejecutar'},
                'mode': {'type': 'string', 'enum': ['query', 'guide', 'plan', 'command']},
                'plan_id': {'type': 'string'},
                'context_refs': {'type': 'object'},
            },
            'required': ['instruction'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_search_knowledge': {
        'command_id': 'nexus.search.universal',
        'owner': 'nexus_runtime',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[LECTURA] Búsqueda transversal en UniversalSearch, Knowledge Fabric y Chronos de Nexus sobre '
            'archivos locales autorizados, entidades y decisiones anteriores con citas reales.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'query': {'type': 'string'},
                'limit': {'type': 'integer'},
            },
            'required': ['query'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_maturity_action': {
        'command_id': 'nexus.maturity.invoke',
        'owner': 'nexus_maturity',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[LECTURA/BORRADOR] Ejecuta capacidades internas de Nexus Maturity: triaje de mensajes (triage_inbox), '
            'borrador de cliente/renovación (draft_client_reply), reescritura con preservación de entidades (rewrite_with_tone), '
            'comparación multi-modelo sin duplicación (compare_models), clima/noticias con procedencia (weather/news), '
            'estado de cámara opt-in (camera_status) o notas de versión Git (release_notes_git).'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'capability': {
                    'type': 'string',
                    'enum': [
                        'triage_inbox', 'draft_client_reply', 'rewrite_with_tone',
                        'compare_models', 'weather', 'news', 'camera_status',
                        'release_notes_git', 'clipboard_search', 'fact_check',
                    ],
                },
                'payload': {'type': 'object'},
            },
            'required': ['capability'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_verify_claims': {
        'command_id': 'nexus.fact_check.claims',
        'owner': 'nexus_maturity',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[VERIFICACIÓN] Verifica afirmaciones y cifras de un texto frente a fuentes de evidencia explícitas '
            '(archivos locales, resultados de búsqueda o URLs ya recuperadas), reportando discrepancies/unverified.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'response_text': {'type': 'string'},
                'evidence_sources': {'type': 'array', 'items': {'type': 'object'}},
            },
            'required': ['response_text', 'evidence_sources'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_world_state': {
        'command_id': 'nexus.digital_twin.inspect',
        'owner': 'nexus_maturity',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[OBSERVACIÓN] Obtiene el Digital Twin operacional unificado del sistema: CPU/RAM/disco reales, '
            'agentes, conectores, leases activos e historial de portapapeles opt-in. Sin argumentos: {}.'
        ),
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_nexus_deep_research': {
        'command_id': 'nexus.research.deep',
        'owner': 'platform_governance',
        'effect_class': 'read',
        'experimental': False,
        'description': '[INVESTIGACIÓN] Rankea fuentes explícitas, sanea inyecciones y detecta contradicciones con dossier citado.',
        'parameters': {
            'type': 'object',
            'properties': {
                'query': {'type': 'string'},
                'sources': {'type': 'array', 'items': {'type': 'object'}},
            },
            'required': ['query', 'sources'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_prompt_library': {
        'command_id': 'nexus.prompts.manage',
        'owner': 'platform_governance',
        'effect_class': 'read',
        'experimental': False,
        'description': '[BIBLIOTECA] Lista o renderiza plantillas de prompts slash reutilizables del usuario.',
        'parameters': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['list', 'render']},
                'slash_cmd': {'type': 'string'},
                'variables': {'type': 'object'},
            },
            'required': ['action'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_blackboard': {
        'command_id': 'nexus.blackboard.read',
        'owner': 'platform_governance',
        'effect_class': 'read',
        'experimental': False,
        'description': '[OBSERVACIÓN] Lee una entrada del Blackboard compartido validando alcance de permiso activo.',
        'parameters': {
            'type': 'object',
            'properties': {
                'key': {'type': 'string'},
                'scopes': {'type': 'array', 'items': {'type': 'string'}},
            },
            'required': ['key'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_health': {
        'command_id': 'nexus.health.matrix',
        'owner': 'platform_governance',
        'effect_class': 'read',
        'experimental': False,
        'description': '[OBSERVACIÓN] Devuelve la matriz viva de salud, latencia, vigencia (TTL) y circuit breakers de capacidades.',
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    'axx_nexus_simulate': {
        'command_id': 'nexus.spatial.simulate',
        'owner': 'spatial_scientific_solvers',
        'effect_class': 'read',
        'experimental': False,
        'description': (
            '[SIMULACIÓN] Ejecuta simulaciones científicas separando estrictamente FEM 2D verificado (`fem_static_linear`), '
            'CFD Navier-Stokes 2D (`cfd_incompressible_2d`), cinemática rígida ideal (`kinematic_ideal`) y aproximaciones educativas.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'discipline': {'type': 'string', 'enum': ['fem_static_linear', 'cfd_incompressible_2d', 'kinematic_ideal', 'educational_approximation']},
                'params': {'type': 'object'},
                'require_engineering_verified': {'type': 'boolean'},
            },
            'required': ['discipline', 'params'],
            'additionalProperties': False,
        },
    },
    'axx_nexus_creative': {
        'command_id': 'nexus.creative.studio',
        'owner': 'creative_studio',
        'effect_class': 'write',
        'experimental': False,
        'description': (
            '[ESTUDIO CREATIVO] Consulta rutas/artefactos verificados (`list_artifacts`, `select_route`) o ejecuta síntesis local PBR/storyboard '
            'respetando aprobación explícita y guardas de pago/presupuesto.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['list_artifacts', 'select_route', 'texture_map', 'storyboard_render']},
                'params': {'type': 'object'},
            },
            'required': ['action'],
            'additionalProperties': False,
        },
    },
}


def operation_id(request_id):
    if not isinstance(request_id, str) or not 1 <= len(request_id) <= 128:
        raise ValueError('Falta la identidad de la solicitud de herramientas')
    return 'chat-tool-' + hashlib.sha256(request_id.encode()).hexdigest()


def step_operation_id(request_id: str, round_index: int, call_index: int, canonical_id: str, args_sha256: str) -> str:
    if not isinstance(request_id, str) or not 1 <= len(request_id) <= 128:
        raise ValueError('Falta la identidad de la solicitud de herramientas')
    if round_index == 0 and call_index == 0:
        return operation_id(request_id)
    seed = f'{request_id}:{round_index}:{call_index}:{canonical_id}:{args_sha256}'
    return 'chat-tool-' + hashlib.sha256(seed.encode('utf-8')).hexdigest()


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
    return '0.23.17'


def _vault_profiles_summary(config: dict | None) -> dict[str, Any]:
    out = {}
    if not isinstance(config, dict):
        config = {}
    loaded = False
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
            loaded = True
    except Exception:
        out = {}
        loaded = False
    if not loaded:
        providers = config.get('providers', [])
        if isinstance(providers, (list, tuple)):
            for pr in providers:
                if isinstance(pr, dict) and pr.get('name'):
                    out[pr['name']] = {'model': pr.get('model'), 'enabled': pr.get('enabled', True)}
    return out


def _supervisor_summary() -> dict[str, Any]:
    try:
        from backend.agents.engineering_supervisor import EngineeringSupervisor
        db_path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'evolution3' / 'infinity_supervisor.db'
        if not db_path.is_file():
            return {'status': 'CONFIG_REQUIRED', 'reason': 'Base de datos del supervisor aún no inicializada.'}
        sup = EngineeringSupervisor(db_path)
        try:
            st = sup.status()
        finally:
            sup.close()
        heartbeat = st.get('last_supervisor_heartbeat') or {}
        # The database may outlive its daemon. A saved PID or RUNNING heartbeat
        # does not verify process identity or liveness.
        observed_state = 'STOPPED' if heartbeat.get('state') == 'STOPPED' else 'UNKNOWN'
        return {
            'status': observed_state,
            'database_status': 'AVAILABLE',
            'status_basis': 'last_saved_heartbeat_process_not_verified',
            'heartbeat_at': heartbeat.get('last_heartbeat'),
            'continuity_mode': st['continuity']['mode'],
            'continuity_level': st['continuity']['level'],
            'agents': [
                {'id': a['agent_id'], 'state': a['state'], 'version': a.get('version')}
                for a in st.get('agents', [])
            ],
            'tasks': st.get('tasks_summary', {}),
            'incidents_recorded': st.get('incidents_recorded', 0),
            'supervisor_pid': heartbeat.get('pid'),
            'supervisor_state': heartbeat.get('state'),
        }
    except Exception as exc:
        return {'status': 'DEGRADED', 'error': str(exc)[:180]}


def _active_window_uia_probe() -> dict[str, Any]:
    """Explicit on-demand active foreground window metadata via Win32 (only called when tool is explicitly invoked)."""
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


def _sentinel_grants_summary(omnis_runtime: Any) -> dict[str, Any]:
    sentinel = getattr(omnis_runtime, 'sentinel', None) if omnis_runtime is not None else None
    if sentinel is None:
        return {'runtime_wired': False, 'active_grants': 0, 'omnis_sentinel_enabled': None}
    try:
        with sentinel.lock:
            active = [
                {'grant_id': gid, 'scope': g.get('scope'), 'conversation_id': g.get('conversation_id')}
                for gid, g in sentinel.grants.items()
                if not g.get('revoked') and not (g.get('cancel') and g['cancel'].is_set())
            ]
        enabled = None
        flags = getattr(omnis_runtime, 'flags', None)
        if flags is not None:
            try:
                enabled = bool(flags.is_enabled('omnis_sentinel_v1'))
            except Exception:
                enabled = None
        return {
            'runtime_wired': True,
            'active_grants': len(active),
            'grants': active[:8],
            'omnis_sentinel_enabled': enabled,
        }
    except Exception as exc:
        return {'runtime_wired': True, 'active_grants': 0, 'error': str(exc)[:120]}


def _permission_state(omnis_runtime: Any, conversation_id: str | None,
                      connect_id: str | None = None) -> dict[str, Any]:
    """Effective authorization state from the real authorities (never hardcoded)."""
    computer = getattr(omnis_runtime, 'computer_use', None) if omnis_runtime is not None else None
    sentinel = getattr(omnis_runtime, 'sentinel', None) if omnis_runtime is not None else None
    broker = getattr(omnis_runtime, 'permissions', None) if omnis_runtime is not None else None
    computer_status = {'active': False, 'allow_input': False}
    if computer is not None and connect_id:
        try:
            computer_status = computer.status(connect_id)
        except Exception:
            pass
    sentinel_status = {'active': False, 'state': 'OFF'}
    if sentinel is not None and conversation_id:
        try:
            sentinel_status = sentinel.status(conversation_id)
        except Exception:
            pass
    broker_status = None
    if broker is not None and conversation_id:
        try:
            broker_status = broker.status(conversation_id, computer_use=computer, sentinel=sentinel,
                                          connect_id=connect_id)
        except Exception:
            broker_status = None
    observe_allowed = bool(sentinel_status.get('active')
                           or (broker is not None and conversation_id and broker.allows(conversation_id, 'observe')))
    input_allowed = bool(computer_status.get('active') and computer_status.get('allow_input') is True)
    return {'computer_status': computer_status, 'sentinel_status': sentinel_status,
            'broker_status': broker_status, 'observe_allowed': observe_allowed,
            'input_allowed': input_allowed, 'has_broker': broker is not None,
            'has_computer': computer is not None, 'has_sentinel': sentinel is not None}


def build_capability_matrix(config: dict | None, commands: Any = None, omnis_runtime: Any = None,
                            *, conversation_id: str | None = None,
                            connect_id: str | None = None) -> list[dict[str, Any]]:
    sup = _supervisor_summary()
    vault = _vault_profiles_summary(config)
    sent = _sentinel_grants_summary(omnis_runtime)
    auth = _permission_state(omnis_runtime, conversation_id, connect_id)
    live_state = ('AVAILABLE' if (auth['observe_allowed'] or sent.get('active_grants', 0) > 0)
                  else 'AUTHORIZATION_REQUIRED' if auth['has_sentinel'] and auth['has_broker']
                  else 'PERMISSION_REQUIRED')
    computer_state = ('AVAILABLE' if auth['input_allowed'] else 'OBSERVE_ONLY' if auth['computer_status'].get('active')
                      else 'AUTHORIZATION_REQUIRED' if auth['has_computer'] else 'PERMISSION_REQUIRED')
    sentinel_state = 'AVAILABLE' if auth['observe_allowed'] else ('AUTHORIZATION_REQUIRED'
                      if auth['has_sentinel'] and auth['has_broker'] else 'PERMISSION_REQUIRED')
    matrix: list[dict[str, Any]] = [
        {'id': 'sentinel', 'state': sentinel_state if sent.get('runtime_wired') else 'UNKNOWN', 'effect_class': 'observe', 'scope': f"grants activos={sent.get('active_grants', 0)}; autorización efectiva={'concedida' if auth['observe_allowed'] else 'pendiente'}", 'tool': 'axx_sentinel_observe', 'executable': True, 'experimental': False},
        {'id': 'live_context', 'state': live_state, 'effect_class': 'observe', 'scope': 'captura visual autorizada por sesión', 'tool': 'axx_sentinel_observe', 'executable': True, 'experimental': False},
        {'id': 'autopilot', 'state': 'AVAILABLE' if getattr(omnis_runtime, 'autopilot', None) is not None else 'UNKNOWN', 'effect_class': 'write', 'scope': 'crear, pausar, reanudar y listar misiones', 'tool': 'axx_autopilot_mission', 'executable': True, 'experimental': False},
        {'id': 'overseer', 'state': sup.get('status', 'AVAILABLE'), 'effect_class': 'read', 'scope': 'supervisión de Codex, Antigravity y agentes conectados', 'tool': 'axx_agents_overseer', 'executable': True, 'experimental': False},
        {'id': 'guardian', 'state': 'UNKNOWN', 'effect_class': 'read', 'scope': 'verificación de requisitos y postcondiciones', 'tool': 'axx_missions_status', 'executable': True, 'experimental': False},
        {'id': 'forgotten_work', 'state': 'UNKNOWN', 'effect_class': 'read', 'scope': 'detección de pendientes omitidos', 'tool': 'axx_missions_status', 'executable': True, 'experimental': False},
        {'id': 'continuity', 'state': 'UNKNOWN', 'effect_class': 'read', 'scope': 'checkpoints SQLite y reanudación tras interrupciones', 'tool': 'axx_missions_status', 'executable': True, 'experimental': False},
        {'id': 'evolution', 'state': 'AVAILABLE' if getattr(omnis_runtime, 'evolution', None) is not None else 'UNKNOWN', 'effect_class': 'read', 'scope': 'aprendizaje de incidentes y estrategias pilot_candidate', 'tool': 'axx_evolution_learnings', 'executable': True, 'experimental': False},
        {'id': 'anticipation', 'state': 'UNKNOWN', 'effect_class': 'read', 'scope': 'oportunidades M15 con abstención segura', 'tool': 'axx_anticipation_opportunities', 'executable': True, 'experimental': True},
        {'id': 'magic_pen', 'state': 'UNKNOWN', 'effect_class': 'render', 'scope': 'señalar, anotar, diagramas y escenas 3D/CAD', 'tool': 'axx_magic_pen_guide', 'executable': True, 'experimental': False},
        {'id': 'computer_use', 'state': computer_state, 'effect_class': 'input', 'scope': 'observación y control dentro del modo de asistencia o autorización Computer Use vigente', 'tool': 'axx_computer_use_status', 'executable': True, 'experimental': True},
        {'id': 'project_infinity', 'state': sup.get('status', 'AVAILABLE'), 'effect_class': 'delegate', 'scope': 'coordinación persistente Codex ↔ Antigravity', 'tool': 'axx_agents_overseer', 'executable': True, 'experimental': False},
        {'id': 'secure_vault', 'state': 'AVAILABLE' if vault else 'CONFIG_REQUIRED', 'effect_class': 'read', 'scope': f"{len(vault)} perfiles DPAPI protegidos (sin exponer secretos)", 'tool': 'axx_omnis_status', 'executable': True, 'experimental': False},
        {'id': 'acts_and_code_studio', 'state': 'AVAILABLE', 'effect_class': 'render', 'scope': 'paneles ACTs Studio y Code Studio en la interfaz', 'tool': 'axx_discover_capabilities', 'executable': False, 'experimental': False},
        {'id': 'nexus_cognitive_runtime', 'state': 'AVAILABLE' if getattr(omnis_runtime, 'nexus', None) is not None else 'UNKNOWN', 'effect_class': 'execute', 'scope': 'planificación dinámica multi-herramienta, búsqueda universal, documentos, Chronos y capacidades Maturity', 'tool': 'axx_nexus_plan_and_run', 'executable': True, 'experimental': False},
        {'id': 'nexus_search_fabric', 'state': 'AVAILABLE' if getattr(omnis_runtime, 'nexus', None) is not None else 'UNKNOWN', 'effect_class': 'read', 'scope': 'búsqueda transversal en archivos locales, Chronos y Knowledge Fabric', 'tool': 'axx_nexus_search_knowledge', 'executable': True, 'experimental': False},
        {'id': 'nexus_maturity', 'state': 'AVAILABLE' if getattr(getattr(omnis_runtime, 'nexus', None), 'maturity', None) is not None else 'UNKNOWN', 'effect_class': 'read', 'scope': 'triaje, borradores, reescritura con entidades, comparación multi-modelo, clima/noticias, portapapeles opt-in, verificación factual y cámara opt-in', 'tool': 'axx_nexus_maturity_action', 'executable': True, 'experimental': False},
        {'id': 'nexus_fact_checker', 'state': 'AVAILABLE' if getattr(getattr(omnis_runtime, 'nexus', None), 'maturity', None) is not None else 'UNKNOWN', 'effect_class': 'read', 'scope': 'verificación por afirmación y discrepancias numéricas frente a citas', 'tool': 'axx_nexus_verify_claims', 'executable': True, 'experimental': False},
        {'id': 'nexus_digital_twin', 'state': 'AVAILABLE' if getattr(getattr(omnis_runtime, 'nexus', None), 'maturity', None) is not None else 'UNKNOWN', 'effect_class': 'observe', 'scope': 'estado operacional unificado (host, agentes, conectores, leases)', 'tool': 'axx_nexus_world_state', 'executable': True, 'experimental': False},
    ]
    # Project ALL executable commands from the live CommandService so discovery returns real executable command_ids!
    if commands is not None and hasattr(commands, 'commands'):
        for cid, meta in sorted(commands.commands.items()):
            if not meta.get('execution_enabled'):
                continue
            adapter = ADAPTERS.get(cid, {})
            matrix.append({
                'id': cid,
                'command_id': cid,
                'state': 'AVAILABLE',
                'effect_class': 'write' if any(k in cid for k in ('write', 'delete', 'send', 'create', 'run')) else 'read',
                'scope': adapter.get('title') or meta.get('title') or cid,
                'tool': cid.replace('.', '_') if cid in ('axx.system.telemetry', 'axx.architecture.status', 'axx.artifact.write') else 'axx_execute_capability',
                'input_schema': legacy_schema(adapter['parameters']) if 'parameters' in adapter else {'type': 'object', 'properties': {}},
                'executable': True,
                'experimental': False,
            })
    return matrix


def build_operational_context(
    config: dict | None,
    envelope: dict[str, Any],
    *,
    omnis_runtime: Any = None,
    tool_names: list[str] | None = None,
    has_live_context_grant: bool = False,
    conversation_id: str | None = None,
    connect_id: str | None = None,
) -> str:
    """Build concise, real-time operational context WITHOUT leaking unauthorized screen observations."""
    if not isinstance(config, dict):
        config = {}
    version = _installed_version()
    req_provider = envelope.get('provider_name') or 'auto'
    req_model = envelope.get('model') or 'desconocido'
    allow_paid = bool(config.get('allow_paid', False))
    vault = _vault_profiles_summary(config)
    sup = _supervisor_summary()
    sent = _sentinel_grants_summary(omnis_runtime)
    auth = _permission_state(omnis_runtime, conversation_id, connect_id)
    broker_mode = ((auth.get('broker_status') or {}).get('mode') if auth.get('broker_status') else None) or 'conversation'
    auth_line = (
        f"Modo de asistencia={broker_mode}; observación={'autorizada' if auth['observe_allowed'] else 'pendiente'}; "
        f"entrada={'autorizada' if auth['input_allowed'] else ('solo observación' if auth['computer_status'].get('active') else 'pendiente')}. "
        'No indiques PERMISSION_REQUIRED si el estado anterior ya concede la capacidad.'
    )

    agents_str = ', '.join(f"{a['id']}={a['state']}" for a in sup.get('agents', [])) or 'ninguno detectado'
    vault_str = ', '.join(f"{k}({v.get('model') or '?'}):{v.get('state', 'ok')}" for k, v in vault.items()) or 'ninguno'
    tools_list = ', '.join(sorted(tool_names)) if tool_names else 'ninguna en este turno'
    sentinel_str = (
        f"grants activos={sent.get('active_grants', 0)}, live_context_en_turno={has_live_context_grant}. "
        f"NO se adjuntan observaciones de pantalla automáticamente; para consultar la ventana activa usa axx_sentinel_observe."
    )

    return (
        f"[CONTEXTO OPERATIVO REAL DE AXX OMNIS]\n"
        f"- Versión instalada: AXX OMNIS {version}\n"
        f"- Proveedor solicitado: {req_provider} | Modelo solicitado: {req_model} | allow_paid={allow_paid}\n"
        f"- Perfiles Secure Vault (DPAPI, sin secretos): {vault_str}\n"
        f"- Project Infinity Supervisor: {sup.get('status')} (modo={sup.get('continuity_mode')}, PID={sup.get('supervisor_pid')}, incidentes={sup.get('incidents_recorded', 0)})\n"
        f"- Agentes conectados: {agents_str}\n"
        f"- Sentinel / Percepción: {sentinel_str}\n"
        f"- Permisos efectivos: {auth_line}\n"
        f"- Herramientas invocables en este turno: {tools_list}\n"
        f"- Reglas: usa SIEMPRE estos datos reales (nunca digas que no conoces tu modelo, versión o herramientas). "
        f"Distingue consultas (axx_missions_status, axx_nexus_search_knowledge, axx_computer_use_status, axx_sentinel_observe) de acciones ejecutivas (axx_autopilot_mission, axx_desktop_action, axx_execute_capability, axx_artifact_write, axx_nexus_plan_and_run). "
        f"REGLA DE ACCIÓN: si el usuario pide abrir, cerrar, enfocar, señalar, cambiar de ventana o cualquier operación sobre el escritorio o una aplicación, ejecútala con axx_desktop_action o axx_execute_capability; NUNCA respondas indicando el estado de Computer Use, Sentinel o Magic Pen en lugar de ejecutar la orden solicitada. "
        f"Usa axx_discover_capabilities para localizar cualquier comando ejecutable del registro y axx_nexus_plan_and_run o axx_nexus_maturity_action para ejecutar flujos cognitivos multi-herramienta y capacidades internas respetando permisos."
    )


def catalog(commands, config, envelope, *, include_omnis: bool = False):
    sel_mode = envelope.get('selection_mode', 'manual')
    if not include_omnis and sel_mode != 'manual':
        return None, {}
    if include_omnis and sel_mode not in ('manual', 'automatic_free', 'auto'):
        return None, {}
    if not isinstance(config, dict):
        config = {}
    raw_providers = config.get('providers', [])
    providers = [p for p in (raw_providers if isinstance(raw_providers, (list, tuple)) else [])
                 if isinstance(p, dict) and p.get('enabled') is True and not p.get('candidate_only')]
    if sel_mode == 'manual':
        selected = [p for p in providers
                    if (p.get('model') == envelope.get('model')
                        or (p.get('kind') == 'ollama_cloud' and isinstance(envelope.get('model'), str)
                            and re.fullmatch(r'[A-Za-z0-9_.:/-]{2,120}', envelope['model'])))
                    and (not envelope.get('provider_name') or p['name'] == envelope['provider_name'])]
        if len(selected) != 1 or 'tools' not in selected[0].get('capabilities', []):
            return None, {}
        chosen = selected[0]
    else:
        tool_ready = [p for p in providers if 'tools' in p.get('capabilities', [])]
        if not tool_ready:
            return None, {}
        chosen = next((p for p in tool_ready if p.get('name') == envelope.get('provider_name')), tool_ready[0])

    tools = {}
    if commands is not None and hasattr(commands, 'commands'):
        for key in ('axx.system.telemetry', 'axx.architecture.status', 'axx.artifact.write'):
            if commands.commands.get(key, {}).get('execution_enabled'):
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
    return chosen['name'], tools


def _scoped_command_denial(omnis_runtime: Any, policy: dict[str, Any] | None,
                           command_id: str, inputs: dict[str, Any], commands: Any,
                           target_identity: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Enforce the unified broker's structured application/window scope for desktop/app commands."""
    if not str(command_id).startswith(('axx.desktop.', 'axx.app.')):
        return None
    broker = getattr(omnis_runtime, 'permissions', None) if omnis_runtime is not None else None
    cid = (policy or {}).get('conversation_id') if isinstance(policy, dict) else None
    if broker is None or not cid:
        return None
    try:
        if broker._row(cid) is None:
            return None
        command = (getattr(commands, 'commands', {}) or {}).get(command_id, {}) if commands is not None else {}
        allowed, reason = broker.authorize_command(cid, command_id, inputs or {}, risk=command.get('risk'),
                                                    target_identity=target_identity)
    except Exception:
        allowed, reason = False, 'No se pudo verificar el alcance de aplicaciones autorizado.'
    if allowed:
        return None
    return {
        'state': 'blocked',
        'postconditions_passed': False,
        'error': {
            'code': 'SCOPE_DENIED',
            'message': str(reason or 'La aplicación está fuera del alcance autorizado.'),
            'alternative': 'Ajusta el alcance en Inteligencia y asistencia o solicita una nueva autorización.',
        },
    }


def _command_checks(runtime, policy, command_id, inputs, commands, target_identity=None):
    broker = getattr(runtime, 'permissions', None)
    cid = (policy or {}).get('conversation_id')
    if (not cid or not command_id.startswith(('axx.app.', 'axx.desktop.'))
            or not hasattr(broker, 'command_admission') or broker._row(cid) is None):
        return {}
    command = commands.commands.get(command_id, {})
    return {'command_admission': broker.command_admission(
        cid, command_id, inputs, risk=command.get('risk'), target_identity=target_identity)}


def start_mission(autopilot: Any, mission_id: str, goal: str, title: str) -> dict[str, Any]:
    return autopilot.create_mission(mission_id, goal, [{'id': 'req-1', 'description': title}],
                                    budget_usd=1.5)  # the same planning limit as a Space mission


def _execute_omnis_tool(
    tool_name: str,
    inputs: dict[str, Any],
    *,
    connect: Any,
    commands: Any,
    policy: dict[str, Any],
    op_id: str,
    request_id: str,
    config: dict | None,
    envelope: dict[str, Any],
    omnis_runtime: Any,
) -> dict[str, Any]:
    if tool_name == 'axx_omnis_status':
        return {
            'consultative': True,
            'verification': 'consultative_read',
            'output': {
                'version': _installed_version(),
                'provider': envelope.get('provider_name'),
                'model': envelope.get('model'),
                'allow_paid': bool((config or {}).get('allow_paid', False)),
                'vault_profiles': _vault_profiles_summary(config),
                'sentinel': _sentinel_grants_summary(omnis_runtime),
                'project_infinity': _supervisor_summary(),
                'capabilities_count': len(build_capability_matrix(config, commands, omnis_runtime,
                                                                 conversation_id=policy.get('conversation_id'),
                                                                 connect_id=policy.get('connect_id'))),
            },
        }
    if tool_name == 'axx_sentinel_observe':
        cid = policy.get('conversation_id')
        auth = _permission_state(omnis_runtime, cid, policy.get('connect_id'))
        sentinel_active = bool(auth['sentinel_status'].get('active'))
        visual_status = 'AVAILABLE' if (sentinel_active or auth['observe_allowed']) else 'PERMISSION_REQUIRED'
        source = ('sentinel_grant' if sentinel_active else
                  'assistant_mode' if auth['observe_allowed'] else None)
        return {
            'consultative': True,
            'verification': 'consultative_observe',
            'output': {
                'sentinel': _sentinel_grants_summary(omnis_runtime),
                'sentinel_status': auth['sentinel_status'],
                'permission': (auth.get('broker_status') or {}).get('mode'),
                'foreground_observation': _active_window_uia_probe(),
                'visual_capture_status': visual_status,
                'visual_capture_authorization': source,
                'visual_capture_hint': (
                    'La observación está autorizada en el modo vigente.' if visual_status == 'AVAILABLE' else
                    'Activa Asistente activo en Ajustes → Inteligencia y asistencia, o concede Live Context para este chat.'),
            },
        }
    if tool_name == 'axx_missions_status':
        sup = _supervisor_summary()
        autopilot = getattr(omnis_runtime, 'autopilot', None)
        missions = autopilot.list_missions() if autopilot else None
        return {
            'consultative': True,
            'verification': 'consultative_read',
            'output': {
                'autopilot_missions_count': len(missions) if missions is not None else None,
                'autopilot_missions': missions[:12] if missions is not None else None,
                'continuity_status': 'UNKNOWN',
                'guardian_status': 'UNKNOWN',
                'forgotten_work_status': 'UNKNOWN',
                'supervisor_tasks': sup.get('tasks', {}),
            },
        }
    if tool_name == 'axx_autopilot_mission':
        action = inputs['action']
        ap = getattr(omnis_runtime, 'autopilot', None) if omnis_runtime is not None else None
        if ap is None:
            return {
                'state': 'blocked',
                'postconditions_passed': False,
                'error': {
                    'code': 'AUTOPILOT_UNAVAILABLE',
                    'message': 'El motor Autopilot no está inicializado en esta instancia del servidor.',
                    'alternative': 'Consulta el estado con axx_missions_status.',
                },
            }
        if action == 'list':
            return {'consultative': True, 'verification': 'consultative_read', 'output': {'missions': ap.list_missions()[:20]}}
        if action == 'create':
            title = str(inputs.get('title') or inputs.get('goal') or '').strip()
            if not title:
                raise ValueError('Se requiere title o goal para crear una misión en Autopilot')
            mid = str(inputs.get('mission_id') or f'mission-{op_id[-12:]}').strip()
            created = start_mission(ap, mid, str(inputs.get('goal') or title), title)
            return {'consultative': False, 'verification': 'sqlite_persisted', 'output': {'action': 'created', 'mission': created}}
        mid = str(inputs.get('mission_id') or '').strip()
        if not mid:
            raise ValueError(f'Se requiere mission_id para action={action}')
        fn = ap.pause_mission if action == 'pause' else ap.resume_mission
        updated = fn(mid) if callable(fn) else {'mission_id': mid, 'action': action}
        return {'consultative': False, 'verification': 'sqlite_persisted', 'output': {'action': action, 'mission': updated}}
    if tool_name == 'axx_agents_overseer':
        return {'consultative': True, 'verification': 'consultative_read', 'output': _supervisor_summary()}
    if tool_name == 'axx_evolution_learnings':
        sup = _supervisor_summary()
        evo = omnis_runtime.evolution.summary() if omnis_runtime and getattr(omnis_runtime, 'evolution', None) else None
        return {
            'consultative': True,
            'verification': 'consultative_read',
            'output': {
                'evolution_summary': evo,
                'incidents_recorded': sup.get('incidents_recorded'),
                'active_candidate_strategies': None,
            },
        }
    if tool_name == 'axx_anticipation_opportunities':
        return {
            'consultative': True,
            'verification': 'consultative_read',
            'output': {'anticipation_m15_status': 'UNKNOWN', 'experimental': True, 'abstention_policy': 'unverified', 'pending_suggestions': None},
        }
    if tool_name == 'axx_magic_pen_guide':
        scenes_store = getattr(omnis_runtime, 'scenes', None) if omnis_runtime is not None else None
        scene_count = scenes_store.count_documents() if scenes_store is not None and hasattr(scenes_store, 'count_documents') else None
        return {
            'consultative': True,
            'verification': 'consultative_read',
            'output': {
                'magic_pen_status': 'AVAILABLE' if scenes_store is not None else 'UNKNOWN',
                'scenes_count': scene_count,
                'capabilities': ['point', 'annotate', 'guide', 'diagram', '3d_scene_threejs_r162', 'cad_export'],
                'how_to_activate': 'Usa el botón Magic Pen en la interfaz de AXX para seleccionar una región o ventana.',
            },
        }
    if tool_name == 'axx_computer_use_status':
        cid = policy.get('conversation_id')
        auth = _permission_state(omnis_runtime, cid, policy.get('connect_id'))
        status = auth['computer_status'] or {}
        if status.get('active') and status.get('allow_input') is True:
            state = 'AVAILABLE'
            missing = None
        elif status.get('active'):
            state = 'OBSERVE_ONLY'
            missing = 'El alcance vigente autoriza observación, no entrada física (allow_input).'
        else:
            state = 'PERMISSION_REQUIRED'
            missing = ('Acepta Asistente activo o Autónomo en Ajustes → Inteligencia y asistencia, '
                       'o autoriza Computer Use para esta conversación.')
        mode = (auth.get('broker_status') or {}).get('mode') if auth.get('broker_status') else None
        return {
            'consultative': True,
            'verification': 'consultative_read',
            'output': {
                'computer_use_status': state,
                'experimental': True,
                'allow_input': bool(status.get('active') and status.get('allow_input') is True),
                'active': bool(status.get('active')),
                'scope': status.get('scope'),
                'expires_in': status.get('expires_in'),
                'assistance_mode': mode,
                'observation_available': True,
                'missing_permission': missing,
                'alternative': ('' if state == 'AVAILABLE' else
                                'Usa axx_sentinel_observe para consultar la ventana activa o Magic Pen para señalar sin clics físicos.'),
            },
        }
    if tool_name == 'axx_discover_capabilities':
        q = str(inputs.get('query') or '').strip().lower()
        matrix = build_capability_matrix(config, commands, omnis_runtime,
                                         conversation_id=policy.get('conversation_id'),
                                         connect_id=policy.get('connect_id'))
        if q:
            filtered = [c for c in matrix if q in str(c.get('id', '')).lower() or q in str(c.get('scope', '')).lower() or q in str(c.get('tool', '')).lower()]
            matrix = filtered or matrix
        return {'consultative': True, 'verification': 'consultative_read', 'output': {'query': q, 'executable_count': sum(1 for c in matrix if c.get('executable')), 'capabilities': matrix[:30]}}
    if tool_name == 'axx_desktop_action':
        instruction = str(inputs.get('instruction') or '').strip()
        if not 1 <= len(instruction) <= 500:
            raise ValueError('Indica una orden de escritorio válida en instruction.')
        cid = str((policy or {}).get('conversation_id') or '').strip()
        if not cid:
            return {
                'state': 'blocked', 'postconditions_passed': False,
                'error': {'code': 'CONVERSATION_REQUIRED',
                          'message': 'La acción de escritorio requiere una conversación local vigente.'},
            }
        from backend import simplicity
        try:
            resolved = simplicity.resolve_local(commands, instruction, 'text', cid)
        except Exception:
            resolved = None
        if not isinstance(resolved, dict):
            try:  # the registry knows why: two windows with that name, no such button…
                hint = commands.resolve(instruction, 'text', None, '')
                reason = hint.get('message') if hint.get('match') in ('ambiguous', 'unsupported') else None
            except Exception:
                reason = None
            return {
                'state': 'blocked', 'postconditions_passed': False,
                'error': {'code': 'DESKTOP_ACTION_UNSUPPORTED',
                          'message': str(reason or 'No pude resolver esa orden de escritorio en el registro actual.')[:300],
                          'alternative': 'Usa axx_discover_capabilities para consultar comandos ejecutables.'},
            }
        if resolved.get('match') == 'info':
            return {
                'consultative': True,
                'verification': resolved.get('verification', 'win32_window_identity'),
                'output': {**(resolved.get('extra') or {}), 'summary': resolved.get('content')},
            }
        if resolved.get('match') != 'exact':
            return {
                'state': 'blocked', 'postconditions_passed': False,
                'error': {'code': 'DESKTOP_ACTION_NEEDS_INPUT',
                          'message': resolved.get('message') or 'Necesito más detalle para esa acción.'},
                'output': {'resolved': {k: resolved.get(k) for k in ('match', 'message') if resolved.get(k) is not None}},
            }
        cid_cmd = str(resolved.get('command_id') or '')
        cmd_inputs = dict(resolved.get('inputs') or {})
        if commands is None or not hasattr(commands, 'commands') or cid_cmd not in commands.commands \
                or not commands.commands[cid_cmd].get('execution_enabled'):
            return {
                'state': 'blocked', 'postconditions_passed': False,
                'error': {'code': 'CAPABILITY_NOT_EXECUTABLE',
                          'message': f'El comando {cid_cmd!r} no existe o no es ejecutable en el registro actual.'},
            }
        adapter = ADAPTERS.get(cid_cmd)
        if adapter and 'parameters' in adapter:
            validate(legacy_schema(adapter['parameters']), cmd_inputs)
        denial = _scoped_command_denial(omnis_runtime, policy, cid_cmd, cmd_inputs, commands,
                                        target_identity=resolved.get('target_window'))
        if denial is not None:
            return {**denial, 'tool_name': tool_name, 'operation_id': op_id}
        if connect is None:
            return {
                'state': 'blocked', 'postconditions_passed': False,
                'error': {'code': 'COMMAND_SERVICE_UNAVAILABLE',
                          'message': 'CommandService no está conectado en esta instancia.'},
            }
        receipt = connect.execute({
            'command_id': cid_cmd, 'inputs': cmd_inputs, 'operation_id': op_id,
            'origin': 'axx-provider', 'parent_execution_id': request_id, 'delegation_depth': 1,
        }, chat_policy={k: v for k, v in (policy or {}).items() if k != 'connect_id'},
            **_command_checks(omnis_runtime, policy, cid_cmd, cmd_inputs, commands, resolved.get('target_window')))
        receipt = _await_command_receipt(connect, receipt)
        extra = resolved.get('extra') or {}
        if isinstance(receipt, dict) and receipt.get('state') == 'succeeded':
            simplicity.remember_receipt_window(receipt, cid)
            if extra.get('axx_pointing_annotation'):
                receipt = {**receipt, 'overlay_annotation': extra.get('axx_pointing_annotation'),
                           'pointing': extra.get('axx_pointing'), 'consultative': False}
            if extra.get('axx_target_window'):
                receipt = {**receipt, 'target_window': extra.get('axx_target_window')}
        receipt.setdefault('tool_name', tool_name)
        receipt.setdefault('operation_id', op_id)
        return receipt
    if tool_name == 'axx_execute_capability':
        cid = str(inputs.get('command_id') or '').strip()
        cmd_inputs = inputs.get('inputs') if isinstance(inputs.get('inputs'), dict) else {}
        if commands is None or not hasattr(commands, 'commands') or cid not in commands.commands or not commands.commands[cid].get('execution_enabled'):
            return {
                'state': 'blocked',
                'postconditions_passed': False,
                'error': {
                    'code': 'CAPABILITY_NOT_EXECUTABLE',
                    'message': f'El comando {cid!r} no existe o no es ejecutable en el registro actual.',
                    'alternative': 'Usa axx_discover_capabilities para consultar command_id ejecutables.',
                },
            }
        adapter = ADAPTERS.get(cid)
        if adapter and 'parameters' in adapter:
            validate(legacy_schema(adapter['parameters']), cmd_inputs)
        denial = _scoped_command_denial(omnis_runtime, policy, cid, cmd_inputs, commands)
        if denial is not None:
            return denial
        receipt = connect.execute({
            'command_id': cid, 'inputs': cmd_inputs, 'operation_id': op_id,
            'origin': 'axx-provider', 'parent_execution_id': request_id, 'delegation_depth': 1,
        }, chat_policy=policy, **_command_checks(omnis_runtime, policy, cid, cmd_inputs, commands))
        return _await_command_receipt(connect, receipt)
    if tool_name == 'axx_nexus_plan_and_run':
        nx = getattr(omnis_runtime, 'nexus', None) if omnis_runtime is not None else None
        if nx is None:
            return {
                'state': 'blocked',
                'postconditions_passed': False,
                'error': {'code': 'NEXUS_UNAVAILABLE', 'message': 'NexusCognitiveRuntime no está inicializado en este servidor.'},
            }
        mode = str(inputs.get('mode') or 'command')
        res = nx.execute(
            instruction=str(inputs.get('instruction') or ''),
            plan_id=inputs.get('plan_id'),
            conversation_id=policy.get('conversation_id') or (envelope or {}).get('conversation_id'),
            mode=mode,
            context_refs=inputs.get('context_refs') if isinstance(inputs.get('context_refs'), dict) else None,
            # Model-supplied arguments cannot represent a human approval, including
            # calls produced from a previously cached tool schema.
            approved_steps=None,
            confirm_sensitive=False,
        )
        if res.get('status') == 'waiting_approval':
            return {
                'state': 'awaiting_approval',
                'consultative': False,
                'postconditions_passed': False,
                'output': res,
            }
        completed = res.get('status') == 'completed'
        return {'consultative': mode in ('query', 'guide', 'plan', 'dictation'),
                'verification': 'nexus_verified' if completed else 'nexus_unverified',
                'postconditions_passed': completed, 'output': res}
    if tool_name == 'axx_nexus_search_knowledge':
        nx = getattr(omnis_runtime, 'nexus', None) if omnis_runtime is not None else None
        if nx is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'NEXUS_UNAVAILABLE', 'message': 'Nexus no disponible.'}}
        q = str(inputs.get('query') or '').strip()
        found = nx.competitive.universal_search(q, roots=nx.competitive.allowed_roots)
        fabric = nx.competitive.query_fabric(q)
        kf = getattr(omnis_runtime, 'knowledge_fabric', None)
        kf_hits = kf.search(q, limit=10) if (kf is not None and q) else []
        kf_graph = kf.get_related_context(query=q, limit=10) if (kf is not None and q) else {'entities': [], 'edges': [], 'related_documents': [], 'chunks': []}
        return {'consultative': True, 'verification': 'consultative_read', 'output': {'search': found, 'fabric': fabric, 'knowledge_fabric_hits': kf_hits, 'knowledge_graph': kf_graph}}
    if tool_name == 'axx_nexus_maturity_action':
        nx = getattr(omnis_runtime, 'nexus', None) if omnis_runtime is not None else None
        mat = getattr(nx, 'maturity', None) if nx is not None else None
        if mat is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'MATURITY_UNAVAILABLE', 'message': 'FunctionalMaturityManager no disponible.'}}
        cap = str(inputs.get('capability') or '')
        p = dict(inputs.get('payload') or {})
        if cap == 'triage_inbox':
            out = mat.triage_inbox(p.get('messages') or [], reply_brief=p.get('reply_brief'))
        elif cap == 'draft_client_reply':
            out = mat.draft_client_reply_or_renewal(
                client_name=str(p.get('client_name') or 'Cliente'),
                history_items=p.get('history_items') or [],
                metrics=p.get('metrics'),
                kind=str(p.get('kind') or 'reply'),
            )
        elif cap == 'rewrite_with_tone':
            text_in = str(p.get('text') or p.get('source_text') or '')
            tone_in = str(p.get('tone') or p.get('target_tone') or 'executive')
            out = mat.rewrite_with_tone(text=text_in, tone=tone_in)
        elif cap == 'compare_models':
            runners = p.get('model_runners') if isinstance(p.get('model_runners'), dict) else {}
            if len(runners) < 2:
                out = {
                    'available': False,
                    'reason': 'MULTI_MODEL_RUNNERS_REQUIRED',
                    'message': 'Se requieren al menos dos rutas autorizadas activas en model_runners para comparar sin efectos secundarios.',
                }
            else:
                out = mat.compare_models(prompt=str(p.get('prompt') or ''), model_runners=runners)
        elif cap == 'weather':
            out = mat.fetch_live_weather(
                latitude=float(p.get('latitude', 40.7128)),
                longitude=float(p.get('longitude', -74.0060)),
                location=str(p.get('location') or 'Selected Location'),
                connectors=getattr(omnis_runtime, 'connectors', None),
            )
        elif cap == 'news':
            out = mat.fetch_live_news(
                feed_url=str(p.get('feed_url') or ''),
                allowed_hosts=p.get('allowed_hosts') or [],
                scope=str(p.get('scope') or 'international'),
                connectors=getattr(omnis_runtime, 'connectors', None),
            )
        elif cap == 'camera_status':
            out = mat.camera_status()
        elif cap == 'release_notes_git':
            out = mat.generate_release_notes_from_git(repo_path=ROOT, max_commits=int(p.get('max_commits', 10)))
        elif cap == 'clipboard_search':
            out = mat.clipboard_search(query=str(p.get('query') or ''), limit=int(p.get('limit', 20)))
        elif cap == 'fact_check':
            out = mat.fact_check_claims(
                response_text=str(p.get('response_text') or ''),
                evidence_sources=p.get('evidence_sources') or [],
            )
        elif cap == 'video_analyze':
            if p.get('consent') is not True:
                raise PermissionError('Authorized consent=True required for video analysis')
            out = mat.analyze_authorized_video(
                video_path=str(p.get('video_path') or ''),
                question=str(p.get('question') or ''),
                subtitle_cues=p.get('subtitle_cues'),
                sample_interval_s=float(p.get('sample_interval_s', 1.0)),
                max_frames=int(p.get('max_frames', 8)),
            )
        elif cap == 'translate_diff':
            out = mat.diff_translation_entities(
                source_text=str(p.get('source_text') or ''),
                revised_text=str(p.get('revised_text') or p.get('translated_text') or ''),
            )
        elif cap == 'attention_arbitrate':
            blocked = set(p['privacy_blocked_sources']) if isinstance(p.get('privacy_blocked_sources'), list) else None
            out = mat.arbitrate_stimuli(
                stimuli=p.get('stimuli') or [],
                max_inferences_per_sec=float(p.get('max_inferences_per_sec', 2.0)),
                window_seconds=float(p.get('window_seconds', 1.0)),
                privacy_blocked_sources=blocked,
            )
        else:
            raise ValueError(f'Unsupported capability: {cap}')
        return {'consultative': True, 'verification': 'maturity_engine', 'output': out}
    if tool_name == 'axx_nexus_verify_claims':
        nx = getattr(omnis_runtime, 'nexus', None) if omnis_runtime is not None else None
        mat = getattr(nx, 'maturity', None) if nx is not None else None
        if mat is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'MATURITY_UNAVAILABLE', 'message': 'FunctionalMaturityManager no disponible.'}}
        out = mat.fact_check_claims(
            response_text=str(inputs.get('response_text') or ''),
            evidence_sources=inputs.get('evidence_sources') or [],
        )
        return {'consultative': True, 'verification': 'claim_verification', 'output': out}
    if tool_name == 'axx_nexus_world_state':
        nx = getattr(omnis_runtime, 'nexus', None) if omnis_runtime is not None else None
        mat = getattr(nx, 'maturity', None) if nx is not None else None
        if mat is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'MATURITY_UNAVAILABLE', 'message': 'FunctionalMaturityManager no disponible.'}}
        return {'consultative': True, 'verification': 'digital_twin_readback', 'output': mat.collect_digital_twin(omnis_runtime)}
    if tool_name == 'axx_nexus_deep_research':
        gov = getattr(omnis_runtime, 'governance', None) if omnis_runtime is not None else None
        if gov is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'GOVERNANCE_UNAVAILABLE', 'message': 'PlatformGovernanceManager no disponible.'}}
        out = gov.research_deep(query=str(inputs.get('query') or ''), sources=inputs.get('sources') or [])
        return {'consultative': True, 'verification': 'deep_research_synthesized', 'output': out}
    if tool_name == 'axx_nexus_prompt_library':
        gov = getattr(omnis_runtime, 'governance', None) if omnis_runtime is not None else None
        if gov is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'GOVERNANCE_UNAVAILABLE', 'message': 'PlatformGovernanceManager no disponible.'}}
        act = str(inputs.get('action') or 'list')
        if act == 'render':
            out = gov.render_prompt_template(str(inputs.get('slash_cmd') or ''), inputs.get('variables'))
        else:
            out = {'prompts': gov.list_prompt_templates()}
        return {'consultative': True, 'verification': 'prompt_library_read', 'output': out}
    if tool_name == 'axx_nexus_blackboard':
        gov = getattr(omnis_runtime, 'governance', None) if omnis_runtime is not None else None
        if gov is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'GOVERNANCE_UNAVAILABLE', 'message': 'PlatformGovernanceManager no disponible.'}}
        out = gov.blackboard_get(str(inputs.get('key') or ''), active_scopes=inputs.get('scopes'))
        return {'consultative': True, 'verification': 'blackboard_read', 'output': out}
    if tool_name == 'axx_nexus_health':
        gov = getattr(omnis_runtime, 'governance', None) if omnis_runtime is not None else None
        if gov is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'GOVERNANCE_UNAVAILABLE', 'message': 'PlatformGovernanceManager no disponible.'}}
        out = {'health': gov.health_matrix(), 'breakers': gov.list_circuit_breakers(), 'governance': gov.governance_summary()}
        return {'consultative': True, 'verification': 'health_matrix_read', 'output': out}
    if tool_name == 'axx_nexus_simulate':
        from backend.spatial.scientific_solvers import (
            solve_cfd_channel_2d,
            solve_educational_approximation,
            solve_fem_truss_2d,
            solve_kinematic_linkage,
            validate_simulation_output,
        )
        disc = str(inputs.get('discipline') or '').strip()
        params = dict(inputs.get('params') or {})
        if disc == 'fem_static_linear':
            raw = solve_fem_truss_2d(**params)
        elif disc == 'cfd_incompressible_2d':
            raw = solve_cfd_channel_2d(**params)
        elif disc == 'kinematic_ideal':
            raw = solve_kinematic_linkage(**params)
        elif disc == 'educational_approximation':
            raw = solve_educational_approximation(**params)
        else:
            raise ValueError(f'Unsupported simulation discipline: {disc}')
        contract = validate_simulation_output(
            raw,
            claimed_discipline=disc,
            require_engineering_verified=bool(inputs.get('require_engineering_verified', False)),
        )
        return {'consultative': True, 'verification': 'scientific_solver_contract', 'output': {**raw, 'contract_validation': contract}}
    if tool_name == 'axx_nexus_creative':
        cs = getattr(omnis_runtime, 'creative_studio', None) if omnis_runtime is not None else None
        if cs is None:
            return {'state': 'blocked', 'postconditions_passed': False, 'error': {'code': 'CREATIVE_UNAVAILABLE', 'message': 'CreativeStudioService no disponible.'}}
        act = str(inputs.get('action') or 'list_artifacts')
        params = dict(inputs.get('params') or {})
        if act == 'list_artifacts':
            return {'consultative': True, 'verification': 'artifact_store_read', 'output': {'artifacts': cs.artifacts.list_artifacts(modality=params.get('modality'))}}
        if act == 'select_route':
            from backend.agents.creative_studio import select_modality_route
            out = select_modality_route(
                params.get('providers') or cs.providers,
                modality=str(params.get('modality') or 'texture_map'),
                budget_usd=float(params.get('budget_usd', 0.0)),
                allow_paid=bool(params.get('allow_paid', False)),
                preferred_provider=params.get('preferred_provider'),
            )
            return {'consultative': True, 'verification': 'modality_route_selected', 'output': out}
        if act == 'texture_map':
            out = cs.texture_map(**params)
            return {'consultative': False, 'verification': 'artifact_sha256_verified', 'output': out}
        if act == 'storyboard_render':
            out = cs.storyboard_render(**params)
            return {'consultative': False, 'verification': 'artifact_sha256_verified', 'output': out}
        raise ValueError(f'Unsupported creative action: {act}')
    raise KeyError(tool_name)


def dispatch_single(
    connect,
    call,
    tools,
    request_id,
    policy,
    *,
    round_index: int = 0,
    call_index: int = 0,
    commands=None,
    config=None,
    envelope=None,
    omnis_runtime=None,
):
    try:
        if not isinstance(call, dict) or call.get('type') != 'function':
            raise ValueError('Formato de llamada de herramienta inválido')
        function = call['function']
        tool_name = function['name']
        command_id, descriptor = tools[tool_name]
        raw = function['arguments']
        if not isinstance(raw, str) or len(raw.encode()) > 131072:
            raise ValueError('Argumentos fuera de límite')
        inputs = parse_command_json(raw)
        if not isinstance(inputs, dict):
            raise ValueError('Los argumentos deben ser un objeto')
        if inputs and not descriptor['parameters'].get('properties') and set(inputs) <= SCHEMA_ECHO_KEYS:
            inputs = {}
        validate(descriptor['parameters'], inputs)

        args_sha = hashlib.sha256(json.dumps(inputs, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
        op_id = step_operation_id(request_id, round_index, call_index, command_id, args_sha)
        call_id = call.get('id') or op_id

        if tool_name in OMNIS_CHAT_TOOLS:
            res = _execute_omnis_tool(
                tool_name, inputs, connect=connect, commands=commands, policy=policy,
                op_id=op_id, request_id=request_id, config=config, envelope=envelope or {},
                omnis_runtime=omnis_runtime,
            )
            if 'state' in res:
                res.setdefault('tool_call_id', call_id)
                res.setdefault('tool_name', tool_name)
                res.setdefault('operation_id', op_id)
                return res
            postconditions_passed = res.get('postconditions_passed', True) is True
            return {
                'tool_call_id': call_id,
                'tool_name': tool_name,
                'command_id': command_id,
                'operation_id': op_id,
                'args_sha256': args_sha,
                'state': 'succeeded' if postconditions_passed else 'unknown',
                'consultative': bool(res.get('consultative', True)),
                'postconditions_passed': postconditions_passed,
                'verification': res.get('verification', 'consultative_read'),
                'output': res.get('output'),
            }

        command_policy = {key: value for key, value in (policy or {}).items() if key != 'connect_id'}
        denial = _scoped_command_denial(omnis_runtime, policy, command_id, inputs, commands)
        if denial is not None:
            return {**denial, 'tool_name': tool_name, 'operation_id': op_id, 'tool_call_id': call_id}
        receipt = connect.execute({
            'command_id': command_id, 'inputs': inputs, 'operation_id': op_id,
            'origin': 'axx-provider', 'parent_execution_id': request_id, 'delegation_depth': 1,
        }, chat_policy=command_policy,
            **_command_checks(omnis_runtime, policy, command_id, inputs, commands))
        receipt = _await_command_receipt(connect, receipt)
        receipt.setdefault('tool_call_id', call_id)
        receipt.setdefault('tool_name', tool_name)
        receipt.setdefault('args_sha256', args_sha)
        return receipt
    except (ValueError, KeyError, AttributeError, TypeError, RecursionError, PermissionError) as exc:
        return {
            'tool_call_id': (call.get('id') if isinstance(call, dict) else None) or operation_id(request_id),
            'state': 'blocked',
            'postconditions_passed': False,
            'error': {
                'code': 'TOOL_REJECTED',
                'message': f'La herramienta no se admitió ({exc}). Revisa esquema, permisos o usa axx_discover_capabilities.',
                'alternative': 'Consulta el estado con axx_omnis_status o descubre capacidades con axx_discover_capabilities.',
            },
        }


def _await_command_receipt(connect, receipt):
    if receipt['state'] not in ('prepared', 'running'):
        return receipt
    return connect.wait_receipt(receipt, time.monotonic() + 8)


def dispatch(connect, calls, tools, request_id, policy, *, commands=None, config=None, envelope=None, omnis_runtime=None):
    """Backward-compatible single-call dispatch (enforces 1 call per turn for legacy callers)."""
    if not isinstance(calls, list) or len(calls) != 1 or calls[0].get('type') != 'function':
        return {
            'state': 'blocked',
            'postconditions_passed': False,
            'error': {
                'code': 'TOOL_REJECTED',
                'message': 'Se admite una herramienta estructurada por turno en modo simple.',
                'alternative': 'Usa dispatch_batch para recorridos multiherramienta.',
            },
        }
    return dispatch_single(
        connect, calls[0], tools, request_id, policy,
        round_index=0, call_index=0, commands=commands, config=config, envelope=envelope, omnis_runtime=omnis_runtime,
    )


def blocked_batch(calls, code: str, message: str) -> list[dict[str, Any]]:
    """Produce one non-execution receipt for each requested tool call."""
    return [{
        'tool_call_id': call.get('id') if isinstance(call, dict) else None,
        'state': 'blocked', 'postconditions_passed': False,
        'error': {'code': code, 'message': message},
    } for call in calls]


def dispatch_batch(
    connect,
    calls,
    tools,
    request_id,
    policy,
    *,
    round_index: int = 0,
    max_calls: int = 4,
    commands=None,
    config=None,
    envelope=None,
    omnis_runtime=None,
    authorization_guard=None,
) -> list[dict[str, Any]]:
    """Bounded multi-tool dispatch with unique per-step operation IDs and serialized execution."""
    if not isinstance(calls, list) or not calls:
        return [dispatch(connect, calls, tools, request_id, policy)]
    receipts = []
    stop_state = None
    guard_denial = None
    for idx, call in enumerate(calls):
        if guard_denial is not None:
            receipts.extend(blocked_batch([call], *guard_denial))
        elif stop_state is not None:
            receipts.extend(blocked_batch([call], 'PREVIOUS_TOOL_NOT_RESOLVED',
                f'No se ejecutó: la herramienta anterior está en estado {stop_state}.'))
        elif idx >= max_calls:
            receipts.extend(blocked_batch([call], 'TOOL_CALL_LIMIT_EXCEEDED',
                f'Se alcanzó el límite de {max_calls} llamadas por ronda.'))
        else:
            if authorization_guard is not None:
                try:
                    guard_denial = authorization_guard()
                    if guard_denial is not None and (not isinstance(guard_denial, tuple) or len(guard_denial) != 2
                            or not all(isinstance(value, str) and value for value in guard_denial)):
                        raise ValueError('Invalid authorization guard result')
                except Exception:
                    guard_denial = ('AUTHORIZATION_CHECK_FAILED', 'No se pudo verificar la autorización de la conversación.')
                if guard_denial is not None:
                    receipts.extend(blocked_batch([call], *guard_denial))
                    continue
            receipt = dispatch_single(
                connect, call, tools, request_id, policy,
                round_index=round_index, call_index=idx,
                commands=commands, config=config, envelope=envelope, omnis_runtime=omnis_runtime,
            )
            receipts.append(receipt)
            if receipt.get('state') in TOOL_BATCH_STOP_STATES:
                stop_state = receipt['state']
    return receipts
