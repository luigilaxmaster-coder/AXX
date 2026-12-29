"""PROJECT ULTRA CONVERGENCE — Single Convergence Hub over AXX's Existing Authorities.

Never duplicates existing SQLite stores, connector catalogs, or task orchestrators.
Wires together:
- UniversalCapabilityRegistry & CapabilityGraph
- UniversalArtifactRegistry
- ExtensionLifecycleManager (reconciled with ConnectorCatalogAndSDK)
- OpenAPIImporter & A2ABridge
- UniversalVoiceEngine
- CreativePipelineOrchestrator
- SpatialEngineHub & UniversalAssetLibrary & EngineeringToolRegistry
- ObsidianKnowledgeVault (distinct from CredentialVault)
- CostLedger & EcosystemTelemetryAdvisor & UniversalEngineSelector & CapabilityComposer
- Act dynamic capability resolution, Space workstation templates, & LIVE dispatcher
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.inference.vault import CredentialVault
from backend.speech.universal_voice import UniversalVoiceEngine

from .a2a_bridge import A2ABridge
from .act_capabilities import resolve_act_capabilities
from .antigravity_adapter import AntigravityAdapter
from .artifact_contract import UniversalArtifactRegistry
from .ecosystem_bundle import build_ecosystem_snapshot, ensure_default_act_voices
from .capability_registry import CapabilityGraph, UniversalCapabilityRegistry
from .cost_ledger import CostLedger
from .creative_workflows import CreativePipelineOrchestrator
from .engineering_tools import EngineeringToolRegistry
from .extension_sdk import ExtensionLifecycleManager
from .google_oauth import GoogleOAuthManager
from .live_dispatcher import LiveConvergenceDispatcher
from .model_orchestrator import (
    CapabilityComposer,
    EcosystemTelemetryAdvisor,
    ModelBenchmarkEvaluator,
    UniversalEngineSelector,
)
from .obsidian_vault import ObsidianKnowledgeVault
from .openapi_importer import OpenAPIImporter
from .space_workstations import instantiate_template, list_templates
from .spatial_engines import SpatialEngineHub
from .universal_assets import UniversalAssetLibrary


class UniversalConvergenceHub:
    """Single facade owned by AgentsRuntime projecting the universal ecosystem."""

    def __init__(self, runtime: Any):
        self.rt = runtime
        base_dir = Path(getattr(runtime, 'base_dir', '.')).resolve()
        db_path = str(getattr(runtime, 'omnis_db_path', None) or (base_dir / 'nexus_omnis.db'))
        self.db_path = db_path
        self.base_dir = base_dir

        self.registry = UniversalCapabilityRegistry(db_path)
        self.graph = CapabilityGraph(self.registry)
        self.artifacts = UniversalArtifactRegistry(db_path, allowed_roots=[base_dir])
        self.cost_ledger = CostLedger(db_path)
        self.telemetry = EcosystemTelemetryAdvisor(db_path)
        self.selector = UniversalEngineSelector(self.registry, self.telemetry)
        self.composer = CapabilityComposer(self.registry, self.selector)
        self.benchmarks = ModelBenchmarkEvaluator(getattr(getattr(runtime, 'magic_pen', None), 'caps', None))

        self.extensions = ExtensionLifecycleManager(
            db_path,
            registry=self.registry,
            connector_catalog=getattr(runtime, 'connectors', None),
        )
        self.openapi = OpenAPIImporter(
            db_path,
            registry=self.registry,
            connector_catalog=getattr(runtime, 'connectors', None),
        )
        self.a2a = A2ABridge(
            db_path,
            registry=self.registry,
            task_graph=getattr(runtime, 'task_graph', None),
        )
        self.voice = UniversalVoiceEngine(db_path)
        self.creative = CreativePipelineOrchestrator(
            db_path,
            output_dir=base_dir / 'creative_pipelines',
            artifact_registry=self.artifacts,
            creative_studio=getattr(runtime, 'creative_studio', None),
            cost_ledger=self.cost_ledger,
            task_graph=getattr(runtime, 'task_graph', None),
        )
        self.spatial = SpatialEngineHub()
        self.assets = UniversalAssetLibrary(
            db_path,
            spatial_asset_registry=getattr(runtime, 'assets', None),
        )
        self.engineering = EngineeringToolRegistry(allowed_roots=[base_dir])
        self.obsidian = ObsidianKnowledgeVault(db_path)
        self.vault = CredentialVault(base_dir / 'convergence-vault.json')
        self.google_oauth = GoogleOAuthManager(base_dir, self.registry)
        self.antigravity = AntigravityAdapter()
        self.live_dispatcher = LiveConvergenceDispatcher(self.graph)

    def sync_all(self, *, providers_config: dict[str, Any] | None = None, mcp_host: Any = None) -> dict[str, int]:
        cfg = providers_config
        if cfg is None:
            adapter = getattr(self.rt, 'inference_adapter', None)
            cfg = getattr(adapter, 'config', None) if adapter is not None else None
        counts = self.registry.sync_from_runtime(
            connectors=getattr(self.rt, 'connectors', None),
            mcp_host=mcp_host or getattr(self.rt, 'mcp_host', None),
            providers_config=cfg,
            capability_table=getattr(getattr(self.rt, 'magic_pen', None), 'caps', None),
            creative_studio=self.creative,
            voice_engine=self.voice,
            spatial_hub=self.spatial,
            obsidian_vault=self.obsidian,
            engineering_tools=self.engineering,
            a2a_bridge=None,
            spaces_service=getattr(self.rt, 'spaces', None),
        )
        counts['creative_artifacts_imported'] = self.artifacts.import_from_creative_store(
            getattr(getattr(self.rt, 'creative_studio', None), 'artifacts', None)
        )
        counts['spatial_assets_imported'] = self.artifacts.import_from_asset_registry(
            getattr(self.rt, 'assets', None)
        )
        return counts

    def overview(self, *, providers_config: dict[str, Any] | None = None, mcp_host: Any = None) -> dict[str, Any]:
        sync_counts = self.sync_all(providers_config=providers_config, mcp_host=mcp_host)
        caps = self.registry.list_capabilities()
        by_category: dict[str, int] = {}
        by_health: dict[str, int] = {}
        for c in caps:
            by_category[c['category']] = by_category.get(c['category'], 0) + 1
            by_health[c['health_status']] = by_health.get(c['health_status'], 0) + 1
        host = mcp_host or getattr(self.rt, 'mcp_host', None)
        mcp_summary = {'host_available': host is not None, 'servers': 0, 'connected': 0, 'tools': 0, 'enabled_tools': 0}
        if host is not None and hasattr(host, 'list'):
            try:
                conns = list((host.list() or {}).get('connections') or [])
                mcp_summary['servers'] = len(conns)
                mcp_summary['connected'] = sum(1 for c in conns if c.get('status') == 'connected')
                mcp_summary['tools'] = sum(len(c.get('tools') or []) for c in conns)
                mcp_summary['enabled_tools'] = sum(sum(1 for t in (c.get('tools') or []) if t.get('enabled')) for c in conns)
            except Exception:
                pass
        return {
            'project': 'PROJECT ULTRA CONVERGENCE',
            'sync_counts': sync_counts,
            'total_capabilities': len(caps),
            'by_category': by_category,
            'by_health': by_health,
            'extensions_installed': len(self.extensions.list_extensions()),
            'openapi_specs': len(self.openapi.list_specs()),
            'a2a_agents': len(self.a2a.list_agents()),
            'obsidian_vaults': len(self.obsidian.list_vaults()),
            'creative_jobs': len(self.creative.list_jobs()),
            'space_templates': [t['template_id'] for t in list_templates()],
            'cost_ledger': self.cost_ledger.summary(),
            'google_oauth': self.google_oauth.status(),
            'mcp_summary': mcp_summary,
            'security': {
                'auto_purchase_credits': False,
                'ax_connect_reserve_pct': 30.0,
                'allow_paid_default': False,
                'runtime_pip_install_allowed': False,
                'obsidian_separate_from_credential_vault': True,
                'mcp_per_frame_audio': False,
            },
        }

    def get_act_capabilities(self, act_id: str | None = None, *, authorized_only: bool = False) -> dict[str, Any]:
        return resolve_act_capabilities(self.registry, act_id, authorized_only=authorized_only)

    def get_space_templates(self) -> list[dict[str, Any]]:
        return list_templates()

    def create_space_from_template(self, template_id: str, *, name: str | None = None) -> dict[str, Any]:
        return instantiate_template(template_id, name=name, spaces_service=getattr(self.rt, 'spaces', None))

    def ecosystem_snapshot(self, *, mcp_host: Any = None, config_path: str | Path | None = None, probe_network: bool = False) -> dict[str, Any]:
        return build_ecosystem_snapshot(self, mcp_host=mcp_host, config_path=config_path, probe_network=probe_network)

    def sync_default_act_voices(self, *, force: bool = False) -> dict[str, Any]:
        return ensure_default_act_voices(self.voice, force=force)

    def close(self) -> None:
        for svc in (
            self.google_oauth,
            self.obsidian,
            self.assets,
            self.creative,
            self.voice,
            self.a2a,
            self.openapi,
            self.extensions,
            self.telemetry,
            self.cost_ledger,
            self.artifacts,
            self.registry,
        ):
            close_fn = getattr(svc, 'close', None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass


__all__ = ['UniversalConvergenceHub']
