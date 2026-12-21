"""R30/R31 exhaustive: every P0–P6 level against every effect class, and every
initiative level I0–I4 against every authorization level, instead of samples."""
import itertools

import pytest

from backend import authorization as authz
from backend.live.presence import INITIATIVE_POLICIES, PresenceCoordinator

RANK = {'DENY': 0, 'ASK_EACH': 1, 'ASK_ONCE': 2, 'ALLOW_SCOPED': 3, 'ALLOW_PERSISTENT': 4}
EXPECTED = {'DENY': 'DENY', 'ASK_EACH': 'ASK', 'ASK_ONCE': 'ASK', 'ALLOW_SCOPED': 'ALLOW', 'ALLOW_PERSISTENT': 'ALLOW'}
TARGET = {'identity': {'app': 'excel'}}
CELLS = list(itertools.product(authz.LEVEL_IDS, authz.EFFECT_CLASSES))


@pytest.mark.parametrize('level,effect', CELLS)
def test_each_level_and_effect_decides_exactly_what_the_matrix_declares(level, effect):
    declared = authz.matrix_document()['matrix'][level][effect]
    result = authz.evaluate_request(level, {'effect': effect, **TARGET}, now=1000.0)
    assert (result['decision'], result['category']) == (EXPECTED[declared], declared)


def test_higher_levels_never_grant_less_and_irreversible_effects_never_run_unasked():
    for effect in authz.EFFECT_CLASSES:
        ranks = [RANK[authz.LEVEL_MATRIX[level][effect]] for level in authz.LEVEL_IDS]
        assert ranks == sorted(ranks), (effect, ranks)
    for level, effect in itertools.product(authz.LEVEL_IDS, authz.IRREVERSIBLE_EFFECTS):
        assert authz.evaluate_request(level, {'effect': effect, **TARGET}, now=1000.0)['decision'] != 'ALLOW'


@pytest.mark.parametrize('level,effect', CELLS)
def test_overrides_beat_every_level(level, effect):
    for flag in ({'self_grant': True}, {'tamper_audit': True}, {'bypass_os_auth': True},
                 {'action_id': 'safety.disable_kill_switch'}, {'paused': True}, {'revoked': True},
                 {'lease_expires_at': 999.0}):
        assert authz.evaluate_request(level, {'effect': effect, **TARGET, **flag}, now=1000.0)['decision'] == 'DENY', flag
    # A consequential effect without a structured target is never allowed, even at P6.
    if effect in authz.CONSEQUENTIAL_EFFECTS and authz.LEVEL_MATRIX[level][effect] != 'DENY':
        assert authz.evaluate_request(level, {'effect': effect}, now=1000.0)['decision'] == 'REQUIRE_REOBSERVATION'


def test_supervised_p2_cannot_be_widened_by_an_allow_grant():
    grant = {'grant_id': 'g', 'effect': 'input', 'category': 'ALLOW_SCOPED', 'scope': {'app': ['excel']},
             'created_at': 900.0, 'expires_at': 5000.0}
    assert authz.evaluate_request('P2', {'effect': 'input', **TARGET}, grants=[grant], now=1000.0)['decision'] == 'ASK'


def initiative_outcome(p_level, i_level, effect, risk, authorized):
    t = [0.0]
    presence = PresenceCoordinator(None, clock=lambda: t[0])
    try:
        session = presence.start_session(conversation_id='c', level=p_level, initiative_level=i_level)
        result = presence.evaluate_initiative(session['presence_session_id'],
                                              {'effect': effect, 'risk': risk, 'reversible': True},
                                              authorized=authorized)
        # Initiative never rewrites the authorization level of the session.
        assert presence._session_locked(session['presence_session_id'])['level'] == p_level
        return result['decision']
    finally:
        presence.close()


@pytest.mark.parametrize('p_level,i_level', list(itertools.product(authz.LEVEL_IDS, INITIATIVE_POLICIES)))
def test_initiative_only_narrows_and_never_widens_authorization(p_level, i_level):
    policy = INITIATIVE_POLICIES[i_level]
    for effect, risk, authorized in itertools.product(('suggestion', 'prepare', 'act'), ('low', 'high'), (True, False)):
        decision = initiative_outcome(p_level, i_level, effect, risk, authorized)
        action = {'suggestion': 'suggest'}.get(effect, effect)
        allowed = (policy[action]
                   and (action == 'suggest' or (risk == 'low' and authorized))
                   and (action != 'act' or p_level not in ('P0', 'P1', 'P2')))
        assert (decision == 'ALLOW') == allowed, (p_level, i_level, effect, risk, authorized, decision)
        if action == 'act' and p_level in ('P0', 'P1', 'P2'):
            assert decision == 'DENY'
