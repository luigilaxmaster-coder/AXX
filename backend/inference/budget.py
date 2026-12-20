"""Atomic inference reservations on the existing ResourceGovernor cost ledger.

Configured USD limits are admission budgets, never a claim about account credit.
Uncertain delivery/usage retains its estimate across restart. No automatic top-up,
provider fallback or replay. Pricing and exact recipient identity are host config.
"""
from __future__ import annotations
import datetime as dt
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import hashlib
import json
import re
import time
from backend.agents.resource_governor import ResourceGovernor
from .router import RouterError, profile_id, automatic_free
from backend.spend_budget import uncapped_authorized


class BudgetError(RouterError):
    code = 'BUDGET_BLOCKED'


def money(value):
    try: number = Decimal(str(value))
    except InvalidOperation: raise ValueError('Invalid configured money amount') from None
    if not number.is_finite() or number < 0 or number > 1000000: raise ValueError('Invalid configured money amount')
    return int((number * 1000000).to_integral_value(rounding=ROUND_CEILING))


def cost(tokens, rate):
    # USD per million tokens -> micro-USD per token; round conservatively.
    return int((Decimal(tokens) * Decimal(str(rate))).to_integral_value(rounding=ROUND_CEILING))


class InferenceCostGate:
    def __init__(self, state_path, policy):
        if (not isinstance(policy, dict) or set(policy) != {'version', 'scopes', 'providers', 'max_autonomous_concurrency'}
                or type(policy['version']) is not int or policy['version'] != 1
                or not isinstance(policy['providers'], dict) or not 1 <= len(policy['providers']) <= 64
                or not isinstance(policy['scopes'], dict) or not {'global', 'daily'} <= set(policy['scopes'])
                or len(policy['scopes']) > 256 or policy['max_autonomous_concurrency'] != 1
                or type(policy['max_autonomous_concurrency']) is not int):
            raise ValueError('Invalid inference budget policy')
        for key, scope in policy['scopes'].items():
            if (not isinstance(key, str) or not 1 <= len(key) <= 180 or not isinstance(scope, dict)
                    or set(scope) - {'limit_usd', 'human_reserve_usd'} or 'limit_usd' not in scope):
                raise ValueError('Invalid budget scope')
            if money(scope.get('human_reserve_usd', 0)) > money(scope['limit_usd']): raise ValueError('Human reserve exceeds scope limit')
        for name, provider in policy['providers'].items():
            if 'provider:' + name not in policy['scopes']: raise ValueError('Each provider requires its independent budget')
            if (not isinstance(name, str) or not isinstance(provider, dict)
                    or set(provider) != {'profile_id', 'rates', 'price_source', 'expires_at', 'max_input_tokens', 'max_output_tokens'}
                    or not re.fullmatch(r'[0-9a-f]{32}', str(provider['profile_id']))
                    or not isinstance(provider['price_source'], str) or not provider['price_source'].startswith('https://')
                    or type(provider['expires_at']) not in (int, float)
                    or not isinstance(provider['rates'], dict) or set(provider['rates']) != {'input', 'output', 'cache_read', 'cache_write'}
                    or any(type(provider[k]) is not int or not 1 <= provider[k] <= 1000000 for k in ('max_input_tokens', 'max_output_tokens'))):
                raise ValueError('Invalid exact provider pricing policy')
            for rate in provider['rates'].values(): money(rate)
        self.policy = json.loads(json.dumps(policy, allow_nan=False))
        self.governor = ResourceGovernor(state_path)
        with self.governor._connect() as db, db:
            db.executescript('''CREATE TABLE IF NOT EXISTS inference_cost_reservations (
                request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
                scopes_json TEXT NOT NULL, autonomous INTEGER NOT NULL, reserved_micro_usd INTEGER NOT NULL,
                charged_micro_usd INTEGER NOT NULL, state TEXT NOT NULL, created_at_ms INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS inference_cost_state ON inference_cost_reservations(state);
                CREATE INDEX IF NOT EXISTS inference_cost_created_provider ON inference_cost_reservations(created_at_ms, provider);''')

    def close(self): self.governor.close()

    def snapshot(self):
        with self.governor._connect() as db:
            states = {row[0]: {'requests': row[1], 'accounted_usd': row[2] / 1000000}
                for row in db.execute('SELECT state,COUNT(*),SUM(charged_micro_usd) FROM inference_cost_reservations GROUP BY state')}
        return {'configured_scopes': self.policy['scopes'], 'reservations': states,
            'account_balance': 'not_available', 'automatic_top_up': False,
            'max_autonomous_concurrency': 1, 'uncertain_delivery_retains_reservation': True,
            'provider_usage': self.provider_usage()}

    def provider_usage(self):
        """Read-only projection of *budgeted* router requests, never account billing.

        Reservation states and ledger entries overlap, so join by request identity
        and count the reservation once. Pending/uncertain amounts are held estimates,
        not settled spend. Windows use request creation time and rolling UTC durations.
        """
        now_ms = int(time.time() * 1000)
        windows = {'day': 86400000, 'week': 604800000, 'month': 2592000000}
        sql = '''SELECT r.provider,
                   COUNT(*) AS requests,
                   SUM(CASE WHEN r.state='settled' THEN r.charged_micro_usd ELSE 0 END) AS settled,
                   SUM(CASE WHEN r.state NOT IN ('settled','released') THEN r.charged_micro_usd ELSE 0 END) AS held,
                   SUM(CASE WHEN r.state='released' THEN 1 ELSE 0 END) AS released,
                   SUM(CASE WHEN r.state='settled' THEN 1 ELSE 0 END) AS measured,
                   COALESCE(SUM(l.input_tokens), 0) AS input_tokens,
                   COALESCE(SUM(l.output_tokens), 0) AS output_tokens,
                   MAX(r.created_at_ms) AS last_request_at_ms
                 FROM inference_cost_reservations r
                 LEFT JOIN cost_ledger l ON l.entry_id = 'inference:' || r.request_id
                 WHERE r.created_at_ms >= ? AND r.created_at_ms <= ?
                 GROUP BY r.provider ORDER BY r.provider LIMIT 65'''
        result = {}
        with self.governor._connect() as db:
            db.execute('BEGIN')  # all three windows observe the same committed snapshot
            for name, duration in windows.items():
                rows = db.execute(sql, (now_ms - duration, now_ms)).fetchall()
                result[name] = {'truncated': len(rows) > 64, 'providers': [
                    {'provider': row['provider'], 'requests': row['requests'],
                     'settled_requests': row['measured'], 'released_requests': row['released'],
                     'estimated_cost_usd': row['settled'] / 1000000,
                     'held_or_uncertain_usd': row['held'] / 1000000,
                     'reported_input_tokens': row['input_tokens'], 'reported_output_tokens': row['output_tokens'],
                     'last_request_at_ms': row['last_request_at_ms']}
                    for row in rows[:64]]}
        return {'state': 'available', 'coverage': 'budgeted_inference_router_only',
                'cost_basis': 'configured_rates_not_provider_invoice', 'account_balance': None,
                'time_basis': 'rolling_utc_request_creation', 'generated_at_ms': now_ms, 'windows': result}

    def reserve(self, request_id, provider, request, context):
        budget_mode = str(provider.get('budget_mode') or '').strip()
        if budget_mode == 'free_only':
            if automatic_free(provider):
                return None
            raise BudgetError("La modalidad 'free_only' bloquea llamadas con costo")
        if budget_mode == 'subscription':
            if provider.get('name') == '@codex' or provider.get('protocol') == 'codex' or automatic_free(provider):
                return None
            raise BudgetError("La modalidad 'subscription' requiere una cuenta de suscripción o modelo local")
        policy = self.policy['providers'].get(provider['name'])
        if policy is None:
            if automatic_free(provider): return None
            raise BudgetError('No configured budget/pricing for the selected provider')
        if (profile_id(provider) != policy['profile_id'] or time.time() >= policy['expires_at']):
            raise BudgetError('Provider identity or pricing revision changed; review its policy')
        if (not isinstance(request_id, str) or not 1 <= len(request_id) <= 128
                or not isinstance(context, dict) or set(context) - {'project_id', 'mission_id', 'subsystem', 'priority'}
                or context.get('priority', 'autonomous') not in ('human', 'autonomous')):
            raise BudgetError('Invalid internal budget context')
        for key in ('project_id', 'mission_id', 'subsystem'):
            if key in context and (not isinstance(context[key], str) or not 1 <= len(context[key]) <= 100
                    or any(ord(c) < 32 for c in context[key])): raise BudgetError('Invalid budget context identity')
        serialized = json.dumps({'messages': request.get('messages'), 'tools': request.get('tools')}, ensure_ascii=False, allow_nan=False)
        # An image/file charge is not determined by the number of base64 bytes.
        # Require a separately reviewed visual budget instead of underestimating it.
        if any(word in serialized for word in ('"image_url"', '"input_image"', '"input_file"')):
            raise BudgetError('Visual/file token estimation requires a reviewed model-specific bound')
        input_upper = len(serialized.encode()) + 1024
        maximum = min(request.get('max_tokens', 1024), provider.get('max_output_tokens', 1024))
        if type(maximum) is not int or not 1 <= maximum <= policy['max_output_tokens'] or input_upper > policy['max_input_tokens']:
            raise BudgetError('Request exceeds configured input/output token limits')
        rates = policy['rates']
        reserved = cost(input_upper, max(Decimal(str(rates[k])) for k in ('input', 'cache_read', 'cache_write'))) + cost(maximum, rates['output'])
        day = dt.datetime.now(dt.timezone.utc).date().isoformat()
        scopes = ['global', 'provider:' + provider['name'], 'daily:' + day]
        scopes.extend(prefix + ':' + context[key] for key, prefix in
            (('project_id', 'project'), ('mission_id', 'mission'), ('subsystem', 'subsystem')) if context.get(key))
        autonomous = context.get('priority', 'autonomous') != 'human'
        uncapped = budget_mode == 'pay_as_you_go' and uncapped_authorized(provider)
        fingerprint = hashlib.sha256(json.dumps({'profile_id': policy['profile_id'], 'request': request,
            'context': context, 'policy': policy}, sort_keys=True, allow_nan=False).encode()).hexdigest()
        with self.governor._connect() as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM inference_cost_reservations WHERE request_id=?', (request_id,)).fetchone():
                raise BudgetError('Inference identity already admitted; reconcile its original result')
            if autonomous and db.execute("SELECT COUNT(*) FROM inference_cost_reservations WHERE autonomous=1 AND state IN ('reserved','delivered','uncertain')").fetchone()[0] >= 1:
                raise BudgetError('Autonomous inference capacity reserved; preserve human capacity')
            for scope in scopes:
                configured = self.policy['scopes'].get(scope, self.policy['scopes'].get('daily') if scope.startswith('daily:') else None)
                if configured is None or uncapped: continue
                used = db.execute('SELECT COALESCE(SUM(charged_micro_usd),0) FROM inference_cost_reservations r '
                    'WHERE EXISTS(SELECT 1 FROM json_each(r.scopes_json) WHERE value=?)', (scope,)).fetchone()[0]
                limit = money(configured['limit_usd']) - (money(configured.get('human_reserve_usd', 0)) if autonomous else 0)
                if used + reserved > limit: raise BudgetError('Configured budget exhausted for scope: ' + scope)
            db.execute('INSERT INTO inference_cost_reservations VALUES(?,?,?,?,?,?,?,?,?,?)',
                (request_id, fingerprint, provider['name'], provider['model'], json.dumps(scopes), int(autonomous),
                 reserved, reserved, 'reserved', int(time.time() * 1000)))
        return {'request_id': request_id, 'reserved_micro_usd': reserved, 'pricing': policy,
            'input_tokens_upper_estimate': input_upper, 'output_tokens_limit': maximum, 'scopes': scopes,
            'local_cap': 'none_owner_authorized' if uncapped else 'enforced',
            'basis': 'configured_rates_and_conservative_text_estimate_not_billing_guarantee'}

    def delivered(self, reservation):
        if not reservation: return
        with self.governor._connect() as db, db:
            db.execute("UPDATE inference_cost_reservations SET state='delivered' WHERE request_id=? AND state='reserved'", (reservation['request_id'],))

    def settle(self, reservation, result):
        if not reservation: return None
        usage = result.get('usage', {}) if result.get('ok') else {}
        actual = (all(type(usage.get(k)) is int and usage[k] >= 0 for k in ('input_tokens', 'output_tokens'))
            and all(k not in usage or type(usage[k]) is int and usage[k] >= 0
                for k in ('cache_read_input_tokens', 'cache_creation_input_tokens')))
        accounting = result if result.get('ok') else result.get('error', result)
        released = accounting.get('upstream_attempted') is False
        amount, state = reservation['reserved_micro_usd'], 'uncertain'
        if released: amount, state = 0, 'released'
        elif not result.get('ok') and accounting.get('upstream_http_status') in (400, 401, 403, 404, 405, 413, 415, 422, 429):
            # A terminal rejection releases concurrency, never its unverified
            # charge estimate. This is not permission to resend the identity.
            state = 'rejected'
        elif result.get('ok') and not actual: state = 'estimated'
        elif actual:
            rates = reservation['pricing']['rates']
            amount = sum(cost(usage.get(token, 0), rates[rate]) for token, rate in
                (('input_tokens', 'input'), ('output_tokens', 'output'), ('cache_read_input_tokens', 'cache_read'), ('cache_creation_input_tokens', 'cache_write')))
            state = 'settled'
        with self.governor._connect() as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM inference_cost_reservations WHERE request_id=?', (reservation['request_id'],)).fetchone()
            if not row or row['state'] in ('released', 'settled', 'uncertain', 'estimated', 'rejected'): raise BudgetError('Reservation already reconciled')
            db.execute('UPDATE inference_cost_reservations SET state=?,charged_micro_usd=? WHERE request_id=?',
                (state, amount, reservation['request_id']))
            if actual and not released:
                db.execute('INSERT INTO cost_ledger VALUES(?,?,?,?,?,?,?,?,?)',
                    ('inference:' + row['request_id'], row['request_id'], 'inference-router', row['provider'], row['model'],
                     usage['input_tokens'], usage['output_tokens'], amount / 1000000, int(time.time() * 1000)))
        return {'state': state, 'reserved_usd': reservation['reserved_micro_usd'] / 1000000,
            'accounted_usd': amount / 1000000, 'actual_usage_reported': actual,
            'cost_basis': 'configured_rates_applied_to_reported_tokens_or_retained_estimate_not_provider_invoice',
            'estimate_exceeded': amount > reservation['reserved_micro_usd'], 'account_balance': 'not_available'}
