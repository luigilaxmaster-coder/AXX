"""AXX Magic Pen — Persistent Geometric Knowledge Library (Versioned Procedural Recipes).

Stores verified, candidate, and rejected geometric recipes on disk with rollback and
strict isolation: a failed or unverified generation can NEVER overwrite an approved recipe.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
from pathlib import Path
from typing import Any


class GeometricKnowledgeLibrary:
    """Disk-persisted versioned recipe store separating approved, candidate, and rejected recipes."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._save({'schema': 'axx.geometric_knowledge.v1', 'approved': {}, 'candidates': {}, 'rejected': {}, 'history': []})

    def _load(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding='utf-8'))

    def _save(self, data: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + '.tmp')
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
        tmp.replace(self.path)

    def register_candidate(
        self,
        *,
        recipe_id: str,
        family: str,
        parameters: dict[str, Any],
        operators: list[str],
        materials: list[str],
        anchors: list[str],
        provenance: str,
        license_name: str = 'internal-procedural',
        units: str = 'unitless',
        constraints: list[str] | None = None,
        references: list[str] | None = None,
        quality_level: str = 'candidate',
    ) -> dict[str, Any]:
        data = self._load()
        entry = {
            'id': recipe_id,
            'family': family,
            'version': len([h for h in data['history'] if h.get('id') == recipe_id]) + 1,
            'state': 'candidate',
            'parameters': copy.deepcopy(parameters),
            'units': units,
            'operators': list(operators),
            'materials': list(materials),
            'anchors': list(anchors),
            'constraints': list(constraints or []),
            'provenance': provenance,
            'license': license_name,
            'references': list(references or []),
            'quality_level': quality_level,
            'works_for': [],
            'fails_for': [],
            'updated_at': round(time.time(), 2),
        }
        entry['sha256'] = hashlib.sha256(json.dumps(entry, sort_keys=True).encode('utf-8')).hexdigest()
        data['candidates'][recipe_id] = entry
        data['history'].append({'action': 'register_candidate', 'id': recipe_id, 'version': entry['version'], 'sha256': entry['sha256'], 'at': entry['updated_at']})
        self._save(data)
        return entry

    def promote_candidate(self, recipe_id: str, *, verification_checks: dict[str, bool], works_for: list[str] | None = None) -> dict[str, Any]:
        """Promote a candidate to approved ONLY when all required verification checks pass."""
        required_checks = ('parametrizable', 'dimension_variation', 'orientation_variation', 'cross_object', 'topology_ok', 'materials_ok', 'export_ok', 'visual_ok')
        failed = [k for k in required_checks if not verification_checks.get(k)]
        if failed:
            raise ValueError(f'Cannot promote recipe {recipe_id}: failed/missing verification checks {failed}')
        data = self._load()
        cand = data['candidates'].get(recipe_id)
        if not cand:
            raise KeyError(f'Candidate recipe not found: {recipe_id}')
        prev = data['approved'].get(recipe_id)
        approved = copy.deepcopy(cand)
        approved['state'] = 'approved'
        approved['quality_level'] = 'verified'
        approved['verification_checks'] = dict(verification_checks)
        approved['works_for'] = list(works_for or approved.get('works_for') or [])
        approved['previous_approved'] = prev
        approved['promoted_at'] = round(time.time(), 2)
        data['approved'][recipe_id] = approved
        data['history'].append({'action': 'promote', 'id': recipe_id, 'version': approved['version'], 'at': approved['promoted_at']})
        self._save(data)
        return approved

    def reject_candidate(self, recipe_id: str, *, reason: str, fails_for: list[str] | None = None) -> dict[str, Any]:
        """Store rejected recipes separately so failed patterns are never repeated and approved recipes stay intact."""
        data = self._load()
        cand = data['candidates'].pop(recipe_id, None) or {'id': recipe_id, 'version': 1}
        rejected = copy.deepcopy(cand)
        rejected['state'] = 'rejected'
        rejected['rejection_reason'] = reason
        rejected['fails_for'] = list(fails_for or [])
        rejected['rejected_at'] = round(time.time(), 2)
        data['rejected'][recipe_id] = rejected
        data['history'].append({'action': 'reject', 'id': recipe_id, 'reason': reason, 'at': rejected['rejected_at']})
        self._save(data)
        return rejected

    def rollback_approved(self, recipe_id: str) -> dict[str, Any] | None:
        """Roll back an approved recipe to its previous verified revision."""
        data = self._load()
        curr = data['approved'].get(recipe_id)
        if not curr or not curr.get('previous_approved'):
            return None
        prev = curr['previous_approved']
        data['approved'][recipe_id] = prev
        data['history'].append({'action': 'rollback', 'id': recipe_id, 'to_version': prev.get('version'), 'at': round(time.time(), 2)})
        self._save(data)
        return prev

    def list_recipes(self, state: str = 'all') -> dict[str, Any]:
        data = self._load()
        if state == 'approved':
            return dict(data['approved'])
        if state == 'candidates':
            return dict(data['candidates'])
        if state == 'rejected':
            return dict(data['rejected'])
        return {'approved': data['approved'], 'candidates': data['candidates'], 'rejected': data['rejected']}
