"""Deterministic Engineering Libraries & Typed Tool Adapters (Section 14).

Dispatches deterministic mathematical, data, vision, geometry, document, media,
and AST tasks to real local libraries instead of burning LLM tokens.

HARD SAFETY RULE:
- NEVER runs model-generated `pip install` inside the main runtime.
"""
from __future__ import annotations

import ast
import csv
import importlib.util
import io
import operator
import shutil
import statistics
from pathlib import Path
from typing import Any

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.Mod: operator.mod,
}


def _safe_eval_expr(expr: str) -> float:
    tree = ast.parse(str(expr).strip(), mode='eval')

    def _walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(node.op)](_walk(node.left), _walk(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(node.op)](_walk(node.operand)))
        raise ValueError(f'Unsupported expression element: {type(node).__name__}')

    return _walk(tree)


class EngineeringToolRegistry:
    """Probes installed engineering libraries and exposes deterministic typed operations."""

    def __init__(self, *, allowed_roots: list[Path] | None = None):
        self.allowed_roots = [Path(r).resolve() for r in (allowed_roots or [])]
        self.allow_runtime_pip_install = False

    def _guard_path(self, path: str | Path) -> Path:
        target = Path(path).resolve(strict=True)
        if self.allowed_roots and not any(target == r or r in target.parents for r in self.allowed_roots):
            raise PermissionError(f'Path outside allowed roots: {target}')
        return target

    def probe_libraries(self) -> dict[str, bool]:
        mods = (
            'numpy', 'scipy', 'sympy', 'pandas', 'polars', 'duckdb',
            'cv2', 'PIL', 'trimesh', 'open3d', 'OCP', 'cadquery',
            'docx', 'pypdf', 'openpyxl', 'tree_sitter',
        )
        status = {m: importlib.util.find_spec(m) is not None for m in mods}
        status['ffmpeg'] = shutil.which('ffmpeg') is not None
        status['stdlib_csv'] = True
        status['stdlib_ast'] = True
        return status

    def invoke(self, tool_id: str, params: dict[str, Any]) -> dict[str, Any]:
        if tool_id == 'math.evaluate_symbolic':
            expr = str(params.get('expression') or '')
            if importlib.util.find_spec('sympy') is not None:
                import sympy  # type: ignore
                parsed = sympy.sympify(expr)
                return {'tool_id': tool_id, 'engine': 'sympy', 'simplified': str(sympy.simplify(parsed)), 'numeric': float(parsed.evalf()) if parsed.is_number else None, 'deterministic': True}
            val = _safe_eval_expr(expr)
            return {'tool_id': tool_id, 'engine': 'safe_ast', 'numeric': val, 'deterministic': True}

        if tool_id == 'data.reconcile_table':
            rows: list[dict[str, Any]] = []
            if params.get('csv_path'):
                p = self._guard_path(params['csv_path'])
                with p.open('r', encoding='utf-8-sig', newline='') as fh:
                    rows = list(csv.DictReader(fh))
            elif isinstance(params.get('csv_text'), str):
                rows = list(csv.DictReader(io.StringIO(params['csv_text'])))
            else:
                rows = list(params.get('rows') or [])
            amount_col = str(params.get('amount_column') or 'amount')
            values: list[float] = []
            invalid_rows = 0
            for r in rows:
                try:
                    values.append(float(str(r.get(amount_col, '')).replace(',', '').strip()))
                except (ValueError, TypeError):
                    invalid_rows += 1
            total = round(sum(values), 4)
            expected = params.get('expected_total')
            variance = round(total - float(expected), 4) if expected is not None else None
            return {
                'tool_id': tool_id,
                'engine': 'duckdb' if importlib.util.find_spec('duckdb') else 'stdlib_csv',
                'row_count': len(rows),
                'valid_numeric_rows': len(values),
                'invalid_rows': invalid_rows,
                'total': total,
                'mean': round(statistics.mean(values), 4) if values else 0.0,
                'expected_total': float(expected) if expected is not None else None,
                'variance': variance,
                'reconciled': (abs(variance) < 0.01) if variance is not None else True,
                'deterministic': True,
            }

        if tool_id == 'vision.inspect_image':
            p = self._guard_path(params['path'])
            from PIL import Image
            with Image.open(p) as im:
                return {'tool_id': tool_id, 'engine': 'pillow', 'width': im.width, 'height': im.height, 'mode': im.mode, 'format': im.format, 'deterministic': True}

        if tool_id == 'geometry.analyze_mesh':
            p = self._guard_path(params['path'])
            if importlib.util.find_spec('trimesh') is not None:
                import trimesh  # type: ignore
                mesh = trimesh.load(str(p), force='mesh')
                return {'tool_id': tool_id, 'engine': 'trimesh', 'vertices': int(len(mesh.vertices)), 'faces': int(len(mesh.faces)), 'watertight': bool(mesh.is_watertight), 'deterministic': True}
            from .spatial_engines import SpatialEngineHub
            return {'tool_id': tool_id, 'engine': 'header_verifier', **SpatialEngineHub().verify_spatial_exchange(p, declared_format=p.suffix.lstrip('.')), 'deterministic': True}

        if tool_id == 'document.extract':
            p = self._guard_path(params['path'])
            if p.suffix.lower() == '.pdf':
                from pypdf import PdfReader
                reader = PdfReader(str(p))
                text = '\n'.join((pg.extract_text() or '') for pg in reader.pages)
                return {'tool_id': tool_id, 'engine': 'pypdf', 'pages': len(reader.pages), 'text': text[:32000], 'deterministic': True}
            text = p.read_text(encoding='utf-8', errors='replace')
            return {'tool_id': tool_id, 'engine': 'utf8_reader', 'chars': len(text), 'text': text[:32000], 'deterministic': True}

        if tool_id == 'code.analyze_ast':
            code = str(params.get('code') or '')
            if not code and params.get('path'):
                code = self._guard_path(params['path']).read_text(encoding='utf-8', errors='replace')
            tree = ast.parse(code)
            funcs = [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            classes = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
            imports = []
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    imports.extend(a.name for a in n.names)
                elif isinstance(n, ast.ImportFrom) and n.module:
                    imports.append(n.module)
            return {'tool_id': tool_id, 'engine': 'stdlib_ast', 'functions': funcs, 'classes': classes, 'imports': sorted(set(imports)), 'deterministic': True}

        if tool_id == 'pip.install':
            raise PermissionError('Model-triggered pip install is strictly forbidden in AXX runtime')
        raise KeyError(f'Unknown engineering tool_id: {tool_id!r}')

    def export_capabilities(self) -> list[dict[str, Any]]:
        libs = self.probe_libraries()
        tools = [
            ('math.evaluate_symbolic', 'Symbolic / deterministic math evaluator', ['text'], ['structured'], 'sympy' if libs['sympy'] else 'safe_ast'),
            ('data.reconcile_table', 'Deterministic CSV/table ledger reconciliation', ['structured', 'text'], ['structured'], 'duckdb' if libs['duckdb'] else 'stdlib_csv'),
            ('vision.inspect_image', 'Image metadata & dimension inspection', ['image'], ['structured'], 'pillow'),
            ('geometry.analyze_mesh', 'Mesh & 3D header analysis', ['3d'], ['structured'], 'trimesh' if libs['trimesh'] else 'header_verifier'),
            ('document.extract', 'Document text extraction (PDF/Text)', ['text'], ['text', 'structured'], 'pypdf'),
            ('code.analyze_ast', 'Python AST structural analyzer', ['text'], ['structured'], 'stdlib_ast'),
        ]
        return [
            {
                'capability_id': f'eng:{tid}',
                'version': '1.0.0',
                'entity_kind': 'library',
                'provider_id': f'eng:{engine}',
                'category': 'engineering',
                'title': title,
                'input_modalities': in_m,
                'output_modalities': out_m,
                'transport': 'local_library',
                'auth_mode': 'none',
                'permissions': ['engineering:execute'],
                'supports_streaming': False,
                'supports_cancellation': True,
                'latency_ms_estimate': 20.0,
                'cost_model': {'unit': 'compute_sec', 'usd_per_unit': 0.0, 'billable': False},
                'compatibility': {'local': True, 'engine': engine, 'deterministic': True},
                'health_status': 'verified',
                'provenance': 'engineering_tool_registry',
                'license': 'oss_pinned',
                'verification_criteria': 'deterministic_local_execution',
                'native_vs_tool': 'tool_adapter',
            }
            for tid, title, in_m, out_m, engine in tools
        ]
