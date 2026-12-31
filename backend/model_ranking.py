"""Ranking of the models that exist today for Magic Pen (explain an image as a detailed 3D model), with what is needed to use each one.

Evidence, strongest first:
  1. Aptitude measured on this computer ("verificado" / "no_soportado") from the capability table. It adds to or subtracts from the market score.
  2. The market score from public catalogues (``market_catalog``): computed only from published fields, never from the model's name.
  3. Nothing else. There is no bundled opinion table: a model without data says so.

"Actualizar" is read-only: it downloads two public catalogues (no key, nothing about the user is sent), asks the catalogues of connections the
owner already saved and the local Ollama. Nothing is connected, activated or downloaded here: for every model that is not connected the ranking
offers a pre-filled connection form and the owner pastes their own key and presses Save.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend import market_catalog

MAX_ENTRIES = 40
MAX_CACHED = 150
# Measured evidence moves a model up or down; 3D weighs most because it is the hardest task of the function.
MEASURED_BONUS = {'scene_3d': 15, 'diagram_2d': 3, 'vision': 3, 'json_estricto': 3, 'explicacion': 1}
TASK_NAMES = {'scene_3d': '3D', 'diagram_2d': 'diagrama 2D', 'vision': 'visión', 'json_estricto': 'JSON estricto', 'explicacion': 'explicación'}
NO_MARKET_BASE = 40.0  # a connected model the catalogues do not list (for example a subscription route) starts neutral and lives on its measurements
STATUS_LABELS = {
    'apto_3d': 'Conectado · apto para 3D (prueba básica superada)',
    'conectado': 'Conectado · sin verificar para 3D',
    'solo_2d': 'Conectado · solo 2D (3D no apto)',
    'instalado': 'Instalado en tu Ollama · sin conexión AXX',
    'configurable': 'No conectado · configúralo aquí',
}
STATUS_ORDER = {'apto_3d': 0, 'conectado': 1, 'solo_2d': 2, 'instalado': 3, 'configurable': 4}
KIND_LABELS = {'anthropic': 'Anthropic', 'openai': 'OpenAI', 'gemini': 'Google Gemini', 'openrouter': 'OpenRouter (una clave para casi todos)', 'ollama_cloud': 'Ollama Cloud'}


def norm(model: str) -> str:
    """Comparable id: lower case, no variant suffix, dots and dashes alike (Anthropic's native 5-5 is OpenRouter's 5.5)."""
    return re.sub(r'[.]', '-', str(model).lower().split(':')[0].strip())


def _measured(aptitude: Optional[Dict[str, str]]) -> Dict[str, Any]:
    levels = aptitude or {}
    bonus, reasons = 0.0, []
    for capability, weight in MEASURED_BONUS.items():
        level = levels.get(capability)
        if level == 'verificado':
            bonus += weight
        elif level == 'no_soportado' and capability == 'scene_3d':
            bonus -= 40
    if levels.get('scene_3d') == 'verificado':
        reasons.append('prueba de 3D superada en este equipo (+%d)' % MEASURED_BONUS['scene_3d'])
    elif levels.get('scene_3d') == 'no_soportado':
        reasons.append('falló la prueba de 3D en este equipo (-40)')
    return {'bonus': bonus, 'reasons': reasons, 'tasks': {
        'verificado': [TASK_NAMES[c] for c in TASK_NAMES if levels.get(c) == 'verificado'],
        'declarado': [TASK_NAMES[c] for c in TASK_NAMES if levels.get(c) == 'declarado'],
        'no_apto': [TASK_NAMES[c] for c in TASK_NAMES if levels.get(c) == 'no_soportado']}}


def _release(created: Optional[float], now: float) -> Optional[int]:
    return int((now - created) / 86400) if created else None


def _configure_options(market: Dict[str, Any], connections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pre-filled connection forms that would make this model usable. The key is never included: the owner types it themselves."""
    options = []
    if market['source'] == 'ollama_cloud':
        options.append({'kind': 'ollama_cloud', 'model': market['model'], 'name': 'ollama-' + re.sub(r'[^a-z0-9]+', '-', market['model'].lower()).strip('-')[:40]})
    else:
        native = market_catalog.NATIVE_KINDS.get(market['company'])
        if native:
            model = market['model'].replace('.', '-') if native == 'anthropic' else market['model']
            options.append({'kind': native, 'model': model, 'name': native + '-' + re.sub(r'[^a-z0-9]+', '-', model.lower()).strip('-')[:40]})
        options.append({'kind': market_catalog.AGGREGATE_KIND, 'model': market['id'], 'name': 'openrouter-' + re.sub(r'[^a-z0-9]+', '-', market['model'].lower()).strip('-')[:40]})
    saved_kinds = {c.get('kind') for c in connections}
    for option in options:
        option['label'] = 'Configurar con ' + KIND_LABELS.get(option['kind'], option['kind'])
        option['has_connection_kind'] = option['kind'] in saved_kinds  # the owner already trusts that provider; a new key may still be needed for a new name
        option['vision'] = True
    return options


