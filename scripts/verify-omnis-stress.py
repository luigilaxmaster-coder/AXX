"""Controlled local command/journal stress; never certifies desktop perception.

All files, approvals, chats and databases are disposable and owned by this test.
Optional resident duration measures these components only, without model calls.
"""
import argparse
import contextlib
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.chat_store import ChatStore
from backend.agents.events import EventHub

INPUTS = ('backend/actions/executor.py', 'backend/actions/tools.py', 'backend/commands.py',
          'backend/chat_store.py', 'backend/memory/task_memory.py', 'backend/agents/events.py',
          'backend/agents/context.py', 'backend/agents/continuity.py', 'backend/agents/overseer.py',
          'backend/actions/artifact_compensation.py', 'scripts/verify-omnis-stress.py')


def fingerprints():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in INPUTS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--operations', type=int, default=1000)
    parser.add_argument('--resident-seconds', type=int, default=0)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/omnis/increment-04/stress.json')
    args = parser.parse_args()
    if not 1 <= args.operations <= 1000 or not 0 <= args.resident_seconds <= 28800:
        parser.error('Use 1..1000 operations and 0..28800 resident seconds')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    source = fingerprints()
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    report = {'result': 'RUNNING', 'source_git_head': head, 'source_hashes': source,
        'coverage': ['CommandService owned file effects', 'EventHub concurrent read/write', 'SQLite', 'memory lineage'],
        'not_covered': ['Sentinel capture', 'Windows input', 'native host residency', 'physical Android', 'provider inference'],
        'requested_operations': args.operations, 'requested_resident_seconds': args.resident_seconds,
        'model_calls': 0, 'gpu': 'not_measured'}
    def save(): args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    save()
    stop = threading.Event(); errors = []; durations = []; counters = {'writes': 0, 'reads': 0}
    try:
        import psutil
        process = psutil.Process(); cpu_start = process.cpu_times(); peak_rss = [process.memory_info().rss]
    except ImportError:
        process = None; cpu_start = None; peak_rss = [0]
    started = time.monotonic()
    # Retain the owned journal even on timeout/failure for independent reconciliation.
    with contextlib.nullcontext(tempfile.mkdtemp(prefix='controlled-', dir=args.output.parent.resolve())) as temporary:
        root = Path(temporary); db = root / 'state.db'
        report['owned_runtime_directory'] = str(root)
        save()
        chats = ChatStore(db); cid = chats.mutate('create', {'title': 'Owned stress fixture'})['id']
        executor = ActionExecutor(db, root / 'artifacts'); commands = CommandService(executor); hub = EventHub(db)
        binding = hub.capture_context(cid)
        def observe():
            index = 0
            try:
                while not stop.wait(.05):
                    hub.publish_event(conversation_id=cid, run_id='controlled-stress', agent_id='stress-observer',
                        event_type='task.progress', payload={'kind': 'controlled_heartbeat', 'index': index},
                        event_context=binding, context_source='act')
                    counters['writes'] += 1
                    current = hub.context_snapshot(cid, event_context=binding)
                    if current.get('grants_permissions') is not False: raise AssertionError('Snapshot granted permissions')
                    counters['reads'] += 1; index += 1
                    if process: peak_rss[0] = max(peak_rss[0], process.memory_info().rss)
            except Exception as exc:
                errors.append({'type': type(exc).__name__, 'message': str(exc)[:200]}); stop.set()
        reader = threading.Thread(target=observe, name='omnis-controlled-load', daemon=True); reader.start()
        try:
            for index in range(args.operations):
                if errors: raise AssertionError('Concurrent observer failed')
                text = 'Owned controlled artifact ' + str(index)
                path = f'controlled-{index:04d}.txt'; operation = f'controlled-stress-{index:04d}'
                begin = time.perf_counter()
                commands.prepare('axx.artifact.write', {'path': path, 'content': text}, operation_id=operation,
                    conversation_id=cid, command_mode='ask', memory_scope=binding['memory_scope'],
                    memory_context_id=binding['memory_context_id'], _memory_dependencies=binding['memory_dependencies'])
                result = commands.execute(operation, approved=True)
                if result['state'] != 'succeeded' or result.get('postconditions_passed') is not True:
                    raise AssertionError('Controlled command did not verify: ' + operation)
                if hashlib.sha256((executor.workspace_root / path).read_bytes()).hexdigest() != hashlib.sha256(text.encode()).hexdigest():
                    raise AssertionError('Independent artifact hash mismatch')
                durations.append((time.perf_counter() - begin) * 1000)
                if (index + 1) % 100 == 0:
                    report.update(verified_operations=index + 1, concurrent=counters.copy(), elapsed_seconds=round(time.monotonic()-started, 3))
                    save(); print('Verified controlled commands:', index + 1, flush=True)
            next_report = time.monotonic() + 30
            while time.monotonic() - started < args.resident_seconds:
                if stop.wait(.5) or errors: raise AssertionError('Resident concurrency failed')
                if time.monotonic() >= next_report:
                    report.update(verified_operations=len(durations), concurrent=counters.copy(), elapsed_seconds=round(time.monotonic()-started, 3))
                    save(); print('Resident component seconds:', report['elapsed_seconds'], flush=True); next_report += 30
            ordered = sorted(durations)
            percentile = lambda p: round(ordered[max(0, math.ceil(p * len(ordered)) - 1)], 3)
            report.update(verified_operations=len(durations), concurrent=counters.copy(),
                command_latency_ms={'p50': percentile(.50), 'p95': percentile(.95), 'p99': percentile(.99), 'max': round(max(durations), 3)},
                database_bytes=sum(p.stat().st_size for p in root.glob('state.db*') if p.is_file()),
                elapsed_seconds=round(time.monotonic() - started, 3), peak_rss_bytes=peak_rss[0] if process else None,
                parent_cpu_seconds=round(sum(process.cpu_times()[:2]) - sum(cpu_start[:2]), 3) if process else None)
            if fingerprints() != source: raise AssertionError('Component source changed during measurement')
            if errors: raise AssertionError('Concurrent observations failed')
            report['result'] = 'PASS_COMPONENT_STRESS'
        except Exception as exc:
            report.update(result='FAIL', failure={'type': type(exc).__name__, 'message': str(exc)[:500]})
            raise
        finally:
            stop.set(); reader.join(timeout=15)
            report['threads_joined'] = not reader.is_alive()
            report['concurrency_errors'] = errors
            if reader.is_alive():
                report['result'] = 'FAIL'; save(); raise TimeoutError('Observer did not stop; preserve test state')
            hub.close(); commands.close(); executor.close(); chats.close(); save()
    print(json.dumps({k: report[k] for k in ('result', 'verified_operations', 'elapsed_seconds')}), flush=True)


if __name__ == '__main__': main()
