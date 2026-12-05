"""AXX Magic Pen V7 — Per-Job Technical Inference Guardrails & Revision Cache.

Keeps Ollama Cloud Pay As You Go active without a global monthly cap, while enforcing
strict per-job technical limits (max paid calls, max repairs, max visual audits,
duplicate-revision audit suppression) so no single generation can burn hundreds of calls.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class JobBudgetExceededError(RuntimeError):
    """Raised when a single generation job attempts to exceed its technical call limit."""


class JobExecutionBudget:
    def __init__(
        self,
        *,
        max_paid_calls: int = 10,
        max_repairs: int = 1,
        max_visual_audits: int = 2,
        cache_path: Path | None = None,
    ) -> None:
        self.max_paid_calls = max(1, int(max_paid_calls))
        self.max_repairs = max(0, int(max_repairs))
        self.max_visual_audits = max(0, int(max_visual_audits))
        self.paid_calls = 0
        self.repairs = 0
        self.visual_audits = 0
        self.cache_hits = 0
        self.audited_revisions: set[str] = set()
        self.call_records: list[dict[str, Any]] = []
        self.cache_path = cache_path or Path('build/magic-pen-vie/v7-inference-cache.json')
        self._cache: dict[str, Any] = {}
        if self.cache_path.exists():
            try:
                self._cache = json.loads(self.cache_path.read_text(encoding='utf-8'))
            except Exception:
                self._cache = {}

    def cache_key(self, kind: str, payload: Any) -> str:
        blob = json.dumps({'kind': kind, 'payload': payload}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode('utf-8')).hexdigest()[:20]

    def get_cached(self, key: str) -> Any | None:
        if key in self._cache:
            self.cache_hits += 1
            return self._cache[key]
        return None

    def put_cached(self, key: str, value: Any) -> None:
        self._cache[key] = value
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self._cache, indent=2, ensure_ascii=False), encoding='utf-8')

    def check_call(self, kind: str, *, revision_hash: str | None = None) -> None:
        if self.paid_calls >= self.max_paid_calls:
            raise JobBudgetExceededError(
                f'Job technical limit reached: {self.paid_calls}/{self.max_paid_calls} paid calls.'
            )
        if kind == 'repair' and self.repairs >= self.max_repairs:
            raise JobBudgetExceededError(f'Job repair limit reached: {self.repairs}/{self.max_repairs}.')
        if kind == 'visual_audit':
            if self.visual_audits >= self.max_visual_audits:
                raise JobBudgetExceededError(f'Job visual audit limit reached: {self.visual_audits}/{self.max_visual_audits}.')
            if revision_hash and revision_hash in self.audited_revisions:
                raise JobBudgetExceededError(f'Duplicate visual audit blocked for unchanged revision {revision_hash[:12]}.')

    def record_call(self, kind: str, *, model: str, seconds: float, usd: float,
                    tokens: dict[str, Any] | None = None, revision_hash: str | None = None) -> None:
        self.paid_calls += 1
        if kind == 'repair':
            self.repairs += 1
        elif kind == 'visual_audit':
            self.visual_audits += 1
            if revision_hash:
                self.audited_revisions.add(revision_hash)
        self.call_records.append({
            'index': self.paid_calls, 'kind': kind, 'model': model,
            'seconds': seconds, 'estimated_usd': usd, 'tokens': tokens or {},
        })

    def summary(self) -> dict[str, Any]:
        in_tok = sum(int(r['tokens'].get('input_tokens', 0)) for r in self.call_records)
        out_tok = sum(int(r['tokens'].get('output_tokens', 0)) for r in self.call_records)
        usd = round(sum(float(r['estimated_usd']) for r in self.call_records), 5)
        secs = round(sum(float(r['seconds']) for r in self.call_records), 2)
        return {
            'paid_calls': self.paid_calls,
            'max_paid_calls': self.max_paid_calls,
            'repairs': self.repairs,
            'visual_audits': self.visual_audits,
            'cache_hits': self.cache_hits,
            'input_tokens': in_tok,
            'output_tokens': out_tok,
            'total_tokens': in_tok + out_tok,
            'estimated_usd': usd,
            'inference_seconds': secs,
            'calls': self.call_records,
        }
