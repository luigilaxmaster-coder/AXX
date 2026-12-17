"""Read-only widget board for the phone: allowlisted projections of PC state.

Every field is rebuilt from scratch, so nothing the desktop services return (reasons with
paths, usernames, URLs, owner ids, tokens) can reach the phone or its home-screen widgets.
The board never starts a model run and never grants a permission; it only reuses the
subscription and Telegram status routes the Notch already consumes.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import math
import threading
import time
from urllib.parse import quote

PROVIDERS = ('claude', 'codex', 'antigravity')
# One colour per coding agent. 1.AXX/scripts/notch/notch.css and mobile/css/widgets.css mirror
# these values; backend/mobile/tests/test_widgets.py fails when they drift apart.
PROVIDER_STYLE = {
    'claude': {'name': 'Claude Code', 'color': '#D97757'},
    'codex': {'name': 'Codex', 'color': '#10A37F'},
    'antigravity': {'name': 'Antigravity', 'color': '#4285F4'},
}
CONNECTIONS = {'connected', 'reachable', 'reported', 'disconnected', 'unknown'}
KNOWN_LABELS = {'gemini-5h': 'Gemini · 5 horas', 'gemini-weekly': 'Gemini · semanal',
                '3p-5h': 'Claude y GPT · 5 horas', '3p-weekly': 'Claude y GPT · semanal'}
CACHE_SECONDS = 10.0       # the phone may poll faster than the 30 s provider cache can change
REFRESH_SECONDS = 90.0     # bound external refresh even when several widgets request it
PROVIDER_DEADLINE = 8.0    # one slow CLI must not hold a phone request slot


def _number(value, low, high):
    return value if type(value) in (int, float) and math.isfinite(value) and low <= value <= high else None


def _text(value, limit, charset=None):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not 0 < len(value) <= limit or not value.isprintable():
        return None
    return value if charset is None or all(c.isalnum() or c in charset for c in value) else None


def window_label(raw):
    known = KNOWN_LABELS.get(raw.get('label'))
    if known:
        return known
    minutes = raw.get('window_minutes')
    if minutes == 300:
        return '5 horas'
    if minutes == 10080:
        return 'Semanal'
    return _text(raw.get('label'), 40) or 'Cuota del proveedor'


def project_window(raw):
    if not isinstance(raw, dict):
        return None
    percent = _number(raw.get('remaining_percent'), 0, 100)
    amount = _number(raw.get('remaining_amount'), 0, 10 ** 15)
    if percent is None and amount is None:
        return None
    return {'label': window_label(raw), 'remaining_percent': percent, 'remaining_amount': amount,
            'resets_at': _number(raw.get('resets_at'), 1, 10 ** 11),
            'expired': raw.get('expired') is True, 'disabled': raw.get('disabled') is True}


def project_agent(provider, raw, *, stale=False):
    """`raw` is a /axx-api/connect/subscriptions answer, or None when it could not be read."""
    style = PROVIDER_STYLE[provider]
    valid = isinstance(raw, dict) and raw.get('provider') == provider and 'error' not in raw
    raw = raw if valid else {}
    connection = raw.get('connection') if raw.get('connection') in CONNECTIONS else 'unknown'
    windows = [w for w in (project_window(item) for item in (raw.get('windows') or [])[:8]) if w]
    return {'provider': provider, 'name': style['name'], 'color': style['color'],
            'plan': _text(raw.get('plan'), 60, ' ._+-'), 'connection': connection,
            'checked_at': _number(raw.get('quota_checked_at') or raw.get('checked_at'), 1, 10 ** 11),
            'stale': bool(stale or not valid or raw.get('stale') is True),
            'available': bool(windows), 'windows': windows}


def project_telegram(raw, service=None):
    """`raw` is the desktop management status (account/bot); `service` is the channel's own status (worker, admitted messages)."""
    if not isinstance(raw, dict) or raw.get('state') == 'unavailable' or 'error' in raw:
        return {'state': 'unavailable', 'account_enabled': False, 'bot_enabled': False, 'worker_running': False, 'messages_admitted': False}
    account, bot = raw.get('account'), raw.get('bot')
    account_on = isinstance(account, dict) and account.get('enabled') is True
    bot_on = isinstance(bot, dict) and bot.get('enabled') is True
    configured = (isinstance(account, dict) and account.get('configured') is True) or (isinstance(bot, dict) and bot.get('configured') is True)
    service = service if isinstance(service, dict) else {}
    return {'state': 'on' if account_on or bot_on else 'off' if configured else 'not_configured',
            'account_enabled': account_on, 'bot_enabled': bot_on,
            'worker_running': service.get('worker_running') is True, 'messages_admitted': service.get('messages') == 'admitted'}


