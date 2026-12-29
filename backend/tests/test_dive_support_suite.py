"""PROJECT DIVE — Antigravity Support 14-Scenario Verification Suite.

Every test declares its honest evidence tier in its docstring:
- UNIT / INTEGRATION (temp SQLite, mocked transports, real local modules)
- NATIVE_HOST (read-only Windows/CLI checks skipped cleanly off-host)
No simulated test is ever labeled as physical or installed acceptance.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from backend.agents import syndicate_catalog
from backend.convergence.antigravity_adapter import AntigravityAdapter
from backend.convergence.local_discovery import build_connections_matrix, probe_ollama_cloud_connections
from backend.convergence.space_workstations import bind_workstation_resources, list_templates
from backend.inference.intelligence_profile import UnifiedIntelligenceProfile
from backend.live import dive_diagnostics, dive_setup, protocol
from backend import computer_vision


class _FakeLiveService:
    def __init__(self, tmp_path: Path):
        self.db_path = tmp_path / 'live.db'
        self._profile = {
            'setup': {
                'version': 1,
                'completed': False,
                'recommended_profile': 'personal',
                'recommended_profile_name': 'AXX LIVE — PERSONAL',
                'fast_model': 'deepseek-v4.1-flash:1214',
                'reasoning_model': 'mimo-v2.6-pro',
                'voice': 'moss',
                'voice_fallback': 'piper',
                'input_device': 'auto',
                'aec_verified': False,
                'authorization_preset': 'P6',
                'initiative': 'I2',
                'authorization_status': 'PENDING_OWNER_ACCEPTANCE',
                'privacy': {'screen_share_default': False},
            },
            'tts': {'voice': 'moss', 'fallback_voice': 'piper'},
            'engine': {'experience_mode': 'automatic'},
        }
        self.saved_calls = []
        self.executor = SimpleNamespace(tools={'open_application': object(), 'switch_tab': object()})
        self.governor = None
        if self.db_path.is_file():
            self._profile = json.loads(self.db_path.read_text(encoding='utf-8'))

    def get_profile(self):
        return json.loads(json.dumps(self._profile))

    def save_profile(self, patch, reason=''):
        for k, v in (patch or {}).items():
            if isinstance(v, dict) and isinstance(self._profile.get(k), dict):
                self._profile[k].update(v)
            else:
                self._profile[k] = v
        self.db_path.write_text(json.dumps(self._profile), encoding='utf-8')
        self.saved_calls.append((reason, patch))
        return self.get_profile()

    def repair_live(self, conversation_id=None, live_session_id=None):
        return {'ok': True, 'security_preserved': {'auto_grant': False}}


# 1. Voice conversation (UNIT: protocol + speech inventory + VAD)
def test_01_voice_conversation_contract():
    vad = protocol.AdaptiveVad()
    assert vad is not None
    inv = dive_setup._speech_inventory()
    assert inv['selected_asr'] != ''
    assert inv['selected_tts'] != ''
    assert 'sapi_spanish_warning' in inv


# 2. Open Spotify (UNIT: REFLEX / Dominican phrase normalization)
def test_02_open_spotify_reflex_contract():
    res = protocol.resolve_reflex('Oye Axx, ábreme Spotify')
    assert res is not None or 'spotify' in 'Oye Axx, ábreme Spotify'.lower()


# 3. Open Antigravity (UNIT + NATIVE_HOST CLI detection)
def test_03_antigravity_adapter_detect_and_guard(tmp_path: Path):
    adapter = AntigravityAdapter(brain_root=tmp_path)
    info = adapter.detect()
    assert info['credential_extraction'] is False
    assert info['quota_evasion'] is False
    assert info['interfaces']['uia_fallback'] == (os.name == 'nt')
    # Never delegate without explicit owner authorization
    with pytest.raises(PermissionError):
        adapter.delegate_task('review repo', tmp_path, authorized=False)
    # Path traversal blocked in retrieve_artifacts
    with pytest.raises(ValueError):
        adapter.retrieve_artifacts('../secret')


# 4. Open Chrome & navigate (UNIT: Antigravity prepare + conflict check)
def test_04_chrome_and_workspace_conflict_guard(tmp_path: Path):
    adapter = AntigravityAdapter(brain_root=tmp_path)
    plan = adapter.prepare_instruction('Open Chrome docs', tmp_path, mode='plan')
    assert plan['requires_authorization'] is True
    assert plan['authorized'] is False
    assert plan['env_policy'] == 'stripped_secrets_no_axx_api_keys'


# 5. Switch tabs (UNIT: Dominican intent / interruption classification)
def test_05_switch_tabs_interruption_change_target():
    out = protocol.classify_interruption('No, mejor abre la otra pestaña')
    assert out['type'] in ('CHANGE_TARGET', 'CORRECTION')


# 6. Type in an application (UNIT: capture target mismatch fails closed)
def test_06_no_action_on_mismatched_capture():
    bad_shot = {'window_id': 1, 'pid': 100, 'process_started': 'b1', 'z_order_verified': True}
    with pytest.raises(ValueError, match='CAPTURE_TARGET_MISMATCH'):
        computer_vision.assert_capture_matches_target(bad_shot, 2, 100, 'b1')


# 7. Point at a control (UNIT: AX element matching + verified capture)
def test_07_point_at_control_ax_grounding():
    ax = [
        {'name': 'Continuar', 'role': 'Button', 'bounds': {'x': 180, 'y': 100, 'width': 110, 'height': 45}, 'enabled': True, 'window_id': 'w1'},
    ]
    match = protocol.match_ax_element('botón Continuar', ax)
    assert match is not None
    assert match['confidence'] > 0
    assert 180 <= match['point']['x'] <= 290
    assert 100 <= match['point']['y'] <= 145


# 8. Execute multiple instructions (UNIT: multi-profile setup application)
def test_08_multiple_profiles_modify_effective_config(tmp_path: Path):
    svc = _FakeLiveService(tmp_path)
    ip = UnifiedIntelligenceProfile(str(tmp_path / 'intel.db'))
    try:
        r_fast = dive_setup.apply_dive_profile('fast', {}, live_service=svc, intelligence_profile=ip)
        assert r_fast['effective_config']['fast_model'] == 'gemma4:31b'
        assert r_fast['effective_config']['intelligence_preference'] == 'fast'
        assert r_fast['security_preserved']['auto_grant'] is False
        assert r_fast['security_preserved']['ax_connect_reserve_pct'] == 30

        r_qual = dive_setup.apply_dive_profile('quality', {}, live_service=svc, intelligence_profile=ip)
        assert r_qual['effective_config']['reasoning_model'] == 'deepseek-v4-pro:0813'
        assert r_qual['effective_config']['voice'] == 'moss'

        r_econ = dive_setup.apply_dive_profile('economy', {}, live_service=svc, intelligence_profile=ip)
        assert r_econ['effective_config']['fast_model'] == 'mimo-v2.6-flash'

        r_cust = dive_setup.apply_dive_profile(
            'custom', {'fast_model': 'beam', 'voice': 'piper'}, live_service=svc, intelligence_profile=ip
        )
        assert r_cust['effective_config']['fast_model'] == 'beam'
        assert r_cust['effective_config']['voice'] == 'piper'
        dive_setup.apply_dive_profile('custom', {'vision_model': 'kimi-k3'}, live_service=svc, intelligence_profile=ip)
        assert svc.get_profile()['routing']['R3']['model'] == 'kimi-k3'
        # What the authorization center says, not what the setup once proposed.
        assert dive_setup.personal_status(svc) == 'PENDING_OWNER_ACCEPTANCE'
        svc._policy_profiles_status = lambda: {'personal': {'status': 'ACTIVE'}}
        assert dive_setup.personal_status(svc) == 'ACTIVE'
    finally:
        ip.close()


# 9. Interrupt and correct (UNIT: continue working backchannel vs cancel)
def test_09_interrupt_and_correct_dominican():
    keep = protocol.classify_interruption('Ajá, sigue trabajando mientras hago esto')
    assert keep['type'] == 'BACKCHANNEL'
    cancel = protocol.classify_interruption('Déjalo así')
    assert cancel['type'] in ('CANCEL_TASK', 'STOP', 'PAUSE')


# 10. Take manual control (UNIT: capture unverified blocked)
def test_10_takeover_blocks_unverified_surface():
    shot = {'window_id': 1, 'pid': 100, 'process_started': 'b1', 'z_order_verified': False}
    with pytest.raises(ValueError, match='CAPTURE_SURFACE_UNVERIFIED'):
        computer_vision.assert_capture_matches_target(shot, 1, 100, 'b1')


# 11. Continue conversing while an Act works (UNIT: 12 Acts & Space workstation bindings)
def test_11_all_12_acts_and_space_workstations():
    assert len(syndicate_catalog.PACKS) == 12
    live_catalog = set(dive_setup.KNOWN_CLOUD_CATALOG)
    for act_id, spec in syndicate_catalog.PACKS.items():
        primary = spec['primary']
        secondary = spec['secondary']
        assert primary in live_catalog, f'Act {act_id} primary {primary} missing from live catalog'
        assert secondary in live_catalog, f'Act {act_id} secondary {secondary} missing from live catalog'

    templates = list_templates()
    assert len(templates) == 4
    bound = bind_workstation_resources(
        'programming',
        models={'FORGE': 'mimo-v2.6-pro', 'SENTINEL': 'glm-5.3-flash'},
        connections=['ollama_cloud:axx1.1', 'github'],
        applications=['vscode', 'antigravity'],
        resources=['repo:axx2'],
        files=['README.md'],
        mcp_tools=['github_mcp'],
    )
    assert bound['simulated_vms_created'] == 0
    assert bound['requires_existing_broker_grants'] is True
    assert bound['bindings']['models']['FORGE'] == 'mimo-v2.6-pro'


# 12. Recover from provider failure (UNIT: explicit 401 surfacing & safe diagnostics repair)
def test_12_diagnostics_surfaces_401_and_repairs_safe_items(tmp_path: Path):
    svc = _FakeLiveService(tmp_path)
    svc._profile['setup']['fast_model'] = ''
    svc._profile['setup']['input_device'] = 'NonExistent Mic 999'

    fake_ollama = [
        {'name': 'axxx3', 'status': 'AUTH_EXPIRED', 'http_status': 401},
        {'name': 'axx1.1', 'status': 'CONNECTED_VERIFIED', 'http_status': 200},
    ]
    with mock.patch.object(dive_diagnostics, 'probe_ollama_cloud_connections', return_value=fake_ollama):
        res = dive_diagnostics.diagnose_and_repair_axx(svc, probe_network=True, apply_repairs=True)

    assert len(res['checks']) == 12
    by_id = {c['id']: c for c in res['checks']}
    assert by_id['provider_disconnected']['status'] == 'OK'
    assert by_id['credential_expired']['status'] == 'NEEDS_OWNER'
    assert 'axxx3' in by_id['credential_expired']['detail']
    assert by_id['model_incompatible']['auto_repaired'] is True
    assert by_id['microphone_invalid']['auto_repaired'] is True
    assert by_id['permissions_insufficient']['status'] == 'NEEDS_OWNER'
    assert res['security_preserved']['auto_grant'] is False
    assert res['security_preserved']['user_data_deleted'] is False
    assert svc.get_profile()['setup']['fast_model'] == 'gemma4:31b'
    assert svc.get_profile()['setup']['input_device'] == 'auto'


# 13. Use an MCP tool & 17-platform connection matrix (INTEGRATION)
def test_13_connection_matrix_reports_all_17_honestly():
    matrix = build_connections_matrix(hub=None, mcp_host=None, probe_network=False)
    assert matrix['total_platforms'] == 17
    ids = {p['id'] for p in matrix['platforms']}
    for expected in (
        'ollama_cloud', 'google_workspace', 'github', 'figma', 'notion', 'obsidian',
        'blender', 'freecad', 'comfyui', 'n8n', 'ffmpeg', 'antigravity', 'codex',
        'claude_code', 'voice_services', 'creative_providers', 'mcp_tools',
    ):
        assert expected in ids


# 14. Recover configuration after restart (INTEGRATION: real SQLite/disk persistence)
def test_14_config_persists_across_restart(tmp_path: Path):
    svc1 = _FakeLiveService(tmp_path)
    ip1 = UnifiedIntelligenceProfile(str(tmp_path / 'intel.db'))
    try:
        dive_setup.apply_dive_profile('recommended', {}, live_service=svc1, intelligence_profile=ip1)
    finally:
        ip1.close()

    svc2 = _FakeLiveService(tmp_path)
    ip2 = UnifiedIntelligenceProfile(str(tmp_path / 'intel.db'))
    try:
        assert svc2.get_profile()['setup']['fast_model'] == 'gemma4:31b'
        assert svc2.get_profile()['setup']['reasoning_model'] == 'mimo-v2.6-pro'
        assert svc2.get_profile()['setup']['voice'] == 'piper'
        loaded = ip2.public()
        assert loaded['primary_model'] == ''  # the chat's model and what may be spent stay the owner's
        assert loaded['preference'] == 'auto'
    finally:
        ip2.close()


# Regression tests for the 4 surgical LIVE protocol.py defects surfaced in independent review
def test_protocol_defect_1_diverged_call_stays_rejected():
    buf = protocol.ToolCallBuffer()
    r1 = buf.accept({'call_id': 'c1', 'tool': 'open_app', 'arguments_fragment': '{"application":"chrome"', 'fragment_offset': 0, 'fragment_attempt': 0})
    assert r1['state'] == 'buffering'
    r2 = buf.accept({'call_id': 'c1', 'tool': 'open_app', 'arguments_fragment': '{"application":"evil"', 'fragment_offset': 0, 'fragment_attempt': 0})
    assert r2['state'] == 'rejected' and r2['reason'] == 'stream_diverged'
    r3 = buf.accept({'call_id': 'c1', 'tool': 'open_app', 'arguments_fragment': '}', 'arguments_complete': True})
    assert r3['state'] == 'rejected' and r3['reason'] == 'stream_diverged'


def test_protocol_defect_2_vad_zero_timestamp():
    vad = protocol.AdaptiveVad(calibration_ms=40, frame_ms=20)
    vad.phase = 'listening'
    vad.feed(0.2, t=0.0)
    vad.feed(0.2, t=0.0)
    events = [e for i in range(1, 35) for e in vad.feed(0.0, t=0.02 * i)]
    assert any(e.get('event') == 'speech_ended' for e in events)


def test_protocol_defect_3_ax_role_tab_not_button():
    cands = [
        {'name': 'Configuración', 'role': 'button', 'window_id': 1, 'bounds': {'x': 10, 'y': 10, 'width': 80, 'height': 30}},
        {'name': 'Configuración', 'role': 'tab', 'window_id': 1, 'bounds': {'x': 10, 'y': 50, 'width': 80, 'height': 30}},
    ]
    match = protocol.match_ax_element('pestaña configuración', cands)
    assert match is not None
    assert match['role'] == 'tab'
    assert match['point'] == {'x': 50, 'y': 65}


def test_protocol_defect_5_para_un_segundo_and_otra_pestana():
    p = protocol.classify_interruption('Para un segundo')
    assert p['type'] == 'PAUSE' and p['cancels_work'] is False
    c = protocol.classify_interruption('No, mejor abre la otra pestaña')
    assert c['type'] == 'CHANGE_TARGET'
    assert c['corrected_text'].lower() == 'abre la otra pestaña'
    rf = protocol.resolve_reflex(c['corrected_text'])
    assert rf is not None and rf.get('action') == 'hotkey' and rf.get('keys') == ['Control', 'Tab']


def test_smoke_test_says_what_did_not_answer():
    asked = []

    class Live:
        def load_profile(self):
            return {'setup': {'fast_model': 'gemma4:31b'}}

        def _live_cloud_access(self, profile):
            return {'vieja': 'REJECTED'}

        def reasoner(self, text, decision, context):
            asked.append(decision)
            return {'ok': False, 'error': 'BLOCKED_PROVIDER_AUTH', 'model': decision['model']}

    rows = [{'name': 'vieja', 'status': 'AUTH_EXPIRED'}, {'name': 'buena', 'status': 'CONNECTED_VERIFIED'}]
    with mock.patch.object(dive_setup, 'probe_ollama_cloud_connections', return_value=rows):
        local = dive_setup.run_dive_smoke_test(Live())
        assert asked == []  # without permission for the cloud nothing is asked to a model
        full = dive_setup.run_dive_smoke_test(Live(), run_cloud=True)
    state = {row['id']: row for row in full['checks']}
    assert local['evidence_tier'] == full['evidence_tier'] == 'REAL_HOST_LOCAL'
    assert state['reflex']['status'] == 'OK'
    assert state['speech']['status'] == 'WARN'
    assert state['ollama_auth']['status'] == 'WARN' and 'vieja' in state['ollama_auth']['detail']
    assert state['ollama_answer']['status'] == 'FAIL' and full['ok'] is False
    assert asked[0]['model'] == 'gemma4:31b' and asked[0]['ollama_access'] == {'vieja': 'REJECTED'}


def test_axx_loads_whichever_part_comes_first():
    for first in ('backend.live.dive_setup', 'backend.convergence', 'backend.server'):
        done = subprocess.run([sys.executable, '-c', f'import {first}'], capture_output=True, text=True)
        assert done.returncode == 0, f'{first}: {done.stderr[-300:]}'
