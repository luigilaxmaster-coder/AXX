"""Nexus adapter for the existing Sentinel/LiveGuide/Magic Pen guidance owner.

No new observer, executor, memory, polling worker or permission authority.
Only fresh LiveGuide observations can advance a Nexus guidance step.
"""
import copy
import json
import time

from backend.agents.context import validate as validate_context


def _plan(nexus, cid, owner):
    row = nexus._db.execute('SELECT * FROM nexus_cognitive_plans WHERE plan_id=?', (owner['plan_id'],)).fetchone()
    if (not row or row['conversation_id'] != cid or row['revision'] != owner['revision']
            or row['status'] in ('revoked', 'failed', 'unknown') or nexus._closing):
        raise PermissionError('GUIDANCE_PLAN_RETIRED')
    plan = json.loads(row['plan_json'])
    if nexus._digest(plan) != owner['plan_sha256']:
        raise PermissionError('GUIDANCE_PLAN_CHANGED')
    validate_context(nexus._db, cid, plan.get('context_binding'))
    step = next((s for s in plan['steps'] if s['step_id'] == owner['step_id']), None)
    if not step or step['family'] != 'magic_pen.guide':
        raise PermissionError('GUIDANCE_STEP_CHANGED')
    return row, plan, step


def start_step(nexus, *, conversation_id, bindings, plan_id, step_id, plan_revision, plan_sha256, **_):
    """Bind a stored, validated GuidePlan to its authorized live window."""
    required = {'id', 'query_id', 'grant_id'}
    if not conversation_id or not required.issubset(bindings):
        return {'family': 'magic_pen.guide', 'dispatched': False, 'verified': False, 'state': 'needs_context',
                'data': {'required': ['authorized_window_grant', 'validated_magic_pen_query'],
                         'next_action': 'Open Magic Pen guidance and authorize its window in Live Context.'}}
    owner = {'plan_id': plan_id, 'step_id': step_id, 'revision': plan_revision, 'plan_sha256': plan_sha256}
    with nexus._lock:
        _plan(nexus, conversation_id, owner)
    pen = getattr(nexus.rt, 'magic_pen', None)
    guide = getattr(nexus.rt, 'live_guide', None)
    if pen is None or guide is None:
        raise ValueError('Magic Pen live guidance unavailable')
    query = pen.query({'id': bindings['id'], 'query_id': bindings['query_id']})
    if query.get('state') != 'completed' or not query.get('guide') or not query.get('guide_window'):
        raise ValueError('Validated guide unavailable')
    prefix = []
    for step in query['guide']['steps']:
        if query.get('guide_progress', {}).get(step['id'], {}).get('state') != 'VERIFIED':
            break
        prefix.append(step['id'])
    with guide.lock:
        active = guide.sessions.get(conversation_id)
        existing_id = active['id'] if active and active.get('owner') == owner else None
    if existing_id:
        observed = guide.tick(conversation_id, existing_id)
        with nexus._lock:
            _plan(nexus, conversation_id, owner)
        verified = (observed['state'] == 'VERIFIED'
                    and observed.get('verified_step_ids') == [s['id'] for s in query['guide']['steps']])
        return {'family': 'magic_pen.guide', 'dispatched': False, 'verified': verified,
                'state': 'verified' if verified else 'waiting_user',
                'data': {'guide_id': existing_id, 'nexus_plan_id': plan_id, 'observation': observed,
                         'source_id': bindings['id'], 'query_id': bindings['query_id']}}
    started = guide.start(conversation_id, bindings['grant_id'], query['guide'],
        expected_window=query.get('guide_window'), owner=owner, verified_step_ids=prefix,
        record=lambda sid, record: pen._guide_record(bindings['id'], bindings['query_id'], sid, record))
    replaced = started.pop('_replaced_owner', None)
    if replaced and replaced['plan_id'] != plan_id:
        nexus.revoke_plan(replaced['plan_id'], reason='guidance_replaced')
    try:
        with nexus._lock:
            _plan(nexus, conversation_id, owner)
    except Exception:
        guide.stop(conversation_id, started['guide_id'])
        raise
    return {'family': 'magic_pen.guide', 'dispatched': False, 'verified': False, 'state': 'waiting_user',
            'data': {**started, 'nexus_plan_id': plan_id, 'source_id': bindings['id'], 'query_id': bindings['query_id']}}


