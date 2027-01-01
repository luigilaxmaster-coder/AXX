"""Measure typed stop delivery on the LIVE WebSocket with a delayed inert host.

Run each command in a fresh Python process, using the same locked DIVE environment.

    python -B scripts/bench_live_priority.py --source-root ../baseline --variant baseline --output build/dive/baseline.json
    python -B scripts/bench_live_priority.py --variant candidate --output build/dive/candidate.json

The source root is a trusted local AXX checkout. No Git checkout is changed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import threading
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DELAY_MS = 180


def load_fixture(root: Path) -> tuple[Any, dict[str, str], str]:
    """Require the actual transport, service and inert fixture from one checkout."""
    if not (root / 'backend/tests/test_presence_independent_live.py').is_file():
        raise ValueError('Expected an AXX checkout containing the LIVE regression fixture.')
    sys.path.insert(0, str(root))
    try:
        import websockets
        from websockets.sync.client import connect  # noqa: F401
        from backend.live import protocol, service, ws
        from backend.tests import test_presence_independent_live as fixture
    except ImportError as exc:
        raise RuntimeError('Use the locked DIVE Python environment with websockets.sync.') from exc

    hashes = {}
    for module in (service, ws, protocol, fixture):
        path = Path(module.__file__).resolve()
        if path != root.joinpath(*module.__name__.split('.')).with_suffix('.py'):
            raise RuntimeError('LIVE modules must all come from the selected checkout.')
        hashes[module.__name__] = hashlib.sha256(path.read_bytes()).hexdigest()
    hashes['benchmark'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return fixture.IndependentLiveTests(), hashes, websockets.__version__


def measure(context: Any, runs: int, warmup: int) -> list[dict[str, Any]]:
    entered = threading.Event()
    returned = threading.Event()
    cancellations: list[str] = []
    observations = []
    current = ''

    def execute(snapshot, action, text, plan):
        nonlocal current
        current = plan['operation_id']
        entered.set()
        time.sleep(DELAY_MS / 1000)
        returned.set()
        return {'state': 'succeeded', 'postconditions_passed': True,
                'operation_id': current, 'command_id': action['command_id']}

    def cancel(conversation_id, operation_id, reason):
        cancellations.append(operation_id)
        return True

    context.setUp()
    try:
        live, sid = context.service(execute=execute, cancel=cancel)
        with context.socket_fixture(live, sid) as socket:
            for index in range(warmup + runs):
                entered.clear()
                returned.clear()
                cancellations.clear()
                socket.send(json.dumps({'type': 'turn.text', 'text': 'Abre Calculadora'}))
                if not entered.wait(2):
                    raise RuntimeError('Inert action was not dispatched.')
                start = time.perf_counter()
                socket.send(json.dumps({'type': 'turn.text', 'text': 'Detente'}))
                paused = verified = preempted = False
                elapsed = None
                # Both orders are valid observations. On the baseline the
                # delayed receipt precedes tts_stop. Drain both before reuse.
                for _ in range(80):
                    event = json.loads(socket.recv(timeout=2))
                    kind = event['type']
                    if kind == 'tts_stop' and event.get('reason') == 'user_pause' and elapsed is None:
                        elapsed = (time.perf_counter() - start) * 1000
                        preempted = not returned.is_set()
                    elif kind == 'paused':
                        paused = True
                    elif kind == 'action_verified' and event.get('operation_id') == current:
                        verified = True
                    elif kind in ('action_failed', 'action_denied', 'error'):
                        raise RuntimeError('LIVE rejected the inert benchmark turn.')
                    if elapsed is not None and paused and verified:
                        break
                else:
                    raise RuntimeError('Incomplete stop, pause or host receipt.')
                if any(operation != current for operation in cancellations):
                    raise RuntimeError('Cancellation referred to the wrong operation.')
                if index >= warmup:
                    observations.append({'elapsed_ms': round(elapsed, 3), 'preempted': preempted,
                                         'cancel_calls': len(cancellations)})
                socket.send(json.dumps({'type': 'session.resume'}))
                for _ in range(20):
                    if json.loads(socket.recv(timeout=2))['type'] == 'resumed':
                        break
                else:
                    raise RuntimeError('The session did not resume between samples.')
    finally:
        context.tearDown()
    return observations


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source-root', type=Path, default=ROOT)
    parser.add_argument('--variant', choices=['baseline', 'candidate'], required=True,
                        help='Experiment label. Source identity comes from the hashes.')
    parser.add_argument('--runs', type=int, default=30)
    parser.add_argument('--warmup', type=int, default=3)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.runs <= 500 or not 0 <= args.warmup <= 50:
        parser.error('Expected 1–500 runs and 0–50 warmups.')
    if args.output.suffix.lower() != '.json' or args.output.exists():
        parser.error('Choose a new JSON output file. Receipts are never overwritten.')
    try:
        context, hashes, dependency = load_fixture(args.source_root.resolve())
        samples = measure(context, args.runs, args.warmup)
        times = sorted(row['elapsed_ms'] for row in samples)
        report = {
            'schema': 'axx.dive.live-priority.v1', 'variant': args.variant,
            'generated_at': datetime.now(timezone.utc).isoformat(),
            'environment': {'python': platform.python_version(), 'system': platform.system(),
                            'websockets': dependency}, 'hashes': hashes,
            'runtime': 'Loopback WebSocket with temporary LIVE storage and an inert host',
            'stage': 'Client sends turn.text Detente until client receives tts_stop',
            'limits': ['No microphone, speakers, model inference or desktop action',
                       'The host acknowledges cancellation and still returns a late verified receipt',
                       'Timing measures delivery of the stop signal. It excludes actual host termination.'],
            'host_delay_ms': DELAY_MS, 'warmup': args.warmup, 'samples': len(samples),
            'percentile_method': 'nearest_rank', 'p99_diagnostic_only': len(samples) < 100,
            'ms': {f'p{q}': times[math.ceil(len(times) * q / 100) - 1] for q in (50, 95, 99)},
            'preemptions': sum(row['preempted'] for row in samples),
            'cancel_calls': sum(row['cancel_calls'] for row in samples),
            'observations': samples,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as output:
            output.write(json.dumps(report, indent=2, allow_nan=False) + '\n')
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        # Omit raw transport, temporary file and operating-system diagnostics.
        print(f'LIVE benchmark failed ({type(exc).__name__}).', file=sys.stderr)
        return 1
    print(json.dumps({k: report[k] for k in ('variant', 'samples', 'ms', 'preemptions', 'cancel_calls')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
