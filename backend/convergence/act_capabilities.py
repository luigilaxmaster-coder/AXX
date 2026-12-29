"""Dynamic Capability Resolution for the 12 Canonical Acts (Section 19).

Each Act automatically gains newly installed/authorized capabilities matching its
domain categories without modifying Act system prompts or core orchestration code.
"""
from __future__ import annotations

from typing import Any

from .capability_registry import UniversalCapabilityRegistry

ACT_CAPABILITY_DOMAINS: dict[str, dict[str, Any]] = {
    'ATLAS': {'role': 'Architecture, planning & coordination', 'categories': ['intelligence', 'spaces', 'productivity', 'knowledge']},
    'FORGE': {'role': 'Software engineering, GitHub, terminal, coding agents & testing', 'categories': ['development', 'engineering', 'agents', 'intelligence']},
    'PRISM': {'role': 'Design, Figma, Blender, Magic Pen, CAD & 3D', 'categories': ['spatial', 'creative', 'design', 'engineering']},
    'SCOUT': {'role': 'Search, research, browsing & documentation', 'categories': ['intelligence', 'knowledge', 'applications', 'automation']},
    'ARCHIVE': {'role': 'Obsidian, Notion, Zotero, Drive & knowledge', 'categories': ['knowledge', 'productivity', 'applications']},
    'MUSE': {'role': 'Image, video, music, voice, narration & creativity', 'categories': ['creative', 'voice', 'media', 'intelligence']},
    'LEDGER': {'role': 'Data, spreadsheets, budgets & financial analysis', 'categories': ['engineering', 'productivity', 'applications']},
    'CHRONOS': {'role': 'Calendars, projects & scheduling', 'categories': ['productivity', 'automation', 'applications']},
    'FLOW': {'role': 'Automation, MCP, APIs, OpenAPI, n8n & workflows', 'categories': ['automation', 'applications', 'agents']},
    'OPERATOR': {'role': 'CUA, desktop applications, windows & devices', 'categories': ['devices', 'applications', 'automation']},
    'PULSE': {'role': 'Observability, performance & health', 'categories': ['development', 'automation', 'engineering']},
    'SENTINEL': {'role': 'Testing, security, evaluation & verification', 'categories': ['development', 'engineering', 'automation', 'agents']},
}


def resolve_act_capabilities(
    registry: UniversalCapabilityRegistry,
    act_id: str | None = None,
    *,
    authorized_only: bool = False,
) -> dict[str, Any]:
    """Return live capabilities dynamically matched to one or all 12 Acts."""
    all_caps = registry.list_capabilities(include_paused=False)
    targets = [act_id.upper()] if act_id else list(ACT_CAPABILITY_DOMAINS)
    out: dict[str, Any] = {}
    for aid in targets:
        spec = ACT_CAPABILITY_DOMAINS.get(aid)
        if not spec:
            continue
        wanted_cats = set(spec['categories'])
        matched: list[dict[str, Any]] = []
        for cap in all_caps:
            cat = str(cap.get('category') or '').lower()
            if cat not in wanted_cats:
                continue
            auth = registry.check_authorization(cap['capability_id'])
            if authorized_only and not auth['authorized']:
                continue
            matched.append({
                'capability_id': cap['capability_id'],
                'title': cap['title'],
                'category': cat,
                'transport': cap['transport'],
                'health_status': cap['health_status'],
                'native_vs_tool': cap['native_vs_tool'],
                'authorized': bool(auth['authorized']),
            })
        out[aid] = {
            'act_id': aid,
            'role': spec['role'],
            'domains': list(spec['categories']),
            'capabilities_count': len(matched),
            'capabilities': matched,
            'prompt_edit_required': False,
        }
    return out