def start_from_query(nexus, body):
    """Normal Magic Pen UI endpoint enters the same Nexus plan journal."""
    result = nexus.execute(instruction='Guía sobre la ventana autorizada', conversation_id=body['conversation_id'],
        mode='guide', hints={'required_families': ['magic_pen.guide']},
        context_refs={'magic_pen.guide': {k: body[k] for k in ('id', 'query_id', 'grant_id')}})
    outcome = next((v for v in result['step_results'].values() if v['family'] == 'magic_pen.guide'), None)
    if not outcome or not outcome.get('data', {}).get('guide_id'):
        raise ValueError('Live guidance requires a validated query and authorized window')
    return {**outcome['data'], 'nexus_status': result['status']}


def tick(nexus, cid, guide_id):
    guide = nexus.rt.live_guide
    owner = guide.owner(cid, guide_id)
    if owner is None:
        return guide.tick(cid, guide_id)  # Existing non-Nexus sessions remain compatible.
    try:
        with nexus._lock:
            _plan(nexus, cid, owner)
        result = guide.tick(cid, guide_id)
        # A revoke/forget/revision during the bounded observation suppresses the
        # response and pointer. No new admission is silently captured.
        with nexus._lock, nexus._db:
            nexus._db.execute('BEGIN IMMEDIATE')
            row, plan, step = _plan(nexus, cid, owner)
            with guide.lock:
                active = guide.sessions.get(cid)
                if not active or active['id'] != guide_id:
                    raise PermissionError('GUIDANCE_SESSION_REPLACED')
                expected = [s['id'] for s in active['plan']['steps']]
            verified = (result['state'] in ('STEP_VERIFIED', 'VERIFIED')
                        and result.get('verified_step_ids') == expected)
            outcomes = json.loads(row['execution_json'] or '{}')
            prior = outcomes.get(owner['step_id'], {})
            outcome = {'family': 'magic_pen.guide', 'dispatched': False, 'verified': verified,
                       'state': 'verified' if verified else 'waiting_user',
                       'data': {**prior.get('data', {}), 'observation': copy.deepcopy(result)}}
            outcomes[owner['step_id']] = outcome
            encoded = json.dumps(outcomes, ensure_ascii=False, allow_nan=False)
            if len(encoded.encode('utf-8')) > 1024 * 1024:
                raise ValueError('Guidance execution receipt exceeds journal budget')
            remaining = [s for s in plan['steps'] if s['step_id'] != owner['step_id']
                         and not outcomes.get(s['step_id'], {}).get('verified')]
            status = ('waiting_resume' if remaining else 'running') if verified else 'waiting_user'
            if row['status'] == 'completed':
                status = 'completed'
            nexus._db.execute('UPDATE nexus_cognitive_plans SET execution_json=?,status=?,updated_at=? WHERE plan_id=?',
                (encoded, status, time.time(), owner['plan_id']))
        if verified and not remaining and status != 'completed':
            if not nexus._complete_plan(owner['plan_id'], revision=owner['revision'], conversation_id=cid,
                    context_binding=plan['context_binding'], trace_id=plan['trace_id'],
                    steps_count=len(outcomes), dispatched=sum(bool(v.get('dispatched')) for v in outcomes.values())):
                raise PermissionError('GUIDANCE_PLAN_RETIRED')
            status = 'completed'
        return {**result, 'nexus_plan_id': owner['plan_id'], 'nexus_status': status}
    except Exception as exc:
        if isinstance(exc, ValueError) and any(code in str(exc) for code in (
                'GEOMETRY_CHANGED', 'geometría cambió', 'SOURCE_BUSY', 'SOURCE_OBSERVATION_INVALIDATED')):
            raise  # Existing bounded reanchor/retry keeps the same ownership.
        guide.stop(cid, guide_id)
        nexus._update_plan_status(owner['plan_id'], 'unknown', revision=owner['revision'])
        raise


def stop(nexus, cid, guide_id):
    try:
        owner = nexus.rt.live_guide.owner(cid, guide_id)
    except ValueError:
        return nexus.rt.live_guide.stop(cid, guide_id)  # Preserve idempotent v1 stop.
    result = nexus.rt.live_guide.stop(cid, guide_id)
    if owner:
        nexus.revoke_plan(owner['plan_id'], reason='guidance_stopped')
    return result


def stop_plan(nexus, plan_id):
    guide = getattr(nexus.rt, 'live_guide', None)
    if guide is None:
        return
    with guide.lock:
        owned = [(cid, session['id']) for cid, session in guide.sessions.items()
                 if (session.get('owner') or {}).get('plan_id') == plan_id]
    for cid, guide_id in owned:
        guide.stop(cid, guide_id)
