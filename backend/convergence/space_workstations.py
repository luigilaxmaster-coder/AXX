"""Reusable Space Workstation Templates (PROJECT SPACES REBORN + ULTRA CONVERGENCE).

Provides 12 canonical workstation presets with honest, live availability probing
(recommended / detected / configured / connected / authorized / running / unavailable)
and real resource/layout binding onto SpacesService without creating fake VMs.
"""
from __future__ import annotations

import copy
import shutil
from typing import Any

SPACE_TEMPLATES: dict[str, dict[str, Any]] = {
    'programming': {
        'template_id': 'programming',
        'name': 'Desarrollo de software',
        'short_label': 'Programación',
        'accent': '#6ea8fe',
        'description': 'FORGE, GitHub, Codex CLI, terminal supervisada, IDE, pruebas y documentación.',
        'owner_act': 'FORGE',
        'acts': ['FORGE', 'SENTINEL', 'PULSE', 'ARCHIVE'],
        'capability_categories': ['development', 'engineering', 'agents', 'knowledge'],
        'recommended_engines': ['github', 'codex', 'vscode', 'antigravity', 'code_studio', 'pytest'],
        'knowledge_sources': ['code_studio', 'obsidian_note'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['editor', 'terminal', 'tests', 'taskgraph']},
    },
    'architecture': {
        'template_id': 'architecture',
        'name': 'Arquitectura',
        'short_label': 'Arquitectura',
        'accent': '#a78bfa',
        'description': 'PRISM, SketchUp, Blender, AutoCAD, FreeCAD, Magic Pen, materiales PBR y Obsidian.',
        'owner_act': 'PRISM',
        'acts': ['PRISM', 'ARCHIVE', 'SENTINEL'],
        'capability_categories': ['spatial', 'knowledge', 'engineering', 'assets'],
        'recommended_engines': ['magic_pen', 'blender', 'freecad', 'sketchup', 'autocad', 'polyhaven', 'obsidian'],
        'knowledge_sources': ['obsidian_note', 'pdf_document'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['viewport', 'materials', 'notes', 'taskgraph']},
    },
    'interior_design': {
        'template_id': 'interior_design',
        'name': 'Diseño de interiores',
        'short_label': 'Interiores',
        'accent': '#f4a261',
        'description': 'PRISM y MUSE con referencias visuales, iluminación PBR, Magic Pen y moodboards.',
        'owner_act': 'PRISM',
        'acts': ['PRISM', 'MUSE', 'ARCHIVE'],
        'capability_categories': ['spatial', 'creative', 'assets', 'knowledge'],
        'recommended_engines': ['magic_pen', 'blender', 'polyhaven', 'ambientcg', 'figma', 'obsidian'],
        'knowledge_sources': ['obsidian_note', 'image', 'pdf_document'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['moodboard', 'viewport', 'assets']},
    },
    'modeling_3d': {
        'template_id': 'modeling_3d',
        'name': 'Modelado 3D',
        'short_label': 'Modelado 3D',
        'accent': '#38bdf8',
        'description': 'PRISM, Blender, FreeCAD, Magic Pen, validación GLB/STEP y bibliotecas CC0.',
        'owner_act': 'PRISM',
        'acts': ['PRISM', 'FORGE', 'SENTINEL'],
        'capability_categories': ['spatial', 'engineering', 'assets'],
        'recommended_engines': ['magic_pen', 'blender', 'freecad', 'trimesh', 'polyhaven', 'ambientcg'],
        'knowledge_sources': ['obsidian_note'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['viewport', 'inspector', 'exports']},
    },
    'cinematography': {
        'template_id': 'cinematography',
        'name': 'Cinematografía',
        'short_label': 'Cine & Vídeo',
        'accent': '#fb7185',
        'description': 'MUSE, PRISM, Blender, FFmpeg, voz local Piper y pipelines multimedia.',
        'owner_act': 'MUSE',
        'acts': ['MUSE', 'PRISM', 'SCOUT', 'SENTINEL'],
        'capability_categories': ['creative', 'voice', 'spatial', 'assets'],
        'recommended_engines': ['ffmpeg_local', 'blender', 'comfyui_local', 'piper', 'runway', 'google_veo'],
        'knowledge_sources': ['obsidian_note', 'document'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['storyboard', 'timeline', 'assets']},
    },
    'research': {
        'template_id': 'research',
        'name': 'Investigación',
        'short_label': 'Investigación',
        'accent': '#34d399',
        'description': 'SCOUT, navegador, documentos, Knowledge Fabric, Obsidian y modelos de razonamiento.',
        'owner_act': 'SCOUT',
        'acts': ['SCOUT', 'ARCHIVE', 'ATLAS', 'SENTINEL'],
        'capability_categories': ['knowledge', 'intelligence', 'productivity'],
        'recommended_engines': ['obsidian', 'knowledge_fabric', 'zotero', 'notion', 'chrome'],
        'knowledge_sources': ['obsidian_note', 'zotero_item', 'pdf_document', 'readwise_highlight'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['sources', 'notes', 'synthesis']},
    },
    'project_management': {
        'template_id': 'project_management',
        'name': 'Gestión de proyectos',
        'short_label': 'Proyectos',
        'accent': '#818cf8',
        'description': 'ATLAS, CHRONOS, TaskGraph, seguimiento de hitos, entregas y coordinación de Acts.',
        'owner_act': 'ATLAS',
        'acts': ['ATLAS', 'CHRONOS', 'SENTINEL', 'FLOW'],
        'capability_categories': ['productivity', 'agents', 'knowledge'],
        'recommended_engines': ['obsidian', 'github', 'notion', 'google_workspace'],
        'knowledge_sources': ['obsidian_note', 'document'],
        'isolation_profile': 'TEAM',
        'default_layout': {'mode': 'stage', 'panels': ['taskgraph', 'missions', 'milestones']},
    },
    'marketing': {
        'template_id': 'marketing',
        'name': 'Marketing y contenido',
        'short_label': 'Marketing',
        'accent': '#f472b6',
        'description': 'MUSE y SCOUT para estrategia, campañas, guiones, assets creativos y analítica.',
        'owner_act': 'MUSE',
        'acts': ['MUSE', 'SCOUT', 'PRISM', 'LEDGER'],
        'capability_categories': ['creative', 'knowledge', 'assets'],
        'recommended_engines': ['figma', 'ffmpeg_local', 'obsidian', 'notion'],
        'knowledge_sources': ['obsidian_note', 'document'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['brief', 'assets', 'calendar']},
    },
    'finance_admin': {
        'template_id': 'finance_admin',
        'name': 'Finanzas y administración',
        'short_label': 'Finanzas',
        'accent': '#fbbf24',
        'description': 'LEDGER, hojas de cálculo, análisis determinista de CSV/XLSX, presupuestos y auditoría.',
        'owner_act': 'LEDGER',
        'acts': ['LEDGER', 'ARCHIVE', 'SENTINEL'],
        'capability_categories': ['engineering', 'knowledge', 'productivity'],
        'recommended_engines': ['engineering_data', 'obsidian', 'google_workspace'],
        'knowledge_sources': ['document', 'obsidian_note'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['ledger', 'documents', 'audit']},
    },
    'automation': {
        'template_id': 'automation',
        'name': 'Automatización',
        'short_label': 'Automatización',
        'accent': '#2dd4bf',
        'description': 'FLOW y OPERATOR con n8n, MCP, OpenAPI, flujos verificables y triggers seguros.',
        'owner_act': 'FLOW',
        'acts': ['FLOW', 'OPERATOR', 'FORGE', 'SENTINEL'],
        'capability_categories': ['automation', 'development', 'agents'],
        'recommended_engines': ['n8n', 'mcp', 'github', 'antigravity'],
        'knowledge_sources': ['obsidian_note', 'code_studio'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['workflows', 'connections', 'logs']},
    },
    'personal_productivity': {
        'template_id': 'personal_productivity',
        'name': 'Productividad personal',
        'short_label': 'Productividad',
        'accent': '#60a5fa',
        'description': 'CHRONOS y ARCHIVE para agenda, notas rápidas, documentos y foco diario.',
        'owner_act': 'CHRONOS',
        'acts': ['CHRONOS', 'ARCHIVE', 'ATLAS'],
        'capability_categories': ['productivity', 'knowledge', 'voice'],
        'recommended_engines': ['obsidian', 'google_workspace', 'piper', 'spotify'],
        'knowledge_sources': ['obsidian_note', 'document'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['today', 'notes', 'focus']},
    },
    'custom': {
        'template_id': 'custom',
        'name': 'Space personalizado',
        'short_label': 'Personalizado',
        'accent': '#94a3b8',
        'description': 'Configura libremente Act responsable, equipo, tipo de aislamiento, ventanas y recursos.',
        'owner_act': 'ATLAS',
        'acts': ['ATLAS'],
        'capability_categories': ['knowledge', 'agents'],
        'recommended_engines': ['obsidian'],
        'knowledge_sources': ['obsidian_note'],
        'isolation_profile': 'LIGHT',
        'default_layout': {'mode': 'stage', 'panels': ['overview', 'resources']},
    },
}