def _market_info(market: Dict[str, Any], now: float, rank: Optional[int] = None, total: int = 0) -> Dict[str, Any]:
    price = {'in': market.get('usd_per_mtok_in'), 'out': market.get('usd_per_mtok_out'), 'free': market.get('free')}
    return {'company': market['company'], 'source': market['source'], 'context': market.get('context'), 'max_output_tokens': market.get('max_output_tokens'),
            'structured_outputs': market.get('structured_outputs'), 'reasoning': market.get('reasoning'), 'price': price, 'released_days_ago': _release(market.get('created'), now),
            'market_rank': rank, 'market_total': total, 'market_score': market.get('score')}


def build(rows: List[Dict[str, Any]], *, market: Optional[Dict[str, Any]] = None, discovered: Optional[List[Dict[str, Any]]] = None,
          ollama: Optional[Dict[str, Any]] = None, connections: Optional[List[Dict[str, Any]]] = None, refreshed: bool = False,
          clock: Callable[[], float] = time.time) -> Dict[str, Any]:
    """rows: selectable vision models from capabilities(); market: load_market() or a cached copy; connections: the owner's saved connections."""
    now = clock()
    connections = connections or []
    kind_of = {c.get('name'): c.get('kind') for c in connections}
    market_models = (market or {}).get('models', [])
    market_models = sorted(market_models, key=lambda m: -m['score'])
    by_norm: Dict[str, Dict[str, Any]] = {}
    market_rank: Dict[str, int] = {}
    for position, item in enumerate(market_models, 1):
        by_norm.setdefault(norm(item['model']), item)  # the best scored variant of a model represents it
        market_rank.setdefault(norm(item['model']), position)
    total = len(market_models)
    info = lambda item: _market_info(item, now, market_rank.get(norm(item['model'])), total)
    account = {norm(m) for catalog in (discovered or []) if catalog.get('ok') for m in catalog.get('models', [])}
    entries, used = [], set()
    for row in rows:
        listed = by_norm.get(norm(row['model']))
        measured = _measured(row.get('aptitude'))
        level = (row.get('aptitude') or {}).get('scene_3d')
        status = 'apto_3d' if level == 'verificado' else 'solo_2d' if level == 'no_soportado' else 'conectado'
        base = listed['score'] if listed else NO_MARKET_BASE
        reasons = (listed['reasons'] if listed else ['sin datos públicos de este modelo; parte de %d' % NO_MARKET_BASE]) + measured['reasons']
        used.add(norm(row['model']))
        entries.append({'provider': 'ChatGPT/Codex' if row['name'] == '@codex' else row['name'], 'connection': row['name'], 'model': row['model'], 'status': status,
                        'score': round(max(0.0, min(130.0, base + measured['bonus'])), 1), 'reasons': reasons, 'tasks': measured['tasks'],
                        'market': info(listed) if listed else None, 'kind': kind_of.get(row['name']),
                        'action': {'type': 'select', 'key': row['name'] + '::' + row['model']}})
    sources = [{'name': 'Conexiones de AXX', 'state': 'ok', 'message': f'{len(entries)} modelo(s) visual(es) conectados y su prueba de aptitud guardada.'}]
    for source in (market or {}).get('sources', []):
        sources.append(source)
    if market is None:
        sources.append({'name': 'Mercado', 'state': 'unavailable', 'message': 'Pulsa «Actualizar ranking» para cargar los modelos actuales de OpenRouter y Ollama Cloud.'})
    if ollama is not None:
        sources.append({'name': 'Ollama local', 'state': 'ok' if ollama.get('available') else 'unavailable',
                        'message': f"{len(ollama.get('models', []))} modelo(s) instalados." if ollama.get('available') else ollama.get('message') or 'Ollama no disponible.'})
        for item in ollama.get('models', []):
            if item.get('configured_as') or norm(item['name']) in used or not item.get('vision'):
                continue
            used.add(norm(item['name']))
            listed = by_norm.get(norm(item['name']))
            entries.append({'provider': 'Ollama', 'connection': '', 'model': item['name'], 'status': 'instalado', 'score': round(listed['score'] if listed else NO_MARKET_BASE, 1),
                            'reasons': (listed['reasons'] if listed else ['visión declarada por Ollama; sin más datos públicos']), 'tasks': _measured({'vision': 'declarado'})['tasks'],
                            'market': info(listed) if listed else None, 'kind': 'ollama',
                            'action': {'type': 'configure', 'options': [{'kind': 'ollama', 'model': item['name'], 'name': 'ollama-' + re.sub(r'[^a-z0-9]+', '-', item['name'].lower()).strip('-')[:40],
                                                                       'label': 'Configurar con tu Ollama local', 'vision': True, 'has_connection_kind': True}],
                                       'note': 'Está instalado en tu Ollama. Guárdalo como conexión y pasa «Probar conexión»: AXX no lo conecta solo.'}})
    for item in market_models:
        if norm(item['model']) in used:
            continue
        used.add(norm(item['model']))
        in_account = norm(item['model']) in account
        options = _configure_options(item, connections)
        note = ('Tu cuenta ya lo ofrece: pega la misma clave. ' if in_account else '') + 'AXX no lo conecta ni guarda claves; tú eliges y la clave es tuya (se guarda cifrada con DPAPI).'
        native = market_catalog.NATIVE_KINDS.get(item['company'])
        entries.append({'provider': KIND_LABELS[native].split(' (')[0] if native else ('Ollama Cloud' if item['source'] == 'ollama_cloud' else item['company']),
                        'connection': '', 'model': item['model'] if item['source'] == 'ollama_cloud' else item['id'], 'status': 'configurable', 'score': item['score'],
                        'reasons': item['reasons'], 'tasks': _measured(None)['tasks'], 'market': info(item), 'kind': None, 'in_account': in_account,
                        'action': {'type': 'configure', 'options': options, 'note': note}})
    entries.sort(key=lambda e: (-e['score'], STATUS_ORDER[e['status']], e['model']))
    connected_first = [e for e in entries if e['status'] in ('apto_3d', 'conectado', 'solo_2d')]
    others = [e for e in entries if e['status'] not in ('apto_3d', 'conectado', 'solo_2d')][:max(0, MAX_ENTRIES - len(connected_first))]
    entries = sorted(connected_first + others, key=lambda e: (-e['score'], STATUS_ORDER[e['status']], e['model']))
    for position, entry in enumerate(entries, 1):
        entry['rank'], entry['status_label'] = position, STATUS_LABELS[entry['status']]
    return {'generated_at': int(now), 'market_at': (market or {}).get('at'), 'refreshed': refreshed, 'entries': entries, 'sources': sources,
            'note': ('Orden = estimación con datos públicos de cada modelo (visión, JSON estricto, salida larga, razonamiento, nivel de precio/tamaño y novedad) '
                     '+ lo que mediste en este equipo. No es un benchmark. Nada se conecta, activa ni descarga sin tu decisión.')}