def project_provider_usage(raw):
    """Expose only numeric, budgeted-router aggregates; never account credentials."""
    details = raw.get('details') if isinstance(raw, dict) else None
    budget = details.get('inference_budgets') if isinstance(details, dict) else None
    if not isinstance(details, dict):
        return {'state': 'unavailable', 'account_balance': None}
    if not isinstance(budget, dict):
        return {'state': 'not_configured', 'account_balance': None}
    source = budget.get('provider_usage')
    if not isinstance(source, dict) or source.get('state') != 'available' or not isinstance(source.get('windows'), dict):
        return {'state': 'unavailable', 'account_balance': None}
    windows = {}
    for period in ('day', 'week', 'month'):
        window = source['windows'].get(period)
        if not isinstance(window, dict) or not isinstance(window.get('providers'), list):
            return {'state': 'unavailable', 'account_balance': None}
        providers = []
        for row in window['providers'][:64]:
            if not isinstance(row, dict):
                continue
            provider = _text(row.get('provider'), 80, ' ._+-')
            numeric = {key: _number(row.get(key), 0, 10 ** 15) for key in
                       ('requests', 'settled_requests', 'released_requests', 'estimated_cost_usd',
                        'held_or_uncertain_usd', 'reported_input_tokens', 'reported_output_tokens', 'last_request_at_ms')}
            if provider is None or any(value is None for value in numeric.values()):
                continue
            providers.append({'provider': provider, **numeric})
        windows[period] = {'providers': providers, 'truncated': window.get('truncated') is True}
    return {'state': 'available', 'coverage': 'budgeted_inference_router_only',
            'cost_basis': 'configured_rates_not_provider_invoice', 'account_balance': None,
            'time_basis': 'rolling_utc_request_creation',
            'generated_at_ms': _number(source.get('generated_at_ms'), 1, 10 ** 15), 'windows': windows}


def project_omnis(raw):
    """Allowlisted summary of OMNIS / Evolution runtime from /axx-api/status."""
    details = raw.get('details') if isinstance(raw, dict) else None
    if not isinstance(details, dict):
        return {'state': 'unavailable'}
    evo = details.get('evolution') if isinstance(details.get('evolution'), dict) else {}
    budget = details.get('inference_budgets') if isinstance(details.get('inference_budgets'), dict) else {}
    profile = _text(budget.get('profile') or details.get('budget_profile'), 32)
    active_missions = _number(evo.get('active_missions'), 0, 1000)
    if active_missions is None:
        active_missions = 0
    supervisor = evo.get('supervisor_running') is True or details.get('supervisor_running') is True
    autopilot = evo.get('autopilot_resident') is True or evo.get('autopilot_active') is True
    return {
        'state': 'available',
        'supervisor': supervisor,
        'autopilot': autopilot,
        'active_missions': int(active_missions),
        'profile': profile or 'ahorro',
    }


MEDIA_TTL = 30.0  # the PC republishes every few seconds; silence means the Notch is closed or offline


MEDIA_EXTRA = {'artist', 'album', 'duration', 'position', 'rate', 'advancing', 'lyrics'}


