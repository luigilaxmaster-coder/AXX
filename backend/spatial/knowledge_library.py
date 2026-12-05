"""AXX Magic Pen — Persistent Geometric Knowledge Library (Versioned Procedural Recipes).

Stores verified, candidate, and rejected geometric recipes on disk with rollback and
strict isolation: a failed or unverified generation can NEVER overwrite an approved recipe.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any


class GeometricKnowledgeLibrary:
    """Disk-persisted versioned recipe store separating approved, candidate, and rejected recipes."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        if not self.path.exists():
            self._save({'schema': 'axx.geometric_knowledge.v1', 'approved': {}, 'candidates': {}, 'rejected': {}, 'history': []})

    def _load(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding='utf-8'))

    def _save(self, data: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + '.tmp')
        with tmp.open('w', encoding='utf-8', newline='\n') as f:
            json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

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
        skill_id: str | None = None,
        skill_version: str = '1.0',
        construction: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(recipe_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,120}', recipe_id):
            raise ValueError('Invalid recipe id')
        if not isinstance(family, str) or not 1 <= len(family) <= 80 or not isinstance(parameters, dict):
            raise ValueError('Invalid recipe family or parameters')
        if not isinstance(skill_version, str) or not re.fullmatch(r'[A-Za-z0-9_.+-]{1,40}', skill_version):
            raise ValueError('Invalid skill version')
        for name, values in (('operators', operators), ('materials', materials), ('anchors', anchors),
                             ('constraints', constraints or []), ('references', references or [])):
            if not isinstance(values, list) or len(values) > 128 or any(not isinstance(v, str) or len(v) > 200 for v in values):
                raise ValueError(f'Invalid recipe {name}')
        if not isinstance(provenance, str) or len(provenance) > 4000 or not isinstance(license_name, str) or len(license_name) > 120:
            raise ValueError('Invalid recipe provenance or license')
        if not isinstance(units, str) or len(units) > 40:
            raise ValueError('Invalid recipe units')
        raw_params = json.dumps(parameters, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        if len(raw_params.encode('utf-8')) > 100_000:
            raise ValueError('Recipe parameters exceed 100 KiB')
        if construction is not None:
            if not isinstance(construction, dict):
                raise ValueError('Construction recipe must be a declarative object')
            raw_construction = json.dumps(construction, sort_keys=True, ensure_ascii=False,
                                          separators=(',', ':'), allow_nan=False)
            if len(raw_construction.encode('utf-8')) > 100_000:
                raise ValueError('Construction recipe exceeds 100 KiB')
        with self._lock:
            data = self._load()
            data.setdefault('versions', {})
            data['versions'].setdefault(recipe_id, [])
            existing = data['candidates'].get(recipe_id)
            recipe_identity = (family, parameters, list(operators), list(materials), list(anchors), units, license_name, skill_id, skill_version, construction)
            if existing and (existing.get('family'), existing.get('parameters'), existing.get('operators'), existing.get('materials'),
                             existing.get('anchors'), existing.get('units'), existing.get('license'), existing.get('skill_id'), existing.get('skill_version'), existing.get('construction')) == recipe_identity:
                return copy.deepcopy(existing)
        entry = {
            'id': recipe_id,
            'family': family,
            'version': len(data['versions'][recipe_id]) + 1,
            'state': 'candidate',
            'parameters': copy.deepcopy(parameters),
            'units': units,
            'operators': list(operators),
            'materials': list(materials),
            'anchors': list(anchors),
            'constraints': list(constraints or []),
            'provenance': str(provenance)[:4000],
            'license': license_name,
            'references': list(references or []),
            'quality_level': quality_level,
            'skill_id': skill_id,
            'skill_version': skill_version,
            'works_for': [],
            'fails_for': [],
            'updated_at': round(time.time(), 2),
        }
        if construction is not None:
            entry['construction'] = copy.deepcopy(construction)
            entry['construction_sha256'] = hashlib.sha256(raw_construction.encode('utf-8')).hexdigest()
        entry['sha256'] = hashlib.sha256(json.dumps(entry, sort_keys=True).encode('utf-8')).hexdigest()
        with self._lock:
            # Reload inside the write lock so another request cannot erase a newer version.
            data = self._load()
            data.setdefault('versions', {})
            data['versions'].setdefault(recipe_id, [])
            current = data['candidates'].get(recipe_id)
            if current and (current.get('family'), current.get('parameters'), current.get('operators'), current.get('materials'),
                            current.get('anchors'), current.get('units'), current.get('license'), current.get('skill_id'), current.get('skill_version'), current.get('construction')) == recipe_identity:
                return copy.deepcopy(current)
            entry['version'] = len(data['versions'][recipe_id]) + 1
            entry['sha256'] = hashlib.sha256(json.dumps(entry, sort_keys=True, ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()
            data['versions'][recipe_id].append(copy.deepcopy(entry))
            data['candidates'][recipe_id] = entry
            data['history'].append({'action': 'register_candidate', 'id': recipe_id, 'version': entry['version'], 'sha256': entry['sha256'], 'at': entry['updated_at']})
            self._save(data)
        return entry

    def promote_candidate(self, recipe_id: str, *, verification_checks: dict[str, bool],
                          evidence: dict[str, Any] | None = None,
                          human_visual_approval: dict[str, Any] | None = None,
                          works_for: list[str] | None = None) -> dict[str, Any]:
        """Promote only with measured exact-revision evidence and an explicit human visual approval."""
        required_checks = ('parametrizable', 'dimension_variation', 'orientation_variation', 'cross_object', 'topology_ok', 'materials_ok', 'export_ok', 'visual_ok')
        failed = [k for k in required_checks if verification_checks.get(k) is not True]
        if failed:
            raise ValueError(f'Cannot promote recipe {recipe_id}: failed/missing verification checks {failed}')
        if not isinstance(evidence, dict):
            raise ValueError('Exact-revision evidence is required before recipe promotion')
        for key in ('scene_sha256', 'render_sha256', 'scene_revision', 'recipe_sha256', 'variation_case_ids', 'generalization_case_ids',
                    'visual_review', 'render_environment', 'export_sha256', 'export_roundtrip_verified'):
            if key not in evidence:
                raise ValueError(f'Missing promotion evidence: {key}')
        for key in ('scene_sha256', 'render_sha256', 'recipe_sha256', 'export_sha256'):
            value = evidence[key]
            if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value.lower()):
                raise ValueError(f'Invalid promotion evidence hash: {key}')
        if type(evidence['scene_revision']) is not int or evidence['scene_revision'] < 1:
            raise ValueError('Invalid evidence scene revision')
        for key in ('variation_case_ids', 'generalization_case_ids'):
            cases = evidence[key]
            if not isinstance(cases, list) or any(not isinstance(v, str) or not v.strip() for v in cases) or len(set(cases)) < 2:
                raise ValueError(f'At least two distinct {key} are required')
        visual = evidence['visual_review']
        if (not isinstance(visual, dict) or visual.get('scene_sha256') != evidence['scene_sha256']
                or visual.get('render_sha256') != evidence['render_sha256']
                or visual.get('source') != 'actual_render'
                or type(visual.get('score')) not in (int, float) or visual['score'] < 90
                or visual.get('critical_defects') != []):
            raise ValueError('Visual evidence must review the exact render and scene with score >= 90 and no critical defects')
        if evidence['render_environment'] not in ('native_webview2', 'browser_actual') or evidence['export_roundtrip_verified'] is not True:
            raise ValueError('Native/browser render and verified export evidence are required')
        if not isinstance(human_visual_approval, dict) or human_visual_approval.get('approved') is not True or human_visual_approval.get('source') != 'human' or not isinstance(human_visual_approval.get('reviewer'), str) or not human_visual_approval['reviewer'].strip():
            raise ValueError('An explicit human visual approval is required')
        with self._lock:
            data = self._load()
        cand = data['candidates'].get(recipe_id)
        if not cand:
            raise KeyError(f'Candidate recipe not found: {recipe_id}')
        if evidence['recipe_sha256'] != cand.get('sha256'):
            raise ValueError('Evidence does not bind to the current candidate recipe revision')
        prev = data['approved'].get(recipe_id)
        approved = copy.deepcopy(cand)
        approved['state'] = 'approved'
        approved['quality_level'] = 'verified'
        approved['verification_checks'] = dict(verification_checks)
        approved['evidence'] = copy.deepcopy(evidence)
        approved['human_visual_approval'] = copy.deepcopy(human_visual_approval)
        approved['works_for'] = list(works_for or approved.get('works_for') or [])
        approved['previous_approved'] = prev
        approved['promoted_at'] = round(time.time(), 2)
        data['approved'][recipe_id] = approved
        data['history'].append({'action': 'promote', 'id': recipe_id, 'version': approved['version'], 'at': approved['promoted_at']})
        with self._lock:
            latest = self._load()
            if latest.get('candidates', {}).get(recipe_id, {}).get('sha256') != cand.get('sha256'):
                raise ValueError('Candidate changed during promotion; review the latest revision')
            latest['approved'][recipe_id] = approved
            latest['history'].append({'action': 'promote', 'id': recipe_id, 'version': approved['version'], 'at': approved['promoted_at']})
            self._save(latest)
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

    def search_approved(self, *, family: str = 'general', limit: int = 6) -> list[dict[str, Any]]:
        """Return a small, deterministic set of human-approved recipe metadata only."""
        if not isinstance(family, str) or not family.strip() or type(limit) is not int or not 1 <= limit <= 12:
            raise ValueError('Invalid recipe search')
        data = self._load()
        entries = [item for item in data.get('approved', {}).values()
                   if item.get('state') == 'approved' and item.get('family') == family
                   and item.get('human_visual_approval', {}).get('approved') is True]
        entries.sort(key=lambda item: (item.get('updated_at', 0), item.get('version', 0)), reverse=True)
        return [copy.deepcopy(item) for item in entries[:limit]]

    def page(self, *, state: str = 'all', offset: int = 0, limit: int = 50) -> dict[str, Any]:
        """Bounded read-only recipe listing for the Magic Pen library surface."""
        if state not in ('all', 'approved', 'candidates', 'rejected'):
            raise ValueError('Unknown recipe state')
        if type(offset) is not int or not 0 <= offset <= 100000 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Invalid recipe page')
        data = self._load()
        if state == 'all':
            rows = [item for key in ('approved', 'candidates', 'rejected') for item in data.get(key, {}).values()]
        else:
            rows = list(data.get(state, {}).values())
        rows.sort(key=lambda item: (item.get('updated_at', 0), item.get('id', '')), reverse=True)
        total = len(rows)
        items = [copy.deepcopy(item) for item in rows[offset:offset + limit]]
        next_offset = offset + len(items)
        return {'state': state, 'total': total, 'offset': offset, 'limit': limit,
                'next_offset': next_offset if next_offset < total else None, 'items': items}
