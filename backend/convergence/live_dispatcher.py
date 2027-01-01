"""LIVE Natural-Language Convergence Dispatcher (PROJECT ULTRA CONVERGENCE — Section 21).

Routes natural-language LIVE utterances across the unified capability ecosystem:
- Keeps simple tasks single-step (never spawns unnecessary multi-agent missions).
- Dispatches long-running jobs (video/3D/A2A) asynchronously with a job_id so
  LIVE voice conversation and barge-in remain completely unblocked.
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from .capability_registry import CapabilityGraph

_INTENT_RULES: list[tuple[str, re.Pattern[str], list[dict[str, str]], bool]] = [
    ('obsidian_to_3d', re.compile(r'obsidian.*(3d|modelo|blender|cad)', re.I),
     [{'category': 'knowledge', 'role': 'search_obsidian', 'act': 'ARCHIVE'}, {'category': 'spatial', 'role': 'build_3d', 'act': 'PRISM'}], True),
    ('voice_narration', re.compile(r'(voz|narrar|narra|voice|tts).*(v[ií]deo|video|guion|audio)?', re.I),
     [{'category': 'voice', 'role': 'synthesize_voice', 'act': 'MUSE'}], False),
    ('blender_task', re.compile(r'\b(prism|blender)\b', re.I),
     [{'category': 'spatial', 'role': 'blender_scene', 'act': 'PRISM'}], True),
    ('github_docs', re.compile(r'github.*(doc|documentaci[oó]n|readme|pr)', re.I),
     [{'category': 'development', 'role': 'github_inspect', 'act': 'FORGE'}, {'category': 'knowledge', 'role': 'update_docs', 'act': 'ARCHIVE'}], False),
    ('creative_proposals', re.compile(r'(genera|crea).*(propuestas|imagen|v[ií]deo|video|storyboard)', re.I),
     [{'category': 'creative', 'role': 'generate_creative', 'act': 'MUSE'}], True),
    ('obsidian_search', re.compile(r'\b(obsidian|mis notas|vault)\b', re.I),
     [{'category': 'knowledge', 'role': 'search_obsidian', 'act': 'ARCHIVE'}], False),
]


class LiveConvergenceDispatcher:
    """Plans non-blocking capability dispatch for LIVE utterances."""

    def __init__(self, graph: CapabilityGraph):
        self.graph = graph

    def plan_utterance(
        self,
        utterance: str,
        *,
        profile: str = 'auto',
        allow_paid: bool = False,
    ) -> dict[str, Any]:
        text = str(utterance or '').strip()
        if not text:
            raise ValueError('Utterance cannot be empty')
        matched_intent = 'simple_query'
        raw_steps = [{'category': 'intelligence', 'role': 'direct_answer', 'act': 'ATLAS'}]
        long_running = False
        for intent_name, pattern, steps, is_long in _INTENT_RULES:
            if pattern.search(text):
                matched_intent = intent_name
                raw_steps = steps
                long_running = is_long
                break

        resolved_steps: list[dict[str, Any]] = []
        for idx, step in enumerate(raw_steps):
            found = self.graph.resolve(
                category=step['category'],
                profile=profile,
                allow_paid=allow_paid,
                limit=2,
            )
            resolved_steps.append({
                'step_id': f'step-{idx + 1}',
                'role': step['role'],
                'owner_act': step['act'],
                'category': step['category'],
                'primary': found['primary'],
                'alternatives': found['alternatives'],
            })

        return {
            'dispatch_id': f'live-{uuid.uuid4().hex[:12]}',
            'utterance': text,
            'intent': matched_intent,
            'multi_agent_mission_required': len(resolved_steps) > 1,
            'async_background_job': long_running,
            'blocks_live_audio': False,
            'barge_in_preserved': True,
            'steps': resolved_steps,
        }
