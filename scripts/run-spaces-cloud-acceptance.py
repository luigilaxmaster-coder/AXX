"""Run three real Space missions against an explicitly selected Ollama Cloud profile.

Uses a fresh local state directory. No AX Connect provider is instantiated.
This is source-runtime evidence, not installed-binary or physical UI acceptance.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True, help='Existing providers.json with DPAPI vault')
    parser.add_argument('--provider-name', required=True)
    parser.add_argument('--sources', type=Path, required=True, help='Directory of public research input documents')
    parser.add_argument('--output', type=Path, required=True, help='New run directory')
    parser.add_argument('--acts', nargs='+', choices=('FORGE', 'PRISM', 'SCOUT'),
                        default=['FORGE', 'PRISM', 'SCOUT'])
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must be a new directory')
    if len(set(args.acts)) != len(args.acts):
        parser.error('Acts must be unique')
    from backend.inference.provider_settings import load_credentials
    from backend.inference.adapter import InferenceAdapter
    from backend.agents.registry import AgentRegistry
    from backend.agents.ambient_state import AmbientStateManager
    from backend.agents.mission_engine import AutonomousMissionEngine
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.spaces import SpacesService

    config = json.loads(args.config.read_text(encoding='utf-8-sig'))
    matches = [p for p in config.get('providers', []) if p.get('name') == args.provider_name
               and p.get('kind') == 'ollama_cloud' and p.get('enabled') is True]
    if len(matches) != 1:
        parser.error('Exactly one enabled Ollama Cloud profile is required')
    load_credentials(args.config)
    if not os.environ.get(matches[0].get('api_key_env', '')):
        parser.error('Selected provider credential is unavailable')
    docs = sorted(p for p in args.sources.iterdir() if p.is_file() and p.suffix.lower() in ('.md', '.txt'))
    if not 2 <= len(docs) <= 8 or any(p.stat().st_size > 200_000 for p in docs):
        parser.error('Provide 2–8 public text sources of at most 200 KB each')
    config = {**config, 'providers': matches, 'allow_paid': False}
    args.output.mkdir(parents=True)
    db = args.output / 'state.db'
    adapter = InferenceAdapter(config, state_path=db)
    registry = AgentRegistry(db)
    ambient = AmbientStateManager(db)
    leases = ResourceLeaseManager(db)
    engine = AutonomousMissionEngine(db_path=db, registry=registry, routines=None,
        ambient=ambient, nexus_skills=None, adapter=adapter, provider=None)
    spaces = SpacesService(db, args.output / 'spaces', leases, mission_budget_usd=0.15, mission_max_calls=4)
    spaces.bind_missions(engine)
    ids, results = {}, {}
    started = time.monotonic()
    try:
        for act in args.acts:
            space = spaces.create({'owner_act_id': act, 'display_name': act + ' acceptance',
                                   'idempotency_key': 'cloud-' + act})
            root = Path(space['workspace_root'])
            if act == 'FORGE':
                (root / 'discount.py').write_text('def discounted(price, rate):\n    return price * (1 + rate)\n', encoding='utf-8')
                (root / 'test_discount.py').write_text(
                    'import unittest\nfrom discount import discounted\n'
                    'class DiscountTests(unittest.TestCase):\n'
                    '    def test_discount(self):\n        self.assertEqual(discounted(100, 0.2), 80)\n'
                    'if __name__ == "__main__":\n    unittest.main()\n', encoding='utf-8')
            elif act == 'SCOUT':
                (root / 'sources').mkdir()
                for doc in docs:
                    (root / 'sources' / doc.name).write_bytes(doc.read_bytes())
            goal = {
                'FORGE': 'Corrige el defecto lógico de discount.py. Ejecuta test_discount.py y conserva la API.',
                'PRISM': 'Diseña una mesa auxiliar industrial de 600 x 450 x 500 mm con tablero y cuatro patas, piezas separadas y materiales identificados.',
                'SCOUT': 'Analiza las fuentes proporcionadas sobre Cua Driver y sus límites de licencia. Cita los archivos y distingue hechos de inferencias.',
            }[act]
            ids[act] = (space, goal)
        for act, (space, goal) in ids.items():
            receipt = spaces.run(space['space_id'], {'instruction': goal, 'revision': space['revision'],
                                                    'provider': 'ollama_cloud'})
            results[act] = receipt['mission']['mission_id']
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            missions = {act: engine.get_mission(mid) for act, mid in results.items()}
            if all(m['status'] != 'running' for m in missions.values()):
                break
            time.sleep(2)
        else:
            for mid in results.values():
                if engine.get_mission(mid)['status'] == 'running':
                    engine.cancel_mission(mid)
            raise TimeoutError('Missions exceeded the deadline; cancellation requested')
        report = {'scope': 'source runtime, real Ollama Cloud; no installed UI acceptance',
                  'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                  'source_dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip()),
                  'elapsed_sec': round(time.monotonic() - started, 2), 'missions': {}}
        for act, mission in missions.items():
            events = mission['events']
            model_events = [e for e in events if e['event_type'] == 'act.model_called']
            root = Path(mission['workspace_root'])
            files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in root.rglob('*') if p.is_file() and '.sandbox_tmp' not in p.parts}
            report['missions'][act] = {
                'space_id': mission['space_context']['space_id'], 'mission_id': mission['mission_id'],
                'status': mission['status'], 'created_at': mission['created_at'], 'finished_at': mission['finished_at'],
                'model_events': [{k: e.get(k) for k in ('act_id', 'provider', 'model_id', 'input_tokens',
                    'output_tokens', 'estimated_usd', 'latency_ms', 'verification_status')} for e in model_events],
                'files_sha256': files, 'result': mission['result'],
            }
        report['verdict'] = 'PARTIAL'  # Artifact verification and installed acceptance remain separate.
        (args.output / 'cloud_missions.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
        print(json.dumps({'verdict': report['verdict'], 'statuses': {a: m['status'] for a, m in missions.items()}}))
    finally:
        spaces.close(); engine.close(); ambient.close(); registry.close(); leases.close(); adapter.close()


if __name__ == '__main__':
    main()
