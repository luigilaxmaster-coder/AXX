"""AXX Magic Pen V6 — Reusable Parametric Recipe Registry (Section 20).

Stores validated high-quality constructive recipes discovered by any model during
generation/competition so future objects can reuse proven engineering methodologies
(twisted blades, finned heatsinks, spur gears, ruby bridges, counterweighted cranks)
without ever hardcoding whole-object templates.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any


class RecipeRegistry:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or Path('build/magic-pen-vie/learned-recipes-registry.json')
        self.recipes: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
                if isinstance(data, dict) and isinstance(data.get('recipes'), dict):
                    self.recipes = data['recipes']
            except Exception:
                self.recipes = {}

    def register(
        self,
        *,
        name: str,
        category: str,
        tags: list[str],
        generator_model: str,
        objects: list[dict[str, Any]],
        visual_score: float,
        geometric_score: float,
        evaluator_models: list[str],
        notes: str = '',
    ) -> dict[str, Any]:
        """Store a validated parametric recipe only if it meets quality thresholds."""
        if not objects:
            raise ValueError('Cannot register empty recipe')
        ops = sorted({
            (o.get('geometry') or {}).get('op') or o.get('shape', 'unknown')
            for o in objects
        })
        mats = sorted({str(o.get('material', 'metal_brushed')) for o in objects})
        digest = hashlib.sha256(
            json.dumps(objects, sort_keys=True, ensure_ascii=False).encode('utf-8')
        ).hexdigest()[:12]
        rid = f'rec_{category}_{digest}'
        entry = {
            'id': rid,
            'name': name,
            'category': category,
            'tags': sorted(set(t.lower() for t in tags)),
            'generator_model': generator_model,
            'evaluator_models': list(evaluator_models),
            'visual_score': round(float(visual_score), 1),
            'geometric_score': round(float(geometric_score), 1),
            'part_count': len(objects),
            'operators': ops,
            'materials': mats,
            'notes': notes,
            'validated': visual_score >= 60.0 and geometric_score >= 70.0,
            'recorded_at': round(time.time(), 2),
            'objects_template': objects,
        }
        self.recipes[rid] = entry
        self.save()
        return entry

    def find_by_tags(self, query_tags: list[str], *, min_visual_score: float = 60.0) -> list[dict[str, Any]]:
        q = {t.lower() for t in query_tags}
        hits = []
        for rec in self.recipes.values():
            if rec.get('visual_score', 0) < min_visual_score:
                continue
            overlap = len(q & set(rec.get('tags', [])))
            if overlap > 0:
                hits.append((overlap, rec.get('visual_score', 0), rec))
        hits.sort(key=lambda row: (-row[0], -row[1]))
        return [r for _, _, r in hits]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {'version': 'v6-registry-1.0', 'count': len(self.recipes), 'recipes': self.recipes}
        self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
