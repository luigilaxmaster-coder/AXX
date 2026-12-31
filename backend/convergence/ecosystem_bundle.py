"""PROJECT ULTRA CONVERGENCE — Unified 7-Domain Ecosystem Facade.

Read-only & action-safe aggregation over existing `UniversalConvergenceHub` stores
(ZERO duplicate SQLite databases, ZERO secret leakage, ZERO auto-grants):
1. Connections (17-platform matrix + Google OAuth PKCE + MCP + Antigravity CLI)
2. Obsidian (authorized vaults + discovered local vaults requiring explicit authorization; separate from DPAPI Vault)
3. Libraries & Assets (deterministic engineering tools + Poly Haven / ambientCG / Sketchfab gated / local)
4. Creativity (jobs, FFmpeg, ComfyUI, allow_paid=False)
5. 3D & Spatial (engines, Blender, FreeCAD, strict artistic_mesh != cad_precision barrier)
6. Acts (all 12 canonical Acts with dynamic capabilities, catalog compatibility, & voice identities)
7. Spaces (4 workstation templates + resource-binding readiness, simulated_vms_created=0)
"""
from __future__ import annotations

import os
from pathlib import Path
import time
from typing import Any

from backend.agents import syndicate_catalog

from .antigravity_adapter import AntigravityAdapter
from .local_discovery import _discover_obsidian_vaults, build_connections_matrix
from .space_workstations import list_templates


def _detect_spanish_piper_voice(data_dir: Path | None = None) -> str:
    base = data_dir
    if base is None:
        local = os.environ.get('LOCALAPPDATA') or ''
        base = Path(local) / 'Axx' if local else None
    if base is not None and (base / 'speech' / 'piper').is_dir():
        try:
            from backend.speech.piper_tts import PiperSpeechService
            svc = PiperSpeechService(base)
            if svc.available:
                models = list(svc._models().keys())
                if 'piper:es_MX-ald-medium' in models:
                    return 'piper:es_MX-ald-medium'
                for m in models:
                    if 'es' in m.lower():
                        return m
        except Exception:
            pass
    return 'piper:es_MX-ald-medium'