def checked_media(body):
    """Host-only input from the desktop. Title, app and flags always; optional artist, album, duration and playback position only to
    look up synchronized lyrics, and only while the owner's Notch lyrics switch is on (`lyrics`). Anything else is rejected."""
    if not isinstance(body, dict) or set(body) - {'title', 'app', 'playing', 'hidden'} - MEDIA_EXTRA or type(body.get('playing')) is not bool \
            or type(body.get('hidden', False)) is not bool:
        raise ValueError('Invalid media state')
    title, app = body.get('title'), body.get('app')
    if (title is not None and _text(title, 120) is None) or (app is not None and _text(app, 80) is None):
        raise ValueError('Invalid media text')
    for key in ('artist', 'album'):
        if body.get(key) is not None and _text(body[key], 300) is None:
            raise ValueError('Invalid media text')
    for key, high in (('duration', 3600), ('position', 3600), ('rate', 8)):
        if body.get(key) is not None and _number(body[key], 0, high) is None:
            raise ValueError('Invalid media timeline')
    if any(body.get(key) is not None and type(body[key]) is not bool for key in ('advancing', 'lyrics')):
        raise ValueError('Invalid media flag')
    hidden = body.get('hidden', False)
    clean = lambda value: None if hidden or value is None else value.strip()
    return {'title': clean(title), 'app': clean(app), 'playing': body['playing'], 'hidden': hidden,
            'artist': clean(body.get('artist')), 'album': clean(body.get('album')),
            'duration': None if hidden else body.get('duration'), 'position': None if hidden else body.get('position'),
            'rate': 1.0 if hidden or body.get('rate') is None else float(body['rate']), 'advancing': False if hidden else body.get('advancing') is not False,
            'lyrics': False if hidden else body.get('lyrics') is True}


def project_media(stored, received_at, now):
    if not stored or now - received_at > MEDIA_TTL:
        return {'state': 'unavailable', 'title': None, 'app': None, 'updated_at': None}
    state = 'hidden' if stored['hidden'] else 'idle' if stored['title'] is None else 'playing' if stored['playing'] else 'paused'
    return {'state': state, 'title': stored['title'], 'app': stored['app'], 'updated_at': received_at}


WIDGET_META = {
    'ollama': {'title': 'Ollama Cloud', 'color': '#7C6CF2'},
    'spaces': {'title': 'Spaces', 'color': '#5FB8FF'},
    'acts': {'title': 'Acts', 'color': '#B68CFF'},
    'assistance': {'title': 'Asistencia', 'color': '#57D6A0'},
}
SPACE_TYPES = {'LIGHT': 'Espacio ligero', 'BROWSER': 'Navegador aislado', 'WINDOW': 'Ventana de aplicación',
               'DESKTOP': 'Escritorio local', 'REMOTE': 'Escritorio remoto', 'TEAM': 'Equipo de Acts'}
SPACE_STATES = {'READY': 'Listo', 'PAUSED': 'En pausa', 'SUSPENDED': 'Suspendido', 'ARCHIVED': 'Archivado'}


def _metric(value, limit=10 ** 15):
    return _number(value, 0, limit)


