"""Backend tests for PROJECT SPACES REBORN + LIVE Modo Fluido (P6) & Spaces voice intents."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.convergence.space_workstations import (
    instantiate_template,
    list_templates,
    list_templates_with_status,
)
from backend.live import dive_setup, http_api as live_http_api, protocol as live_protocol
from backend.permission_broker import UnifiedPermissionBroker
from backend.workspaces.desktop_spaces import validate_operation
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService
from backend.workspaces.window_spaces import WindowSpaceBindings, list_eligible_windows

_SHA64 = 'a' * 64


class _FakeSpacesHandler:
    def __init__(self, *, path='', spaces=None, live=None, broker=None, convergence=None):
        self.path = path
        self._spaces = spaces
        self.live = live
        self.server = SimpleNamespace(live=live, permission_broker=broker, convergence=convergence)
        self._rt = SimpleNamespace(spaces=spaces, convergence=convergence, live=live, permissions=broker)
        self.sent = []

    def _simplicity_runtime(self):
        return self._rt

    def _send_json(self, code, payload):
        self.sent.append((code, payload))


def test_12_workstation_templates_exist_and_probe_honest_statuses():
    templates = list_templates()
    assert len(templates) == 12
    expected_ids = {
        'programming', 'architecture', 'interior_design', 'modeling_3d',
        'cinematography', 'research', 'project_management', 'marketing',
        'finance_admin', 'automation', 'personal_productivity', 'custom',
    }
    assert {t['template_id'] for t in templates} == expected_ids
    for tpl in templates:
        assert tpl['owner_act']
        assert isinstance(tpl['acts'], list) and len(tpl['acts']) >= 1
        assert isinstance(tpl['recommended_engines'], list)
        assert tpl['isolation_profile'] in ('LIGHT', 'BROWSER', 'DESKTOP', 'TEAM', 'REMOTE')

    probed = list_templates_with_status()
    assert len(probed) == 12
    valid_states = {'recommended', 'detected', 'configured', 'connected', 'authorized', 'running', 'unavailable'}
    for tpl in probed:
        assert 'engine_states' in tpl
        for row in tpl['engine_states']:
            assert row['status'] in valid_states


def test_instantiate_template_creates_real_space_without_vms(tmp_path: Path):
    db = tmp_path / 'spaces.db'
    leases = ResourceLeaseManager(db)
    svc = SpacesService(db, tmp_path / 'spaces', leases)
    try:
        res = instantiate_template(
            'architecture',
            name='Torre Central',
            spaces_service=svc,
        )
        assert res['space'] is not None
        sid = res['space']['space_id']
        assert res['space']['display_name'] == 'Torre Central'
        assert res['space']['owner_act_id'] == 'PRISM'
        assert res['simulated_vms_created'] == 0
        assert res['isolation_profile'] in ('LIGHT', 'DESKTOP')
        svc.close()

        # Persisted across fresh service reopen
        reopened = SpacesService(db, tmp_path / 'spaces', leases)
        try:
            loaded = reopened.detail(sid)['space']
            assert loaded['display_name'] == 'Torre Central'
            assert loaded['workspace_layout']['template_id'] == 'architecture'
        finally:
            reopened.close()
    finally:
        leases.close()


def test_space_update_layout_revision_fencing_and_non_destructive_unlink(tmp_path: Path):
    db = tmp_path / 'spaces.db'
    leases = ResourceLeaseManager(db)
    svc = SpacesService(db, tmp_path / 'spaces', leases)
    try:
        created = svc.create({'display_name': 'Dev Lab', 'owner_act_id': 'FORGE', 'space_type': 'LIGHT'})
        sid = created['space_id']
        rev0 = created['revision']

        # Create a real file on disk and attach as resource
        user_file = tmp_path / 'important_spec.md'
        user_file.write_text('# Do not delete me\n', encoding='utf-8')
        after_intake, resource = svc.intake(sid, str(user_file))
        rid = resource['resource_id']
        rev1 = after_intake['revision']

        # Layout update with matching revision succeeds
        updated = svc.update_layout(sid, {
            'revision': rev1,
            'workspace_layout': {'view_mode': 'horizontal', 'preset': 'split_70_30', 'panels': ['stage', 'chat']},
            'application_bindings': ['vscode', 'github'],
        })
        assert updated['revision'] > rev1
        assert updated['workspace_layout']['view_mode'] == 'horizontal'
        assert updated['workspace_layout']['preset'] == 'split_70_30'

        # Stale revision must raise conflict (SP-30)
        with pytest.raises(ValueError):
            svc.update_layout(sid, {'revision': rev0, 'workspace_layout': {'view_mode': 'compact'}})

        # Non-destructive unlink removes reference from Space but preserves original file on disk (SP-35)
        unlinked = svc.unlink_resource(sid, rid)
        assert unlinked['unlinked_resource_id'] == rid
        assert unlinked['original_file_deleted'] is False
        assert user_file.is_file()
        assert user_file.read_text(encoding='utf-8') == '# Do not delete me\n'
        assert all(r['resource_id'] != rid for r in svc.detail(sid)['resources'])
    finally:
        svc.close()
        leases.close()


def test_desktop_spaces_dynamic_surface_bounds_validation():
    # Default 1024x768 accepts 500x400 with valid frame SHA-256 and rejects 1500x900
    validate_operation('click', {'x': 500, 'y': 400, 'frame_sha256': _SHA64})
    with pytest.raises(ValueError):
        validate_operation('click', {'x': 1500, 'y': 900, 'frame_sha256': _SHA64})

    # Dynamic 1920x1080 surface accepts 1500x900 and rejects 2000x900
    validate_operation('click', {'x': 1500, 'y': 900, 'frame_sha256': _SHA64}, surface_width=1920, surface_height=1080)
    with pytest.raises(ValueError):
        validate_operation('click', {'x': 2000, 'y': 900, 'frame_sha256': _SHA64}, surface_width=1920, surface_height=1080)

    # Frame SHA-256 fencing must never be weakened
    with pytest.raises(ValueError):
        validate_operation('click', {'x': 500, 'y': 400}, surface_width=1920, surface_height=1080)

    # 4K surface bounds
    validate_operation('click', {'x': 3500, 'y': 2000, 'frame_sha256': _SHA64}, surface_width=3840, surface_height=2160)


def test_window_spaces_enumeration_excludes_password_managers_and_guards_actions(tmp_path: Path):
    rows = list_eligible_windows(limit=25)
    assert isinstance(rows, list)
    for row in rows:
        proc = str(row.get('process_name') or '').lower()
        assert '1password' not in proc
        assert 'bitwarden' not in proc
        assert 'keepass' not in proc
        assert 'hwnd' in row and 'pid' in row and 'title' in row

    db = tmp_path / 'spaces.db'
    leases = ResourceLeaseManager(db)
    svc = SpacesService(db, tmp_path / 'spaces', leases)
    bindings = WindowSpaceBindings(svc, leases)
    try:
        with pytest.raises(ValueError):
            bindings.window_action('missing-space', 'focus')
        with pytest.raises(ValueError):
            bindings.window_action('missing-space', 'destroy_all')
    finally:
        svc.close()
        leases.close()


def test_frictionless_mode_requires_owner_confirmation_and_preserves_hard_guards(tmp_path: Path):
    broker = UnifiedPermissionBroker(str(tmp_path / 'auth.db'))
    # Must NEVER activate without explicit owner_confirmed=True
    denied = dive_setup.set_frictionless_mode(enabled=True, owner_confirmed=False, broker=broker)
    assert denied['ok'] is False
    assert denied['enabled'] is False
    assert denied['requires_owner_confirmation'] is True
    assert 'password_managers_blocked' in denied['hard_guards_preserved']

    # Explicit human confirmation activates P6 cleanly
    live_stub = SimpleNamespace(config={})
    activated = dive_setup.set_frictionless_mode(
        live_stub,
        enabled=True,
        owner_confirmed=True,
        acceptance_ref='owner_clicked_fluid_mode',
        broker=broker,
    )
    assert activated['ok'] is True, activated
    assert activated['enabled'] is True
    assert activated['level'] == 'P6'
    assert activated['security_preserved']['auto_grant'] is False
    assert activated['security_preserved']['auto_purchase_credits'] is False
    assert activated['security_preserved']['ax_connect_reserve_pct'] == 30
    assert activated['security_preserved']['hard_denied_rules_active'] is True
    assert live_stub.config['delegated_level'] == 'P6'

    # Turning OFF cleanly reverts to supervised P2
    reverted = dive_setup.set_frictionless_mode(
        live_stub,
        enabled=False,
        owner_confirmed=True,
        broker=broker,
    )
    assert reverted['ok'] is True, reverted
    assert reverted['enabled'] is False
    assert reverted['level'] == 'P2'
    assert live_stub.config['delegated_level'] == 'P2'

    # HTTP route test
    handler = _FakeSpacesHandler(
        path='/axx-api/live/dive-setup/frictionless-mode',
        live=live_stub,
        broker=broker,
    )
    handled = live_http_api.post(
        handler,
        '/axx-api/live/dive-setup/frictionless-mode',
        {'enabled': True, 'owner_confirmed': False},
    )
    assert handled is True
    assert handler.sent[-1][0] == 200
    assert handler.sent[-1][1]['requires_owner_confirmation'] is True


def test_live_spaces_voice_reflex_commands():
    r1 = live_protocol.resolve_reflex('Axx, abre mi espacio de arquitectura')
    assert r1['kind'] == 'reflex'
    assert r1['action'] == 'space_focus'
    assert r1['inputs']['query'] == 'arquitectura'

    r2 = live_protocol.resolve_reflex('crea un espacio para este proyecto')
    assert r2['kind'] == 'reflex'
    assert r2['action'] == 'space_create'
    assert 'proyecto' in r2['inputs']['name']

    r3 = live_protocol.resolve_reflex('enséñame qué está haciendo PRISM')
    assert r3['kind'] == 'reflex'
    assert r3['action'] == 'space_inspect_act'
    assert r3['inputs']['act_id'] == 'prism'

    r4 = live_protocol.resolve_reflex('pausa esa misión')
    assert r4['kind'] == 'reflex'
    assert r4['action'] == 'space_mission_control'
    assert r4['inputs']['op'] == 'pause'

    r5 = live_protocol.resolve_reflex('organízame estas ventanas')
    assert r5['kind'] == 'reflex'
    assert r5['action'] == 'space_arrange_windows'

    r6 = live_protocol.resolve_reflex('mueve esta ventana al espacio de programación')
    assert r6['kind'] == 'reflex'
    assert r6['action'] == 'space_bind_window'
    assert 'programacion' in r6['inputs']['space_query']

    # Existing non-space open command must remain untouched
    r7 = live_protocol.resolve_reflex('abre Spotify')
    assert r7['kind'] == 'reflex'
    assert r7['action'] == 'open_app'
    assert r7['inputs']['application'] == 'spotify'
