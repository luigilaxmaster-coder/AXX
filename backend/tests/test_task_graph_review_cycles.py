"""A review that comes before the fixes it asks for must not be made to wait for those fixes.

Observed on the installed build (FORJA team, 2026-12-21): ATLAS planned SENTINEL review → FORGE fix →
SENTINEL re-review five times; the normalizer made every review wait for every FORGE task, the graph
became cyclic, and each round was dropped without running a single task.
"""
from backend.agents.mission_engine import _normalize_task_graph_nodes, _unschedulable


def plan():
    return [
        {'task_id': 'r2-a', 'act': 'SENTINEL', 'goal': 'Auditar engine.py', 'depends_on': ['r1-a']},
        {'task_id': 'r2-b', 'act': 'FORGE', 'goal': 'Corregir defectos', 'depends_on': ['r2-a']},
        {'task_id': 'r2-c', 'act': 'FORGE', 'goal': 'Pruebas de cada defecto', 'depends_on': ['r2-b']},
        {'task_id': 'r2-d', 'act': 'ATLAS', 'goal': 'Cierre', 'depends_on': ['r2-a', 'r2-c']},
        {'task_id': 'r2-e', 'act': 'SENTINEL', 'goal': 'Revisión final', 'depends_on': ['r2-d']},
    ]


def test_review_before_fixes_is_schedulable():
    nodes = _normalize_task_graph_nodes(plan(), 'x')
    deps = {n['task_id']: n['depends_on'] for n in nodes}
    assert deps['r2-a'] == []  # the earlier finished task is linked back by the repair planner
    assert set(deps['r2-e']) >= {'r2-b', 'r2-c', 'r2-d'}  # the final review still waits for all the work
    assert _unschedulable(nodes) == set()


def test_review_after_independent_work_still_waits_for_it():
    nodes = _normalize_task_graph_nodes([
        {'task_id': 'a', 'act': 'FORGE', 'goal': 'Código', 'depends_on': []},
        {'task_id': 'b', 'act': 'SCOUT', 'goal': 'Fuentes', 'depends_on': []},
        {'task_id': 'c', 'act': 'SENTINEL', 'goal': 'Revisar', 'depends_on': []},
    ], 'x')
    assert nodes[2]['depends_on'] == ['a', 'b']


def test_a_cycle_written_by_the_model_is_detected():
    nodes = [{'task_id': 'a', 'act': 'FORGE', 'depends_on': ['b']},
             {'task_id': 'b', 'act': 'ATLAS', 'depends_on': ['a']},
             {'task_id': 'c', 'act': 'ATLAS', 'depends_on': []}]
    assert _unschedulable(nodes) == {'a', 'b'}
    assert _unschedulable([{'task_id': 'a', 'act': 'FORGE', 'depends_on': ['done']}], {'done'}) == set()
