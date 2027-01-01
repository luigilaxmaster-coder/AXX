"""Evaluate the optional Laya /v1/systemone adapter on a Dominican-Spanish corpus.

Two modes:
  * --endpoint-url http://host:port/v1/systemone : real already-running laya-serve
    endpoint (requires the owner to start it; this script never downloads weights).
  * --fixture : local deterministic HTTP stub to validate the adapter contract,
    transport, rate limits, latency measurement and consumption metrics.  It is
    NOT the Laya model; fixture accuracy is labelled as contract-only.

Without an endpoint (and without --fixture) the script reports BLOCKED and
never invents accuracy.
"""
from __future__ import annotations

import argparse
import json
import statistics
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.inference.systemone import DECISION_KINDS, LayaSystemOne

CORPUS: list[dict[str, Any]] = [
    {'kind': 'attention', 'text': 'Abre Excel', 'expected': 'direct_user'},
    {'kind': 'attention', 'text': 'Ajá, sigue', 'expected': 'backchannel'},
    {'kind': 'attention', 'text': '¿Qué hora es?', 'expected': 'question'},
    {'kind': 'attention', 'text': 'No, mejor la otra', 'expected': 'correction'},
    {'kind': 'attention', 'text': 'Espérate un chin', 'expected': 'stop_or_pause'},
    {'kind': 'attention', 'text': 'Dale, ok, entiendo', 'expected': 'backchannel'},
    {'kind': 'backchannel', 'text': 'Ajá, sigue trabajando', 'expected': 'backchannel'},
    {'kind': 'backchannel', 'text': 'Sigue trabajando mientras hago esto', 'expected': 'backchannel'},
    {'kind': 'backchannel', 'text': 'Para ya, detente', 'expected': 'interruption'},
    {'kind': 'backchannel', 'text': 'No, esa no, la anterior', 'expected': 'interruption'},
    {'kind': 'correction', 'text': 'No, mejor en la otra ventana', 'expected': 'change_target'},
    {'kind': 'correction', 'text': 'Déjalo así', 'expected': 'cancel_current'},
    {'kind': 'correction', 'text': 'Espérate un momento', 'expected': 'pause'},
    {'kind': 'correction', 'text': 'Abre Chrome', 'expected': 'none'},
    {'kind': 'quick_decision', 'text': 'Abre Excel', 'expected': 'reflex_priority'},
    {'kind': 'quick_decision', 'text': 'Resume este correo', 'expected': 'delegate_fast'},
    {'kind': 'quick_decision', 'text': 'Planifica y analiza la arquitectura', 'expected': 'delegate_reasoning'},
    {'kind': 'quick_decision', 'text': 'Eso de ahí', 'expected': 'clarify'},
    {'kind': 'semantic_endpoint', 'text': 'Abre Excel y busca la última cotización', 'expected': 'complete'},
    {'kind': 'semantic_endpoint', 'text': 'Abre...', 'expected': 'incomplete'},
    {'kind': 'semantic_endpoint', 'text': 'Para ya', 'expected': 'stop_requested'},
    {'kind': 'stale_context', 'text': 'Señala eso de ahí', 'expected': 'stale_window'},
    {'kind': 'stale_context', 'text': 'Señala el botón Enviar', 'expected': 'fresh'},
    {'kind': 'stale_context', 'text': 'La otra', 'expected': 'ambiguous'},
]


