"""General Forgotten Work Intelligence for AXX OMNIS.

Detects forgotten requirements beyond typed file criteria:
- missing deliverables / artifacts
- partial implementations (NotImplementedError / empty pass stubs)
- disconnected functions/routes never referenced
- missing tests for delivered modules
- protected prefix regressions (confirmed artifact altered/removed)

Unverified model-assisted observations are strictly tagged as 'hypothesis' /
'pending_review'. Random TODO comments are never converted into obligations.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from typing import Any, Callable


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit_forgotten_work(
    workspace: str | Path,
    requirements: list[dict[str, Any]],
    *,
    confirmed_artifacts: dict[str, str] | None = None,
    runtime_checks: list[Callable[[Path], dict[str, Any]]] | None = None,
    model_auditor: Callable[[list[dict[str, Any]], list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Run deterministic software audits and optional model-assisted hypothesis checks."""
    root = Path(workspace).resolve()
    findings: list[dict[str, Any]] = []
    hypotheses: list[dict[str, Any]] = []

    # 1. Protected confirmed prefix check
    for rel_path, expected_sha in (confirmed_artifacts or {}).items():
        target = root / rel_path
        if not target.is_file():
            findings.append({
                'kind': 'protected_file_regression',
                'severity': 'critical',
                'classification': 'verified_omission',
                'requirement_id': 'confirmed_prefix',
                'path': rel_path,
                'evidence': 'Confirmed artifact disappeared from workspace',
            })
        elif _sha256_file(target) != expected_sha:
            findings.append({
                'kind': 'protected_file_regression',
                'severity': 'critical',
                'classification': 'verified_omission',
                'requirement_id': 'confirmed_prefix',
                'path': rel_path,
                'evidence': f'Confirmed artifact digest changed (expected {expected_sha[:12]})',
            })

    # 2. Requirement-linked deterministic software verification
    for req in requirements:
        req_id = str(req.get('id') or 'unnamed')
        kind = req.get('kind', 'artifact')
        rel = req.get('path')

        if rel:
            target = root / rel
            if not target.is_file():
                findings.append({
                    'kind': 'missing_artifact',
                    'severity': 'high',
                    'classification': 'verified_omission',
                    'requirement_id': req_id,
                    'path': rel,
                    'evidence': f'Expected deliverable {rel} does not exist',
                })
                continue

            if target.suffix == '.py':
                src = target.read_text(encoding='utf-8', errors='replace')
                try:
                    tree = ast.parse(src, filename=str(target))
                except SyntaxError as exc:
                    findings.append({
                        'kind': 'syntax_error',
                        'severity': 'critical',
                        'classification': 'verified_omission',
                        'requirement_id': req_id,
                        'path': rel,
                        'evidence': f'Python syntax error at line {exc.lineno}',
                    })
                    continue

                # Check for required symbols and partial stub implementations
                defined_funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        defined_funcs[node.name] = node
                        if _is_stub_function(node):
                            findings.append({
                                'kind': 'partial_implementation',
                                'severity': 'high',
                                'classification': 'verified_omission',
                                'requirement_id': req_id,
                                'path': rel,
                                'symbol': node.name,
                                'evidence': f'Function {node.name} is an unimplemented stub (pass / NotImplementedError)',
                            })

                for sym in req.get('required_symbols') or []:
                    if sym not in defined_funcs:
                        findings.append({
                            'kind': 'missing_symbol',
                            'severity': 'high',
                            'classification': 'verified_omission',
                            'requirement_id': req_id,
                            'path': rel,
                            'symbol': sym,
                            'evidence': f'Required symbol {sym} not defined in {rel}',
                        })

                # Check wiring/connectivity if caller_path is declared
                caller_rel = req.get('must_be_referenced_in')
                if caller_rel:
                    caller_path = root / caller_rel
                    caller_text = caller_path.read_text(encoding='utf-8', errors='replace') if caller_path.is_file() else ''
                    for sym in req.get('required_symbols') or []:
                        if sym not in caller_text:
                            findings.append({
                                'kind': 'disconnected_symbol',
                                'severity': 'high',
                                'classification': 'verified_omission',
                                'requirement_id': req_id,
                                'path': caller_rel,
                                'symbol': sym,
                                'evidence': f'Symbol {sym} is not wired/referenced in {caller_rel}',
                            })

        if kind == 'test_required':
            test_rel = req.get('test_path')
            if not test_rel or not (root / test_rel).is_file():
                findings.append({
                    'kind': 'missing_tests',
                    'severity': 'medium',
                    'classification': 'verified_omission',
                    'requirement_id': req_id,
                    'path': test_rel or '',
                    'evidence': f'Required test file {test_rel} is missing',
                })

        if kind == 'route_wired':
            route_path = req.get('route')
            router_file = req.get('router_file')
            if router_file and route_path:
                rf = root / router_file
                text = rf.read_text(encoding='utf-8', errors='replace') if rf.is_file() else ''
                if route_path not in text:
                    findings.append({
                        'kind': 'unwired_route',
                        'severity': 'high',
                        'classification': 'verified_omission',
                        'requirement_id': req_id,
                        'path': router_file,
                        'evidence': f'Required route {route_path} is not registered in {router_file}',
                    })

    # 2b. Optional deterministic runtime behavior checks
    for check_fn in (runtime_checks or []):
        res = check_fn(root)
        if not res.get('passed'):
            findings.append({
                'kind': 'runtime_behavior_failure',
                'severity': str(res.get('severity', 'high')),
                'classification': 'verified_omission',
                'requirement_id': str(res.get('requirement_id', 'runtime')),
                'path': str(res.get('path', '')),
                'evidence': str(res.get('evidence', 'Runtime check failed'))[:500],
            })

    # 3. Optional model-assisted review: strictly stored as hypotheses unless verified
    if model_auditor is not None:
        raw_model_items = model_auditor(requirements, findings) or []
        for item in raw_model_items:
            if not isinstance(item, dict):
                continue
            hypotheses.append({
                'kind': str(item.get('kind', 'semantic_gap')),
                'severity': str(item.get('severity', 'medium')),
                'classification': 'hypothesis',
                'pending_review': True,
                'requirement_id': str(item.get('requirement_id', 'unknown')),
                'evidence': str(item.get('evidence', ''))[:500],
            })

    return {
        'workspace': str(root),
        'verified_findings': findings,
        'hypotheses': hypotheses,
        'has_verified_omissions': len(findings) > 0,
        'todo_comments_converted_to_obligations': 0,
    }


def _is_stub_function(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    body = [stmt for stmt in node.body if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str))]
    if not body:
        return True
    if len(body) == 1:
        stmt = body[0]
        if isinstance(stmt, ast.Pass):
            return True
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
            return True
        if isinstance(stmt, ast.Raise):
            exc = stmt.exc
            if isinstance(exc, ast.Name) and exc.id == 'NotImplementedError':
                return True
            if isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name) and exc.func.id == 'NotImplementedError':
                return True
    return False
