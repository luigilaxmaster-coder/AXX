"""PROJECT RESTORE G1: drive the real AX Connect provider against the Codex runtime on this machine.

Usage (from the repository root):
    python scripts/restore/axx-connect-transport-smoke.py [--codex PATH] [--output receipt.json]

It constructs backend.connect.provider.CodexProvider with a throw-away state database and calls
status(): runtime discovery and version admission, initialize, config/read, account/read and every
model/list page, exactly as the app does. It sends no turn, uses no plan quota, writes no Axx
setting and never prints the account e-mail or any token. When --codex is omitted the normal
discovery (AXX_CODEX_PATH, then %APPDATA%\\npm) is used, which is what the installed app sees.

Exit code 0 means the runtime started and returned a non-empty catalog; 1 otherwise.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--codex', help='Explicit codex executable (sets AXX_CODEX_PATH for this process only)')
    parser.add_argument('--output', help='Write the sanitized JSON receipt here')
    args = parser.parse_args()
    if args.codex:
        os.environ['AXX_CODEX_PATH'] = os.path.abspath(args.codex)  # keep the .exe name; discovery checks it
    from backend.connect.provider import CodexProvider, VERIFIED_CODEX_VERSIONS

    state = Path(tempfile.mkdtemp(prefix='axx-connect-smoke-'))
    provider = CodexProvider(None, state / 'connect.db', state)
    started = time.monotonic()
    try:
        status = provider.status()
    finally:
        provider.close()
        shutil.rmtree(state, ignore_errors=True)
    account = status.get('account') or {}
    receipt = {
        'level': 'TRANSPORT (real runtime, real app-server calls; no turn, no quota used)',
        'platform': sys.platform,
        'elapsed_s': round(time.monotonic() - started, 2),
        'verified_versions': list(VERIFIED_CODEX_VERSIONS),
        'runtime': status.get('runtime'),
        'state': status.get('state'),
        'authenticated': status.get('authenticated'),
        'account': {'type': account.get('type'), 'planType': account.get('planType')} if account else None,
        'catalog_state': status.get('catalog_state'),
        'catalog_size': len(status.get('model_catalog') or []),
        'models': status.get('models'),
        'default_model': status.get('default_model'),
        'selected_model': status.get('selected_model'),
        'selected_model_in_catalog': status.get('selected_model_in_catalog'),
        'catalog_error': status.get('catalog_error'),
        'error': status.get('error'),
        'diagnostic': status.get('diagnostic'),
    }
    ok = bool((status.get('runtime') or {}).get('available')) and receipt['catalog_size'] > 0
    receipt['result'] = 'PASS' if ok else 'FAIL'
    text = json.dumps(receipt, indent=2, ensure_ascii=False)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text + '\n', encoding='utf-8')
    print(text)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