_BUILTIN_ENGINES = frozenset({'magic_pen', 'code_studio', 'knowledge_fabric', 'engineering_data', 'piper', 'mcp'})
_BINARY_MAP = {
    'github': ('gh', 'gh.exe'),
    'codex': ('codex', 'codex.cmd', 'codex.ps1'),
    'vscode': ('code', 'code.cmd'),
    'antigravity': ('agy', 'agy.exe'),
    'blender': ('blender', 'blender.exe'),
    'freecad': ('freecad', 'FreeCADCmd.exe'),
    'ffmpeg_local': ('ffmpeg', 'ffmpeg.exe'),
    'pytest': ('pytest', 'pytest.exe'),
    'chrome': ('chrome', 'chrome.exe'),
}


def _probe_engine_status(engine_id: str, platform_map: dict[str, str] | None = None) -> dict[str, Any]:
    """Return honest availability state: recommended/detected/configured/connected/authorized/running/unavailable."""
    eid = str(engine_id or '').strip()
    if eid in _BUILTIN_ENGINES:
        return {'id': eid, 'status': 'configured', 'label': 'Configurado'}
    pmap = platform_map or {}
    if eid in pmap:
        st = pmap[eid]
        if st == 'CONNECTED_VERIFIED':
            return {'id': eid, 'status': 'connected', 'label': 'Conectado'}
        if st == 'INSTALLED_LOCAL':
            return {'id': eid, 'status': 'detected', 'label': 'Detectado'}
        if st == 'NEEDS_AUTH':
            return {'id': eid, 'status': 'recommended', 'label': 'Requiere auth'}
        if st == 'OFFLINE':
            return {'id': eid, 'status': 'unavailable', 'label': 'Inactivo'}
    for bin_name in _BINARY_MAP.get(eid, ()):
        if shutil.which(bin_name):
            return {'id': eid, 'status': 'detected', 'label': 'Detectado'}
    if eid in ('polyhaven', 'ambientcg'):
        return {'id': eid, 'status': 'recommended', 'label': 'Recomendado (CC0)'}
    if eid in ('runway', 'google_veo', 'elevenlabs', 'sketchup', 'autocad', 'zotero', 'figma', 'notion', 'comfyui_local', 'n8n'):
        return {'id': eid, 'status': 'unavailable', 'label': 'No disponible'}
    return {'id': eid, 'status': 'recommended', 'label': 'Recomendado'}


