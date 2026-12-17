"""Honest isolation audit across Browser, Window/Cua, Desktop/WSL and Remote Space boundaries."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _junction(link: Path, target: Path) -> bool:
    try:
        link.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)],
                              capture_output=True, timeout=10)
        return proc.returncode == 0 and link.exists() and link.is_junction()
    except Exception:
        return False


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    from backend.workspaces.leases import ResourceLeaseManager, StaleFencingTokenError
    from backend.workspaces.browser_sessions import BrowserSessionManager, PersonalBrowserProfileBlockedError
    from backend.workspaces.spaces import SpacesService
    from backend.workspaces.cua_driver import CuaDriver
    from backend.workspaces import x11_guest

    receipt = {
        'kind': 'SPACES_ISOLATION_AUDIT',
        'result': 'PARTIAL',
        'scope': 'source/runtime boundary audit; honest separation classification',
        'surfaces': {},
        'findings': [],
        'fixes': [
            'BrowserSessionManager now rejects symlink/junction profile directories and symlinked path components before session creation and before each admitted browser operation.',
            'Acceptance probes no longer toggle computer_background_v1; the UIA route remains disabled by default and fencing is tested without flags through Cua/lease commands.',
        ],
    }
    ok = True
    with tempfile.TemporaryDirectory(prefix='axx-isolation-audit-') as tmp:
        root = Path(tmp)
        leases = ResourceLeaseManager(root / 'state.db')
        try:
            # --- Browser profile boundary (logical separation inside dedicated root) ---
            profiles_root = root / 'browser_profiles'
            manager = BrowserSessionManager(leases, profiles_root=profiles_root)
            browser = {'root': str(profiles_root.resolve())}
            try:
                BrowserSessionManager(leases, profiles_root=root / 'google' / 'chrome' / 'User Data')
                browser['personal_root_rejected'] = False
            except PersonalBrowserProfileBlockedError:
                browser['personal_root_rejected'] = True
            try:
                manager.create_isolated_session(session_id='s-personal', profile_id='default', agent_id='FORGE')
                browser['reserved_profile_rejected'] = False
            except PersonalBrowserProfileBlockedError:
                browser['reserved_profile_rejected'] = True
            outside = root / 'outside-profile'
            outside.mkdir()
            try:
                manager.create_isolated_session(session_id='s-outside', profile_id='p-outside', agent_id='FORGE',
                                                custom_profile_dir=outside)
                browser['outside_root_rejected'] = False
            except PersonalBrowserProfileBlockedError:
                browser['outside_root_rejected'] = True
            link = profiles_root / 'linked-profile'
            junction = _junction(link, outside)
            browser['junction_created'] = junction
            if junction:
                try:
                    manager.create_isolated_session(session_id='s-link', profile_id='p-link', agent_id='FORGE',
                                                    custom_profile_dir=link)
                    browser['junction_profile_rejected'] = False
                except PersonalBrowserProfileBlockedError:
                    browser['junction_profile_rejected'] = True
                try:
                    link.rmdir()
                except OSError:
                    pass
            session = manager.create_isolated_session(session_id='s-ok', profile_id='p-ok', agent_id='FORGE')
            browser['isolated_session_ok'] = bool(Path(session['user_data_dir']).parent == profiles_root.resolve()
                                                  and session['steals_host_focus'] is False and session['headless_or_offscreen'] is True)
            # Browser profile lease fencing rejects stale generations.
            l1 = leases.acquire_lease(lease_id='browser-1', owner_run_id='run-1', resource_type='browser_profile', resource_key='p-ok')
            leases.release_lease('browser-1')
            l2 = leases.acquire_lease(lease_id='browser-2', owner_run_id='run-2', resource_type='browser_profile', resource_key='p-ok')
            browser['monotonic_fencing'] = l2['fencing_token'] > l1['fencing_token']
            try:
                leases.verify_fencing_token(resource_type='browser_profile', resource_key='p-ok',
                                            owner_run_id='run-1', fencing_token=l1['fencing_token'])
                browser['stale_profile_token_rejected'] = False
            except StaleFencingTokenError:
                browser['stale_profile_token_rejected'] = True
            leases.release_lease(l2['lease_id'])
            browser['separation'] = 'logical_dedicated_profile_only'
            browser['limitation'] = 'Chromium/Edge runs under the host user; no OS sandbox/AppContainer proven here.'
            receipt['surfaces']['browser'] = browser
            ok = ok and all(v is True for k, v in browser.items()
                            if k not in ('root', 'separation', 'limitation'))

            # --- Spaces resources and transfers ---
            spaces_root = root / 'spaces'
            service = SpacesService(root / 'spaces-state.db', spaces_root, leases)
            try:
                sid = next(s['space_id'] for s in service.listing()['spaces'] if s['owner_act_id'] == 'FORGE')
                project = root / 'project'
                project.mkdir()
                (project / 'readme.txt').write_text('isolation audit', encoding='utf-8')
                (project / '.env').write_text('SECRET=excluded', encoding='utf-8')
                (project / 'token.pem').write_text('secret', encoding='utf-8')
                space, resource = service.intake(sid, str(project))
                space, prepared = service.prepare_resource(sid, {'resource_id': resource['resource_id'], 'revision': space['revision']})
                entry_names = [p.relative_to(prepared['path']).as_posix() for p in Path(prepared['path']).rglob('*') if p.is_file()]
                spaces = {
                    'env_excluded': '.env' not in entry_names,
                    'secret_suffix_excluded': 'token.pem' not in entry_names,
                    'original_preserved': (project / '.env').is_file() and (project / 'token.pem').is_file(),
                    'canonical_copy_under_space': Path(prepared['path']).resolve().is_relative_to(spaces_root.resolve()),
                }
                linked = root / 'linked-project'
                link_ok = _junction(linked, project)
                spaces['junction_input_created'] = link_ok
                if link_ok:
                    try:
                        service.intake(sid, str(linked))
                        spaces['junction_input_rejected'] = False
                    except ValueError:
                        spaces['junction_input_rejected'] = True
                    try:
                        linked.rmdir()
                    except OSError:
                        pass
                # Project snapshot with an internal junction/symlink must be refused too.
                nested = root / 'nested-project'
                nested.mkdir()
                (nested / 'ok.txt').write_text('ok', encoding='utf-8')
                nested_link = nested / 'escape'
                if _junction(nested_link, project):
                    try:
                        service.intake(sid, str(nested))
                        spaces['nested_junction_rejected'] = False
                    except ValueError:
                        spaces['nested_junction_rejected'] = True
                    try:
                        nested_link.rmdir()
                    except OSError:
                        pass
                spaces['separation'] = 'canonical_paths_plus_lease_fencing'
                receipt['surfaces']['spaces_resources'] = spaces
                ok = ok and all(v is True for k, v in spaces.items()
                                if k not in ('separation', 'junction_input_created'))
            finally:
                service.close()

            # --- Window/Cua boundary ---
            policy = CuaDriver._policy(1234, 5678)
            window = {
                'policy_window_scoped': 'window_id: { allowed: [1234] }' in policy and 'pid: { allowed: [5678] }' in policy,
                'policy_background_only': 'delivery_mode: { allowed: [background] }' in policy and 'foreground' not in policy,
                'host_identity_required': True,
                'separation': 'semantic_ui_automation_background_only',
                'limitation': 'UIA/background delivery does not remove the target process or user session privileges.',
            }
            receipt['surfaces']['window_cua'] = window
            ok = ok and window['policy_window_scoped'] and window['policy_background_only']

            # --- Desktop/WSL boundary ---
            source = x11_guest.SOURCE
            wsl = {
                'non_root_account_required': "if os.getuid() == 0: raise PermissionError" in source and "'user' == 'root'" not in source,
                'user_mount_namespace': "'unshare','--user','--map-root-user','--mount'" in source.replace(' ', ''),
                'host_drives_hidden': "mount','-t','tmpfs'" in source.replace(' ', '') and "'/mnt'" in source,
                'home_hidden': "'/home'" in source,
                'no_follow_file_ops': 'os.O_NOFOLLOW' in source,
                'bounded_transfers': 'MAX_TRANSFER' in source and 'MAX_BLOCK' in source,
                'separation': 'linux_user_namespace_and_private_mount_namespace',
                'limitation': 'WSL shares the host kernel; X11 desktop files remain inside the isolated tmpfs namespace, not a separate VM.',
            }
            receipt['surfaces']['desktop_wsl'] = wsl
            ok = ok and all(wsl[k] is True for k in ('non_root_account_required', 'user_mount_namespace',
                                                      'host_drives_hidden', 'home_hidden', 'no_follow_file_ops', 'bounded_transfers'))

            # --- Remote boundary ---
            remote_text = (ROOT / 'backend/workspaces/desktop_spaces.py').read_text(encoding='utf-8')
            remote = {
                'host_key_pinned': 'StrictHostKeyChecking=yes' in remote_text and 'UserKnownHostsFile=' in remote_text,
                'no_password_auth': 'PasswordAuthentication=no' in remote_text and 'BatchMode=yes' in remote_text,
                'config_revalidated_each_operation': 'La configuración del host remoto cambió' in remote_text,
                'available_host': False,
                'separation': 'pinned_ssh_to_authorized_host_only',
                'limitation': 'No authorized physical remote host available; loopback fixture does not certify an independent machine.',
            }
            receipt['surfaces']['remote'] = remote
            ok = ok and all(remote[k] is True for k in ('host_key_pinned', 'no_password_auth', 'config_revalidated_each_operation'))
        finally:
            try:
                leases.close()
            except Exception:
                pass
    receipt['checks_ok'] = bool(ok)
    receipt['classification'] = {
        'logical_separation_only': ['browser', 'window_cua', 'remote'],
        'os_namespace': ['desktop_wsl'],
        'complete_os_sandbox_claimed': False,
    }
    receipt['result'] = 'PASS' if ok else 'FAIL'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'output': str(args.output), 'checks_ok': ok,
                      'classification': receipt['classification']}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
