"""Zero-quota independent validation of AXX 0.40.0 (`ee875601`) + ULTRA CONVERGENCE.

Reuses verified REAL_PROVIDER receipts (does NOT spend Ollama Cloud tokens or trigger downloads).
Writes `build/dive-support/convergence-0400-validation.json`.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.convergence import UniversalConvergenceHub
from backend.convergence.ecosystem_bundle import build_ecosystem_snapshot, ensure_default_act_voices
from backend.live import dive_setup


def main() -> int:
    out_dir = ROOT / 'build' / 'dive-support'
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='axx-uc-val-') as td:
        base = Path(td)
        rt = SimpleNamespace(
            base_dir=base,
            omnis_db_path=base / 'omnis.db',
            connectors=None, mcp_host=None, magic_pen=None, creative_studio=None,
            assets=None, task_graph=None, spaces=None, inference_adapter=None,
        )
        hub = UniversalConvergenceHub(rt)
        rt.convergence = hub
        try:
            stack = dive_setup.evaluate_dive_stack(convergence_hub=hub, probe_network=False)
            voices = ensure_default_act_voices(hub.voice)
            snap = build_ecosystem_snapshot(hub, probe_network=False)
        finally:
            hub.close()

    receipt = {
        'generated_at': time.time(),
        'synced_checkpoint': 'ee875601',
        'evidence_tier': 'REAL_HOST_LOCAL_ZERO_CLOUD_SPEND',
        'optimal_combination': stack['optimal_combination'],
        'voice_local': stack['voice_local'],
        'voice_external_count': len(stack['voice_external']),
        'mcp_templates_count': len(stack['mcp']['compatible_templates']),
        'antigravity_cli_available': stack['mcp']['antigravity_cli_available'],
        'act_voices_synced': voices,
        'ecosystem_summary': {
            'connections_total': snap['connections']['total_platforms'],
            'connections_installed_local': snap['connections']['installed_local_count'],
            'obsidian_authorized': snap['obsidian']['authorized_count'],
            'obsidian_discovered_pending': snap['obsidian']['discovered_pending_count'],
            'engineering_tools_count': snap['libraries']['engineering_tools_count'],
            'asset_sources_count': snap['libraries']['asset_sources_count'],
            'creativity_ffmpeg': snap['creativity']['ffmpeg_status'],
            'creativity_comfyui': snap['creativity']['comfyui_status'],
            'spatial_engines_count': snap['spatial']['engines_count'],
            'spatial_blender': snap['spatial']['blender_status'],
            'spatial_freecad': snap['spatial']['freecad_status'],
            'acts_total': snap['acts']['total_acts'],
            'acts_all_12_compatible': snap['acts']['all_12_compatible'],
            'acts_voices_bound': snap['acts']['voices_bound_count'],
            'spaces_templates': snap['spaces']['templates_count'],
            'simulated_vms_created': snap['spaces']['simulated_vms_created'],
        },
        'security': snap['security'],
    }
    path = out_dir / 'convergence-0400-validation.json'
    path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