def _load_cache(path: Optional[Path]) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8')) if path else None
        return data if isinstance(data, dict) and isinstance(data.get('models'), list) else None
    except (OSError, ValueError):
        return None


def _save_cache(path: Optional[Path], market: Dict[str, Any]) -> None:
    if not path:
        return
    try:
        trimmed = {**market, 'models': sorted(market['models'], key=lambda m: -m['score'])[:MAX_CACHED]}
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(str(path) + '.tmp')
        temporary.write_text(json.dumps(trimmed, ensure_ascii=False), encoding='utf-8')
        os.replace(temporary, path)
    except OSError:
        pass  # a cache that cannot be written only costs the next offline start a refresh


def gather(capabilities: Dict[str, Any], config: Dict[str, Any], *, refresh: bool, discover_fn: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]],
           ollama_fn: Callable[[str], Dict[str, Any]], ollama_url: str, market_fn: Callable[[], Dict[str, Any]] = market_catalog.load_market,
           cache_path: Optional[Path] = None, clock: Callable[[], float] = time.time) -> Dict[str, Any]:
    """Without ``refresh`` nothing leaves the computer (the last downloaded market, if any, is reused). With it: public catalogues, the owner's saved
    connections (read-only, with their own key) and the local Ollama."""
    rows = [*capabilities.get('vision', []), *capabilities.get('codex_vision', [])]
    connections = [p for p in config.get('providers', []) if isinstance(p, dict)]
    if not refresh:
        return build(rows, market=_load_cache(cache_path), connections=connections, refreshed=False, clock=clock)
    market = market_fn()
    if market.get('models'):
        _save_cache(cache_path, market)
    else:
        market = {**(_load_cache(cache_path) or {'models': [], 'at': None}), 'sources': market.get('sources', [])}
    ollama = ollama_fn(ollama_url)
    for item in ollama.get('models', []):  # same rule as /axx-api/ollama/models: "connected" only when the owner saved it for this Ollama
        item['configured_as'] = next((p['name'] for p in connections if p.get('model') == item['name']
                                      and str(p.get('base_url', '')).rstrip('/').removesuffix('/v1') == ollama.get('base_url')), None)
    seen, discovered = set(), []
    for provider in connections:
        kind = provider.get('kind')
        if not provider.get('enabled', True) or kind in (None, 'freellmapi', 'custom', 'compat') or (kind, provider.get('base_url')) in seen:
            continue
        seen.add((kind, provider.get('base_url')))
        label = KIND_LABELS.get(kind, kind).split(' (')[0]
        try:
            result = discover_fn({'name': provider['name'], 'provider': kind, 'base_url': provider['base_url'], 'protocol': provider.get('protocol', 'openai')}, config)
            models = result.get('models') if isinstance(result, dict) else None
            discovered.append({'connection': provider['name'], 'provider': label, 'ok': isinstance(models, list), 'models': [m for m in models or [] if isinstance(m, str)][:300],
                               'message': '' if isinstance(models, list) else 'Catálogo no disponible.'})
        except Exception as exc:  # a catalog that fails must not hide the others; the reason is shown, never a stack trace
            discovered.append({'connection': provider['name'], 'provider': label, 'ok': False, 'models': [], 'message': str(exc)[:200] or 'Catálogo no disponible.'})
    result = build(rows, market=market if market.get('models') else None, discovered=discovered, ollama=ollama, connections=connections, refreshed=True, clock=clock)
    for catalog in discovered:
        result['sources'].append({'name': 'Catálogo de ' + catalog['connection'], 'state': 'ok' if catalog['ok'] else 'unavailable',
                                  'message': f"{len(catalog['models'])} modelo(s) en la cuenta." if catalog['ok'] else catalog['message']})
    return result


