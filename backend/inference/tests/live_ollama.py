"""Opt-in live Axx router evaluation. Uses installed Windows Ollama weights only."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request

from backend.inference.adapter import InferenceAdapter
from backend.inference.model_candidates import _fixture, _fixture_version, _valid_result
from backend.inference.process_manager import spawn_managed_process, terminate_process_tree
from backend.inference.router import NoRedirect


@contextmanager
def local_adapter():
    binary = shutil.which('ollama')
    weights = Path(os.environ.get('OLLAMA_MODELS') or Path.home() / '.ollama' / 'models')
    manifest = weights / 'manifests/registry.ollama.ai/library/llama3.2/1b'
    if os.name != 'nt' or not binary or not manifest.is_file():
        raise RuntimeError('Requires Windows, Ollama and the previously installed llama3.2:1b model')
    with tempfile.TemporaryDirectory(prefix='axx-live-route-') as root:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            host = f'127.0.0.1:{sock.getsockname()[1]}'
        env = {k: v for k, v in os.environ.items()
               if k.upper() in ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'LOCALAPPDATA', 'APPDATA')}
        env.update(OLLAMA_HOST=host, OLLAMA_MODELS=str(weights), OLLAMA_NO_CLOUD='1',
                   OLLAMA_MAX_LOADED_MODELS='1', OLLAMA_NUM_PARALLEL='1', OLLAMA_CONTEXT_LENGTH='4096',
                   HOME=root, USERPROFILE=root)
        proc, job = spawn_managed_process([binary, 'serve'], cwd=Path(binary).parent, env=env,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
            url = 'http://' + host
            for _ in range(40):
                if proc.poll() is not None:
                    raise RuntimeError('Isolated Ollama failed to start')
                try:
                    with opener.open(url + '/api/tags', timeout=.5) as response:
                        tags = json.load(response)['models']
                    break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError('Isolated Ollama unavailable')
            model = 'llama3.2:1b'
            tag = next(item for item in tags if item['name'] == model)
            digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
            if tag.get('remote_host') or tag.get('remote_model') or tag.get('digest') != digest:
                raise RuntimeError('Expected exact local weights')
            with opener.open(url + '/api/show', json.dumps({'model': model}).encode(), timeout=5) as response:
                metadata = json.load(response)
            if metadata.get('remote_host') or metadata.get('remote_model') or 'completion' not in metadata['capabilities']:
                raise RuntimeError('Local completion capability not confirmed')
            provider = dict(name='ollama-loopback', kind='ollama', model=model, base_url=url + '/v1',
                            api_key_env='AXX_UNUSED_LOCAL', enabled=True, free_confirmed=True,
                            route_kind='direct', cost_evidence='direct_local', capabilities=['text'],
                            daily_attempt_limit=10, context_window=4096)
            with InferenceAdapter({'providers': [provider]}, Path(root) / 'state.db') as adapter:
                yield adapter, model, digest, metadata
        finally:
            terminate_process_tree(proc, job)


def evaluate() -> dict:
    tests = []
    with local_adapter() as (adapter, model, digest, metadata):
        for task in ('chat', 'parameters', 'translation', 'chat', 'chat', 'chat'):
            messages, expected = _fixture(task)
            start = time.monotonic()
            result = adapter.route(dict(task=task, selection_mode='automatic_free', messages=messages,
                                        generation={'max_tokens': 64, 'temperature': 0}))
            route = result.get('route', {})
            if not result.get('ok') or route.get('responder_model') != model or route.get('attempts') != 1:
                raise RuntimeError(result.get('error', {}).get('code', 'UNVERIFIED_RESPONDER'))
            telemetry = route['stage_telemetry']
            tests.append(dict(task=task, fixture_version=_fixture_version(task),
                              valid=_valid_result(task, result['message'], expected),
                              elapsed_ms=round(1000 * (time.monotonic() - start), 2),
                              model_load_ms=telemetry['model_load_ms'], inference_ms=telemetry['inference_ms'],
                              selection=telemetry['automatic_selection']))
    if (tests[-1]['selection']['median_ms'] is None
            or tests[-1]['selection']['samples'] != 3
            or any(test['selection']['samples'] for test in tests[:3])):
        raise RuntimeError('No persisted same-task measurement')
    return dict(model=model, digest=digest, declared=metadata['capabilities'], tests=tests)


if __name__ == '__main__':
    receipt = evaluate()
    print(json.dumps(receipt, indent=2))
    raise SystemExit(0 if all(item['valid'] for item in receipt['tests']) else 1)