def project_ollama(raw):
    """Allowlisted official balance/usage summary for phone and Android widgets."""
    if not isinstance(raw, dict):
        return {'state': 'unavailable', 'connection': 'unknown', 'balance': None}
    connection = raw.get('connection') if isinstance(raw.get('connection'), dict) else {}
    state = _text(connection.get('state'), 40, '_.-') or 'unknown'
    plan = raw.get('plan') if isinstance(raw.get('plan'), dict) else {}
    balance_raw = raw.get('balance') if isinstance(raw.get('balance'), dict) else {}
    included = balance_raw.get('included') if isinstance(balance_raw.get('included'), dict) else None
    legacy = balance_raw.get('legacy_limits') if isinstance(balance_raw.get('legacy_limits'), dict) else None
    purchased = balance_raw.get('purchased') if isinstance(balance_raw.get('purchased'), dict) else {}
    balance = None
    if balance_raw:
        modality = _text(balance_raw.get('modality'), 24, '_.-') or 'unknown'
        balance = {'modality': modality,
                   'included_balance_usd': _metric((included or {}).get('balance_usd')),
                   'included_allowance_usd': _metric((included or {}).get('allowance_usd')),
                   'period_from': _text((included or {}).get('period_from'), 40, 'TZ:.-+'),
                   'period_until': _text((included or {}).get('period_until'), 40, 'TZ:.-+'),
                   'purchased_balance_usd': _metric(purchased.get('balance_usd')),
                   'legacy': None}
        if legacy:
            balance['legacy'] = {
                key: ({'remaining_percent': _number((legacy.get(key) or {}).get('remaining_percent'), 0, 100),
                       'resets_at': _text((legacy.get(key) or {}).get('resets_at'), 40, 'TZ:.-+')}
                      if isinstance(legacy.get(key), dict) else None)
                for key in ('session', 'weekly')}
    usage = {}
    for window in ('24h', '7d', '30d'):
        row = (raw.get('usage') or {}).get(window) if isinstance(raw.get('usage'), dict) else None
        totals = row.get('totals') if isinstance(row, dict) and isinstance(row.get('totals'), dict) else None
        if totals:
            usage[window] = {'request_count': _metric(totals.get('request_count')),
                             'usage_usd': _metric(totals.get('usage_usd')),
                             'input_tokens': _metric(totals.get('input_tokens')),
                             'cached_input_tokens': _metric(totals.get('cached_input_tokens')),
                             'output_tokens': _metric(totals.get('output_tokens'))}
    groups = []
    model_usage = raw.get('model_usage') if isinstance(raw.get('model_usage'), dict) else {}
    model_totals = model_usage.get('totals') if isinstance(model_usage.get('totals'), dict) else {}
    for row in (model_totals.get('groups') or [])[:8]:
        if not isinstance(row, dict):
            continue
        model = _text(row.get('model'), 120, ' ._+-:/')
        if model:
            groups.append({'model': model, 'request_count': _metric(row.get('request_count')),
                           'usage_usd': _metric(row.get('usage_usd'))})
    recorded = raw.get('axx_recorded') if isinstance(raw.get('axx_recorded'), dict) else {}
    ledger = recorded.get('ledger') if isinstance(recorded.get('ledger'), dict) else None
    ledger_clean = {key: _metric((ledger or {}).get(key)) for key in
                    ('limit_usd', 'spent_usd', 'remaining_usd', 'daily_usd', 'weekly_usd', 'monthly_usd', 'calls')} \
        if isinstance(ledger, dict) else None
    sync = raw.get('sync') if isinstance(raw.get('sync'), dict) else {}
    error = sync.get('error') if isinstance(sync.get('error'), dict) else None
    return {
        'state': 'available' if connection.get('state') == 'CONNECTED' else state,
        'connection': state,
        'plan': {'name': _text(plan.get('name'), 60, ' _.+-'), 'source': _text(plan.get('source'), 40, '_.-') or 'unavailable'},
        'active_provider': _text(connection.get('active_provider'), 80, ' ._+-'),
        'active_model': _text(connection.get('active_model'), 120, ' ._+-:/'),
        'balance': balance, 'usage': usage, 'top_models': groups,
        'axx_recorded': {'estimate': True, 'ledger': ledger_clean,
                         'note': 'Registrado por AXX; no es saldo ni factura oficial.'} if ledger_clean else None,
        'external': {'available': False, 'usage_usd': None},
        'sync': {'updated_at': _metric(sync.get('updated_at'), 10 ** 11),
                 'stale': sync.get('stale') is True, 'cached': sync.get('cached') is True,
                 'age_seconds': _metric(sync.get('age_seconds'), 10 ** 7),
                 'error_code': _text(error.get('code'), 60, '_.-') if error else None},
        'profile_count': _number(connection.get('profile_count', len(connection.get('profiles') or [])), 0, 64) or 0,
    }


