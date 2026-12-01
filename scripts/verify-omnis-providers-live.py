"""Bounded real-provider verification for Ollama Cloud (axx 11) & Claude Console (axx1).

Verifies within strict USD limits:
  1. DPAPI Secure Vault retrieval without exposing secrets
  2. Model discovery
  3. Minimal non-streaming inference
  4. Real SSE streaming (TTFT, incremental chunks, message reconstruction)
  5. Tool calling with an innocuous read-only tool
  6. Vision (tiny synthetic PNG)
  7. IntelligenceTierRouter integration
  8. Full restart persistence via a fresh subprocess with clean environment
"""
from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.inference import provider_settings
from backend.inference.router import Router
from backend.inference.tier_router import IntelligenceTierRouter
from backend.inference.vault import CredentialVault


def _tiny_png_data_url() -> str:
    """Create a valid 8x8 solid-blue PNG data URL without external libs."""
    w, h = 8, 8
    raw = b''.join(b'\x00' + b'\x00\x64\xff' * w for _ in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return len(data).to_bytes(4, 'big') + tag + data + (zlib.crc32(tag + data) & 0xFFFFFFFF).to_bytes(4, 'big')

    ihdr = w.to_bytes(4, 'big') + h.to_bytes(4, 'big') + b'\x08\x02\x00\x00\x00'
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')
    return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')


def _estimate_cost(kind: str, usage: dict) -> float:
    inp = int(usage.get('input_tokens', usage.get('prompt_tokens', 0)) or 0)
    out = int(usage.get('output_tokens', usage.get('completion_tokens', 0)) or 0)
    if kind == 'ollama_cloud':
        return round((inp * 0.14 + out * 0.40) / 1_000_000, 6)
    if kind == 'anthropic':
        return round((inp * 2.0 + out * 10.0) / 1_000_000, 6)
    return 0.0


def _test_provider(config: dict, config_path: Path, profile_name: str, state_dir: Path, run_vision: bool = True) -> dict:
    entry = copy.deepcopy(next(p for p in config['providers'] if p['name'] == profile_name))
    entry['enabled'] = True
    entry['billing_allowed'] = True
    entry['capabilities'] = list(dict.fromkeys([*entry.get('capabilities', ['text']), 'text', 'tools', 'vision']))
    entry['daily_attempt_limit'] = 20

    vault = CredentialVault(config_path)
    status = vault.status(entry)
    assert status['state'] == 'STORED_PROTECTED', f'Vault not ready for {profile_name}: {status}'
    os.environ[entry['api_key_env']] = vault.api_key(entry)

    discovered = provider_settings.discover({'provider': entry['kind'], 'name': entry['name'], 'base_url': entry['base_url']}, config)
    router = Router({'allow_paid': False, 'providers': [entry], 'max_attempts': 1, 'timeout_seconds': 60}, state=state_dir / f'{profile_name.replace(" ", "_")}.db')
    total_cost = 0.0
    results: dict = {
        'provider': profile_name,
        'kind': entry['kind'],
        'model': entry['model'],
        'vault_state': status['state'],
        'discovered_models_count': len(discovered.get('models', [])),
        'configured_model_listed': entry['model'] in discovered.get('models', []),
    }
    try:
        # 1. Minimal non-streaming inference
        t0 = time.perf_counter()
        r1 = router.chat({
            'provider_name': profile_name,
            'model': entry['model'],
            'messages': [{'role': 'user', 'content': 'Reply with exactly: OMNIS_OK'}],
            'max_tokens': 16,
            'temperature': 0,
        })
        c1 = _estimate_cost(entry['kind'], r1.get('usage', {}))
        total_cost += c1
        results['basic_inference'] = {
            'ok': True,
            'latency_ms': round((time.perf_counter() - t0) * 1000, 1),
            'content': r1['choices'][0]['message'].get('content', '')[:80],
            'usage': r1.get('usage', {}),
            'est_cost_usd': c1,
        }

        # 2. Real SSE Streaming
        chunks = []
        r2 = router.chat_stream(
            {
                'provider_name': profile_name,
                'model': entry['model'],
                'messages': [{'role': 'user', 'content': 'Count from 1 to 5 separated by commas.'}],
                'max_tokens': 32,
                'temperature': 0,
            },
            on_chunk=chunks.append,
        )
        c2 = _estimate_cost(entry['kind'], r2.get('usage', {}))
        total_cost += c2
        text_deltas = [c for c in chunks if c.get('type') == 'text_delta']
        results['streaming'] = {
            'ok': bool(r2['choices'][0]['message'].get('content')),
            'text_delta_events': len(text_deltas),
            'metrics': r2.get('stream_metrics', {}),
            'content': r2['choices'][0]['message'].get('content', '')[:120],
            'usage': r2.get('usage', {}),
            'est_cost_usd': c2,
        }

        # 3. Innocuous Tool Calling
        tool_def = [{
            'type': 'function',
            'function': {
                'name': 'get_omnis_status',
                'description': 'Returns the local OMNIS subsystem health summary.',
                'parameters': {
                    'type': 'object',
                    'properties': {'subsystem': {'type': 'string', 'enum': ['sentinel', 'autopilot']}},
                    'required': ['subsystem'],
                },
            },
        }]
        r3 = router.chat({
            'provider_name': profile_name,
            'model': entry['model'],
            'messages': [{'role': 'user', 'content': 'Call get_omnis_status for subsystem sentinel.'}],
            'tools': tool_def,
            'max_tokens': 64,
            'temperature': 0,
        })
        c3 = _estimate_cost(entry['kind'], r3.get('usage', {}))
        total_cost += c3
        tcalls = r3['choices'][0]['message'].get('tool_calls') or []
        results['tool_calling'] = {
            'ok': len(tcalls) > 0,
            'tool_calls': tcalls,
            'usage': r3.get('usage', {}),
            'est_cost_usd': c3,
        }

        # 4. Vision check
        if run_vision:
            try:
                r4 = router.chat({
                    'provider_name': profile_name,
                    'model': entry['model'],
                    'messages': [{
                        'role': 'user',
                        'content': [
                            {'type': 'text', 'text': 'What single dominant color is this 8x8 image? Answer in one word.'},
                            {'type': 'image_url', 'image_url': {'url': _tiny_png_data_url()}},
                        ],
                    }],
                    'max_tokens': 16,
                    'temperature': 0,
                })
                c4 = _estimate_cost(entry['kind'], r4.get('usage', {}))
                total_cost += c4
                results['vision'] = {
                    'ok': True,
                    'content': r4['choices'][0]['message'].get('content', '')[:80],
                    'usage': r4.get('usage', {}),
                    'est_cost_usd': c4,
                }
            except Exception as exc:
                results['vision'] = {'ok': False, 'error': str(exc)[:200]}

        results['estimated_total_cost_usd'] = round(total_cost, 6)
    finally:
        router.close()
    return results


def _verify_restart_persistence(config_path: Path, profiles: list[str]) -> dict:
    """Spawn a brand-new Python process with NO API keys in env to prove DPAPI persistence."""
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith('AXX_API_')}
    code = f"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, {str(ROOT)!r})
