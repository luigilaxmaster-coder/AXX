"""Correlated JSONL telemetry, resource sampling, and SHA-256 manifest helpers for PROJECT OMEGA."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
import threading
import time
import uuid
import psutil


class OmegaTelemetry:
    """Thread-safe correlated event logger synchronized with video recording offset."""

    def __init__(self, run_dir: Path, mission_id: str, trace_id: str | None = None):
        self.run_dir = Path(run_dir).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        for sub in ('clips', 'screenshots', 'artifacts', 'logs', 'workspace'):
            (self.run_dir / sub).mkdir(exist_ok=True)
        self.mission_id = mission_id
        self.trace_id = trace_id or f'trace-{uuid.uuid4().hex[:12]}'
        self.t0_monotonic = time.monotonic()
        self.recording_start_monotonic: float | None = None
        self._lock = threading.Lock()
        self.chapters: list[dict] = []
        self.execution_path = self.run_dir / 'execution.jsonl'
        self.actions_path = self.run_dir / 'actions.jsonl'
        self.agent_events_path = self.run_dir / 'agent-events.jsonl'
        self.provider_usage_path = self.run_dir / 'provider-usage.jsonl'

    def mark_recording_started(self, monotonic_ts: float | None = None) -> None:
        with self._lock:
            self.recording_start_monotonic = monotonic_ts if monotonic_ts is not None else time.monotonic()

    def video_offset_ms(self, now_mono: float | None = None) -> int:
        ts = now_mono if now_mono is not None else time.monotonic()
        base = self.recording_start_monotonic if self.recording_start_monotonic is not None else self.t0_monotonic
        return max(0, int(round((ts - base) * 1000.0)))

    def add_chapter(self, title: str, act_id: str = 'AXX') -> dict:
        now_m = time.monotonic()
        chap = {
            'title': title,
            'act_id': act_id,
            'offset_ms': self.video_offset_ms(now_m),
            'timestamp_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        with self._lock:
            self.chapters.append(chap)
        return chap

    def _append_jsonl(self, path: Path, payload: dict) -> dict:
        now_m = time.monotonic()
        record = {
            'event_id': uuid.uuid4().hex[:16],
            'trace_id': self.trace_id,
            'mission_id': self.mission_id,
            'timestamp_monotonic': round(now_m, 6),
            'timestamp_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
            'video_offset_ms': self.video_offset_ms(now_m),
            **payload,
        }
        line = json.dumps(record, ensure_ascii=False) + '\n'
        with self._lock:
            with path.open('a', encoding='utf-8') as f:
                f.write(line)
        return record

    def log_execution(
        self,
        *,
        act_id: str,
        event_type: str,
        execution_status: str,
        verification_status: str = 'NOT_VERIFIED',
        action_id: str = '',
        details: dict | None = None,
    ) -> dict:
        return self._append_jsonl(self.execution_path, {
            'act_id': act_id,
            'action_id': action_id,
            'event_type': event_type,
            'execution_status': execution_status,
            'verification_status': verification_status,
            'details': details or {},
        })

    def log_action(
        self,
        *,
        act_id: str,
        action_id: str,
        tool: str,
        execution_status: str,
        verification_status: str,
        latency_ms: float = 0.0,
        details: dict | None = None,
    ) -> dict:
        return self._append_jsonl(self.actions_path, {
            'act_id': act_id,
            'action_id': action_id,
            'event_type': 'action.recorded',
            'tool': tool,
            'execution_status': execution_status,
            'verification_status': verification_status,
            'latency_ms': round(float(latency_ms), 3),
            'details': details or {},
        })

    def log_agent_event(
        self,
        *,
        act_id: str,
        phase: str,
        event_type: str,
        execution_status: str,
        verification_status: str = 'NOT_VERIFIED',
        action_id: str = '',
        details: dict | None = None,
    ) -> dict:
        return self._append_jsonl(self.agent_events_path, {
            'act_id': act_id,
            'action_id': action_id,
            'phase': phase,
            'event_type': event_type,
            'execution_status': execution_status,
            'verification_status': verification_status,
            'details': details or {},
        })

    def log_provider_usage(
        self,
        *,
        act_id: str,
        provider: str,
        model: str,
        status: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: float = 0.0,
        details: dict | None = None,
    ) -> dict:
        return self._append_jsonl(self.provider_usage_path, {
            'act_id': act_id,
            'action_id': '',
            'event_type': 'provider.usage',
            'provider': provider,
            'model': model,
            'execution_status': status,
            'verification_status': 'CONFIRMED' if status in ('ok', 'cached', 'quota_read') else 'NOT_VERIFIED',
            'input_tokens': int(input_tokens),
            'output_tokens': int(output_tokens),
            'latency_ms': round(float(latency_ms), 3),
            'details': details or {},
        })


class ResourceSampler:
    """Periodic CPU/RAM telemetry sampler writing resource-metrics.csv."""

    def __init__(self, telemetry: OmegaTelemetry, interval_sec: float = 0.5):
        self.telemetry = telemetry
        self.csv_path = telemetry.run_dir / 'resource-metrics.csv'
        self.interval = max(0.2, float(interval_sec))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.samples: list[dict] = []

    def start(self) -> None:
        psutil.cpu_percent(interval=None)
        with self.csv_path.open('w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['timestamp_utc', 'video_offset_ms', 'cpu_percent', 'process_rss_mib', 'system_ram_used_mib', 'system_ram_percent', 'gpu_status'])
        self._thread = threading.Thread(target=self._loop, name='omega-resource-sampler', daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        proc = psutil.Process()
        while not self._stop.is_set():
            cpu = psutil.cpu_percent(interval=None)
            vm = psutil.virtual_memory()
            rss = proc.memory_info().rss / (1024 * 1024)
            row = {
                'timestamp_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
                'video_offset_ms': self.telemetry.video_offset_ms(),
                'cpu_percent': round(cpu, 2),
                'process_rss_mib': round(rss, 2),
                'system_ram_used_mib': round((vm.total - vm.available) / (1024 * 1024), 2),
                'system_ram_percent': round(vm.percent, 2),
                'gpu_status': 'NOT_SUPPORTED_ON_IRIS_XE',
            }
            self.samples.append(row)
            with self.csv_path.open('a', encoding='utf-8', newline='') as f:
                csv.writer(f).writerow([
                    row['timestamp_utc'],
                    row['video_offset_ms'],
                    row['cpu_percent'],
                    row['process_rss_mib'],
                    row['system_ram_used_mib'],
                    row['system_ram_percent'],
                    row['gpu_status'],
                ])
            self._stop.wait(self.interval)

    def stop(self) -> dict:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3.0)
        cpus = [s['cpu_percent'] for s in self.samples]
        rss = [s['process_rss_mib'] for s in self.samples]
        return {
            'sample_count': len(self.samples),
            'cpu_avg_percent': round(sum(cpus) / len(cpus), 2) if cpus else 0.0,
            'cpu_peak_percent': round(max(cpus), 2) if cpus else 0.0,
            'rss_peak_mib': round(max(rss), 2) if rss else 0.0,
            'gpu_vram': 'UNKNOWN (Intel Iris Xe host; no nvidia-smi)',
        }


def compute_checksums(run_dir: Path) -> Path:
    """Compute SHA-256 for every artifact file in run_dir and save checksums.sha256."""
    run_dir = Path(run_dir).resolve()
    out = run_dir / 'checksums.sha256'
    lines = []
    for path in sorted(p for p in run_dir.rglob('*') if p.is_file() and p != out):
        rel = path.relative_to(run_dir).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f'{digest}  {rel}')
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return out
