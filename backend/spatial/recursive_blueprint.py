"""AXX Magic Pen V5 — Recursive Object Blueprint & Semantic Bill of Materials (BOM).

Implements 8-level adaptive recursive decomposition (L0..L7), explicit BOM lifecycle
states, dependency-aware scheduling, and localized worker context extraction so no
single LLM call ever needs to serialize an entire complex scene at once.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any

LEVEL_NAMES = (
    'object',               # L0: complete object
    'subsystem',            # L1: functional subsystems
    'assembly',             # L2: assemblies
    'component',            # L3: components
    'subcomponent',         # L4: subcomponents
    'feature',              # L5: geometric features
    'manufacturing_detail', # L6: functional & manufacturing details
    'microdetail',          # L7: microdetail & materials
)

BOM_STATES = (
    'planned',
    'generating',
    'compiled',
    'assembled',
    'audited',
    'refined',
    'accepted',
    'failed',
)

VALID_TRANSITIONS = {
    'planned': {'generating', 'failed'},
    'generating': {'compiled', 'failed', 'planned'},
    'compiled': {'assembled', 'audited', 'refined', 'generating', 'failed'},
    'assembled': {'audited', 'refined', 'accepted', 'generating', 'failed'},
    'audited': {'refined', 'accepted', 'failed', 'generating'},
    'refined': {'compiled', 'assembled', 'audited', 'accepted', 'generating', 'failed'},
    'accepted': {'refined', 'audited', 'generating'},
    'failed': {'planned', 'generating'},
}

HIGH_COMPLEXITY_KEYWORDS = (
    'gpu', 'tarjeta gráfica', 'motherboard', 'placa base', 'cpu', 'disipador', 'radiador', 'aio',
    'compresor', 'compressor', 'turbina', 'turbine', 'fan', 'combustor', 'cámara de combustión',
    'cigüeñal', 'crankshaft', 'culata', 'valvetrain', 'distribución', 'pistón', 'biela',
    'escape', 'escapement', 'volante', 'balance', 'barrilete', 'barrel', 'tren de engranajes',
    'puente', 'bridge', 'objetivo', 'lens', 'pentaprisma', 'obturador', 'actuador', 'pinza',
    'bomba', 'engranaje', 'gear', 'rodamiento', 'bearing', 'fuente', 'psu', 'chasis', 'gabinete',
)


def plan_recursion_depth(name: str, *, level: int, required: bool = True,
                         quality: str = 'ultra', subitems: int = 0,
                         has_references: bool = False) -> int:
    """Adaptively decide how deep a node should be decomposed (L2..L7).

    Depth is driven by functional complexity, references, and requested quality —
    never by a fixed global depth or raw part count.
    """
    low = (name or '').lower()
    is_complex = any(k in low for k in HIGH_COMPLEXITY_KEYWORDS)
    base = 5 if is_complex else 3
    if quality in ('ultra', 'professional', 'maximum'):
        base += 1 if is_complex else 0
    if has_references and is_complex:
        base += 1
    if subitems >= 4:
        base = max(base, 5)
    if not required:
        base = min(base, 4)
    return max(level, min(7, base))


def needs_further_decomposition(node: dict[str, Any]) -> bool:
    """Recursive planner predicate: True if node is still too coarse for its target depth."""
    level = int(node.get('level', 0))
    target = int(node.get('depth_target', 3))
    if level >= target:
        return False
    if node.get('children'):
        return False
    # Leaf components already built with multi-part procedural recipes (>=2 objects) do not need more splits
    if len(node.get('object_ids', [])) >= 3 and level >= 3:
        return False
    return bool(node.get('required', True)) and level < min(target, 5)


@dataclass
class BOMItem:
    id: str
    name: str
    level: int
    parent_id: str | None = None
    required: bool = True
    state: str = 'planned'
    function: str = ''
    bounds_center: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    bounds_size: list[float] = field(default_factory=lambda: [1.0, 1.0, 1.0])
    material_hint: str = 'metal_brushed'
    anchors: dict[str, list[float]] = field(default_factory=dict)
    connections: list[dict[str, Any]] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    uncertainties: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    children: list[str] = field(default_factory=list)
    object_ids: list[str] = field(default_factory=list)
    depth_target: int = 4
    audit_score: float | None = None
    last_error: str | None = None
    basis: str = 'assumed'

    def to_dict(self) -> dict[str, Any]:
        return {
            'id': self.id,
            'name': self.name,
            'level': self.level,
            'level_name': LEVEL_NAMES[min(max(self.level, 0), 7)],
            'parent_id': self.parent_id,
            'required': self.required,
            'state': self.state,
            'function': self.function,
            'bounds_center': list(self.bounds_center),
            'bounds_size': list(self.bounds_size),
            'material_hint': self.material_hint,
            'anchors': copy.deepcopy(self.anchors),
            'connections': copy.deepcopy(self.connections),
            'constraints': list(self.constraints),
            'references': list(self.references),
            'uncertainties': list(self.uncertainties),
            'depends_on': list(self.depends_on),
            'children': list(self.children),
            'object_ids': list(self.object_ids),
            'depth_target': self.depth_target,
            'audit_score': self.audit_score,
            'last_error': self.last_error,
            'basis': self.basis,
        }


class ObjectBlueprint:
    """Canonical structural blueprint + semantic BOM for recursive 3D generation."""

    def __init__(self, *, identity: str, category: str, dimensions: list[float],
                 silhouette: str = '', quality: str = 'ultra',
                 references: list[str] | None = None,
                 uncertainties: list[str] | None = None,
                 coordinate_system: str = '+Y up, +X right, +Z front (camera)') -> None:
        self.identity = identity
        self.category = category
        self.dimensions = [float(x) for x in dimensions[:3]]
        self.silhouette = silhouette
        self.quality = quality
        self.references = list(references or [])
        self.uncertainties = list(uncertainties or [])
        self.coordinate_system = coordinate_system
        self.revision = 0
        self.items: dict[str, BOMItem] = {}
        # Register L0 root node
        self.add_item(BOMItem(
            id='root', name=identity, level=0, parent_id=None, required=True,
            function=f'Complete assembly: {identity}',
            bounds_center=[0.0, 0.0, 0.0], bounds_size=list(self.dimensions),
            references=self.references, uncertainties=self.uncertainties,
            depth_target=7 if quality in ('ultra', 'maximum') else 5,
        ))

    def add_item(self, item: BOMItem) -> BOMItem:
        if item.state not in BOM_STATES:
            raise ValueError(f'Invalid BOM state: {item.state}')
        if not 0 <= item.level <= 7:
            raise ValueError(f'Invalid recursion level: {item.level}')
        if item.parent_id and item.parent_id not in self.items:
            raise ValueError(f'Unknown parent_id: {item.parent_id}')
        self.items[item.id] = item
        if item.parent_id and item.id not in self.items[item.parent_id].children:
            self.items[item.parent_id].children.append(item.id)
        self.revision += 1
        return item

    def transition(self, item_id: str, new_state: str, *, error: str | None = None,
                   object_ids: list[str] | None = None, audit_score: float | None = None) -> BOMItem:
        if item_id not in self.items:
            raise KeyError(f'Unknown BOM item: {item_id}')
        if new_state not in BOM_STATES:
            raise ValueError(f'Invalid BOM state: {new_state}')
        item = self.items[item_id]
        if new_state != item.state and new_state not in VALID_TRANSITIONS[item.state]:
            raise ValueError(f'Invalid BOM transition {item.state} -> {new_state} for {item_id}')
        item.state = new_state
        if error is not None:
            item.last_error = error
        elif new_state in ('compiled', 'assembled', 'accepted'):
            item.last_error = None
        if object_ids is not None:
            item.object_ids = list(object_ids)
        if audit_score is not None:
            item.audit_score = float(audit_score)
        self.revision += 1
        return item

    def leaf_work_items(self) -> list[BOMItem]:
        """Return leaf BOM items (no children, level >= 1) in topological dependency order."""
        leaves = [it for it in self.items.values() if it.level >= 1 and not it.children]
        ordered, visited = [], set()

        def visit(it: BOMItem):
            if it.id in visited:
                return
            visited.add(it.id)
            for dep in it.depends_on:
                if dep in self.items and dep not in visited:
                    d_item = self.items[dep]
                    if not d_item.children and d_item.level >= 1:
                        visit(d_item)
            ordered.append(it)

        for it in leaves:
            visit(it)
        return ordered

    def missing_required(self) -> list[dict[str, Any]]:
        """Required leaf components that have not produced compiled geometry or failed."""
        missing = []
        for it in self.leaf_work_items():
            if not it.required:
                continue
            if it.state in ('planned', 'generating', 'failed') or not it.object_ids:
                missing.append({'id': it.id, 'name': it.name, 'state': it.state, 'error': it.last_error})
        return missing

    def can_finalize(self) -> tuple[bool, list[dict[str, Any]]]:
        missing = self.missing_required()
        return (len(missing) == 0), missing

    def neighbors_of(self, item_id: str, *, max_neighbors: int = 6) -> list[dict[str, Any]]:
        """Find spatially closest or sibling components so workers see only local neighbors."""
        target = self.items[item_id]
        tc = target.bounds_center
        candidates = []
        for other in self.items.values():
            if other.id == item_id or other.level == 0 or other.children:
                continue
            dist = math.dist(tc, other.bounds_center)
            same_parent = other.parent_id == target.parent_id
            candidates.append((0 if same_parent else 1, dist, other))
        candidates.sort(key=lambda row: (row[0], row[1]))
        return [
            {
                'id': o.id, 'name': o.name, 'bounds_center': o.bounds_center,
                'bounds_size': o.bounds_size, 'anchors': o.anchors, 'state': o.state,
            }
            for _, _, o in candidates[:max_neighbors]
        ]

    def extract_worker_context(self, item_id: str, *, allowed_ops: list[str] | None = None,
                               allowed_materials: list[str] | None = None) -> dict[str, Any]:
        """Build a minimal, isolated worker packet for ONE component/subsystem."""
        it = self.items[item_id]
        parent = self.items.get(it.parent_id) if it.parent_id else None
        return {
            'object_identity': self.identity,
            'category': self.category,
            'coordinate_system': self.coordinate_system,
            'component': {
                'id': it.id,
                'name': it.name,
                'level': it.level,
                'level_name': LEVEL_NAMES[it.level],
                'parent': parent.name if parent else None,
                'function': it.function,
                'required': it.required,
                'bounds_center': list(it.bounds_center),
                'bounds_size': list(it.bounds_size),
                'material_hint': it.material_hint,
                'anchors': copy.deepcopy(it.anchors),
                'connections': copy.deepcopy(it.connections),
                'constraints': list(it.constraints),
                'references': list(it.references),
                'uncertainties': list(it.uncertainties),
                'depth_target': it.depth_target,
                'basis': it.basis,
            },
            'neighbors': self.neighbors_of(item_id),
            'allowed_operators': list(allowed_ops or (
                'extrude', 'revolve', 'loft', 'sweep', 'helix', 'blade',
                'bezier', 'nurbs', 'shell', 'pattern', 'section', 'csg',
            )),
            'allowed_materials': list(allowed_materials or (
                'aluminum_brushed', 'aluminum_anodized_dark', 'steel_machined',
                'brass_turned', 'copper_polished', 'pcb_fr4_green', 'pcb_fr4_black',
                'glass_tempered', 'plastic_abs_matte', 'rubber_matte',
                'emissive_led', 'ceramic_white',
            )),
            'acceptance_criteria': [
                'Zero floating parts: anchor directly to parent or neighbor bounds.',
                'No primitive box/cylinder substitutes for complex geometry.',
                'Use procedural operators, feature generators, or FeatureGraph recipes.',
                'Stay within allocated bounds_center/bounds_size unless explicitly spanning a connection.',
                'All geometry coordinates are local; position/rotation are global.',
            ],
        }

    def bom_summary(self) -> dict[str, Any]:
        counts = {s: 0 for s in BOM_STATES}
        for it in self.leaf_work_items():
            counts[it.state] += 1
        ok, missing = self.can_finalize()
        return {
            'identity': self.identity,
            'category': self.category,
            'revision': self.revision,
            'total_nodes': len(self.items),
            'leaf_components': sum(counts.values()),
            'states': counts,
            'can_finalize': ok,
            'missing_required_count': len(missing),
        }

    def to_dict(self) -> dict[str, Any]:
        payload = {
            'identity': self.identity,
            'category': self.category,
            'dimensions': self.dimensions,
            'silhouette': self.silhouette,
            'quality': self.quality,
            'coordinate_system': self.coordinate_system,
            'references': self.references,
            'uncertainties': self.uncertainties,
            'revision': self.revision,
            'summary': self.bom_summary(),
            'items': {k: v.to_dict() for k, v in self.items.items()},
        }
        payload['sha256'] = hashlib.sha256(
            json.dumps(payload['items'], sort_keys=True, ensure_ascii=False).encode('utf-8')
        ).hexdigest()
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'ObjectBlueprint':
        bp = cls(
            identity=data['identity'],
            category=data['category'],
            dimensions=data['dimensions'],
            silhouette=data.get('silhouette', ''),
            quality=data.get('quality', 'ultra'),
            references=data.get('references'),
            uncertainties=data.get('uncertainties'),
            coordinate_system=data.get('coordinate_system', '+Y up, +X right, +Z front (camera)'),
        )
        bp.items.clear()
        for k, raw in data['items'].items():
            bp.items[k] = BOMItem(
                id=raw['id'], name=raw['name'], level=int(raw['level']),
                parent_id=raw.get('parent_id'), required=bool(raw.get('required', True)),
                state=raw.get('state', 'planned'), function=raw.get('function', ''),
                bounds_center=list(raw.get('bounds_center', [0, 0, 0])),
                bounds_size=list(raw.get('bounds_size', [1, 1, 1])),
                material_hint=raw.get('material_hint', 'metal_brushed'),
                anchors=copy.deepcopy(raw.get('anchors', {})),
                connections=copy.deepcopy(raw.get('connections', [])),
                constraints=list(raw.get('constraints', [])),
                references=list(raw.get('references', [])),
                uncertainties=list(raw.get('uncertainties', [])),
                depends_on=list(raw.get('depends_on', [])),
                children=list(raw.get('children', [])),
                object_ids=list(raw.get('object_ids', [])),
                depth_target=int(raw.get('depth_target', 4)),
                audit_score=raw.get('audit_score'),
                last_error=raw.get('last_error'),
                basis=raw.get('basis', 'assumed'),
            )
        bp.revision = int(data.get('revision', 0))
        return bp
