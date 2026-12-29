"""Reusable Space Workstation Templates (PROJECT ULTRA CONVERGENCE — Section 20).

Binds Acts, models, applications, MCP tools, libraries, Obsidian vaults, creative
engines, and asset collections onto real SpacesService instances without creating
12 fake virtual machines.
"""
from __future__ import annotations

import copy
from typing import Any

SPACE_TEMPLATES: dict[str, dict[str, Any]] = {
    'architecture': {
        'template_id': 'architecture',
        'name': 'Space Arquitectura',
        'description': 'PRISM, SketchUp, Blender, FreeCAD, Magic Pen, PBR libraries & Obsidian documentation.',
        'owner_act': 'PRISM',
        'acts': ['PRISM', 'ARCHIVE', 'SENTINEL'],
        'capability_categories': ['spatial', 'knowledge', 'engineering', 'assets'],
        'recommended_engines': ['magic_pen', 'blender', 'freecad', 'sketchup', 'polyhaven', 'ambientcg'],
        'knowledge_sources': ['obsidian_note', 'pdf_document'],
        'isolation_profile': 'LIGHT',
    },
    'programming': {
        'template_id': 'programming',
        'name': 'Space Programación',
        'description': 'FORGE, GitHub, Codex CLI, supervised terminal, test runner & docs.',
        'owner_act': 'FORGE',
        'acts': ['FORGE', 'SENTINEL', 'PULSE', 'ARCHIVE'],
        'capability_categories': ['development', 'engineering', 'agents', 'knowledge'],
        'recommended_engines': ['github', 'codex', 'vscode', 'code_studio', 'pytest'],
        'knowledge_sources': ['code_studio', 'obsidian_note'],
        'isolation_profile': 'LIGHT',
    },
    'cinematography': {
        'template_id': 'cinematography',
        'name': 'Space Cinematografía',
        'description': 'MUSE, PRISM, video/image generators, TTS, FFmpeg & Blender.',
        'owner_act': 'MUSE',
        'acts': ['MUSE', 'PRISM', 'SCOUT', 'SENTINEL'],
        'capability_categories': ['creative', 'voice', 'spatial', 'assets'],
        'recommended_engines': ['comfyui_local', 'runway', 'google_veo', 'elevenlabs', 'ffmpeg_local', 'blender'],
        'knowledge_sources': ['obsidian_note', 'document'],
        'isolation_profile': 'LIGHT',
    },
    'research': {
        'template_id': 'research',
        'name': 'Space Investigación',
        'description': 'SCOUT, Zotero, Obsidian, documents, federated search & reasoning models.',
        'owner_act': 'SCOUT',
        'acts': ['SCOUT', 'ARCHIVE', 'ATLAS', 'SENTINEL'],
        'capability_categories': ['knowledge', 'intelligence', 'productivity'],
        'recommended_engines': ['obsidian', 'zotero', 'notion', 'knowledge_fabric'],
        'knowledge_sources': ['obsidian_note', 'zotero_item', 'pdf_document', 'readwise_highlight'],
        'isolation_profile': 'LIGHT',
    },
}


def list_templates() -> list[dict[str, Any]]:
    return [copy.deepcopy(v) for v in SPACE_TEMPLATES.values()]


def instantiate_template(
    template_id: str,
    *,
    name: str | None = None,
    spaces_service: Any = None,
) -> dict[str, Any]:
    tmpl = SPACE_TEMPLATES.get(template_id)
    if not tmpl:
        raise KeyError(f'Unknown Space workstation template: {template_id!r}')
    space_name = str(name or tmpl['name']).strip()
    created_space: dict[str, Any] | None = None
    if spaces_service is not None and hasattr(spaces_service, 'create_space'):
        try:
            created_space = spaces_service.create_space(
                name=space_name,
                owner_act=tmpl['owner_act'],
                profile=tmpl['isolation_profile'],
            )
        except TypeError:
            created_space = spaces_service.create_space(space_name)
    return {
        'template_id': template_id,
        'name': space_name,
        'owner_act': tmpl['owner_act'],
        'acts': list(tmpl['acts']),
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
