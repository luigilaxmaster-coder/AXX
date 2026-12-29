"""Tests for 0.40.0 Optimal Auto-Setup + ULTRA CONVERGENCE 7-Domain Ecosystem Facade."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from backend.convergence import UniversalConvergenceHub
from backend.convergence.ecosystem_bundle import build_ecosystem_snapshot, ensure_default_act_voices
from backend.convergence.http_routes import ConvergenceRoutes
from backend.inference.intelligence_profile import UnifiedIntelligenceProfile
from backend.live import dive_setup, http_api as live_http_api


class _FakeHandler:
    def __init__(self, runtime, *, path='', query='', config_path=None, mcp_host=None):
        self.path = path + (('?' + query) if query else '')
        self.server = SimpleNamespace(live=runtime.live)
        self.live = runtime.live
        self.config_path = config_path
        self.mcp_host = mcp_host
        self._rt = runtime
        self.sent = []

    def _simplicity_runtime(self):
        return self._rt

    def _send_json(self, code, payload):
        self.sent.append((code, payload))


class _FakeLive:
    def __init__(self):
        self.profile = {
            'setup': {
                'version': 1, 'completed': False, 'recommended_profile': 'personal',
                'recommended_profile_name': 'AXX LIVE — PERSONAL',
                'fast_model': 'deepseek-v4.1-flash:1214', 'reasoning_model': 'mimo-v2.6-pro',
                'voice': 'moss', 'voice_fallback': 'piper', 'input_device': 'auto',
                'aec_verified': False, 'authorization_preset': 'P6', 'initiative': 'I2',
                'authorization_status': 'PENDING_OWNER_ACCEPTANCE',
                'privacy': {'screen_share_default': False},
            },
            'tts': {'voice': 'moss', 'fallback_voice': 'piper'},
            'engine': {'experience_mode': 'automatic'},
        }
        self.executor = SimpleNamespace(tools={'open_app': object()})

    def get_profile(self):
        return json.loads(json.dumps(self.profile))

    def save_profile(self, patch, reason=''):
        for k, v in (patch or {}).items():
            if isinstance(v, dict) and isinstance(self.profile.get(k), dict):
                self.profile[k].update(v)
            else:
                self.profile[k] = v
        return self.get_profile()

    def _policy_profiles_status(self):
        return {'personal': {'status': 'PENDING_OWNER_ACCEPTANCE'}}


def _make_runtime(tmp_path: Path):
    rt = SimpleNamespace(
        base_dir=tmp_path,
        omnis_db_path=tmp_path / 'omnis.db',
        live=_FakeLive(),
        intelligence_profile=UnifiedIntelligenceProfile(str(tmp_path / 'intel.db')),
        connectors=None,
        mcp_host=None,
        magic_pen=None,
        creative_studio=None,
        assets=None,
        task_graph=None,
        spaces=None,
        inference_adapter=None,
    )
    rt.convergence = UniversalConvergenceHub(rt)
    return rt


def test_evaluate_dive_stack_zero_quota_and_honest_external_voice(tmp_path: Path):
    rt = _make_runtime(tmp_path)
    try:
        ev = dive_setup.evaluate_dive_stack(rt.live, convergence_hub=rt.convergence, probe_network=False)
        opt = ev['optimal_combination']
        assert opt['fast_voice'] is True
        assert opt['bridge_phrases_preserved'] is True
        assert opt['fast_direct_model'] == 'gemma4:31b'
        assert opt['fast_tools_model'] == 'glm-5.3-flash'
        assert opt['vision_model'] == 'gemma4:31b'
        assert opt['reasoning_model'] == 'mimo-v2.6-pro'
        assert opt['fallback_model'] == 'deepseek-v4.1-flash:1214'
        assert ev['security']['auto_grant'] is False
        assert ev['security']['auto_purchase_credits'] is False
        assert ev['security']['ax_connect_reserve_pct'] == 30
        assert ev['security']['external_voice_auto_activated'] is False
        assert ev['mcp']['tools_default_disabled'] is True
        assert len(ev['mcp']['compatible_templates']) >= 8
        assert ev['voice_local']['piper_idle_reap_seconds'] == 180
        assert ev['voice_local']['piper_disk_cache_prewarm_supported'] is True
        assert ev['voice_local']['asr_alternatives']['dominican_lexicon_active'] is True
        gemma = next(m for m in ev['ollama_models'] if m['model'] == 'gemma4:31b')
        assert gemma['multiturn_6turn_pass'] is True
        assert gemma['multiturn_reasoning_chars'] == 0
        assert len(ev['voice_external']) >= 6
        assert all(v['auto_activate'] is False for v in ev['voice_external'])
    finally:
        rt.convergence.close()
        rt.intelligence_profile.close()


def test_auto_configure_test_and_save_syncs_all_stores(tmp_path: Path):
    rt = _make_runtime(tmp_path)
    try:
        fake_conns = [{'name': 'axx1.1', 'status': 'CONNECTED_VERIFIED', 'http_status': 200}]
        with mock.patch.object(dive_setup, 'probe_ollama_cloud_connections', return_value=fake_conns):
            res = dive_setup.auto_configure_test_and_save(
                rt.live,
                intelligence_profile=rt.intelligence_profile,
                convergence_hub=rt.convergence,
                run_cloud=False,
            )
        assert res['ok'] is True
        assert res['saved'] is True
        assert res['fast_voice'] is True
        assert res['bridge_phrases_preserved'] is True
        assert res['voice_pipeline_synced'] is True
        assert res['security_preserved']['auto_grant'] is False
        assert res['security_preserved']['ax_connect_reserve_pct'] == 30
        assert rt.live.get_profile()['setup']['fast_model'] == 'gemma4:31b'
        assert rt.live.get_profile()['routing']['R3']['model'] == 'gemma4:31b'
        assert rt.intelligence_profile.public()['preference'] == 'auto'
        vc = rt.convergence.voice.get_pipeline_config()
        assert vc['transport'] == 'hybrid_duplex'
        assert vc['mcp_per_frame'] is False
    finally:
        rt.convergence.close()
        rt.intelligence_profile.close()


def test_ecosystem_snapshot_covers_all_7_domains_and_act_voices(tmp_path: Path):
    rt = _make_runtime(tmp_path)
    try:
        # Authorize a temporary Obsidian vault (separate from DPAPI CredentialVault)
        vault_dir = tmp_path / 'my-vault'
        vault_dir.mkdir()
        (vault_dir / 'nota.md').write_text('# Hola\nContenido de prueba [[otra]].', encoding='utf-8')
        rt.convergence.obsidian.authorize_vault(vault_id='v1', name='Mi Vault', root_path=str(vault_dir))

        # Bind 12 Acts local Spanish Piper voices idempotently
        v1 = ensure_default_act_voices(rt.convergence.voice, data_dir=tmp_path)
        assert v1['total_acts'] == 12
        assert len(v1['bound_acts']) == 12
        assert v1['downloads_triggered'] == 0
        v2 = ensure_default_act_voices(rt.convergence.voice, data_dir=tmp_path)
        assert v2['bound_acts'] == []
        assert len(v2['skipped_acts']) == 12

        snap = build_ecosystem_snapshot(rt.convergence, probe_network=False)
        for domain in ('connections', 'obsidian', 'libraries', 'creativity', 'spatial', 'acts', 'spaces'):
            assert domain in snap
        assert snap['connections']['total_platforms'] == 17
        assert snap['connections']['mcp_templates_count'] >= 8
        assert 'numpy' in snap['connections']['libraries_runtime']
        assert snap['voice_readiness']['piper_idle_reap_supported'] is True
        assert snap['voice_readiness']['dominican_asr_lexicon_active'] is True
        assert snap['obsidian']['distinct_from_credential_vault'] is True
        assert snap['obsidian']['dot_obsidian_blocked'] is True
        assert snap['obsidian']['authorized_count'] == 1
        assert snap['libraries']['runtime_pip_install_allowed'] is False
        assert snap['creativity']['allow_paid_default'] is False
        assert snap['spatial']['precision_barrier_enforced'] is True
        assert snap['acts']['total_acts'] == 12
        assert snap['acts']['all_12_compatible'] is True
        assert snap['acts']['voices_bound_count'] == 12
        assert snap['spaces']['templates_count'] == 4
        assert snap['spaces']['simulated_vms_created'] == 0
        assert snap['security']['ax_connect_reserve_pct'] == 30.0
    finally:
        rt.convergence.close()
        rt.intelligence_profile.close()


def test_http_routes_evaluate_auto_configure_and_ecosystem(tmp_path: Path):
    rt = _make_runtime(tmp_path)
    try:
        # LIVE dive-setup GET evaluate + POST auto-configure
        h_get = _FakeHandler(rt, path='/axx-api/live/dive-setup/evaluate', query='probe=0')
        assert live_http_api.get(h_get, '/axx-api/live/dive-setup/evaluate') is True
        assert h_get.sent[0][0] == 200
        assert h_get.sent[0][1]['optimal_combination']['fast_direct_model'] == 'gemma4:31b'

        h_post = _FakeHandler(rt, path='/axx-api/live/dive-setup/auto-configure')
        with mock.patch.object(dive_setup, 'probe_ollama_cloud_connections', return_value=[]):
            assert live_http_api.post(h_post, '/axx-api/live/dive-setup/auto-configure', {'run_cloud': False}) is True
        assert h_post.sent[0][0] == 200
        assert h_post.sent[0][1]['saved'] is True

        # Convergence routes: ecosystem, acts/sync-voices, spaces/bind-resources
        ch = _FakeHandler(rt, path='/axx-api/agents/v1/convergence/ecosystem', query='probe=0')
        cr = ConvergenceRoutes(ch, rt)
        assert cr.get('/axx-api/agents/v1/convergence/ecosystem') is True
        assert ch.sent[-1][0] == 200
        assert ch.sent[-1][1]['acts']['total_acts'] == 12

        assert cr.post('/axx-api/agents/v1/convergence/acts/sync-voices', {'force': False}) is True
        assert ch.sent[-1][0] == 200
        assert ch.sent[-1][1]['total_acts'] == 12

        assert cr.post('/axx-api/agents/v1/convergence/spaces/bind-resources', {
            'template_id': 'architecture',
            'models': {'PRISM': 'gemma4:31b'},
            'applications': ['blender'],
            'mcp_tools': ['obsidian_mcp'],
        }) is True
        assert ch.sent[-1][0] == 200
        assert ch.sent[-1][1]['simulated_vms_created'] == 0
        assert ch.sent[-1][1]['bindings']['models']['PRISM'] == 'gemma4:31b'
    finally:
        rt.convergence.close()
        rt.intelligence_profile.close()


def test_auto_configure_and_act_voices_persist_across_restart(tmp_path: Path):
    rt1 = _make_runtime(tmp_path)
    try:
        with mock.patch.object(dive_setup, 'probe_ollama_cloud_connections', return_value=[]):
            res = dive_setup.auto_configure_test_and_save(
                rt1.live,
                intelligence_profile=rt1.intelligence_profile,
                convergence_hub=rt1.convergence,
                run_cloud=False,
                prewarm_cache=False,
            )
        assert res['saved'] is True
        ensure_default_act_voices(rt1.convergence.voice, data_dir=tmp_path)
        saved_live_profile = rt1.live.get_profile()
    finally:
        rt1.convergence.close()
        rt1.intelligence_profile.close()

    # Reopen brand-new instances from the exact same SQLite files (simulated restart).
    rt2 = _make_runtime(tmp_path)
    try:
        rt2.live.profile = saved_live_profile
        vc = rt2.convergence.voice.get_pipeline_config()
        assert vc['transport'] == 'hybrid_duplex'
        assert vc['vad_enabled'] is True
        assert vc['aec_enabled'] is True
        assert vc['denoising_enabled'] is True
        assert vc['mcp_per_frame'] is False
        assert rt2.intelligence_profile.public()['preference'] == 'auto'
        voices = rt2.convergence.voice.list_act_voices()
        assert len(voices) == 12
        assert all(v['tts_provider'] == 'piper' and v['language'] == 'es-DO' for v in voices)
    finally:
        rt2.convergence.close()
        rt2.intelligence_profile.close()


def test_cold_import_backend_server_has_no_circular_import():
    import subprocess
    import sys
    proc = subprocess.run(
        [sys.executable, '-c', 'import backend.server, backend.live.http_api, backend.convergence'],
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