def _fixture_decision(kind: str, text: str) -> str:
    low = text.casefold().strip()
    if kind == 'attention':
        if 'abre' in low:
            return 'direct_user'
        if '?' in low or '¿' in low or 'qué hora' in low:
            return 'question'
        if any(w in low for w in ('no,', 'mejor')):
            return 'correction'
        if any(w in low for w in ('espera', 'espérate', 'para')):
            return 'stop_or_pause'
        if any(w in low for w in ('ajá', 'ok', 'entiendo', 'dale')):
            return 'backchannel'
        return 'other'
    if kind == 'backchannel':
        if any(w in low for w in ('sigue', 'continúa', 'continua')) and 'para' not in low:
            return 'backchannel'
        return 'interruption'
    if kind == 'correction':
        if 'otra' in low or 'otro' in low:
            return 'change_target'
        if 'déjalo' in low or 'dejalo' in low:
            return 'cancel_current'
        if any(w in low for w in ('espera', 'espérate')):
            return 'pause'
        if 'abre' in low:
            return 'none'
        return 'none'
    if kind == 'quick_decision':
        if 'abre' in low:
            return 'reflex_priority'
        if any(w in low for w in ('planifica', 'analiza', 'diseña')):
            return 'delegate_reasoning'
        if 'resume' in low:
            return 'delegate_fast'
        return 'clarify'
    if kind == 'semantic_endpoint':
        if 'para' in low:
            return 'stop_requested'
        if low.endswith('...'):
            return 'incomplete'
        return 'complete'
    if kind == 'stale_context':
        if 'otra' in low:
            return 'ambiguous'
        if 'eso' in low:
            return 'stale_window'
        return 'fresh'
    return 'other'


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != '/v1/systemone':
            self.send_response(404)
            self.end_headers()
            return
        try:
            length = int(self.headers.get('Content-Length') or 0)
            payload = json.loads(self.rfile.read(length).decode('utf-8'))
            state = payload.get('state') or {}
            questions = payload.get('questions') or {}
            kind = str(state.get('kind') or '')
            decision = _fixture_decision(kind, str(state.get('utterance') or ''))
            answers: dict[str, Any] = {}
            if kind == 'attention':
                answers = {'attention': {'choice': decision, 'confidence': 0.86},
                           'needs_response': {'choice': 'A' if decision != 'backchannel' else 'B', 'confidence': 0.82}}
            elif kind == 'backchannel':
                answers = {'backchannel': {'choice': 'A' if decision == 'backchannel' else 'B', 'confidence': 0.84},
                           'intent_after': {'choice': 'continue_working' if decision == 'backchannel' else 'cancel_task',
                                            'confidence': 0.8}}
            elif kind == 'correction':
                answers = {'correction': {'choice': decision, 'confidence': 0.83},
                           'is_correction': {'choice': 'B' if decision == 'none' else 'A', 'confidence': 0.8}}
            elif kind == 'quick_decision':
                answers = {'decision': {'choice': decision, 'confidence': 0.82},
                           'is_executable': {'choice': 'B' if decision == 'clarify' else 'A', 'confidence': 0.8}}
            elif kind == 'semantic_endpoint':
                answers = {'endpoint': {'choice': decision, 'confidence': 0.85},
                           'is_complete': {'choice': 'A' if decision == 'complete' else 'B', 'confidence': 0.82}}
            elif kind == 'stale_context':
                answers = {'context_freshness': {'choice': decision, 'confidence': 0.8},
                           'should_abstain': {'choice': 'B' if decision == 'fresh' else 'A', 'confidence': 0.78}}
            body = json.dumps({'answers': answers, 'routing': {'model': 'multilingual'},
                               'route': 'auto' if kind in ('attention', 'intent', 'semantic_endpoint') else 'review'}).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as exc:  # pragma: no cover - defensive fixture
            body = json.dumps({'error': type(exc).__name__}).encode('utf-8')
            self.send_response(422)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)


