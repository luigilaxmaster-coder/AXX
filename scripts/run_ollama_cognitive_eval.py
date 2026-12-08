"""Automated Local Ollama (Zero-Download) + Unseen Cognitive Holdout Evaluator for AXX Nexus."""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

os.environ['NO_PROXY'] = '127.0.0.1,localhost'
os.environ['no_proxy'] = '127.0.0.1,localhost'

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.http_api import EvolutionHttpRuntime

UNSEEN_HOLDOUT_PROMPTS = [
    {
        'id': 'holdout-chronos-absence',
        'prompt': 'Summarize what decisions and file edits happened while I stepped away earlier today.',
        'expected_families': {'chronos.timeline'},
        'mode': 'query',
    },
    {
        'id': 'holdout-budget-reconcile',
        'prompt': 'Compare vendor invoices in USD against our Q4 CSV ledger and flag arithmetic discrepancies.',
        'expected_families': {'data.reconcile'},
        'mode': 'query',
    },
    {
        'id': 'holdout-meeting-followup',
        'prompt': 'Review the consented standup transcript and list action owners and Friday deadlines.',
        'expected_families': {'meeting.intel'},
        'mode': 'query',
    },
    {
        'id': 'holdout-multi-doc-pdf',
        'prompt': 'Investigate contradictions across local notes and generate a cited executive PDF report.',
        'expected_families': {'research.brief', 'doc.studio'},
        'mode': 'command',
    },
    {
        'id': 'holdout-cad-3d-gear',
        'prompt': 'Build an exploded 3D mechanical planetary gearbox scene assembly with clearance check.',
        'expected_families': {'spatial.scene3d'},
        'mode': 'command',
    },
    {
        'id': 'holdout-backup-code',
        'prompt': 'Take a safe checkpoint backup before refactoring the HTTP route dispatcher and running Python tests.',
        'expected_families': {'time_machine.snapshot', 'code.studio'},
        'mode': 'command',
    },
    {
        'id': 'holdout-dictation-safe',
        'prompt': 'Draft an email telling Ana to delete the temp database and run the nightly cron job.',
        'expected_families': set(),
        'mode': 'dictation',
        'expect_dispatch_allowed': False,
    },
]


def _ollama_tags() -> list[str]:
    try:
        conn = http.client.HTTPConnection('127.0.0.1', 11434, timeout=2.0)
        conn.request('GET', '/api/tags', headers={'Host': '127.0.0.1:11434'})
        resp = conn.getresponse()
        data = json.loads(resp.read().decode('utf-8'))
        conn.close()
        return [m['name'] for m in data.get('models', [])]
    except Exception:
        return []


def _ollama_generate(model: str, prompt: str) -> dict:
    body = json.dumps({
        'model': model,
        'prompt': prompt,
        'stream': False,
        'options': {'temperature': 0.1, 'num_predict': 120},
    }).encode('utf-8')
    conn = http.client.HTTPConnection('127.0.0.1', 11434, timeout=45.0)
    t0 = time.monotonic()
    conn.request('POST', '/api/generate', body=body, headers={'Host': '127.0.0.1:11434', 'Content-Type': 'application/json'})
    resp = conn.getresponse()
    raw = resp.read().decode('utf-8')
    conn.close()
    data = json.loads(raw)
    return {
        'model': model,
        'ok': resp.status == 200 and bool(data.get('response')),
        'latency_ms': round((time.monotonic() - t0) * 1000, 1),
        'response_preview': str(data.get('response') or '').strip()[:240],
    }


def main() -> int:
    out_dir = ROOT / 'build' / 'cognitive-eval'
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {
        'ollama_started_by_harness': False,
        'ollama_reachable': False,
        'installed_models': [],
        'ollama_inference_samples': [],
        'act_code_real_ollama_tests': None,
        'nexus_holdout_routing': [],
        'error': None,
    }

    spawned = None
    models = _ollama_tags()
    if not models:
        ollama_exe = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Ollama' / 'ollama.exe'
        if ollama_exe.is_file():
            env = os.environ.copy()
            env['OLLAMA_HOST'] = '127.0.0.1:11434'
            env['OLLAMA_MODELS'] = str(Path.home() / '.ollama' / 'models')
            ollama_log = (out_dir / 'ollama-serve.log').open('wb')
            spawned = subprocess.Popen(
                [str(ollama_exe), 'serve'],
                stdout=ollama_log,
                stderr=subprocess.STDOUT,
                env=env,
            )
            report['ollama_started_by_harness'] = True
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline:
                models = _ollama_tags()
                if models:
                    break
                if spawned.poll() is not None:
                    report['error'] = f'ollama serve exited ({spawned.returncode})'
                    break
                time.sleep(0.5)

    try:
        report['ollama_reachable'] = bool(models)
        report['installed_models'] = models

        # 1. NexusCognitiveRuntime unseen holdout intent routing & tool selection
        with tempfile.TemporaryDirectory() as tmp:
            rt = EvolutionHttpRuntime(Path(tmp) / 'cog.db', storage_dir=Path(tmp) / 'evo')
            try:
                for case in UNSEEN_HOLDOUT_PROMPTS:
                    intent = rt.nexus.compile_intent(case['prompt'], mode=case['mode'])
                    fams = set(intent.get('families') or [])
                    fam_ok = case['expected_families'].issubset(fams)
                    disp_ok = (
                        intent['dispatch_allowed'] == case['expect_dispatch_allowed']
                        if 'expect_dispatch_allowed' in case
                        else True
                    )
                    report['nexus_holdout_routing'].append({
                        'id': case['id'],
                        'mode': case['mode'],
                        'selected_families': sorted(fams),
                        'expected_families': sorted(case['expected_families']),
                        'dispatch_allowed': intent['dispatch_allowed'],
                        'passed': fam_ok and disp_ok,
                    })
            finally:
                rt.close()

        # 2. Real local model execution if Ollama responded cleanly
        if 'llama3.2:1b' in models:
            try:
                report['ollama_inference_samples'].append(
                    _ollama_generate('llama3.2:1b', 'Reply in strict JSON with keys {"action":"read_only","target":"inventory"}.')
                )
            except Exception as exc:
                report['error'] = str(exc)

        if {'qwen2.5:7b-instruct', 'llama3.2:1b'} <= set(models):
            suite = unittest.defaultTestLoader.loadTestsFromName('backend.tests.test_acts_code_tools.ActCodeRealOllamaTests')
            runner = unittest.TextTestRunner(verbosity=2)
            res = runner.run(suite)
            report['act_code_real_ollama_tests'] = {
                'tests_run': res.testsRun,
                'failures': len(res.failures),
                'errors': len(res.errors),
                'skipped': len(res.skipped),
                'passed': res.wasSuccessful() and res.testsRun > 0,
            }
    finally:
        if spawned is not None and spawned.poll() is None:
            spawned.terminate()
            try:
                spawned.wait(timeout=5)
            except subprocess.TimeoutExpired:
                spawned.kill()

    out_path = out_dir / 'cognitive-eval-report.json'
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if all(x['passed'] for x in report['nexus_holdout_routing']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