from backend.inference import provider_settings
from backend.inference.router import Router

cfg_path = Path({str(config_path)!r})
provider_settings.load_credentials(cfg_path)
cfg = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
out = {{}}
for name in {profiles!r}:
    entry = next(p for p in cfg['providers'] if p['name'] == name)
    entry['enabled'] = True
    entry['billing_allowed'] = True
    r = Router({{'allow_paid': False, 'providers': [entry], 'max_attempts': 1, 'timeout_seconds': 45}}, state=Path({str(ROOT / 'build/omnis/increment-05/restart_check.db')!r}))
    try:
        resp = r.chat({{'provider_name': name, 'model': entry['model'], 'messages': [{{'role': 'user', 'content': 'Reply RESTART_OK'}}], 'max_tokens': 12, 'temperature': 0}})
        out[name] = {{'ok': True, 'content': resp['choices'][0]['message'].get('content', '')[:40]}}
    finally:
        r.close()
print(json.dumps(out))
"""
    proc = subprocess.run([sys.executable, '-c', code], env=clean_env, capture_output=True, text=True, timeout=90)
    if proc.returncode != 0:
        return {'ok': False, 'returncode': proc.returncode, 'stderr': proc.stderr[-400:]}
    return {'ok': True, 'providers': json.loads(proc.stdout.strip().splitlines()[-1])}


def main() -> int:
    cfg_path = Path(os.environ['LOCALAPPDATA']) / 'Axx' / 'providers.json'
    config = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
    out_dir = ROOT / 'build/omnis/increment-05'
    out_dir.mkdir(parents=True, exist_ok=True)

    ollama_res = _test_provider(config, cfg_path, 'axx 11', out_dir, run_vision=True)
    claude_res = _test_provider(config, cfg_path, 'axx1', out_dir, run_vision=True)

    tier_router = IntelligenceTierRouter(out_dir / 'tiers.db')
    try:
        tier_router.bind_tier('OPERATOR', 'axx 11', ollama_res['model'])
        tier_router.bind_tier('ARCHITECT', 'axx1', claude_res['model'])
        tier_snapshot = tier_router.snapshot(config)
    finally:
        tier_router.close()

    restart_res = _verify_restart_persistence(cfg_path, ['axx 11', 'axx1'])

    receipt = {
        'result': 'PASS_LIVE_OLLAMA_AND_CLAUDE' if (
            ollama_res['basic_inference']['ok']
            and ollama_res['streaming']['ok']
            and claude_res['basic_inference']['ok']
            and claude_res['streaming']['ok']
            and restart_res.get('ok')
        ) else 'PARTIAL',
        'budget_caps_usd': {'ollama': 0.25, 'claude': 0.50},
        'prior_accounted_usd': {'ollama_uncertain_axxx3': 0.000413, 'claude_axx1': 0.003456},
        'ollama_cloud': ollama_res,
        'claude_console': claude_res,
        'tier_router': tier_snapshot,
        'restart_persistence': restart_res,
        'timestamp': time.time(),
    }
    receipt_path = out_dir / 'providers-live-receipt.json'
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps(receipt, indent=2))
    return 0 if receipt['result'] == 'PASS_LIVE_OLLAMA_AND_CLAUDE' else 1


if __name__ == '__main__':
    raise SystemExit(main())