def serve_fixture() -> tuple[ThreadingHTTPServer, int]:
    server = ThreadingHTTPServer(('127.0.0.1', 0), FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def evaluate(adapter: LayaSystemOne, corpus: list[dict[str, Any]]) -> dict[str, Any]:
    latencies: list[float] = []
    rows: list[dict[str, Any]] = []
    correct = 0
    reviewed = 0
    failed = 0
    for case in corpus:
        result = adapter.evaluate(case['text'], kind=case['kind'], session_id='eval-laya')
        hit = bool(result.get('ok') and result.get('decision') == case['expected'])
        correct += 1 if hit else 0
        reviewed += 1 if result.get('route') == 'review' else 0
        failed += 0 if result.get('ok') else 1
        if result.get('latency_ms') is not None:
            latencies.append(float(result['latency_ms']))
        rows.append({'kind': case['kind'], 'text': case['text'], 'expected': case['expected'],
                     'decision': result.get('decision'), 'ok': bool(result.get('ok')),
                     'route': result.get('route'), 'confidence': result.get('confidence'),
                     'correct': hit, 'latency_ms': result.get('latency_ms'),
                     'error': result.get('error')})
    by_kind: dict[str, dict[str, Any]] = {}
    for row in rows:
        bucket = by_kind.setdefault(row['kind'], {'cases': 0, 'correct': 0, 'review': 0})
        bucket['cases'] += 1
        bucket['correct'] += 1 if row['correct'] else 0
        bucket['review'] += 1 if row['route'] == 'review' else 0
    for bucket in by_kind.values():
        bucket['accuracy'] = round(bucket['correct'] / bucket['cases'], 4) if bucket['cases'] else 0.0
    status = adapter.status()
    return {
        'cases': len(corpus), 'correct': correct,
        'accuracy': round(correct / len(corpus), 4) if corpus else 0.0,
        'review_rate': round(reviewed / len(corpus), 4) if corpus else 0.0,
        'failed': failed, 'by_kind': by_kind,
        'latency_ms': {'mean': round(statistics.mean(latencies), 3) if latencies else None,
                       'p50': round(statistics.median(latencies), 3) if latencies else None,
                       'p95': round(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)], 3) if latencies else None,
                       'max': round(max(latencies), 3) if latencies else None},
        'consumption': {'calls': status.get('calls'), 'queries': status.get('queries'),
                        'state_bytes': status.get('state_bytes'), 'failures': status.get('failures'),
                        'timeouts': status.get('timeouts'), 'rate_limited': status.get('rate_limited'),
                        'estimated_cost_usd': status.get('estimated_cost_usd', 0.0)},
        'rows': rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--endpoint-url', default='')
    parser.add_argument('--fixture', action='store_true')
    parser.add_argument('--out', default=str(ROOT / 'build' / 'laya-eval'))
    args = parser.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    if args.fixture:
        server, port = serve_fixture()
        base_url, endpoint = f'http://127.0.0.1:{port}', '/v1/systemone'
        model_label = 'fixture_stub_not_laya'
        mode = 'FIXTURE_CONTRACT_ONLY'
    elif args.endpoint_url:
        parsed = urllib.parse.urlsplit(args.endpoint_url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            raise SystemExit('URL de endpoint inválida')
        base_url = f'{parsed.scheme}://{parsed.netloc}'
        endpoint = parsed.path or '/v1/systemone'
        model_label = 'convaiinnovations/laya-multilingual (configured endpoint)'
        mode = 'REAL_ENDPOINT'
        server = None
    else:
        report = {'result': 'BLOCKED', 'reason': 'NO_LAY_SERVER_OR_FIXTURE',
                  'detail': ('Laya no está instalada ni hay endpoint /v1/systemone autorizado. '
                             'No se descargaron pesos. Usa --endpoint-url con laya-serve local o --fixture para validar el contrato.'),
                  'corpus_cases': len(CORPUS)}
        (out / 'LAYA_EVAL.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False))
        return 2
    try:
        adapter = LayaSystemOne(base_url=base_url, endpoint=endpoint, model=model_label,
                                timeout_ms=500, confidence_threshold=0.72,
                                max_calls_per_minute=120, max_calls_per_session=1000)
        report = evaluate(adapter, CORPUS)
        report.update({'result': 'PASS' if mode == 'FIXTURE_CONTRACT_ONLY' else 'MEASURED',
                       'mode': mode, 'model': model_label,
                       'note': ('Fixture stub determinista: valida contrato HTTP /v1/systemone, transporte, '
                                'métricas y fail-open; NO mide precisión de Laya ni español dominicano real. '
                                'La evaluación real requiere laya-serve y pesos autorizados.') if mode == 'FIXTURE_CONTRACT_ONLY'
                               else 'Medición contra endpoint Laya configurado; confirma modelo/versión en tu servidor.'})
        if server is not None:
            server.shutdown(); server.server_close()
    except Exception as exc:
        report = {'result': 'BLOCKED', 'mode': mode, 'error': type(exc).__name__ + ': ' + str(exc)[:160]}
    (out / 'LAYA_EVAL.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = [f"# Laya /v1/systemone evaluation ({report.get('mode')})", '',
             f"Result: **{report.get('result')}** · model: `{report.get('model')}` · cases: {report.get('cases')}",
             f"Accuracy: **{report.get('accuracy')}** · review rate: {report.get('review_rate')} · failures: {report.get('failed')}",
             f"Latency ms: {json.dumps(report.get('latency_ms'), ensure_ascii=False)}",
             f"Consumption: {json.dumps(report.get('consumption'), ensure_ascii=False)}", '',
             f"> {report.get('note')}"]
    (out / 'SUMMARY.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'rows'}, ensure_ascii=False))
    return 0 if report.get('result') in ('PASS', 'MEASURED') else 2


if __name__ == '__main__':
    raise SystemExit(main())
