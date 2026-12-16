"""Explicit native Cua acceptance on an AXX-owned fixture window."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--driver', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    pins = runpy.run_path(str(ROOT / 'scripts/setup-spaces-cua.py'))
    exe = args.driver.resolve()
    if hashlib.sha256(exe.read_bytes()).hexdigest() != pins['EXE_SHA256']:
        raise SystemExit('Driver hash mismatch')
    os.environ.update(AXX_CUA_DRIVER_PATH=str(exe), AXX_CUA_DRIVER_SHA256=pins['EXE_SHA256'],
                      AXX_CUA_DRIVER_VERSION=pins['VERSION'])
    import backend.omega.overlay_and_fixture as fixture_module
    from backend.omega.overlay_and_fixture import OmegaMaterialsFixtureApp
    from backend.workspaces.window_identity import read_window_identity
    from backend.workspaces.leases import ResourceLeaseManager, build_window_identity_key
    from backend.workspaces.focus_guard import AttentionGuardian
    from backend.workspaces.manager import BackgroundInteractionRouter
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    # The fixture exposes a read-only status control for independent UIA readback.
    fixture_module.FIXTURE_SCRIPT = fixture_module.FIXTURE_SCRIPT.replace(
        "'STATIC', 'READY', 0x50000000, bx, by + 48, 420, 26, main, None",
        "'EDIT', 'READY', 0x50000800, bx, by + 48, 420, 26, main, C.c_void_p(204)")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        fixture = OmegaMaterialsFixtureApp(root, root / 'saved.json')
        leases = executor = service = None
        try:
            window = fixture.launch()
            hwnd, pid = int(window['window_id']), window['pid']
            live = read_window_identity(hwnd)
            key = build_window_identity_key(**{k: live[k] for k in ('hwnd','pid','process_start_ms','class_name','process_name')})
            leases = ResourceLeaseManager(root / 'state.db')
            lease = leases.acquire_lease(lease_id='fixture', owner_run_id='fixture-run', resource_type='window', resource_key=key)
            router = BackgroundInteractionRouter(lease_manager=leases, focus_guard=AttentionGuardian(leases),
                                                 browser_manager=None, vm_provider=None)
            executor = ActionExecutor(root / 'state.db', root / 'artifacts')
            executor.runtime_services['spaces_interaction_router'] = router
            service = CommandService(executor)
            inputs = dict(owner_run_id='fixture-run', fencing_token=lease['fencing_token'], window_key=key,
                hwnd=hwnd, pid=pid, control_id='201',
                postcondition=dict(automation_id='204', field='value', equals='GUARDADO OK: A-950-OMEGA'))
            pending = service.prepare('axx.spaces.window.invoke', inputs)
            result = service.execute(pending['operation_id'], approved=True)
            saved = (root / 'saved.json').is_file() and json.loads((root / 'saved.json').read_text(encoding='utf-8')).get('saved_value') == 'A-950-OMEGA'
            receipt = dict(result='PASS' if result['state'] == 'succeeded' and saved else 'FAIL',
                driver_version=pins['VERSION'], driver_sha256=pins['EXE_SHA256'],
                command_state=result['state'], fixture_file_verified=saved, error=result.get('error'))
        finally:
            if service: service.close()
            if executor: executor.close()
            if leases: leases.close()
            fixture.close()
    print(json.dumps(receipt, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
