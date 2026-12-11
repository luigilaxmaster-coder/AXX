"""Bounded data-only document specifications for the existing artifact writer."""
from __future__ import annotations

import json
import hashlib
from typing import Any


def validate_document_spec(spec: Any) -> dict[str, Any]:
    if not isinstance(spec, dict) or set(spec) - {'kind', 'title', 'sections', 'rows', 'slides'}:
        raise ValueError('Document specification contains unsupported fields')
    try:
        encoded = json.dumps(spec, ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError('Document specification must contain finite JSON data') from exc
    if len(encoded) > 65536:
        raise ValueError('Document specification exceeds 64 KiB')
    spec = json.loads(encoded)
    kind = spec.get('kind')
    if not isinstance(kind, str) or kind.lower().lstrip('.') not in {'md', 'markdown', 'html', 'csv', 'pdf', 'docx', 'xlsx', 'pptx'}:
        raise ValueError('Unsupported document format')
    title = spec.get('title')
    if not isinstance(title, str) or not title.strip() or len(title) > 200:
        raise ValueError('Document title must contain 1 to 200 characters')

    def texts(value: Any, count: int, length: int) -> bool:
        return isinstance(value, list) and len(value) <= count and all(isinstance(x, str) and len(x) <= length for x in value)

    if not texts(spec.get('sections', []), 100, 8000):
        raise ValueError('Document sections must be bounded text entries')
    rows = spec.get('rows', [])
    if (not isinstance(rows, list) or len(rows) > 500
            or any(not isinstance(row, list) or len(row) > 100
                   or any(type(cell) not in (str, int, float, bool) or isinstance(cell, str) and len(cell) > 8000 for cell in row) for row in rows)):
        raise ValueError('Document rows must contain bounded scalar cells')
    slides = spec.get('slides', [])
    if (not isinstance(slides, list) or len(slides) > 50
            or any(not isinstance(slide, dict) or set(slide) - {'title', 'bullets'}
                   or not isinstance(slide.get('title'), str) or len(slide['title']) > 200
                   or not texts(slide.get('bullets', []), 50, 8000) for slide in slides)):
        raise ValueError('Document slides must contain bounded titles and bullets')
    return dict(spec, kind=kind.lower().lstrip('.'))


def document_spec_hash(spec: Any) -> str:
    normalized = validate_document_spec(spec)
    return hashlib.sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
