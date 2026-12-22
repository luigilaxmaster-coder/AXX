"""Real source-runtime checks with synthetic inputs and isolated Axx state.

No login/logout, account configuration edits, real screen capture, paid fallback,
or model download. This is not acceptance of the installed native application.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import uuid
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.connect.provider import CodexProvider
from backend.magic_pen import MagicPenService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--mode', choices=('pen-2d', 'pen-3d'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    os.environ['AXX_CODEX_PATH'] = str(args.runtime.resolve(strict=True))
    report = {'scope': 'REAL_SOURCE_RUNTIME_SYNTHETIC_INPUT', 'native': 'NOT_RUN',
              'mode': args.mode, 'model': args.model, 'paid_fallback': False,
              'source_sha256': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                  for name in ('backend/connect/provider.py', 'backend/magic_pen.py')}}
    with tempfile.TemporaryDirectory(prefix='axx-functional-provider-') as tmp:
        provider = CodexProvider(None, Path(tmp) / 'state.db', tmp)
        service = None
        try:
            status = provider.status()
            report['runtime'] = status.get('runtime')
            if not status.get('authenticated'):
                raise RuntimeError('Managed ChatGPT authentication unavailable')
            if args.model not in status.get('models', []):
                raise RuntimeError('Selected model absent from runtime catalogue')
            service = MagicPenService(Path(tmp) / 'artifacts', codex_provider=provider)
            image = Image.new('RGB', (96, 64), 'white')
            draw = ImageDraw.Draw(image)
            draw.rectangle((12, 12, 42, 52), fill='#d33b36')
            draw.ellipse((56, 16, 84, 44), fill='#2878c8')
            document = service.acquire(image, {'id': 'synthetic-owned-fixture'})
            document = service.save({'id': document['id'], 'expected_revision': 1,
                'selection': {'shape': 'rect', 'bounds': [0, 0, 96, 64]}, 'strokes': []})
            if args.mode == 'pen-2d':
                # Reproduce the owner's persisted 2D-only aptitude without
                # modifying, deleting or upgrading that real aptitude record.
                service.caps.verify('@codex', args.model, 'scene_3d', False,
                                    'Isolated reproduction of existing 2D-only aptitude', mode='json_2d')
            question = ('Explica en español las dos figuras de la imagen con dos pasos y un diagrama 2D.'
                        if args.mode == 'pen-2d' else
                        'Crea un modelo 3D sencillo de un cubo azul con dos pasos que expliquen su forma. Geometría conceptual, sin afirmar calidad profesional.')
            request = {'id': document['id'], 'revision': document['revision'], 'request_id': uuid.uuid4().hex,
                       'question': question, 'provider': '@codex', 'model': args.model,
                       'selection_mode': 'manual', 'format': 'presentation', 'effort': 'auto'}
            if args.mode == 'pen-3d':
                request.update(input_mode='text', requested_quality='draft')
            started = time.monotonic()
            result = service.start(request)
            deadline = started + (260 if args.mode == 'pen-3d' else 85)
            while result.get('state') == 'running' and time.monotonic() < deadline:
                time.sleep(.1)
                result = service.query({'id': document['id'], 'query_id': result['id']})
            if result.get('state') == 'running':
                service.cancel({'id': document['id'], 'query_id': result['id']})
                result = service.query({'id': document['id'], 'query_id': result['id']})
            presentation = result.get('presentation') or {}
            scene = presentation.get('scene') or {}
            report.update(state=result.get('state'), error=result.get('error'),
                          elapsed_seconds=round(time.monotonic() - started, 2),
                          steps=len(presentation.get('steps', [])), scene_objects=len(scene.get('objects', [])),
                          scene_document_ref=result.get('scene_document_ref'), usage=result.get('usage'),
                          generation_trace=result.get('generation_trace'),
                          plan_sha256=hashlib.sha256(json.dumps(presentation, sort_keys=True).encode()).hexdigest())
            report['verified'] = result.get('state') == 'completed' and bool(presentation.get('steps'))
            if args.mode == 'pen-3d':
                report['verified'] = report['verified'] and bool(scene.get('objects'))
            report['professional_quality'] = 'NOT_ESTABLISHED'
        except Exception as exc:
            report.update(verified=False, error_type=type(exc).__name__, error=str(exc)[:500])
        finally:
            if service:
                service.close()
            provider.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report.get('verified') else 1


if __name__ == '__main__':
    raise SystemExit(main())
