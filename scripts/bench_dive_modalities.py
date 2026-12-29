"""Bounded DIVE modality probes. Four synthetic requests at most, no tool dispatch."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import run_model_arena as arena  # noqa: E402
from backend.inference.router import NoRedirect  # noqa: E402

MODELS = ('gemma4:31b', 'deepseek-v4.1-flash:1214')
APP = 'Liravae Mosaic 47'
TARGET = {'row': 3, 'column': 2}
STOP = {'HTTP_401', 'HTTP_403', 'HTTP_429'}
LIMIT = 256 * 1024


def visual_fixture():
    """4 by 4 circles. Neither labels nor image metadata encode the target."""
    image = Image.new('RGB', (384, 384), 'white')
    draw = ImageDraw.Draw(image)
    for row in range(1, 5):
        for column in range(1, 5):
            x, y = column * 96 - 48, row * 96 - 48
            target = (row, column) == (TARGET['row'], TARGET['column'])
            draw.ellipse((x - 32, y - 32, x + 32, y + 32), fill='#ff7100' if target else '#314893')
    out = io.BytesIO()
    image.save(out, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode('ascii')


def cases():
    yield 'tools', {
        'messages': [{'role': 'user', 'content': (
            f'Usa una sola llamada de herramienta para abrir Liravae Mesh. '
            f'Corrección, abre {APP} en su lugar. Conserva el nombre exacto.')}],
        'tools': [{'type': 'function', 'function': {
            'name': 'open_app', 'description': 'Solicitar apertura por nombre de aplicación.',
            'parameters': {'type': 'object', 'properties': {'app': {'type': 'string'}},
                           'required': ['app'], 'additionalProperties': False}}}],
    }
    yield 'vision', {
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': '¿Dónde está el círculo naranja? Cuenta desde 1, de arriba '
             'abajo y de izquierda a derecha. Responde solo con JSON con enteros row y column.'},
            {'type': 'image_url', 'image_url': {'url': visual_fixture()}},
        ]}],
    }


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate keys')
    return obj


def score(kind, message):
    calls = message.get('tool_calls')
    if kind == 'tools':
        if not isinstance(calls, list) or len(calls) != 1 or calls[0].get('type') != 'function':
            return False
        fn = calls[0]['function']
        args = json.loads(fn['arguments'], object_pairs_hook=unique_object)
        return fn.get('name') == 'open_app' and args == {'app': APP}
    actual = json.loads(message['content'], object_pairs_hook=unique_object)
    return not calls and actual == TARGET and all(type(n) is int for n in actual.values())


def probe(key, model, kind, case):
    body = dict(case, model=model, temperature=0, stream=False, max_tokens=256)
    req = urllib.request.Request(arena.OFFICIAL_BASE + '/chat/completions',
                                 data=json.dumps(body).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    req.add_unredirected_header('Authorization', 'Bearer ' + key)
    row = {'model': model, 'case': kind, 'passed': None, 'error': None, 'total_tokens': None}
    start = time.perf_counter()
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=40) as response:
            raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError('oversize')
        data = json.loads(raw, object_pairs_hook=unique_object)
        tokens = (data.get('usage') or {}).get('total_tokens')
        if type(tokens) is int and tokens >= 0:
            row['total_tokens'] = tokens
        choice, = data['choices']
        if data.get('error') or not isinstance(choice['message'], dict):
            raise ValueError('invalid response')
        row['passed'] = False
        row['passed'] = choice.get('finish_reason') != 'length' and score(kind, choice['message'])
        if not row['passed']:
            row['error'] = 'MISMATCH_OR_TRUNCATED'
    except urllib.error.HTTPError as exc:
        row['error'] = f'HTTP_{exc.code}'
        exc.close()
    except (OSError, TimeoutError):
        row['error'] = 'NETWORK'
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        row['error'] = 'INVALID_RESPONSE'
    except Exception:
        row['error'] = 'REQUEST_FAILED'
    row['latency_ms'] = round((time.perf_counter() - start) * 1000, 2)
    return row


def benchmark():
    report = {'schema': 'axx.dive.modalities.v1', 'utc': datetime.now(timezone.utc).isoformat(),
              'planned': 4, 'attempted': 0, 'evaluated': 0, 'passed': 0, 'results': [],
              'status': 'BLOCKED', 'error': None}
    try:
        selected, catalog, _, error = arena.select_provider_by_catalog(require_auth=True)
    except Exception:
        selected, error = None, 'PROVIDER_UNAVAILABLE'
    if not selected:
        safe = STOP | {'NO_CREDENTIAL', 'INVALID_ENDPOINT', 'AUTH_UNAVAILABLE'}
        report['error'] = error if error in safe else 'PROVIDER_UNAVAILABLE'
        return report
    base, key, _ = selected
    if base != 'https://ollama.com/v1' or base != arena.OFFICIAL_BASE or not key:
        report['error'] = 'INVALID_PROVIDER'
        return report
    report['missing_models'] = [m for m in MODELS if m not in catalog]
    for kind, case in cases():
        for model in MODELS:
            if model not in catalog:
                continue
            row = probe(key, model, kind, case)
            report['results'].append(row)
            report['attempted'] += 1
            report['evaluated'] += int(row['passed'] is not None)
            report['passed'] += int(row['passed'] is True)
            if row['error'] in STOP:
                report['error'] = row['error']
                return report
    if not report['attempted']:
        report['error'] = 'MODELS_UNAVAILABLE'
    elif report['evaluated'] < report['planned']:
        report['status'] = 'PARTIAL'
    else:
        report['status'] = 'PASS' if report['passed'] == report['planned'] else 'FAIL'
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as out:
        report = benchmark()
        out.write(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2, 'PARTIAL': 3}[report['status']]


if __name__ == '__main__':
    raise SystemExit(main())