def ensure_default_act_voices(
    voice_engine: Any,
    *,
    force: bool = False,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Idempotently bind local Spanish Piper voice identities for all 12 canonical Acts."""
    default_voice = _detect_spanish_piper_voice(data_dir)
    # Slight deterministic pacing/expressiveness differentiation without downloading models.
    profiles: dict[str, tuple[float, float]] = {
        'ATLAS': (0.98, 0.45),
        'FORGE': (1.04, 0.35),
        'PRISM': (1.00, 0.55),
        'SCOUT': (1.05, 0.45),
        'ARCHIVE': (0.95, 0.35),
        'MUSE': (1.00, 0.72),
        'LEDGER': (0.98, 0.30),
        'CHRONOS': (1.02, 0.42),
        'FLOW': (1.04, 0.40),
        'OPERATOR': (1.06, 0.35),
        'PULSE': (1.02, 0.30),
        'SENTINEL': (0.96, 0.25),
    }
    bound: list[str] = []
    skipped: list[str] = []
    for act_id in syndicate_catalog.PACKS:
        existing = voice_engine.get_act_voice_identity(act_id)
        if existing and not force:
            skipped.append(act_id)
            continue
        speed, expr = profiles.get(act_id, (1.0, 0.45))
        voice_engine.set_act_voice_identity(
            act_id,
            tts_provider='piper',
            voice_id=default_voice,
            language='es-DO',
            speed=speed,
            expressiveness=expr,
        )
        bound.append(act_id)
    return {
        'default_voice': default_voice,
        'bound_acts': bound,
        'skipped_acts': skipped,
        'total_acts': len(syndicate_catalog.PACKS),
        'downloads_triggered': 0,
    }


def build_ecosystem_snapshot(
    hub: Any,
    *,
    mcp_host: Any = None,
    config_path: str | Path | None = None,
    probe_network: bool = False,
) -> dict[str, Any]:
    """Return a single unified snapshot across all 7 ULTRA CONVERGENCE domains."""
    t0 = time.perf_counter()
    host = mcp_host or getattr(getattr(hub, 'rt', None), 'mcp_host', None)
    cfg_path = Path(config_path) if config_path else None

    matrix = build_connections_matrix(hub, mcp_host=host, config_path=cfg_path, probe_network=probe_network)
    plat_by_id = {p['id']: p for p in (matrix.get('platforms') or [])}
    agy_status = AntigravityAdapter().detect()

    # 1. Connections
    google_status = hub.google_oauth.status() if getattr(hub, 'google_oauth', None) else {}
    connections_domain = {
        'total_platforms': matrix['total_platforms'],
        'verified_count': matrix['verified_count'],
        'installed_local_count': matrix['installed_local_count'],
        'google_oauth_connected': bool(google_status.get('connected')),
        'antigravity_installed': bool(agy_status.get('installed')),
        'mcp_status': plat_by_id.get('mcp_tools', {}),
        'platforms': matrix['platforms'],
    }

    # 2. Obsidian (strictly separate from DPAPI CredentialVault)
    authorized_vaults = hub.obsidian.list_vaults()
    discovered_vaults = _discover_obsidian_vaults()
    auth_paths = {str(Path(v.get('root_path') or '').resolve()).lower() for v in authorized_vaults if v.get('root_path')}
    pending_discovery = [
        {**dv, 'authorization_status': 'DISCOVERED_NEEDS_AUTHORIZATION'}
        for dv in discovered_vaults
        if str(Path(dv.get('endpoint_url') or '').resolve()).lower() not in auth_paths
    ]
    obsidian_domain = {
        'distinct_from_credential_vault': True,
        'dot_obsidian_blocked': True,
        'authorized_count': len(authorized_vaults),
        'discovered_pending_count': len(pending_discovery),
        'authorized_vaults': authorized_vaults,
        'discovered_vaults': pending_discovery,
    }

    # 3. Libraries & Assets
    eng_libs = hub.engineering.probe_libraries()
    eng_tools = hub.engineering.export_capabilities()
    asset_sources = hub.assets.list_sources()
    libraries_domain = {
        'engineering_libraries': eng_libs,
        'engineering_tools_count': len(eng_tools),
        'runtime_pip_install_allowed': False,
        'asset_sources_count': len(asset_sources),
        'asset_sources': asset_sources,
    }

    # 4. Creativity
    jobs = hub.creative.list_jobs()
    creativity_domain = {
        'jobs_count': len(jobs),
        'allow_paid_default': False,
        'ffmpeg_status': (plat_by_id.get('ffmpeg') or {}).get('status'),
        'comfyui_status': (plat_by_id.get('comfyui') or {}).get('status'),
        'recent_jobs': jobs[:10],
    }

    # 5. 3D & Spatial
    spatial_engines = hub.spatial.list_engines()
    spatial_domain = {
        'engines_count': len(spatial_engines),
        'engines': spatial_engines,
        'precision_barrier_enforced': True,
        'blender_status': (plat_by_id.get('blender') or {}).get('status'),
        'freecad_status': (plat_by_id.get('freecad') or {}).get('status'),
    }

    # 6. Acts (12 canonical Acts joined with capabilities, voice identities & live catalog compatibility)
    act_caps = hub.get_act_capabilities()
    from backend.live.dive_setup import KNOWN_CLOUD_CATALOG  # dive_setup itself loads this package
    live_catalog = set(KNOWN_CLOUD_CATALOG)
    acts_rows: list[dict[str, Any]] = []
    all_compatible = True
    for act_id, pack in syndicate_catalog.PACKS.items():
        primary = pack.get('primary')
        secondary = pack.get('secondary')
        compat = (primary in live_catalog) and (secondary in live_catalog)
        if not compat:
            all_compatible = False
        voice_id = hub.voice.get_act_voice_identity(act_id)
        cap_info = act_caps.get(act_id) or {}
        acts_rows.append({
            'act_id': act_id,
            'role': pack.get('role'),
            'primary_model': primary,
            'secondary_model': secondary,
            'catalog_compatible': compat,
            'capabilities_count': int(cap_info.get('capabilities_count') or 0),
            'voice_identity': voice_id,
            'prompt_edit_required': False,
        })
    acts_domain = {
        'total_acts': len(acts_rows),
        'all_12_compatible': all_compatible,
        'voices_bound_count': sum(1 for a in acts_rows if a['voice_identity'] is not None),
        'acts': acts_rows,
    }

    # 7. Spaces (4 workstation templates, 0 simulated VMs)
    templates = list_templates()
    spaces_domain = {
        'templates_count': len(templates),
        'simulated_vms_created': 0,
        'resource_binding_supported': True,
        'templates': templates,
    }

    try:
        from backend.speech.dominican_asr_lexicon import evaluate_asr_alternatives
        asr_alternatives = evaluate_asr_alternatives()
    except Exception:
        asr_alternatives = {'dominican_lexicon_active': False, 'alternatives': []}

    try:
        from .http_routes import MCP_QUICK_TEMPLATES
        mcp_templates_count = len(MCP_QUICK_TEMPLATES)
    except Exception:
        mcp_templates_count = 0

    connections_domain['mcp_templates_count'] = mcp_templates_count
    connections_domain['libraries_runtime'] = matrix.get('libraries_runtime', {})
    connections_domain['local_ai_runtimes'] = matrix.get('local_ai_runtimes', {})

    return {
        'generated_at': time.time(),
        'duration_ms': round((time.perf_counter() - t0) * 1000.0, 1),
        'project': 'PROJECT ULTRA CONVERGENCE',
        'connections': connections_domain,
        'obsidian': obsidian_domain,
        'libraries': libraries_domain,
        'creativity': creativity_domain,
        'spatial': spatial_domain,
        'acts': acts_domain,
        'spaces': spaces_domain,
        'voice_readiness': {
            'piper_idle_reap_supported': True,
            'piper_disk_cache_prewarm_supported': True,
            'dominican_asr_lexicon_active': bool(asr_alternatives.get('dominican_lexicon_active')),
            'asr_alternatives': asr_alternatives,
        },
        'security': {
            'auto_purchase_credits': False,
            'ax_connect_reserve_pct': 30.0,
            'auto_grant': False,
            'obsidian_separate_from_credential_vault': True,
            'mcp_per_frame_audio': False,
        },
    }
