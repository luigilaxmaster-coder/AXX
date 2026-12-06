"""Controlled I04 verticals inside the real isolated Tauri host.

The GuidePlan is an authored acceptance fixture, not a generated-model claim.
Its source image, target, overlay, input broker, postcondition and ACT transport
are real. No stable data or arbitrary desktop image is read or copied.
"""
import base64
import ctypes
from ctypes import wintypes
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import time
import uuid
from PIL import Image
from backend.actions import windows_automation as uia
from backend.magic_pen import MagicPenService, write_json, physical_dpi_context


def run(page, request, appdata, output, model, cua=False):
    root = Path(__file__).resolve().parents[1]
    output = Path(output); result = {'guide_origin': 'authored_fixture_not_model_generation', 'result': 'FAIL'}
    cid = page.evaluate('()=>Axx.chatWorkspace.active.id')
    for flag in ('omnis_active_v1', 'omnis_overseer_v1', 'omnis_continuity_v1', 'agent_profiles_v1', 'team_chat_v1'):
        current = request('GET', '/axx-api/agents/v1/flags')['flags']
        record = next(r for r in current if r['flag_id'] == flag)
        if not record['enabled']:
            request('POST', '/axx-api/agents/v1/flags/set', {'flag_id': flag, 'enabled': True,
                'expected_revision': record['revision'], 'reason': 'Owned native I04 acceptance', 'gate_receipt_ref': str(output)})
    if cua:
        current = request('GET', '/axx-api/agents/v1/flags')['flags']
        record = next(r for r in current if r['flag_id'] == 'omnis_cua_read_v1')
        request('POST', '/axx-api/agents/v1/flags/set', {'flag_id': 'omnis_cua_read_v1', 'enabled': True,
            'expected_revision': record['revision'], 'reason': 'Owned pinned CUA read acceptance', 'gate_receipt_ref': str(output)})
    csc = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    target_exe = output.parent / 'I04Control.exe'
    references = ['/reference:' + str(csc.parent / 'WPF' / (name + '.dll'))
                  for name in ('PresentationFramework', 'PresentationCore', 'WindowsBase')]
    subprocess.run([str(csc), '/nologo', '/target:winexe', '/out:' + str(target_exe),
        '/reference:' + str(csc.parent / 'System.Xaml.dll'), *references,
        str(root / 'scripts/fixtures/UnifiedControl.cs')], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    child = subprocess.Popen([str(target_exe)], creationflags=subprocess.CREATE_NO_WINDOW)
    pen = None
    try:
        for _ in range(60):
            windows = [w for w in uia.list_windows() if w['pid'] == child.pid]
            if windows: break
            time.sleep(.1)
        assert len(windows) == 1
        window = windows[0]; hwnd = window['window_id']; birth = uia.process_started(child.pid)
        page.evaluate("()=>Axx.sentinel.open('source')")
        page.locator('#slc-refresh').click()
        page.locator('#slc-window option', has_text=window['title']).wait_for(state='attached')
        page.locator('#slc-window').select_option(label=window['title'])
        page.locator('#slc-mode').select_option('LIVE_GUIDANCE')
        if cua:
            page.locator('#slc-engine-field > summary').click()
            page.locator('#slc-observer').select_option('cua')
        page.locator('#slc-next').click()
        page.locator('#slc-observe').check(); page.locator('#slc-retain').check()
        page.locator('#slc-send').uncheck()
        page.locator('#slc-start').click()
        page.locator('#slc-stop').wait_for(state='visible')
        for _ in range(80):
            state = request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid)
            if state.get('evidence'): break
            page.wait_for_timeout(250)
        if not state.get('evidence'):
            try: request('POST', '/axx-api/agents/v1/sentinel/observe', {'conversation_id': cid, 'grant_id': state['grant_id']})
            except Exception as exc: result['observation_failure'] = str(exc)[:1000]
        assert state.get('evidence'), state
        print('I04 source: real authorized ' + state['observer'] + ' observation received', flush=True)
        scene = request('GET', '/axx-api/agents/v1/sentinel/scene?conversation_id=' + cid + '&grant_id=' + state['grant_id'])
        assert any(n['name'] == 'Confirmar' for n in scene['nodes'])
        assert any(n['name'] == 'Pendiente' for n in scene['nodes'])
        if cua: assert any(n['provenance'] == 'cua_driver_uia' for n in scene['nodes'])
        shot = uia.capture_window(hwnd, child.pid, birth)
        # Explicitly retain this disposable window image as a Magic Pen fixture.
        pen = MagicPenService(appdata / 'artifacts')
        document = pen.acquire(Image.open(io.BytesIO(base64.b64decode(shot['jpeg']))),
            {'id': 'owned-fixture', **shot['window_bounds']})
        query_id = uuid.uuid4().hex
        plan = {'schema_version': '1.0', 'kind': 'guide', 'goal': 'Ensayo nativo: confirmar', 'steps': [
            {'id': 'g1', 'instruction': 'Pulsa Confirmar en la ventana de ensayo.',
             'target': {'name': 'Confirmar', 'control_type': 'Button'},
             'postcondition': {'kind': 'exists', 'target': {'name': 'Confirmado', 'control_type': 'Text'}}}]}
        document['queries'] = [{'id': query_id, 'source_id': document['id'], 'revision': document['revision'],
            'state': 'completed', 'format': 'guide', 'guide': plan, 'guide_progress': {},
            'guide_window': {'window_id': hwnd, 'pid': child.pid, 'process_started': birth, 'title': window['title']},
            'response': '', 'question': 'Authored native acceptance fixture'}]
        write_json(pen.directory(document['id']) / 'document.json', document)
        focus_op = 'native-focus-' + uuid.uuid4().hex[:12]
        request('POST', '/axx-api/commands/prepare', {'command_id': 'axx.desktop.window.focus', 'operation_id': focus_op,
            'conversation_id': cid, 'command_mode': 'ask', 'inputs': {'window_id': hex(hwnd), 'pid': child.pid}})
        focus = request('POST', '/axx-api/commands/execute', {'operation_id': focus_op, 'approved': True})
        assert focus['state'] == 'succeeded', focus
        # Restore the authored fixture through the shipped renderer/IPC. Avoid
        # open(), which deliberately captures the whole desktop in normal use.
        page.evaluate('''async id=>{const p=Axx.magicPen;p.active=true;p.root.hidden=false;p.session(true);
            await p.sessionChain;await p.restore(id);p.renderAnswers();p.openAnswer();}''', document['id'])
        page.wait_for_function('()=>Axx.magicPen.guide?.liveId', timeout=30000)
        page.wait_for_function("()=>Axx.magicPen.guide?.message?.includes('Pulsa Confirmar')", timeout=30000)
        overlay_windows = []
        until = time.monotonic() + 20
        while time.monotonic() < until:
            overlay_windows = [w for w in uia.list_windows() if w['title'] == 'Axx · Magic Pen']
            if overlay_windows: break
            page.wait_for_timeout(100)
        assert overlay_windows, 'Native guide overlay did not become visible'
        print('I04 guide: real native overlay visible', flush=True)
        before = uia.observe_geometry(hwnd)['window_bounds']
        with physical_dpi_context() as user:
            user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
            assert user.SetWindowPos(wintypes.HWND(hwnd), None, before['x'] + 100, before['y'] + 50,
                                     before['width'], before['height'], 0x14)
        page.wait_for_timeout(900)
        # The target instance moved; repeated fresh ticks must re-resolve it.
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            state = request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid)
            if state.get('evidence'):
                scene = request('GET', '/axx-api/agents/v1/sentinel/scene?conversation_id=' + cid + '&grant_id=' + state['grant_id'])
                if scene['window']['bounds']['x'] == before['x'] + 100: break
            page.wait_for_timeout(300)
        assert scene['window']['bounds']['x'] == before['x'] + 100
        guide_state = page.evaluate('()=>({running:Axx.magicPen.guide?.running,message:Axx.magicPen.guide?.message})')
        if not guide_state['running']:
            page.evaluate('()=>Axx.magicPen.startGuide(true)')
        page.wait_for_function('()=>Axx.magicPen.guide?.liveId&&Axx.magicPen.guide.running', timeout=30000)
        page.screenshot(path=str(output.with_suffix('.guide.png')), full_page=True)
        observed = uia.inspect_controls(hwnd, child.pid)
        control = next(c for c in observed['controls'] if c.get('name') == 'Confirmar' and c.get('control_type') == 'ControlType.Button')
        operation_id = 'native-guide-' + uuid.uuid4().hex[:12]
        command = request('POST', '/axx-api/commands/prepare', {'command_id': 'axx.desktop.window.invoke',
            'operation_id': operation_id, 'conversation_id': cid, 'command_mode': 'ask', 'inputs': {
                'window_id': hex(hwnd), 'pid': child.pid, 'control_id': control['control_id'],
                'expected_title': window['title'], 'expected_name': 'Confirmar'}})
        effect = request('POST', '/axx-api/commands/execute', {'operation_id': operation_id, 'approved': True})
        # Native Invoke acknowledges delivery, not application completion. Keep
        # unknown intact and require the separate, fresh GuidePlan oracle below.
        assert effect.get('dispatch_status') == 'delivered' and effect['state'] in ('succeeded', 'unknown'), effect
        if effect['state'] == 'unknown':
            assert effect['evidence'].get('reconciliation_required') is True and effect['postconditions_passed'] is False
        page.wait_for_function("()=>Axx.magicPen.doc?.queries?.at(-1)?.guide_progress?.g1?.state==='VERIFIED'", timeout=45000)
        saved = request('POST', '/axx-api/pen/query', {'id': document['id'], 'query_id': query_id})
        assert saved['guide_progress']['g1']['state'] == 'VERIFIED', saved
        assert saved['guide_progress']['g1']['source'] == 'fresh_uia_postconditions'
        page.screenshot(path=str(output.with_suffix('.verified.png')), full_page=True)
        result['guide'] = {'result': 'PASS_NATIVE_MOVED_WINDOW_AND_UIA_POSTCONDITION', 'observer': state['observer'],
            'configured_plan': True, 'model_generated': False, 'command_operation_id': operation_id,
            'command_state': effect['state'], 'command_retried': False,
            'record': saved['guide_progress']['g1'], 'manual_restart_after_move': not guide_state['running'],
            'limitations': ['no mixed-monitor DPI test', 'no scroll/menu test', 'no semantic model generation test',
                            'delivered Invoke retains its separate unknown journal state when not reconciled']}
        page.evaluate('()=>{Axx.magicPen.close();return Axx.magicPen.sessionChain;}')
        page.evaluate('()=>Axx.sentinel.stop()')
        print('I04 native guide: moved window, existing broker action and fresh persisted postcondition', flush=True)

        # Original prefix via the real approval/executor/verifier path; handoff
        # recipient is a real local ACT, not a transport fixture.
        profile = {'schema_version': '1.0', 'agent_id': 'omnis-native-recipient', 'revision': 1,
            'name': 'OMNIS acceptance recipient', 'role': 'Revisor', 'instructions': '', 'enabled': True,
            'appearance': {'form_id': 0, 'palette_id': 2, 'material_preset': 'optical_glass'},
            'intelligence': {'route': 'manual', 'fallback': 'none', 'provider_profile_ref': 'ollama-local', 'model_id': model},
            'workspace': {'runtime': 'none', 'foreground_policy': 'deny'},
            'permissions': {'tool_grant_refs': [], 'delegation_enabled': False},
            'limits': {'max_concurrent_jobs': 1, 'max_retries': 0}, 'memory_scope': 'agent'}
        request('POST', '/axx-api/agents/v1/profiles', profile)
        run_id = 'omnis-native-' + uuid.uuid4().hex[:12]
        first, second = run_id + '-first', run_id + '-second'
        actor = run_id + '-owner'
        workspace = (appdata / 'artifacts').resolve()
        request('POST', '/axx-api/agents/v1/profiles', profile | {'agent_id': actor, 'name': actor,
            'workspace': profile['workspace'] | {'allowed_roots': [str(workspace)]}})
        request('POST', '/axx-api/agents/v1/profiles/permissions/grant', {
            'grant_id': actor + '.files', 'agent_id': actor, 'tool_id': 'axx.computer',
            'resource_pattern': str(workspace / (first + '.txt')), 'operation_kinds': ['files'], 'approval_mode': 'ask'})
        criteria = [{'id': name, 'kind': 'text_exact', 'parameters': {'path': name + '.txt', 'text': name}}
                    for name in (first, second)]
        request('POST', '/axx-api/agents/v1/runs/start', {'run_id': run_id, 'conversation_id': cid,
            'lead_agent_id': actor, 'goal_spec': {'objective': 'Produce the two exact declared files', 'criteria': criteria},
            'nodes': [{'task_id': first, 'action_spec': {'tool_name': 'file_artifact_writer', 'inputs': {'path': first + '.txt', 'content': first}}},
                {'task_id': second, 'depends_on': [first], 'action_spec': {'criterion_id': second,
                    'command_id': 'axx.artifact.write', 'inputs': {'path': second + '.txt', 'content': second}}}]})
        operation = 'native-original-' + uuid.uuid4().hex[:12]
        request('POST', '/axx-api/agents/v1/approvals/request', {'conversation_id': cid, 'run_id': run_id,
            'task_id': first, 'agent_id': actor, 'operation_id': operation, 'tool_name': 'file_artifact_writer',
            'parameters': {'path': first + '.txt', 'content': first}})
        request('POST', '/axx-api/agents/v1/approvals/resolve', {'operation_id': operation, 'approved': True})
        prefix = request('POST', '/axx-api/agents/v1/runs/execute-task', {'task_id': first, 'operation_id': operation})['task']
        assert prefix['state'] == 'completed', prefix
        audit = request('POST', '/axx-api/agents/v1/intelligence/watch', {'conversation_id': cid, 'run_id': run_id})
        assert audit['missing_requirement_ids'] == [second] and not audit['goal_verified'], audit
        prepared = request('POST', '/axx-api/agents/v1/intelligence/prepare', {'conversation_id': cid, 'run_id': run_id})
        checkpoint = prepared['checkpoint']
        body = {'conversation_id': cid, 'checkpoint_id': checkpoint['checkpoint_id'],
            'expected_checkpoint_sha256': checkpoint['checkpoint_sha256'], 'target_act_id': profile['agent_id'],
            'target_revision': 1, 'operation_id': 'omnis-handoff-native-' + uuid.uuid4().hex[:12], 'confirmed': True}
        handoff = request('POST', '/axx-api/agents/v1/intelligence/handoff', body)
        assert handoff['handoff_acknowledged'] and handoff['model_verified']
        assert handoff['continuation']['effects_dispatched'] == 1 and handoff['continuation']['after']['goal_verified'], handoff
        replay = request('POST', '/axx-api/agents/v1/intelligence/handoff', body)
        assert replay['replayed']
        result['continuity'] = {'result': 'PASS_NATIVE_IPC_REAL_LOCAL_ACT_HANDOFF', 'receipt': handoff,
            'prefix_operation_id': operation, 'target_transport': 'existing_ACT_router',
            'limits': ['coordinator executes original typed producer', 'no external Codex/Claude acceptance', 'no worktree owner transfer']}
        print('I04 native continuity: exact missing requirement, local ACT ACK and one remaining effect', flush=True)
        result['result'] = 'PASS_NATIVE_I04_PARTIAL'
        return result
    finally:
        output.with_suffix('.operational.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
        if pen: pen.close()
        if child.poll() is None: child.terminate()
        child.wait(10)