def project_spaces(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get('spaces'), list):
        return {'state': 'unavailable', 'spaces': [], 'counts': {'total': 0, 'ready': 0, 'paused': 0, 'archived': 0}}
    spaces = []
    for row in raw['spaces'][:64]:
        if not isinstance(row, dict):
            continue
        space_id = _text(row.get('space_id'), 64, '0123456789abcdef')
        name = _text(row.get('display_name'), 80, ' ._+-:/()[]·')
        if not space_id or not name:
            continue
        space_type = _text(row.get('space_type'), 16, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ_') or 'LIGHT'
        lifecycle = _text(row.get('lifecycle_state'), 16, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ_') or 'READY'
        active = row.get('active_missions') if isinstance(row.get('active_missions'), list) else []
        active_ids = [text for text in (_text(item, 160, 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-:.') for item in active[:8]) if text]
        spaces.append({'space_id': space_id, 'display_name': name, 'space_type': space_type,
                       'type_label': SPACE_TYPES.get(space_type, 'Espacio'),
                       'lifecycle_state': lifecycle, 'state_label': SPACE_STATES.get(lifecycle, lifecycle),
                       'owner_act_id': _text(row.get('owner_act_id'), 32, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ_-'),
                       'revision': _number(row.get('revision'), 0, 10 ** 9) or 0,
                       'last_activity': _metric(row.get('last_activity'), 10 ** 11),
                       'active_missions': len(active[:32]), 'active_mission_ids': active_ids})
    counts = {'total': len(spaces),
              'ready': sum(1 for s in spaces if s['lifecycle_state'] == 'READY'),
              'paused': sum(1 for s in spaces if s['lifecycle_state'] in ('PAUSED', 'SUSPENDED')),
              'archived': sum(1 for s in spaces if s['lifecycle_state'] == 'ARCHIVED'),
              'active_missions': sum(s['active_missions'] for s in spaces)}
    return {'state': 'available', 'spaces': spaces, 'counts': counts}


def project_acts(profiles_raw, governor_raw, spaces_raw):
    profiles = profiles_raw.get('profiles') if isinstance(profiles_raw, dict) else None
    if not isinstance(profiles, list):
        return {'state': 'unavailable', 'acts': []}
    governor = governor_raw if isinstance(governor_raw, dict) else {}
    active_by_act = governor.get('active_by_act') if isinstance(governor.get('active_by_act'), dict) else {}
    owner_spaces = {}
    if isinstance(spaces_raw, dict) and isinstance(spaces_raw.get('spaces'), list):
        for row in spaces_raw['spaces']:
            if isinstance(row, dict) and isinstance(row.get('owner_act_id'), str):
                owner_spaces[row['owner_act_id']] = owner_spaces.get(row['owner_act_id'], 0) + 1
    acts = []
    for profile in profiles[:48]:
        if not isinstance(profile, dict):
            continue
        name = _text(profile.get('name'), 60, ' ._+-:/()[]')
        act_id = _text(profile.get('agent_id'), 80, 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-')
        if not name or not act_id:
            continue
        intelligence = profile.get('intelligence') if isinstance(profile.get('intelligence'), dict) else {}
        active = active_by_act.get(act_id)
        if active is None:
            active = active_by_act.get('syndicate-' + act_id.casefold(), 0)
        acts.append({'act_id': act_id, 'name': name,
                     'role': _text(profile.get('role'), 60, ' ._+-:/()[]'),
                     'enabled': profile.get('enabled') is True,
                     'revision': _number(profile.get('revision'), 0, 10 ** 9) or 0,
                     'model': _text(intelligence.get('model_id'), 120, ' ._+-:/'),
                     'provider': _text(intelligence.get('provider_profile_ref'), 80, ' ._+-'),
                     'active_jobs': _number(active, 0, 1000) or 0,
                     'owned_spaces': owner_spaces.get(act_id, 0)})
    return {'state': 'available', 'acts': acts, 'total': len(acts),
            'enabled': sum(1 for a in acts if a['enabled']),
            'active_jobs': sum(a['active_jobs'] for a in acts),
            'governor_profile': _text(governor.get('profile'), 40, '_.-')}


def project_assistance(raw):
    if not isinstance(raw, dict):
        return {'state': 'unavailable', 'mode': 'conversation', 'active': False,
                'live_context': False, 'computer_use': False, 'paused': False}
    active = raw.get('active') is True
    paused = raw.get('paused') is True
    live = raw.get('live_context') if isinstance(raw.get('live_context'), dict) else {}
    computer = raw.get('computer_use') if isinstance(raw.get('computer_use'), dict) else {}
    return {'state': 'paused' if active and paused else 'active' if active else 'inactive',
            'mode': _text(raw.get('mode'), 24, 'abcdefghijklmnopqrstuvwxyz_') or 'conversation',
            'mode_label': _text(raw.get('mode_label'), 40, ' ._+-'),
            'active': active, 'paused': paused,
            'live_context': bool(active and not paused and live.get('active') is True),
            'computer_use': bool(active and not paused and computer.get('active') is True),
            'expires_in': _number(raw.get('expires_in'), 0, 86400)}


def catalog():
    """Widget types this PC can feed. New types are added here without touching old clients."""
    items = [{'id': 'agent:' + p, 'kind': 'agent', 'provider': p, 'title': PROVIDER_STYLE[p]['name'],
              'color': PROVIDER_STYLE[p]['color']} for p in PROVIDERS]
    items += [{'id': 'agents', 'kind': 'agents', 'title': 'Mis agentes'},
              {'id': 'music', 'kind': 'music', 'title': 'Música'},
              {'id': 'telegram', 'kind': 'telegram', 'title': 'Telegram'},
              {'id': 'approvals', 'kind': 'approvals', 'title': 'Aprobaciones'},
              {'id': 'pc', 'kind': 'pc', 'title': 'Mi PC'}]
    items += [{'id': kind, 'kind': kind, 'title': meta['title'], 'color': meta['color']}
              for kind, meta in WIDGET_META.items()]
    return items


class WidgetBoard:
    def __init__(self, desktop_call, pending_operations, pc_name, clock=time.time):
        self._call, self._pending, self._pc_name, self._clock = desktop_call, pending_operations, pc_name, clock
        self._lock = threading.Lock()
        self._last_agent = {}
        self._cached = None
        self._cached_at = 0.0
        self._refreshed_at = 0.0
        self._lyrics_cache = {}
        self._media = (None, 0.0)  # replaced as one tuple, so it never waits for a slow provider rebuild

    def set_media(self, body):
        self._media = (checked_media(body), self._clock())
        return {'updated': True}

    def _post(self, path, body):
        try:
            value = self._call('POST', path, body)
            return value if isinstance(value, dict) else None
        except Exception:
            return None

    def _query(self, path):
        try:
            value = self._call('GET', path, None)
            return value if isinstance(value, dict) else None
        except Exception:  # a backend failure keeps the last known value, marked stale
            return None

    def _agents(self, refresh):
        suffix = '&refresh=1' if refresh else ''
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(PROVIDERS), thread_name_prefix='axx-widgets')
        futures = {p: pool.submit(self._query, '/axx-api/connect/subscriptions?provider=' + quote(p) + suffix) for p in PROVIDERS}
        concurrent.futures.wait(futures.values(), timeout=PROVIDER_DEADLINE)
        pool.shutdown(wait=False, cancel_futures=True)
        agents = []
        for provider, future in futures.items():
            raw = future.result() if future.done() and not future.cancelled() else None
            row = project_agent(provider, raw)
            if row['stale'] and not row['windows'] and self._last_agent.get(provider):
                row = {**self._last_agent[provider], 'stale': True}  # keep the last real balance, labelled as older
            elif not row['stale']:
                self._last_agent[provider] = row
            agents.append(row)
        return agents

    LYRICS_STATES = ('synced', 'plain', 'missing', 'instrumental', 'metadata_required', 'unavailable', 'busy')

    def lyrics(self, device_id, have=None):
        """The synchronized lyric of what the Notch is playing, for the phone's lyrics widget. The PC does the lookup (the same bounded
        LRCLIB service and rules as the Notch); the phone only gets the lines when the owner's Notch lyrics switch is on, never under the
        privacy curtain, and never the unsynchronized full text. `have` (the track key the phone already holds) saves resending the lines."""
        now = self._clock()
        stored, received = self._media
        if not stored or now - received > MEDIA_TTL:
            return {'state': 'no_media'}
        if stored['hidden']:
            return {'state': 'hidden'}
        if not stored['lyrics']:
            return {'state': 'disabled'}
        title, artist = stored['title'], stored['artist']
        if not title or not artist:
            return {'state': 'metadata_required'}
        duration = stored['duration'] or 0
        key = hashlib.sha256(json.dumps([title, artist, stored['album'] or '', round(duration)], ensure_ascii=False).encode()).hexdigest()[:16]
        position = stored['position'] or 0
        if stored['playing'] and stored['advancing']:
            position += (now - received) * stored['rate']
        position = min(duration or 3600, max(0, position))
        head = {'track_key': key, 'title': title, 'artist': artist, 'duration': duration, 'position': round(position, 2),
                'playing': stored['playing'], 'advancing': stored['advancing'], 'rate': stored['rate']}
        if have == key and key in self._lyrics_cache:
            return {'state': 'same', **head}
        cached = self._lyrics_cache.get(key)
        if cached is None:
            raw = self._post('/axx-api/media/lyrics', {'title': title, 'artist': artist, 'album': stored['album'] or '', 'duration': duration})
            state = raw.get('state') if raw and raw.get('state') in self.LYRICS_STATES else 'unavailable'
            lines = []
            if state == 'synced':
                for row in (raw.get('lines') or [])[:1500]:
                    at = _number(row.get('at'), 0, 3600) if isinstance(row, dict) else None
                    text = row.get('text') if isinstance(row, dict) else None
                    if at is not None and isinstance(text, str) and len(text) <= 1500 and (not lines or at >= lines[-1]['at']):
                        lines.append({'at': at, 'text': text.strip()[:160]})
                if not lines:
                    state = 'missing'
            cached = {'state': state, 'lines': lines, 'retry_after': _number(raw.get('retry_after') if raw else None, 2, 3600) or 30}
            if state in ('synced', 'plain', 'instrumental', 'missing'):   # transient states ('busy', 'unavailable') are asked again
                self._lyrics_cache[key] = cached
                while len(self._lyrics_cache) > 8:
                    self._lyrics_cache.pop(next(iter(self._lyrics_cache)))
        return {'state': cached['state'], **head, 'lines': cached['lines'], 'retry_after': cached['retry_after']}

    def snapshot(self, device_id, refresh=False):
        now = self._clock()
        # A request that finds a rebuild in progress serves the previous board instead of queueing behind it.
        owner = self._lock.acquire(blocking=self._cached is None)
        try:
            if owner:
                refresh = refresh and now - self._refreshed_at >= REFRESH_SECONDS
                if self._cached is None or refresh or now - self._cached_at >= CACHE_SECONDS:
                    if refresh:
                        self._refreshed_at = now
                    status_raw = self._query('/axx-api/status')
                    ollama_raw = self._query('/axx-api/ollama/center' + ('?refresh=1' if refresh else ''))
                    spaces_raw = self._query('/axx-api/workspaces/v1/spaces')
                    profiles_raw = self._query('/axx-api/agents/v1/profiles')
                    governor_raw = self._query('/axx-api/agents/v1/governor/status')
                    conversations = self._query('/axx-api/chat/conversations')
                    items = conversations.get('conversations') if isinstance(conversations, dict) else conversations
                    permission_raw = {}
                    if isinstance(items, list) and items:
                        latest = max((c for c in items if isinstance(c, dict) and isinstance(c.get('id'), str)),
                                     key=lambda c: float(c.get('updated') or 0), default=None)
                        if latest:
                            permission_raw = self._query('/axx-api/permission/status?conversation_id=' + quote(latest['id'])) or {}
                    self._cached = {'agents': self._agents(refresh),
                                    'omnis': project_omnis(status_raw),
                                    'provider_usage': project_provider_usage(status_raw),
                                    'ollama': project_ollama(ollama_raw),
                                    'spaces': project_spaces(spaces_raw),
                                    'acts': project_acts(profiles_raw, governor_raw, spaces_raw),
                                    'assistance': project_assistance(permission_raw),
                                    'telegram': project_telegram(self._query('/axx-api/telegram/desktop/status'), self._query('/axx-api/telegram/status'))}
                    self._cached_at = now
            cached = self._cached
        finally:
            if owner:
                self._lock.release()
        pending = sum(1 for item in (self._pending() or []) if isinstance(item, dict) and item.get('device_id') == device_id)
        media = project_media(*self._media, now)
        return {'widgets_version': 1, 'generated_at': now, 'pc_name': str(self._pc_name())[:80],
                **cached, 'media': media, 'approvals': {'pending': pending}, 'catalog': catalog()}
