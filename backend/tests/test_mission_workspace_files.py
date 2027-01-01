
from pathlib import Path

from backend.agents.mission_engine import AutonomousMissionEngine


def test_named_files_are_read_only_inside_the_workspace(tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    (ws / 'notas.txt').write_text('recuperar Chat y Magic Pen', encoding='utf-8')
    (tmp_path / 'secreto.txt').write_text('fuera', encoding='utf-8')
    (ws / 'grande.txt').write_text('x' * (70 * 1024), encoding='utf-8')
    goal = 'Resume notas.txt, ../secreto.txt, grande.txt y falta.md'
    assert AutonomousMissionEngine._named_workspace_files(goal, ws) == [('notas.txt', 'recuperar Chat y Magic Pen')]
    assert AutonomousMissionEngine._named_workspace_files(goal, None) == []
    (ws / 'lista larga.txt').write_text('mango', encoding='utf-8')
    assert AutonomousMissionEngine._named_workspace_files('Archivos: lista larga.txt', ws) == [('lista larga.txt', 'mango')]


def test_archive_without_upstream_work_answers_the_task(tmp_path):
    ws = tmp_path / 'ws'
    (ws / 'artifacts').mkdir(parents=True)
    (ws / 'notas.txt').write_text('objetivo: recuperar AX Connect', encoding='utf-8')
    seen = {}

    class Fake:
        _space_policies = {}
        _named_workspace_files = staticmethod(AutonomousMissionEngine._named_workspace_files)
        _run_advisory_node = AutonomousMissionEngine._run_advisory_node

        def _route_cloud(self, **kw):
            seen['prompt'] = kw['messages'][0]['content']
            return {'ok': True, 'content': 'Recuperar AX Connect.', 'provider': 'ollama_cloud', 'model': 'm'}

    out = AutonomousMissionEngine._run_archive_node(Fake(), 'm1', 't1', 'Resume notas.txt', ws / 'artifacts', [], {}, ws=ws)
    assert out['ok'] and 'objetivo: recuperar AX Connect' in seen['prompt']
    assert (ws / 'artifacts' / 'archive_output.md').read_text(encoding='utf-8').endswith('Recuperar AX Connect.\n')
    assert not (ws / 'artifacts' / 'decisions.md').exists()


def test_a_plan_that_forgets_the_space_owner_gets_a_closing_check():
    from backend.agents.mission_engine import _with_owner
    plan = [{'task_id': 'a', 'act': 'FORGE', 'depends_on': []}, {'task_id': 'b', 'act': 'FLOW', 'depends_on': ['a']}]
    closed = _with_owner(plan, 'ATLAS')
    assert closed[:2] == plan and closed[2]['act'] == 'ATLAS' and closed[2]['depends_on'] == ['b']
    assert _with_owner(plan, 'FLOW') == plan
    assert _with_owner([], 'ATLAS') == []
