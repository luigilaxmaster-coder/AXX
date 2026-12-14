"""Diagram Studio semantic AST, selective diagram-design templates, Mermaid parser, QA, and SVG/PNG export (PR-04 / MP-04).

Enforces:
- Semantic model of nodes, ports, edges, groups, layers, and layout constraints.
- Safe declarative style templates inspired by diagram-design (never loading untrusted HTML/scripts).
- Import/export Mermaid and JSON AST with visible preservation of unsupported elements.
- Geometric QA (collision/overlap detection, bounds checking, label clipping check) and Security QA
  (blocking <script>, foreignObject, event handlers, and external URLs).
- Deterministic, clip-free SVG and PNG export.
"""
from __future__ import annotations

import copy
import html
import io
import math
import re
import textwrap
from typing import Any
import unicodedata

from PIL import Image, ImageDraw

from backend.spatial.patches import apply_scene_patch
from backend.spatial.scene_document import SceneDocumentError, SceneDocumentStore, _check_id

DIAGRAM_STYLE_TEMPLATES: dict[str, dict[str, str]] = {
    'obsidian_spatial': {
        'background': '#0d1117',
        'node_fill': '#161b22',
        'node_stroke': '#58a6ff',
        'text_color': '#e6edf3',
        'edge_stroke': '#8b949e',
        'group_fill': '#11161d',
        'group_stroke': '#30363d',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
    'architecture_c4': {
        'background': '#f8fafc',
        'node_fill': '#1168bd',
        'node_stroke': '#0b4884',
        'text_color': '#ffffff',
        'edge_stroke': '#475569',
        'group_fill': '#e2e8f0',
        'group_stroke': '#64748b',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
    'flowchart_clean': {
        'background': '#ffffff',
        'node_fill': '#eff6ff',
        'node_stroke': '#2563eb',
        'text_color': '#1e293b',
        'edge_stroke': '#334155',
        'group_fill': '#f8fafc',
        'group_stroke': '#94a3b8',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
    'cad_block_schematic': {
        'background': '#0a192f',
        'node_fill': '#112240',
        'node_stroke': '#64ffda',
        'text_color': '#ccd6f6',
        'edge_stroke': '#64ffda',
        'group_fill': '#0d213f',
        'group_stroke': '#233554',
        'font_family': 'Consolas, monospace',
    },
    'circuit_blueprint': {
        'background': '#003366',
        'node_fill': '#004080',
        'node_stroke': '#ffffff',
        'text_color': '#ffffff',
        'edge_stroke': '#99ccff',
        'group_fill': '#002b55',
        'group_stroke': '#66b2ff',
        'font_family': 'Consolas, monospace',
    },
    'sequence_timeline': {
        'background': '#18181b',
        'node_fill': '#27272a',
        'node_stroke': '#a855f7',
        'text_color': '#f4f4f5',
        'edge_stroke': '#c084fc',
        'group_fill': '#202024',
        'group_stroke': '#52525b',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
    'mindmap_radial': {
        'background': '#0f172a',
        'node_fill': '#1e293b',
        'node_stroke': '#38bdf8',
        'text_color': '#f1f5f9',
        'edge_stroke': '#7dd3fc',
        'group_fill': '#131c31',
        'group_stroke': '#334155',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
    'state_machine': {
        'background': '#111827',
        'node_fill': '#1f2937',
        'node_stroke': '#10b981',
        'text_color': '#f9fafb',
        'edge_stroke': '#34d399',
        'group_fill': '#17202f',
        'group_stroke': '#374151',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
    'data_pipeline': {
        'background': '#090d16',
        'node_fill': '#161f30',
        'node_stroke': '#f59e0b',
        'text_color': '#f3f4f6',
        'edge_stroke': '#fbbf24',
        'group_fill': '#0f1623',
        'group_stroke': '#374151',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
    'network_topology': {
        'background': '#0c0a09',
        'node_fill': '#1c1917',
        'node_stroke': '#06b6d4',
        'text_color': '#fafaf9',
        'edge_stroke': '#22d3ee',
        'group_fill': '#141210',
        'group_stroke': '#44403c',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
    'er_schema': {
        'background': '#ffffff',
        'node_fill': '#fdf4ff',
        'node_stroke': '#c026d3',
        'text_color': '#3b0764',
        'edge_stroke': '#86198f',
        'group_fill': '#faf5ff',
        'group_stroke': '#d8b4fe',
        'font_family': 'Consolas, monospace',
    },
    'minimal_technical': {
        'background': '#fafafa',
        'node_fill': '#ffffff',
        'node_stroke': '#171717',
        'text_color': '#171717',
        'edge_stroke': '#404040',
        'group_fill': '#f5f5f5',
        'group_stroke': '#a3a3a3',
        'font_family': 'Segoe UI, Inter, sans-serif',
    },
}

UNSAFE_CONTENT_RE = re.compile(
    r'(?:<\s*script\b|<\s*foreignObject\b|\bjavascript\s*:|\bon[a-z]+\s*=|https?://)',
    re.IGNORECASE,
)


_DEFAULT_CANVAS = (1200, 800)
_LABEL_LINE_HEIGHT = 20

DIAGRAM_FAMILIES = frozenset({
    'flow', 'architecture', 'tree', 'state', 'sequence', 'er', 'uml',
    'network', 'scientific', 'anatomy', 'math', 'timeline', 'circuit',
    'spatial', 'swimlane',
})
NODE_ROLES = frozenset({
    'default', 'start', 'end', 'process', 'decision', 'datastore',
    'actor', 'service', 'event', 'endpoint', 'annotation', 'component',
})
RUNTIME_STATES = frozenset({
    'planned', 'queued', 'running', 'verified', 'failed', 'blocked', 'cancelled', 'unknown',
})
LAYOUT_ALGORITHMS = frozenset({
    'auto', 'layered', 'orthogonal', 'swimlane', 'tree', 'radial', 'force', 'circular', 'timeline', 'grid',
})


def analyze_diagram_topology(diagram: dict[str, Any]) -> dict[str, Any]:
    """Compute adjacency, Tarjan SCCs, cycle backedges, and topological layers."""
    nodes = [n['id'] for n in (diagram.get('nodes') or [])]
    node_set = set(nodes)
    adj: dict[str, list[str]] = {nid: [] for nid in nodes}
    indeg: dict[str, int] = {nid: 0 for nid in nodes}
    for e in (diagram.get('edges') or []):
        u, v = e.get('from'), e.get('to')
        if u in node_set and v in node_set:
            adj[u].append(v)
            indeg[v] += 1

    # Tarjan's SCC (iterative-safe for <=256 nodes)
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index_counter
        indices[v] = lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj[v]:
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            sccs.append(comp)

    for nid in nodes:
        if nid not in indices:
            strongconnect(nid)

    # Detect backedges via DFS coloring (0=unvisited, 1=visiting, 2=done)
    color: dict[str, int] = {nid: 0 for nid in nodes}
    backedges: list[str] = []
    dag_adj: dict[str, list[str]] = {nid: [] for nid in nodes}
    dag_indeg: dict[str, int] = {nid: 0 for nid in nodes}
    edge_lookup: dict[tuple[str, str], list[str]] = {}
    for e in (diagram.get('edges') or []):
        edge_lookup.setdefault((e['from'], e['to']), []).append(e['id'])

    def dfs(u: str) -> None:
        color[u] = 1
        for v in adj[u]:
            if color[v] == 1:
                for eid in edge_lookup.get((u, v), []):
                    if eid not in backedges:
                        backedges.append(eid)
            else:
                dag_adj[u].append(v)
                dag_indeg[v] += 1
                if color[v] == 0:
                    dfs(v)
        color[u] = 2

    roots = [nid for nid in nodes if indeg[nid] == 0]
    for nid in roots + [n for n in nodes if n not in roots]:
        if color[nid] == 0:
            dfs(nid)

    # Longest-path topological layering on the cycle-broken DAG
    layer_of: dict[str, int] = {nid: 0 for nid in nodes}
    q = [nid for nid in nodes if dag_indeg[nid] == 0]
    processed: set[str] = set()
    rem_indeg = dict(dag_indeg)
    while q:
        u = q.pop(0)
        processed.add(u)
        for v in dag_adj[u]:
            if layer_of[v] < layer_of[u] + 1:
                layer_of[v] = layer_of[u] + 1
            rem_indeg[v] -= 1
            if rem_indeg[v] == 0:
                q.append(v)
    cyclic_sccs = [c for c in sccs if len(c) > 1 or any(e.get('from') == c[0] and e.get('to') == c[0] for e in (diagram.get('edges') or []))]
    return {
        'has_cycles': bool(backedges or cyclic_sccs),
        'sccs': cyclic_sccs,
        'backedge_ids': backedges,
        'layers': layer_of,
        'roots': roots,
    }


def _label_lines(label: str) -> list[str]:
    wide = any(char in 'MW@' or unicodedata.east_asian_width(char) in ('F', 'W') for char in label)
    return textwrap.wrap(label, width=19 if wide else 28, break_on_hyphens=False) or [label]


def _label_box(label: str) -> tuple[float, int]:
    lines = _label_lines(label)
    widest = max(sum(15 if char in 'MW@' or unicodedata.east_asian_width(char) in ('F', 'W') else 10.5
                     for char in line) for line in lines)
    return max(144, widest + 32), max(56, len(lines) * _LABEL_LINE_HEIGHT + 24)


def _diagram_canvas(diagram: dict) -> tuple[int, int]:
    canvas = diagram.get('canvas', _DEFAULT_CANVAS)
    if (not isinstance(canvas, (tuple, list)) or len(canvas) != 2
            or any(type(value) is not int or value < 256 or value > 50000 for value in canvas)
            or canvas[0] * canvas[1] > 60_000_000):
        raise SceneDocumentError('Diagram canvas exceeds supported pixel dimensions')
    return tuple(canvas)


def normalize_diagram_ast(raw_diagram: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a semantic Diagram Studio AST."""
    if not isinstance(raw_diagram, dict):
        raise SceneDocumentError('diagram AST must be an object')
    canvas_width, canvas_height = _diagram_canvas(raw_diagram)
    margin_x, margin_y = (12 / canvas_width, 12 / canvas_height) if 'canvas' in raw_diagram else (0.02, 0.02)
    style = str(raw_diagram.get('style_template', 'obsidian_spatial'))
    if style not in DIAGRAM_STYLE_TEMPLATES:
        raise SceneDocumentError(f'Unknown diagram style_template: {style!r}')

    raw_nodes = raw_diagram.get('nodes') or []
    if not isinstance(raw_nodes, list) or len(raw_nodes) > 256:
        raise SceneDocumentError('diagram.nodes must be a list of at most 256 nodes')

    nodes: list[dict[str, Any]] = []
    seen_nodes: set[str] = set()
    for idx, n in enumerate(raw_nodes):
        if not isinstance(n, dict):
            raise SceneDocumentError('Each diagram node must be an object')
        nid = _check_id(n.get('id') or f'd{idx + 1}', 'diagram.node.id')
        if nid in seen_nodes:
            raise SceneDocumentError(f'Duplicate diagram node id: {nid}')
        seen_nodes.add(nid)
        label = str(n.get('label', nid)).strip()
        if not label or len(label) > 200:
            raise SceneDocumentError(f'Invalid label on diagram node {nid}')
        if UNSAFE_CONTENT_RE.search(label):
            raise SceneDocumentError(f'Unsafe active content or remote URL blocked in node {nid} label')

        min_width_px, min_height_px = _label_box(label)
        min_w, min_h = min_width_px / canvas_width, min_height_px / canvas_height
        bounds = n.get('bounds')
        if isinstance(bounds, list) and len(bounds) == 4 and all(type(v) in (int, float) and math.isfinite(v) for v in bounds):
            x, y, w, h = [float(v) for v in bounds]
            w = min(1 - 2 * margin_x, max(w, min_w))
            h = min(1 - 2 * margin_y, max(h, min_h))
            x = min(max(margin_x, x), 1 - margin_x - w)
            y = min(max(margin_y, y), 1 - margin_y - h)
        else:
            col = idx % 3
            row = idx // 3
            w = min(0.96, max(0.22, min_w))
            h = min(0.96, max(0.11, min_h))
            x = min(0.06 + col * 0.31, 0.98 - w)
            y = min(0.08 + row * 0.18, 0.98 - h)

        ports = n.get('ports')
        if not isinstance(ports, list) or not ports:
            ports = ['in', 'out', 'top', 'bottom']
        else:
            ports = [str(p)[:40] for p in ports[:16]]

        role = str(n.get('role', 'default'))[:40]
        if role not in NODE_ROLES:
            role = 'default'
        runtime_state = str(n.get('runtime_state', 'planned'))[:30]
        if runtime_state not in RUNTIME_STATES:
            runtime_state = 'planned'
        nodes.append({
            'id': nid,
            'label': label,
            'bounds': [round(value, 6) for value in (x, y, w, h)],
            'ports': ports,
            'role': role,
            'layer': str(n.get('layer', 'default'))[:60],
            'group_id': str(n['group_id'])[:80] if n.get('group_id') else None,
            'object_id': str(n['object_id'])[:80] if n.get('object_id') else None,
            'step_id': str(n['step_id'])[:80] if n.get('step_id') else None,
            'pinned': bool(n.get('pinned', False)),
            'runtime_state': runtime_state,
            'aria_label': str(n.get('aria_label') or label)[:240],
        })

    raw_edges = raw_diagram.get('edges') or []
    if not isinstance(raw_edges, list) or len(raw_edges) > 512:
        raise SceneDocumentError('diagram.edges must be a list of at most 512 edges')
    edges: list[dict[str, Any]] = []
    for idx, e in enumerate(raw_edges):
        if not isinstance(e, dict):
            raise SceneDocumentError('Each diagram edge must be an object')
        eid = _check_id(e.get('id') or f'e{idx + 1}', 'diagram.edge.id')
        src = _check_id(e.get('from'), 'diagram.edge.from')
        dst = _check_id(e.get('to'), 'diagram.edge.to')
        if src not in seen_nodes or dst not in seen_nodes:
            raise SceneDocumentError(f'Edge {eid} references unknown node ({src} -> {dst})')
        elabel = str(e.get('label', '')).strip()[:120]
        if UNSAFE_CONTENT_RE.search(elabel):
            raise SceneDocumentError(f'Unsafe content blocked in edge {eid} label')
        edges.append({
            'id': eid,
            'from': src,
            'to': dst,
            'from_port': str(e.get('from_port', 'out'))[:40],
            'to_port': str(e.get('to_port', 'in'))[:40],
            'label': elabel,
        })

    groups = []
    for idx, g in enumerate(raw_diagram.get('groups') or []):
        if isinstance(g, dict):
            gid = _check_id(g.get('id') or f'g{idx + 1}', 'diagram.group.id')
            glabel = str(g.get('label', gid)).strip()[:120]
            if UNSAFE_CONTENT_RE.search(glabel):
                raise SceneDocumentError(f'Unsafe content blocked in group {gid}')
            groups.append({'id': gid, 'label': glabel})

    layers = [str(l)[:60] for l in (raw_diagram.get('layers') or ['default'])[:16]]
    constraints = list(raw_diagram.get('constraints') or [])[:64]
    unsupported = [str(u)[:240] for u in (raw_diagram.get('unsupported_elements') or [])[:64]]

    family = str(raw_diagram.get('family', 'flow')).lower()
    if family not in DIAGRAM_FAMILIES:
        family = 'flow'
    layout_alg = str(raw_diagram.get('layout', 'auto')).lower()
    if layout_alg not in LAYOUT_ALGORITHMS:
        layout_alg = 'auto'

    return {
        'style_template': style,
        'family': family,
        'layout': layout_alg,
        **({'canvas': [canvas_width, canvas_height]} if 'canvas' in raw_diagram else {}),
        'nodes': nodes,
        'edges': edges,
        'groups': groups,
        'layers': layers,
        'constraints': constraints,
        'unsupported_elements': unsupported,
        'runtime_sequence': int(raw_diagram.get('runtime_sequence', 0) or 0),
        'reduced_motion': bool(raw_diagram.get('reduced_motion', False)),
    }


def _resolve_layout_algorithm(ast: dict[str, Any], requested: str) -> str:
    if requested != 'auto':
        return requested
    family = ast.get('family', 'flow')
    if family == 'timeline':
        return 'timeline'
    if family == 'swimlane' or ast.get('groups'):
        return 'swimlane' if ast.get('groups') and not ast.get('edges') else 'layered'
    if family in ('tree', 'anatomy'):
        return 'tree'
    if family == 'network':
        return 'radial'
    edges = ast.get('edges') or []
    if edges:
        # Pure linear chains keep compact serpentine grid unless caller requests 'layered'
        out_deg: dict[str, int] = {}
        in_deg: dict[str, int] = {}
        for e in edges:
            out_deg[e['from']] = out_deg.get(e['from'], 0) + 1
            in_deg[e['to']] = in_deg.get(e['to'], 0) + 1
        is_branching = any(d > 1 for d in out_deg.values()) or any(d > 1 for d in in_deg.values())
        if is_branching or len(ast.get('nodes') or []) <= 12:
            return 'layered'
    return 'grid'


def auto_layout_diagram(
    diagram: dict[str, Any],
    *,
    snap_grid: float = 0.02,
    algorithm: str = 'auto',
    preserve_pinned: bool = False,
) -> dict[str, Any]:
    """Topology-aware non-overlapping layout (layered/DAG, swimlane, tree, radial, timeline, grid).

    Sizes every node from its wrapped label content and expands the canvas so zero overlaps and
    zero clipped labels occur at 10/30/100/250 nodes. Preserves pinned manual positions when requested.
    """
    ast = normalize_diagram_ast(diagram)
    nodes = ast['nodes']
    if not nodes:
        return ast
    if type(snap_grid) not in (int, float) or not math.isfinite(snap_grid) or not 0 < snap_grid <= 0.05:
        raise SceneDocumentError('Diagram grid must be between 0 and 0.05')
    if algorithm not in LAYOUT_ALGORITHMS:
        raise SceneDocumentError(f'Unknown layout algorithm: {algorithm!r}')

    effective = _resolve_layout_algorithm(ast, algorithm)
    ast['layout'] = effective
    topo = analyze_diagram_topology(ast)
    ast['topology'] = {
        'has_cycles': topo['has_cycles'],
        'scc_count': len(topo['sccs']),
        'backedge_ids': topo['backedge_ids'],
    }
    backedge_set = set(topo['backedge_ids'])
    for e in ast['edges']:
        e['is_backedge'] = e['id'] in backedge_set

    margin = 48
    gap_x = max(28, round(_DEFAULT_CANVAS[0] * snap_grid))
    gap_y = max(32, round(_DEFAULT_CANVAS[0] * snap_grid * 1.4))

    # Build ordered rows according to topology-aware algorithm
    nodes_by_id = {n['id']: n for n in nodes}
    max_per_row = min(3, max(1, math.ceil(math.sqrt(len(nodes)))))

    if effective in ('layered', 'orthogonal', 'tree') and ast['edges']:
        buckets: dict[int, list[dict[str, Any]]] = {}
        for n in nodes:
            buckets.setdefault(topo['layers'].get(n['id'], 0), []).append(n)
        # Barycenter ordering sweep within each layer to reduce edge crossings
        pred_map: dict[str, list[str]] = {n['id']: [] for n in nodes}
        for e in ast['edges']:
            if not e.get('is_backedge'):
                pred_map[e['to']].append(e['from'])
        pos_in_prev: dict[str, int] = {}
        ordered_rows: list[list[dict[str, Any]]] = []
        for lvl in sorted(buckets.keys()):
            layer_nodes = buckets[lvl]
            if pos_in_prev:
                layer_nodes.sort(
                    key=lambda nd: (
                        (nd.get('group_id') or ''),
                        sum(pos_in_prev.get(p, 0) for p in pred_map[nd['id']]) / max(1, len(pred_map[nd['id']])),
                        nd['id'],
                    )
                )
            for idx_n, nd in enumerate(layer_nodes):
                pos_in_prev[nd['id']] = idx_n
            for start in range(0, len(layer_nodes), max_per_row):
                ordered_rows.append(layer_nodes[start:start + max_per_row])
        rows = ordered_rows
    elif effective == 'swimlane' and ast.get('groups'):
        grouped: dict[str, list[dict[str, Any]]] = {}
        for n in nodes:
            grouped.setdefault(n.get('group_id') or '__ungrouped__', []).append(n)
        rows = []
        for gkey in sorted(grouped.keys()):
            g_nodes = grouped[gkey]
            for start in range(0, len(g_nodes), max_per_row):
                rows.append(g_nodes[start:start + max_per_row])
    elif effective == 'timeline':
        per_band = max(4, min(10, len(nodes)))
        rows = [nodes[i:i + per_band] for i in range(0, len(nodes), per_band)]
    elif effective in ('radial', 'circular', 'force'):
        # Concentric ring packing guaranteed collision-free by chord sizing
        boxes = {n['id']: _label_box(n['label']) for n in nodes}
        max_w = max(b[0] for b in boxes.values())
        max_h = max(b[1] for b in boxes.values())
        cell_diag = math.hypot(max_w + gap_x, max_h + gap_y)
        ring_positions: dict[str, tuple[float, float, float, float]] = {}
        placed = 0
        ring = 0
        max_extent = 0.0
        while placed < len(nodes):
            if ring == 0:
                nd = nodes[placed]
                bw, bh = boxes[nd['id']]
                ring_positions[nd['id']] = (-bw / 2.0, -bh / 2.0, bw, bh)
                max_extent = max(max_extent, bw / 2.0, bh / 2.0)
                placed += 1
            else:
                radius = ring * cell_diag
                cap = max(6, int((2.0 * math.pi * radius) / cell_diag))
                batch = nodes[placed:placed + cap]
                for i, nd in enumerate(batch):
                    ang = (2.0 * math.pi * i) / max(1, len(batch))
                    bw, bh = boxes[nd['id']]
                    cx = radius * math.cos(ang)
                    cy = radius * math.sin(ang)
                    ring_positions[nd['id']] = (cx - bw / 2.0, cy - bh / 2.0, bw, bh)
                    max_extent = max(max_extent, abs(cx) + bw / 2.0, abs(cy) + bh / 2.0)
                placed += len(batch)
            ring += 1
        side = max(_DEFAULT_CANVAS[0], int(math.ceil(2.0 * max_extent + 2 * margin)))
        side = min(side, 7500)
        ast['canvas'] = [side, side]
        _diagram_canvas(ast)
        for nd in nodes:
            if preserve_pinned and nd.get('pinned'):
                continue
            rx, ry, bw, bh = ring_positions[nd['id']]
            px = rx + side / 2.0
            py = ry + side / 2.0
            nd['bounds'] = [round(v, 6) for v in (px / side, py / side, bw / side, bh / side)]
        return ast
    else:
        cols = min(3, max(1, math.ceil(math.sqrt(len(nodes)))))
        raw_rows = [nodes[index:index + cols] for index in range(0, len(nodes), cols)]
        rows = [list(reversed(r)) if (ri % 2 and len(r) == cols) else r for ri, r in enumerate(raw_rows)]

    # Compute pixel dimensions from actual wrapped label boxes
    row_boxes = [[_label_box(nd['label']) for nd in row] for row in rows]
    row_widths = [sum(b[0] for b in rb) + max(0, len(rb) - 1) * gap_x for rb in row_boxes]
    row_heights = [max((b[1] for b in rb), default=56) for rb in row_boxes]
    width = max(_DEFAULT_CANVAS[0], int(math.ceil(2 * margin + max(row_widths, default=0))))
    height = max(_DEFAULT_CANVAS[1], int(math.ceil(2 * margin + sum(row_heights) + max(0, len(rows) - 1) * gap_y)))
    ast['canvas'] = [width, height]
    _diagram_canvas(ast)

    # Track pinned rectangles in pixel space so unpinned nodes never collide with them
    occupied: list[tuple[float, float, float, float]] = []
    if preserve_pinned:
        for nd in nodes:
            if nd.get('pinned'):
                bx, by, bw, bh = nd['bounds']
                occupied.append((bx * width, by * height, bw * width, bh * height))

    y = float(margin)
    for row, rb, row_h in zip(rows, row_boxes, row_heights):
        total_w = sum(b[0] for b in rb) + max(0, len(rb) - 1) * gap_x
        x = max(float(margin), (width - total_w) / 2.0)
        for nd, (bw, bh) in zip(row, rb):
            if preserve_pinned and nd.get('pinned'):
                x += bw + gap_x
                continue
            px, py = x, y + (row_h - bh) / 2.0
            # Local collision shift against any pinned manual nodes
            if occupied:
                tries = 0
                while tries < 24 and any(
                    px < ox + ow + 6 and px + bw + 6 > ox and py < oy + oh + 6 and py + bh + 6 > oy
                    for ox, oy, ow, oh in occupied
                ):
                    py += row_h + gap_y
                    tries += 1
                if py + bh + margin > height:
                    height = int(math.ceil(py + bh + margin))
                    ast['canvas'] = [width, height]
            occupied.append((px, py, bw, bh))
            nd['_px_box'] = (px, py, bw, bh)
            x += bw + gap_x
        y += row_h + gap_y

    final_w, final_h = ast['canvas']
    for nd in nodes:
        if '_px_box' in nd:
            px, py, bw, bh = nd.pop('_px_box')
            nd['bounds'] = [round(v, 6) for v in (px / final_w, py / final_h, bw / final_w, bh / final_h)]
    return ast


def bind_diagram_runtime_state(
    diagram: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    sequence: int | None = None,
) -> dict[str, Any]:
    """Bind real TaskGraph/Acts/EventHub execution observations onto a Diagram Studio AST.

    Distinguishes planned vs observed states and advances sequence monotonically without fabricating activity.
    """
    ast = normalize_diagram_ast(copy.deepcopy(diagram))
    nodes_by_id = {n['id']: n for n in ast['nodes']}
    nodes_by_step = {n['step_id']: n for n in ast['nodes'] if n.get('step_id')}
    applied = 0
    max_seq = ast.get('runtime_sequence', 0)
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        ev_seq = int(ev.get('sequence', 0) or 0)
        if ev_seq > max_seq:
            max_seq = ev_seq
        target = nodes_by_id.get(ev.get('node_id')) or nodes_by_step.get(ev.get('step_id'))
        if target is None:
            continue
        st = str(ev.get('state', '')).lower()
        if st in RUNTIME_STATES:
            target['runtime_state'] = st
            applied += 1
    ast['runtime_sequence'] = max(max_seq, int(sequence or 0))
    ast['runtime_binding'] = {'applied_events': applied, 'sequence': ast['runtime_sequence']}
    return ast


def build_workflow_diagram(
    title: str,
    steps: list[dict[str, Any]],
    *,
    family: str = 'flow',
    style_template: str = 'obsidian_spatial',
) -> dict[str, Any]:
    """Build a semantic, topology-laid-out Diagram Studio AST from real Nexus/TaskGraph steps."""
    nodes = []
    edges = []
    groups_seen: dict[str, str] = {}
    for idx, step in enumerate(steps):
        sid = str(step.get('id') or f's{idx + 1}')
        label = str(step.get('label') or step.get('title') or sid)
        gid = step.get('group_id')
        if gid:
            groups_seen[str(gid)] = str(step.get('group_label') or gid)
        nodes.append({
            'id': sid,
            'step_id': sid,
            'label': label,
            'role': step.get('role', 'process'),
            'group_id': str(gid) if gid else None,
            'runtime_state': step.get('state', 'planned'),
        })
        for dep in (step.get('depends_on') or []):
            edges.append({'id': f'e_{dep}_{sid}', 'from': str(dep), 'to': sid, 'label': str(step.get('edge_label', ''))})
    if not edges and len(nodes) > 1:
        for a, b in zip(nodes, nodes[1:]):
            edges.append({'id': f'e_{a["id"]}_{b["id"]}', 'from': a['id'], 'to': b['id'], 'label': ''})
    raw = {
        'family': family,
        'style_template': style_template,
        'nodes': nodes,
        'edges': edges,
        'groups': [{'id': gid, 'label': glabel} for gid, glabel in groups_seen.items()],
        'layers': [title[:60] or 'default'],
    }
    return auto_layout_diagram(raw)


def parse_mermaid_to_diagram(mermaid_text: str, *, style_template: str = 'obsidian_spatial') -> dict[str, Any]:
    """Parse Mermaid flowchart/graph syntax into Diagram Studio AST, preserving unsupported lines visibly."""
    if not isinstance(mermaid_text, str) or not mermaid_text.strip():
        raise SceneDocumentError('Mermaid input must be a non-empty string')
    if UNSAFE_CONTENT_RE.search(mermaid_text):
        raise SceneDocumentError('Unsafe script or remote URL in Mermaid source')

    nodes_by_id: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    unsupported: list[str] = []

    edge_re = re.compile(
        r'^\s*([A-Za-z0-9_.-]+)(?:\[\"?([^\]\"]+)\"?\])?\s*-->\s*(?:\|([^|]+)\|)?\s*([A-Za-z0-9_.-]+)(?:\[\"?([^\]\"]+)\"?\])?\s*$'
    )
    node_re = re.compile(r'^\s*([A-Za-z0-9_.-]+)\[\"?([^\]\"]+)\"?\]\s*$')
    seq_participant_re = re.compile(r'^\s*(?:participant|actor)\s+([A-Za-z0-9_.-]+)(?:\s+as\s+(.+))?\s*$', re.I)
    seq_edge_re = re.compile(r'^\s*([A-Za-z0-9_.-]+)\s*(?:->>|-->>|->|-->)\s*([A-Za-z0-9_.-]+)\s*:\s*(.+?)\s*$')
    state_edge_re = re.compile(r'^\s*(\[\*\]|[A-Za-z0-9_.-]+)\s*-->\s*(\[\*\]|[A-Za-z0-9_.-]+)(?:\s*:\s*(.+))?\s*$')
    er_edge_re = re.compile(r'^\s*([A-Za-z0-9_.-]+)\s+[|o}{]{1,2}(?:--|\.\.)[|o}{]{1,2}\s+([A-Za-z0-9_.-]+)\s*:\s*(.+?)\s*$')

    def _safe_state_id(tok: str, is_target: bool = False) -> tuple[str, str]:
        if tok == '[*]':
            return ('state_end' if is_target else 'state_start', 'End' if is_target else 'Start')
        return (tok, tok)

    in_er_block = False
    for raw_line in mermaid_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith('%%'):
            continue
        if in_er_block:
            if line == '}':
                in_er_block = False
            continue
        if re.match(r'^(?:flowchart|graph)\s+(?:TD|TB|LR|RL|BT)\b', line, re.I) or re.match(
            r'^(?:sequenceDiagram|stateDiagram(?:-v2)?|erDiagram)\s*$', line, re.I
        ):
            continue
        m_part = seq_participant_re.match(line)
        if m_part:
            pid, plabel = m_part.groups()
            nodes_by_id[pid] = {'id': pid, 'label': (plabel or pid).strip()}
            continue
        m_seq = seq_edge_re.match(line)
        if m_seq:
            src_id, dst_id, elabel = m_seq.groups()
            nodes_by_id.setdefault(src_id, {'id': src_id, 'label': src_id})
            nodes_by_id.setdefault(dst_id, {'id': dst_id, 'label': dst_id})
            edges.append({'id': f'e{len(edges) + 1}', 'from': src_id, 'to': dst_id, 'label': elabel.strip()})
            continue
        m_er = er_edge_re.match(line)
        if m_er:
            src_id, dst_id, elabel = m_er.groups()
            nodes_by_id.setdefault(src_id, {'id': src_id, 'label': src_id})
            nodes_by_id.setdefault(dst_id, {'id': dst_id, 'label': dst_id})
            edges.append({'id': f'e{len(edges) + 1}', 'from': src_id, 'to': dst_id, 'label': elabel.strip().strip('"')})
            continue
        m_er_blk = re.match(r'^([A-Za-z0-9_.-]+)\s*\{\s*$', line)
        if m_er_blk:
            eid = m_er_blk.group(1)
            nodes_by_id.setdefault(eid, {'id': eid, 'label': eid})
            in_er_block = True
            continue
        m_edge = edge_re.match(line)
        if m_edge:
            src_id, src_label, edge_label, dst_id, dst_label = m_edge.groups()
            if src_id not in nodes_by_id:
                nodes_by_id[src_id] = {'id': src_id, 'label': (src_label or src_id).strip()}
            elif src_label:
                nodes_by_id[src_id]['label'] = src_label.strip()
            if dst_id not in nodes_by_id:
                nodes_by_id[dst_id] = {'id': dst_id, 'label': (dst_label or dst_id).strip()}
            elif dst_label:
                nodes_by_id[dst_id]['label'] = dst_label.strip()
            edges.append({
                'id': f'e{len(edges) + 1}',
                'from': src_id,
                'to': dst_id,
                'label': (edge_label or '').strip(),
            })
            continue
        m_state = state_edge_re.match(line)
        if m_state:
            s_raw, d_raw, slabel = m_state.groups()
            src_id, src_lbl = _safe_state_id(s_raw, False)
            dst_id, dst_lbl = _safe_state_id(d_raw, True)
            nodes_by_id.setdefault(src_id, {'id': src_id, 'label': src_lbl})
            nodes_by_id.setdefault(dst_id, {'id': dst_id, 'label': dst_lbl})
            edges.append({'id': f'e{len(edges) + 1}', 'from': src_id, 'to': dst_id, 'label': (slabel or '').strip()})
            continue
        m_node = node_re.match(line)
        if m_node:
            nid, nlabel = m_node.groups()
            nodes_by_id[nid] = {'id': nid, 'label': nlabel.strip()}
            continue
        unsupported.append(line)

    raw_ast = {
        'style_template': style_template,
        'nodes': list(nodes_by_id.values()),
        'edges': edges,
        'unsupported_elements': unsupported,
    }
    return auto_layout_diagram(raw_ast)


def export_diagram_to_mermaid(diagram: dict[str, Any]) -> str:
    ast = normalize_diagram_ast(diagram)
    lines = ['flowchart TD']
    for node in ast['nodes']:
        safe_label = node['label'].replace('"', "'")
        lines.append(f'    {node["id"]}["{safe_label}"]')
    for edge in ast['edges']:
        if edge.get('label'):
            safe_elabel = edge['label'].replace('|', '/')
            lines.append(f'    {edge["from"]} -->|{safe_elabel}| {edge["to"]}')
        else:
            lines.append(f'    {edge["from"]} --> {edge["to"]}')
    for unsup in ast.get('unsupported_elements') or []:
        lines.append(f'    %% UNSUPPORTED: {unsup}')
    return '\n'.join(lines)


def check_diagram_qa(diagram: dict[str, Any], *, canvas_width: int | None = None) -> dict[str, Any]:
    """Run geometric and security QA on a Diagram Studio AST (MP-04)."""
    ast = normalize_diagram_ast(diagram)
    natural_width, height = _diagram_canvas(ast)
    width = natural_width if canvas_width is None else canvas_width
    nodes = ast['nodes']
    overlaps: list[tuple[str, str]] = []
    out_of_bounds: list[str] = []
    clipped_labels: list[str] = []

    for i, a in enumerate(nodes):
        ax, ay, aw, ah = a['bounds']
        if ax < 0.0 or ay < 0.0 or ax + aw > 1.001 or ay + ah > 1.001:
            out_of_bounds.append(a['id'])
        label_w, label_h = _label_box(a['label'])
        if aw * width + 0.1 < label_w or ah * height + 0.1 < label_h:
            clipped_labels.append(a['id'])
        for b in nodes[i + 1:]:
            bx, by, bw, bh = b['bounds']
            if ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by:
                overlaps.append((a['id'], b['id']))

    passed = not overlaps and not out_of_bounds and not clipped_labels
    return {
        'passed': passed,
        'node_count': len(nodes),
        'edge_count': len(ast['edges']),
        'overlaps': overlaps,
        'out_of_bounds': out_of_bounds,
        'clipped_labels': clipped_labels,
        'unsupported_elements': ast.get('unsupported_elements', []),
        'active_scripts_blocked': True,
    }


def _node_pixels(node: dict, width: int, height: int) -> tuple[float, float, float, float]:
    x, y, w, h = node['bounds']
    return x * width, y * height, w * width, h * height


def _edge_points(edge: dict, nodes: dict, width: int, height: int) -> tuple[float, float, float, float]:
    sx, sy, sw, sh = _node_pixels(nodes[edge['from']], width, height)
    dx, dy, dw, dh = _node_pixels(nodes[edge['to']], width, height)
    sx, sy, dx, dy = sx + sw / 2, sy + sh / 2, dx + dw / 2, dy + dh / 2
    vx, vy = dx - sx, dy - sy
    if not (vx or vy):
        return sx, sy, dx, dy
    source = 0.5 / max(abs(vx) / sw, abs(vy) / sh)
    target = 0.5 / max(abs(vx) / dw, abs(vy) / dh)
    return sx + vx * source, sy + vy * source, dx - vx * target, dy - vy * target


def export_diagram_svg(diagram: dict[str, Any], *, width: int | None = None, height: int | None = None) -> str:
    """Export Diagram Studio AST to a sanitized, self-contained, clip-free SVG document (MP-04)."""
    ast = normalize_diagram_ast(diagram)
    natural_width, natural_height = _diagram_canvas(ast)
    width, height = _diagram_canvas({'canvas': [
        natural_width if width is None else width, natural_height if height is None else height,
    ]})
    theme = DIAGRAM_STYLE_TEMPLATES[ast['style_template']]
    nodes_by_id = {n['id']: n for n in ast['nodes']}

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {natural_width} {natural_height}" width="{width}" height="{height}" data-style="{html.escape(ast["style_template"])}">',
        '<defs>',
        f'  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        f'    <path d="M 0 1 L 10 5 L 0 9 z" fill="{theme["edge_stroke"]}"/>',
        '  </marker>',
        '</defs>',
        f'<rect x="0" y="0" width="{natural_width}" height="{natural_height}" fill="{theme["background"]}"/>',
    ]

    # Render edges first
    for edge in ast['edges']:
        sx, sy, dx, dy = _edge_points(edge, nodes_by_id, natural_width, natural_height)
        parts.append(
            f'<line id="{html.escape(edge["id"])}" x1="{sx:.1f}" y1="{sy:.1f}" x2="{dx:.1f}" y2="{dy:.1f}" '
            f'stroke="{theme["edge_stroke"]}" stroke-width="2" marker-end="url(#arrow)"/>'
        )
        if edge.get('label'):
            mx = (sx + dx) / 2.0
            my = (sy + dy) / 2.0 - 8.0
            parts.append(
                f'<text x="{mx:.1f}" y="{my:.1f}" fill="{theme["text_color"]}" font-family="{html.escape(theme["font_family"])}" '
                f'font-size="13" text-anchor="middle">{html.escape(edge["label"])}</text>'
            )

    for node in ast['nodes']:
        nx, ny, nw, nh = _node_pixels(node, natural_width, natural_height)
        cx = nx + nw / 2.0
        lines = _label_lines(node['label'])
        cy = ny + (nh - (len(lines) - 1) * _LABEL_LINE_HEIGHT) / 2.0 + 5.0
        label = node['label']
        text = html.escape(label) if len(lines) == 1 else ''.join(
            f'<tspan x="{cx:.1f}" y="{cy + index * _LABEL_LINE_HEIGHT:.1f}">{html.escape(line)}</tspan>'
            for index, line in enumerate(lines)
        )
        parts.append(
            f'<g id="{html.escape(node["id"])}" class="diagram-node" data-layer="{html.escape(node["layer"])}" aria-label="{html.escape(label)}">'
            f'<rect x="{nx:.1f}" y="{ny:.1f}" width="{nw:.1f}" height="{nh:.1f}" rx="8" ry="8" '
            f'fill="{theme["node_fill"]}" stroke="{theme["node_stroke"]}" stroke-width="2"/>'
            f'<text x="{cx:.1f}" y="{cy:.1f}" fill="{theme["text_color"]}" font-family="{html.escape(theme["font_family"])}" '
            f'font-size="15" font-weight="600" text-anchor="middle">{text}</text>'
            '</g>'
        )

    parts.append('</svg>')
    return '\n'.join(parts)


def export_diagram_png(diagram: dict[str, Any], *, width: int | None = None, height: int | None = None) -> bytes:
    """Render Diagram Studio AST to PNG bytes using Pillow."""
    ast = normalize_diagram_ast(diagram)
    natural_width, natural_height = _diagram_canvas(ast)
    width, height = _diagram_canvas({'canvas': [
        natural_width if width is None else width, natural_height if height is None else height,
    ]})
    if width * height > 12_000_000:
        raise SceneDocumentError('Diagram exceeds PNG pixel budget; use SVG or smaller output dimensions')
    theme = DIAGRAM_STYLE_TEMPLATES[ast['style_template']]
    img = Image.new('RGBA', (width, height), theme['background'])
    draw = ImageDraw.Draw(img)
    nodes_by_id = {n['id']: n for n in ast['nodes']}

    for edge in ast['edges']:
        sx, sy, dx, dy = _edge_points(edge, nodes_by_id, width, height)
        draw.line([(sx, sy), (dx, dy)], fill=theme['edge_stroke'], width=2)

    for node in ast['nodes']:
        nx, ny, nw, nh = _node_pixels(node, width, height)
        draw.rounded_rectangle(
            [nx, ny, nx + nw, ny + nh],
            radius=8,
            fill=theme['node_fill'],
            outline=theme['node_stroke'],
            width=2,
        )
        lines = _label_lines(node['label'])
        line_height = _LABEL_LINE_HEIGHT * height / natural_height
        first_y = ny + nh / 2 - (len(lines) - 1) * line_height / 2
        for index, line in enumerate(lines):
            draw.text((nx + nw / 2, first_y + index * line_height), line,
                      fill=theme['text_color'], anchor='mm')

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def update_scene_diagram_node(
    store: SceneDocumentStore,
    *,
    document_id: str,
    base_revision: int,
    operation_id: str,
    node_id: str,
    label: str | None = None,
    bounds: list[float] | None = None,
) -> dict[str, Any]:
    """Persist an interactive node edit (move/resize/relabel) into SceneDocument v2 via CAS ScenePatch."""
    doc = store.get_document(document_id)
    diagram = copy.deepcopy(doc.get('diagram') or {'nodes': [], 'edges': []})
    found = False
    for node in diagram.get('nodes', []):
        if node.get('id') == node_id:
            if label is not None:
                node['label'] = label
            if bounds is not None:
                node['bounds'] = bounds
            found = True
            break
    if not found:
        raise SceneDocumentError(f'Diagram node {node_id} not found in document {document_id}')
    normalized_diag = normalize_diagram_ast(diagram)
    patch = {
        'document_id': document_id,
        'base_revision': base_revision,
        'operation_id': operation_id,
        'target_object_ids': [],
        'allowed_paths': ['diagram.nodes', 'diagram.edges'],
        'changes': [{'op': 'diagram.update', 'diagram': normalized_diag}],
    }
    return apply_scene_patch(store, patch)