# ---------------------------------------------------------------------------
# Unified intelligence ranking: separate connection, availability, declared
# and verified capabilities, measured performance, Model Arena quality, cost
# and recommendations per task. It never invents a score or a benchmark.
# ---------------------------------------------------------------------------

RANKING_CATEGORIES = (
    ('conversation', 'Mejor para conversación', ('chat',), ()),
    ('programming', 'Mejor para programación', ('code',), ()),
    ('computer_use', 'Mejor para Computer Use', ('vision', 'tools'), ()),
    ('vision', 'Mejor para visión', ('vision',), ()),
    ('magic_pen', 'Mejor para Magic Pen', ('vision', 'scene_3d'), ()),
    ('planning', 'Mejor para planificación', ('plan',), ()),
    ('fast', 'Mejor para tareas rápidas', (), ()),
    ('quality_cost', 'Mejor relación calidad/coste', (), ()),
    ('live', 'Mínimo recomendado para LIVE', ('chat',), ()),
)
MAX_RANKING_ENTRIES = 60


def _load_arena_evidence(path: Optional[Path] = None) -> Dict[str, Any]:
    candidates = []
    if path:
        candidates.append(Path(path))
    env_path = os.environ.get('AXX_MODEL_ARENA_EVIDENCE', '').strip()
    if env_path:
        candidates.append(Path(env_path))
    candidates.append(Path(__file__).resolve().parent / 'data' / 'model_arena_evidence.json')
    candidates.append(Path(__file__).resolve().parent.parent.parent / 'build' / 'model-arena' / 'v2-evidence-summary.json')
    for candidate in candidates:
        try:
            if candidate.is_file():
                data = json.loads(candidate.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    return {'available': True, 'path': str(candidate), **data}
        except (OSError, ValueError):
            continue
    return {'available': False, 'models': {}, 'note': 'Sin evidencia Model Arena empaquetada; no se inventan puntuaciones.'}


def _read_router_performance(state_path: Optional[str | Path]) -> Dict[str, Any]:
    if not state_path:
        return {}
    try:
        db = sqlite3.connect(f'file:{Path(state_path).as_posix()}?mode=ro', uri=True, timeout=2.0)
        db.row_factory = sqlite3.Row
    except Exception:
        return {}
    result: Dict[str, Any] = {}
    try:
        rows = db.execute(
            'SELECT profile_id, task, success, elapsed_ms FROM inference_attempt_window '
            'ORDER BY at DESC LIMIT 400').fetchall()
        grouped: Dict[str, List[sqlite3.Row]] = {}
        for row in rows:
            grouped.setdefault(str(row['profile_id']), []).append(row)
        for key, values in grouped.items():
            latencies = [float(v['elapsed_ms']) for v in values if v['elapsed_ms'] is not None]
            successes = sum(1 for v in values if v['success'])
            result[key] = {
                'samples': len(values), 'successes': successes,
                'success_rate': round(successes / len(values), 4) if values else None,
                'avg_ms': round(statistics.fmean(latencies), 1) if latencies else None,
                'p50_ms': round(statistics.median(latencies), 1) if latencies else None,
                'sources': ['router_attempt_window'],
                'measured': True,
            }
        for row in db.execute('SELECT name, successes, failures, latency_ms, last_status FROM metrics').fetchall():
            total = int(row['successes'] or 0) + int(row['failures'] or 0)
            result.setdefault('metrics:' + str(row['name']), {
                'samples': total,
                'success_rate': round(int(row['successes']) / total, 4) if total else None,
                'avg_ms': round(float(row['latency_ms']) / total, 1) if total and row['latency_ms'] is not None else None,
                'last_status': row['last_status'],
                'sources': ['router_metrics'], 'measured': total > 0,
            })
    except Exception:
        pass
    finally:
        db.close()
    return result


def _arena_match(arena: Dict[str, Any], model: str) -> Optional[Dict[str, Any]]:
    models = (arena or {}).get('models') or {}
    if not isinstance(models, dict):
        return None
    if model in models:
        return models[model]
    target = norm(model)
    for key, value in models.items():
        if norm(key) == target or target.startswith(norm(key)) or norm(key).startswith(target):
            return value
    return None


def _declared_capabilities(provider: Dict[str, Any]) -> Dict[str, Any]:
    caps = list(provider.get('capabilities') or [])
    tasks = list(provider.get('tasks') or [])
    return {
        'input_modalities': caps,
        'tasks': tasks or ['*'],
        'text': 'text' in caps,
        'vision': 'vision' in caps,
        'tools': 'tools' in caps,
        'source': 'provider_configuration',
    }


def intelligence_ranking(config: Dict[str, Any], capabilities: Optional[Dict[str, Any]] = None, *,
                         provider_status: Optional[Dict[str, Any]] = None,
                         state_path: Optional[str | Path] = None,
                         arena_evidence: Optional[Path] = None) -> Dict[str, Any]:
    """Full task-oriented ranking with explicit declared-vs-measured evidence.

    Fields unavailable on this machine stay null with a reason; no value is
    derived from a model name or reputation.
    """
    from backend.inference.router import profile_id
    config = config or {}
    providers = [p for p in config.get('providers', []) if isinstance(p, dict)]
    caps_rows = []
    for key in ('vision', 'text_geometry', 'codex_vision'):
        caps_rows.extend((capabilities or {}).get(key) or [])
    verified_map = {(row.get('name'), row.get('model')): row.get('aptitude') or {} for row in caps_rows if isinstance(row, dict)}
    status_map = {p.get('name'): p for p in (provider_status or {}).get('providers', []) if isinstance(p, dict)}
    performance = _read_router_performance(state_path)
    arena = _load_arena_evidence(arena_evidence)
    entries: List[Dict[str, Any]] = []
    seen_names: set[str] = set()
    now = int(time.time())
    for provider in providers:
        if provider.get('candidate_only') is True or provider.get('kind') == 'freellmapi':
            # Internal keyless gateway candidates are not user-facing models;
            # keeping them out avoids recommending anonymous proxy routes as
            # "best" for a responsibility.
            continue
        name, model = str(provider.get('name') or ''), str(provider.get('model') or '')
        if not name or not model:
            continue
        seen_names.add(norm(model))
        status = status_map.get(name, {})
        declared = _declared_capabilities(provider)
        aptitude = verified_map.get((name, model), {})
        verified = {k: v for k, v in aptitude.items() if v in ('verificado', 'no_soportado')}
        profile = profile_id(provider)
        perf = performance.get(profile) or performance.get('metrics:' + name)
        arena_row = _arena_match(arena, model)
        cost = {
            'free_confirmed': provider.get('free_confirmed') is True,
            'billing_allowed': provider.get('billing_allowed') is True,
            'cost_evidence': provider.get('cost_evidence', 'unknown'),
            'route_kind': provider.get('route_kind', 'unknown'),
            'usd_per_mtok_in': None, 'usd_per_mtok_out': None,
            'note': 'Sin facturación por tokens verificada; solo autorización y evidencia de coste de la conexión.',
        }
        state = status.get('state') or ('disabled' if provider.get('enabled') is not True else
                                        'ready_locally' if provider.get('free_confirmed') or provider.get('billing_allowed') else 'free_not_confirmed')
        connection = {
            'configured': True, 'enabled': provider.get('enabled') is True,
            'kind': provider.get('kind'), 'base_url': provider.get('base_url'),
            'has_key': bool(status.get('has_key')) if 'has_key' in status else None,
            'credential_required': provider.get('auth_optional') is not True and provider.get('kind') != 'ollama',
        }
        availability = {
            'state': state,
            'ready': state in ('ready_locally', 'ready'),
            'cooldown_s': status.get('cooldown_remaining'),
            'attempts_today': status.get('attempts_today'),
            'daily_limit': status.get('daily_attempt_limit'),
            'model_loaded': status.get('model_loaded'),
            'source': 'router_status' if status else 'provider_configuration',
        }
        entries.append({
            'provider': name, 'model': model, 'kind': provider.get('kind'),
            'connection': connection, 'availability': availability,
            'declared_capabilities': declared,
            'verified_capabilities': {
                'values': verified, 'has_verified': bool(verified),
                'source': 'capability_table' if verified else None,
                'note': ('Capacidades declaradas, no verificadas.' if not verified else
                         'Solo los valores verificado/no_soportado son mediciones reales.'),
            },
            'performance': perf or {'samples': 0, 'success_rate': None, 'avg_ms': None,
                                    'sources': [], 'measured': False,
                                    'note': 'Sin intentos medidos para esta conexión en la ventana local.'},
            'quality': ({'available': True, **arena_row} if isinstance(arena_row, dict) else {
                'available': False, 'measured': False,
                'note': 'Sin evidencia Model Arena para este modelo.'}),
            'cost': cost,
            'recommendations': {},
        })
    # Include models with Model Arena evidence that are not configured yet.
    if arena.get('available') and isinstance(arena.get('models'), dict):
        for model, row in arena['models'].items():
            if len(entries) >= MAX_RANKING_ENTRIES or norm(model) in seen_names:
                continue
            entries.append({
                'provider': None, 'model': model, 'kind': None,
                'connection': {'configured': False, 'enabled': False, 'kind': None, 'has_key': None,
                               'credential_required': None},
                'availability': {'state': 'not_configured', 'ready': False, 'source': 'model_arena_evidence'},
                'declared_capabilities': {'input_modalities': [], 'tasks': [], 'text': None, 'vision': None,
                                          'tools': None, 'source': None},
                'verified_capabilities': {'values': {}, 'has_verified': False, 'source': None,
                                          'note': 'Sin conexión configurada para verificar capacidades.'},
                'performance': {'samples': 0, 'success_rate': None, 'avg_ms': None, 'sources': [], 'measured': False,
                                'note': 'Sin intentos locales para este modelo.'},
                'quality': {'available': True, **row},
                'cost': {'free_confirmed': False, 'billing_allowed': False, 'cost_evidence': 'unknown',
                         'route_kind': 'unknown', 'usd_per_mtok_in': None, 'usd_per_mtok_out': None,
                         'note': 'Modelo sin conexión configurada.'},
                'recommendations': {},
            })
    entries = sorted(entries, key=lambda e: (
        0 if e['availability']['ready'] else 1 if e['connection']['configured'] else 2,
        -(e['quality'].get('score') or 0) if isinstance(e['quality'], dict) else 0,
        e['provider'] or '', e['model']))[:MAX_RANKING_ENTRIES]

    def _task_declared(entry: Dict[str, Any], task: str) -> bool:
        tasks = entry['declared_capabilities'].get('tasks') or []
        return task in tasks or '*' in tasks or (not tasks and entry['declared_capabilities'].get('text'))

    def _category_rank(entry: Dict[str, Any], category: str) -> Dict[str, Any]:
        declared = entry['declared_capabilities']
        verified = entry['verified_capabilities'].get('values') or {}
        arena_row = entry['quality'] if entry['quality'].get('available') else None
        perf = entry['performance']
        reasons: List[str] = []
        evidence: List[str] = []
        eligible = bool(entry['connection']['configured'] and entry['availability']['ready'])
        score = 0.0
        if category == 'conversation':
            ok = _task_declared(entry, 'chat')
            score += 1.0 if ok else 0.0
            reasons.append('tarea chat declarada' if ok else 'chat no declarado')
        elif category == 'programming':
            ok = _task_declared(entry, 'code')
            score += 1.0 if ok else 0.0
            reasons.append('tarea code declarada' if ok else 'code no declarado')
        elif category == 'computer_use':
            ok = bool(declared.get('tools') and (declared.get('vision') or verified.get('vision') == 'verificado'))
            score += 1.0 if declared.get('tools') else 0.0
            score += 1.0 if (declared.get('vision') or verified.get('vision') == 'verificado') else 0.0
            reasons.append('herramientas y visión declaradas' if ok else 'faltan herramientas o visión declaradas')
        elif category == 'vision':
            ok = bool(declared.get('vision') or verified.get('vision') == 'verificado')
            score += 1.0 if ok else 0.0
            reasons.append('visión declarada' if declared.get('vision') else
                           'visión verificada' if verified.get('vision') == 'verificado' else 'visión no declarada')
        elif category == 'magic_pen':
            ok = bool(declared.get('vision') or verified.get('vision') in ('verificado', 'no_soportado'))
            if verified.get('scene_3d') == 'verificado':
                score += 2.0; reasons.append('3D verificado en este equipo'); evidence.append('capability_table')
            elif verified.get('scene_3d') == 'no_soportado':
                score -= 2.0; reasons.append('3D no soportado en prueba real')
            elif verified.get('diagram_2d') == 'verificado':
                score += 0.5; reasons.append('diagrama 2D verificado')
            elif declared.get('vision'):
                score += 0.2; reasons.append('visión declarada (sin prueba 3D)')
            evidence.append('provider_declaration') if declared.get('vision') else None
        elif category == 'planning':
            ok = _task_declared(entry, 'plan') or _task_declared(entry, 'chat')
            score += 1.0 if ok else 0.0
            reasons.append('tarea plan/chat declarada' if ok else 'planificación no declarada')
        elif category == 'fast':
            ok = bool(entry['availability']['ready'])
            if perf.get('avg_ms') is not None:
                score += max(0.0, 3000.0 - float(perf['avg_ms'])) / 1000.0
                reasons.append(f"latencia media medida {perf['avg_ms']} ms ({perf.get('samples', 0)} muestras)")
                evidence.append('router_attempt_window')
            elif entry['availability'].get('state') == 'ready_locally' and declared.get('task_priority') is None:
                score += 0.1
                reasons.append('conexión lista; sin latencia medida')
            if entry['kind'] == 'ollama':
                score += 0.2; reasons.append('modelo local directo')
        elif category == 'live':
            # The lightest model that already answers well: conversational, fast when measured, tools a plus.
            ok = _task_declared(entry, 'chat')
            if not ok:
                reasons.append('chat no declarado')
            if perf.get('avg_ms') is not None:
                score += max(0.0, 3000.0 - float(perf['avg_ms'])) / 1000.0
                reasons.append(f"latencia media medida {perf['avg_ms']} ms ({perf.get('samples', 0)} muestras)")
                evidence.append('router_attempt_window')
            if declared.get('tools'):
                score += 1.0; reasons.append('herramientas declaradas')
            if entry['cost'].get('free_confirmed') or entry['kind'] == 'ollama':
                score += 0.5; reasons.append('gratuito o local')
        elif category == 'quality_cost':
            ok = bool(entry['availability']['ready'])
            if arena_row:
                rate = arena_row.get('success_rate')
                if isinstance(rate, (int, float)):
                    score += float(rate) * 3.0
                    reasons.append(f"Model Arena V2 {arena_row.get('passed')}/{arena_row.get('total')} tareas superadas")
                    evidence.append('model_arena_v2')
                if arena_row.get('security_gate') == 'PASS':
                    score += 0.5; reasons.append('security gate PASS')
                elif arena_row.get('security_gate') == 'FAIL':
                    score -= 1.0; reasons.append('security gate FAIL')
            if entry['cost'].get('free_confirmed') or entry['kind'] == 'ollama':
                score += 1.5; reasons.append('coste gratuito/local confirmado'); evidence.append('provider_configuration')
            elif entry['cost'].get('billing_allowed'):
                score += 0.5; reasons.append('cuota autorizada por el propietario')
        # Measured performance bonus when available and success is strong.
        if perf.get('success_rate') is not None and perf.get('samples', 0) >= 3:
            score += float(perf['success_rate']) * 0.5
            if 'router_attempt_window' not in evidence:
                evidence.append('router_attempt_window')
        if not entry['connection']['configured']:
            eligible = False
            reasons.append('sin conexión configurada')
        elif not entry['availability']['ready']:
            reasons.append(f"disponibilidad: {entry['availability']['state']}")
        if not reasons:
            reasons.append('sin evidencia suficiente')
        return {'eligible': bool(eligible and ok), 'score': round(score, 3),
                'reason': '; '.join(reasons), 'evidence': list(dict.fromkeys(evidence)),
                'evidence_kind': 'measured' if any(e in ('router_attempt_window', 'model_arena_v2', 'capability_table')
                                                    for e in evidence) else 'declared'}

    for category, _label, _req, _ in RANKING_CATEGORIES:
        for entry in entries:
            entry['recommendations'][category] = _category_rank(entry, category)
    categories = []
    for category, label, _req, _ in RANKING_CATEGORIES:
        ranked = sorted(
            [{'provider': e['provider'], 'model': e['model'], **e['recommendations'][category]}
             for e in entries if e['connection']['configured']],
            key=lambda r: (0 if r['eligible'] else 1, -r['score'], r['model']))
        best = ranked[0] if ranked and ranked[0]['eligible'] else None
        categories.append({
            'id': category, 'label': label,
            'best': best,
            'options': [r for r in ranked if r['eligible']][:3],
            'note': ('Sin candidato con evidencia declarada/medida suficiente.' if best is None else
                     'Recomendación basada en la evidencia indicada; no es un benchmark universal.'),
        })
    return {
        'generated_at': now,
        'schema_version': '2.0',
        'dimensions': ['connection', 'availability', 'declared_capabilities', 'verified_capabilities',
                       'performance', 'quality', 'cost', 'recommendations'],
        'categories': categories,
        'entries': entries,
        'evidence_sources': {
            'model_arena': {'available': bool(arena.get('available')), 'path': arena.get('path'),
                            'note': arena.get('note')},
            'router_performance': {'available': bool(performance),
                                   'source': 'state.db inference_attempt_window / metrics'},
            'capability_table': {'available': bool(verified_map),
                                 'source': 'provider_capabilities.json'},
            'provider_configuration': {'connections': len(providers)},
        },
        'note': ('Separa conexión, disponibilidad, capacidades declaradas y verificadas, rendimiento medido, '
                 'calidad Model Arena V2 y coste. Una capacidad declarada no es una prueba; los campos sin '
                 'medición permanecen nulos.'),
    }
