"""Backend tests for PROJECT SPACES REBORN + the Windows window picker."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from unittest.mock import patch

import pytest

from backend.convergence.space_workstations import (
    instantiate_template,
    list_templates,
    list_templates_with_status,
)
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService
from backend.workspaces.window_spaces import WindowSpaceBindings, list_eligible_windows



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


def test_window_spaces_enumeration_excludes_password_managers_and_guards_actions(tmp_path: Path):
    from backend.actions import windows_automation as uia
    # What Windows really returns: no program name in the row.
    rows = [{'window_id': n, 'pid': n, 'title': name or 'sin nombre', 'class_name': 'App', 'foreground': False}
            for n, name in enumerate(('notepad.exe', 'KeePassXC.exe', 'bitwarden.exe', ''), 1)]
    names = {1: 'notepad.exe', 2: 'keepassxc.exe', 3: 'bitwarden.exe', 4: ''}
    with patch.object(uia, 'list_windows', lambda: rows), patch.object(uia, 'process_name', names.get):
        assert [row['process_name'] for row in list_eligible_windows(limit=25)] == ['notepad.exe']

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


def test_same_template_twice_makes_two_spaces_and_an_unlinked_file_can_come_back(tmp_path: Path):
    db = tmp_path / 'spaces.db'
    leases = ResourceLeaseManager(db)
    svc = SpacesService(db, tmp_path / 'spaces', leases)
    svc.window_bindings = WindowSpaceBindings(svc, leases)
    try:
        first, second = (instantiate_template('programming', spaces_service=svc)['space'] for _ in range(2))
        assert first['space_id'] != second['space_id']
        assert svc.occupancy(first['space_id'])['window_bound'] is False
        source = tmp_path / 'plan.txt'
        source.write_text('plan', encoding='utf-8')
        _, kept = svc.intake(first['space_id'], str(source))
        for _ in range(2):
            body = {'target_space_id': second['space_id'], 'resource_id': kept['resource_id'], 'revision': svc._get(first['space_id'])['revision']}
            passed = svc.handoff(first['space_id'], body)
            passed = passed.get('resource', passed)
            svc.unlink_resource(second['space_id'], passed['resource_id'])
        assert source.read_text(encoding='utf-8') == 'plan'
    finally:
        svc.close()
        leases.close()
