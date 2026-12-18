"""Ephemeral Magic Pen guidance over Sentinel's one authorized observation owner.

No input, capture persistence, model polling or timer-based completion. The
existing GuidePlan verifier decides progress from newly observed UIA state.
"""
import copy
import threading
import time
import uuid
from backend import guide_plan


class LiveGuide:
    def __init__(self, sentinel, flags):
        self.sentinel, self.flags = sentinel, flags
        self.lock = threading.RLock()
        self.sessions = {}

    def _enabled(self):
        if not self.flags.is_enabled('omnis_active_v1'):
            raise ValueError('OMNIS_ACTIVE_DISABLED')

    def start(self, cid, grant_id, plan, *, verified_step_ids=(), record=None, expected_window=None, owner=None):
        self._enabled()
        plan = guide_plan.validate_guide(plan)
        verified = list(verified_step_ids)
        if verified != [s['id'] for s in plan['steps'][:len(verified)]]:
            raise ValueError('Guide requires its exact verified prefix')
        scene = self.sentinel.scene(cid, grant_id, fresh=True)
        if expected_window is not None and any(scene['window'].get(k) != expected_window.get(k)
                for k in ('window_id', 'pid', 'process_started')):
            raise ValueError('Guide and authorized window do not match')
        with self.lock:
            for active_cid, active in list(self.sessions.items()):
                status = self.sentinel.status(active_cid)
                if not status.get('active') or status.get('grant_id') != active['grant_id']: self.sessions.pop(active_cid)
            if cid not in self.sessions and len(self.sessions) >= 4: raise ValueError('Live guide budget exceeded')
            replaced = copy.deepcopy((self.sessions.get(cid) or {}).get('owner'))
            self.sessions[cid] = {'id': uuid.uuid4().hex, 'grant_id': grant_id, 'plan': plan,
                'window': scene['window'], 'index': len(verified), 'baseline': None, 'armed': False,
                'verified': verified, 'last_scene_id': None, 'record': record, 'owner': copy.deepcopy(owner)}
            return {'guide_id': self.sessions[cid]['id'], 'goal': plan['goal'], 'steps': len(plan['steps']),
                    'input_allowed': False, 'completion_source': 'fresh_uia_postconditions', '_replaced_owner': replaced}

    def owner(self, cid, guide_id):
        with self.lock:
            session = self.sessions.get(cid)
            if not session or session['id'] != guide_id:
                raise ValueError('Guide unavailable')
            return copy.deepcopy(session.get('owner'))

    def forget(self, cid):
        with self.lock: self.sessions.pop(cid, None)

    def close(self):
        with self.lock: self.sessions.clear()

    def stop(self, cid, guide_id):
        with self.lock:
            active = self.sessions.get(cid)
            if active and active['id'] == guide_id: self.sessions.pop(cid)
        return {'state': 'STOPPED', 'bounds': None}

    def tick(self, cid, guide_id):
        self._enabled()
        with self.lock:
            session = self.sessions.get(cid)
            if not session or session['id'] != guide_id: raise ValueError('Guide unavailable')
            if session.get('reading'):
                raise ValueError('SOURCE_BUSY')
            session['reading'] = True
        # Capture without holding the guide lock. Stop and replacement invalidate this tick.
        try:
            scene = self.sentinel.scene(cid, session['grant_id'], fresh=True)
        except BaseException as exc:
            with self.lock:
                session['reading'] = False
                if self.sessions.get(cid) is session and not any(code in str(exc) for code in (
                        'GEOMETRY_CHANGED', 'geometría cambió', 'SOURCE_BUSY', 'SOURCE_OBSERVATION_INVALIDATED')):
                    self.sessions.pop(cid)
            raise
        with self.lock:
            session['reading'] = False
            if self.sessions.get(cid) is not session:
                return {'state': 'STOPPED', 'bounds': None}
            self._enabled()
            original, current = session['window'], scene['window']
            if any(current[k] != original[k] for k in ('window_id', 'pid', 'process_started')):
                self.sessions.pop(cid); raise ValueError('Guide window instance changed')
            # Background windows may still be observed and verified over UIA;
            # an overlay pointer is emitted only while the target is foreground
            # (checked below), so a focus change never draws on another window.
            if (not 0 <= scene['age_ms'] <= 2000 or scene['coverage']['truncated']):
                return {'state': 'UNKNOWN', 'bounds': None, 'guide_id': guide_id,
                        'verified_step_ids': list(session['verified']), 'input_allowed': False,
                        'scene_id': scene['scene_id'], 'age_ms': scene['age_ms']}
            if session['index'] == len(session['plan']['steps']):
                return {'state': 'VERIFIED', 'bounds': None, 'guide_id': guide_id,
                        'verified_step_ids': list(session['verified']), 'source': 'uia_postconditions',
                        'scene_id': scene['scene_id'], 'window': copy.deepcopy(current), 'age_ms': scene['age_ms']}
            step = session['plan']['steps'][session['index']]
            observed = {'controls': [dict(n, control_type=n['role'], control_id=n['node_id']) for n in scene['nodes']],
                        'truncated': scene['coverage']['truncated']}
            status, target = guide_plan.resolve(observed, step['target'])
            post = step['postcondition']
            post_status, post_target = guide_plan.resolve(observed, post.get('target', step['target']))
            fresh = scene['scene_id'] != session['last_scene_id']
            if not session['armed'] and status == 'found':
                can_arm = post['kind'] != 'value_changed' or post_status == 'found'
                session.update(baseline=guide_plan.snapshot(post_target) if post_target else None, armed=can_arm)
                # Merely finding the target does not establish that the user changed it.
                state = 'WAITING_USER' if can_arm else 'UNKNOWN'
            elif session['armed'] and fresh and current.get('foreground') is True:
                state = guide_plan.evaluate(post, post_status, post_target, session['baseline'], current['title'])
                if state == 'VERIFIED':
                    if session['record']:
                        session['record'](step['id'], {'state': 'VERIFIED', 'observation_id': scene['scene_id'],
                            'source': 'fresh_uia_postconditions', 'at': time.time()})
                    session['verified'].append(step['id']); session['index'] += 1
                    session.update(armed=False, baseline=None)
                    state = 'STEP_VERIFIED'
                elif state == 'WAITING': state = 'WAITING_USER'
            else: state = 'WAITING_USER' if status == 'found' else 'TARGET_UNAVAILABLE'
            session['last_scene_id'] = scene['scene_id']
            age = scene['age_ms']
            # Incomplete/disabled/occluded targets never generate a pointer.
            visible = (state == 'WAITING_USER' and status == 'found' and target['enabled']
                       and current['foreground'] is True and age <= 2000)
            return {'guide_id': guide_id, 'state': state, 'step_id': step['id'], 'instruction': step['instruction'],
                'bounds': copy.deepcopy(target['bounds']) if visible else None,
                'window': copy.deepcopy(current), 'scene_id': scene['scene_id'], 'age_ms': round(age),
                'verified_step_ids': list(session['verified']), 'input_allowed': False,
                'source': 'fresh_uia_postconditions', 'overlay_ttl_ms': 600}