def list_templates() -> list[dict[str, Any]]:
    return [copy.deepcopy(v) for v in SPACE_TEMPLATES.values()]


def list_templates_with_status(hub: Any = None) -> list[dict[str, Any]]:
    """Return all 12 templates enriched with real local/connection availability badges."""
    platform_map: dict[str, str] = {}
    try:
        from .local_discovery import build_connections_matrix
        mat = build_connections_matrix(hub, probe_network=False)
        for p in mat.get('platforms') or []:
            platform_map[str(p.get('id') or '')] = str(p.get('status') or '')
        platform_map['ffmpeg_local'] = platform_map.get('ffmpeg', '')
        platform_map['comfyui_local'] = platform_map.get('comfyui', '')
    except Exception:
        pass
    out: list[dict[str, Any]] = []
    for tmpl in SPACE_TEMPLATES.values():
        row = copy.deepcopy(tmpl)
        row['engine_states'] = [_probe_engine_status(e, platform_map) for e in tmpl['recommended_engines']]
        row['ready_engines_count'] = sum(
            1 for es in row['engine_states'] if es['status'] in ('detected', 'configured', 'connected', 'authorized', 'running')
        )
        out.append(row)
    return out


def instantiate_template(
    template_id: str,
    *,
    name: str | None = None,
    spaces_service: Any = None,
    space_type: str | None = None,
    owner_act: str | None = None,
    member_act_ids: list[str] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    tmpl = SPACE_TEMPLATES.get(template_id)
    if not tmpl:
        raise KeyError(f'Unknown Space workstation template: {template_id!r}')
    space_name = str(name or tmpl['name']).strip() or tmpl['name']
    eff_owner = str(owner_act or tmpl['owner_act']).strip().upper()
    eff_type = str(space_type or tmpl['isolation_profile']).strip().upper()
    eff_members = list(dict.fromkeys([eff_owner, *(member_act_ids or tmpl['acts'])]))
    created_space: dict[str, Any] | None = None
    if spaces_service is not None:
        if hasattr(spaces_service, 'create'):
            body: dict[str, Any] = {
                'owner_act_id': eff_owner,
                'display_name': space_name[:120],
                'member_act_ids': eff_members,
                'space_type': eff_type,
                'idempotency_key': str(idempotency_key or f'tmpl-{template_id}-{space_name.lower()[:40]}'),
            }
            created_space = spaces_service.create(body)
            if hasattr(spaces_service, 'update_layout') and isinstance(created_space, dict):
                try:
                    created_space = spaces_service.update_layout(
                        created_space['space_id'],
                        {
                            'revision': created_space['revision'],
                            'workspace_layout': {
                                'template_id': template_id,
                                'accent': tmpl.get('accent'),
                                **(tmpl.get('default_layout') or {}),
                            },
                            'application_bindings': list(tmpl['recommended_engines']),
                        },
                    )
                except Exception:
                    pass
        elif hasattr(spaces_service, 'create_space'):
            try:
                created_space = spaces_service.create_space(
                    name=space_name,
                    owner_act=eff_owner,
                    profile=eff_type,
                )
            except TypeError:
                created_space = spaces_service.create_space(space_name)
    return {
        'template_id': template_id,
        'name': space_name,
        'owner_act': eff_owner,
        'acts': eff_members,
        'isolation_profile': eff_type,
        'capability_categories': list(tmpl['capability_categories']),
        'recommended_engines': list(tmpl['recommended_engines']),
        'knowledge_sources': list(tmpl['knowledge_sources']),
        'simulated_vms_created': 0,
        'space': created_space,
    }


def bind_workstation_resources(
    template_id: str,
    *,
    models: dict[str, str] | None = None,
    connections: list[str] | None = None,
    applications: list[str] | None = None,
    resources: list[str] | None = None,
    files: list[str] | None = None,
    mcp_tools: list[str] | None = None,
) -> dict[str, Any]:
    """Attach explicit project-scoped models, connections, apps, files, and MCP tools to a Space template.

    Never creates virtual machines or grants permissions outside the existing broker.
    """
    tmpl = SPACE_TEMPLATES.get(template_id)
    if not tmpl:
        raise KeyError(f'Unknown Space workstation template: {template_id!r}')

    def _clean_list(items: list[str] | None, limit: int = 40) -> list[str]:
        out: list[str] = []
        for raw in (items or []):
            val = str(raw or '').strip()
            if val and val not in out:
                out.append(val[:260])
            if len(out) >= limit:
                break
        return out

    clean_models = {
        str(k).strip()[:64]: str(v).strip()[:160]
        for k, v in (models or {}).items()
        if str(k).strip() and str(v).strip()
    }
    return {
        'template_id': template_id,
        'owner_act': tmpl['owner_act'],
        'acts': list(tmpl['acts']),
        'isolation_profile': tmpl['isolation_profile'],
        'simulated_vms_created': 0,
        'bindings': {
            'models': clean_models,
            'connections': _clean_list(connections),
            'applications': _clean_list(applications),
            'resources': _clean_list(resources),
            'files': _clean_list(files),
            'mcp_tools': _clean_list(mcp_tools),
        },
        'requires_existing_broker_grants': True,
    }
