"""PROJECT PRESENCE 0.35.0 installed acceptance (isolated owner session).

Usage (after installing the built 0.35.0):
  python -X utf8 scripts/presence_035_installed.py [output_dir]

Runs against the installed Axx.exe with an isolated AXX_OWNER_SESSION_FILE and
WebView2 CDP. It exercises the real installed backend for owner policy profiles
(AXX LIVE — PERSONAL P6/I2), P0-P6 authorization, LIVE session start/stop and
the rendered LIVE / authorization surfaces. It does not claim physical AEC,
barge-in or natural speech acceptance.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.run_omega_v3 import _http_json  # noqa: E402

EXE = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Axx' / 'Axx.exe'
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    pass
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build' / 'presence-0.35.0-installed'
OUT.mkdir(parents=True, exist_ok=True)
PORT_CDP = 9235
REPORT: dict = {
    'kind': 'PRESENCE_036_INSTALLED_ACCEPTANCE',
    'version_expected': '0.36.0',
    'checks': [],
    'failures': [],
    'limitations': [
        'Isolated owner session; owner acceptance was performed by the acceptance script with explicit owner_confirmed flags.',
        'No physical human speech, AEC/double-talk or barge-in naturalness test is claimed here.',
        'No Android device/APK physical validation is included.',
    ],
    'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
}


def check(name, condition, detail=None):
    entry = {'name': name, 'pass': bool(condition), 'detail': detail}
    REPORT['checks'].append(entry)
    if not condition:
        REPORT['failures'].append(entry)
    print(('PASS: ' if condition else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:240]), flush=True)
    return bool(condition)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def stop_installed():
    targets = []
    for proc in psutil.process_iter(['name', 'exe']):
        try:
            if (proc.info.get('name') or '').lower() == 'axx.exe' and Path(proc.info.get('exe') or '').resolve() == EXE.resolve():
                targets.append(proc)
        except Exception:
            continue
    children = []
    for proc in targets:
        try:
            children.extend(proc.children(recursive=True))
        except Exception:
            pass
    for proc in children + targets:
        try:
            proc.terminate()
        except Exception:
            pass
    _, alive = psutil.wait_procs(children + targets, timeout=6)
    for proc in alive:
        try:
            proc.kill()
        except Exception:
            pass
    time.sleep(0.8)


def launch_installed():
    stop_installed()
    # Isolate AXX data (state.db, conversations, live events, WebView2 profile)
    # from the owner's real %LOCALAPPDATA%\\Axx data directory.
    isolated = Path(tempfile.mkdtemp(prefix='presence035-data-'))
    session = isolated / 'owner-session.json'
    env = os.environ.copy()
    env['LOCALAPPDATA'] = str(isolated)
    env['AXX_OWNER_SESSION_FILE'] = str(session)
    env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = f'--remote-debugging-port={PORT_CDP} --remote-allow-origins=*'
    REPORT['isolated_localappdata'] = str(isolated)
    proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env)
    deadline = time.monotonic() + 80
    while time.monotonic() < deadline:
        try:
            if session.is_file():
                doc = json.loads(session.read_text(encoding='utf-8'))
                if doc.get('port') and doc.get('token'):
                    status = _http_json(int(doc['port']), str(doc['token']), 'GET', '/axx-api/status', timeout=5)
                    if status.get('ready'):
                        return proc, doc, session
        except Exception:
            pass
        if proc.poll() is not None:
            raise RuntimeError(f'Axx.exe exited with {proc.returncode}')
        time.sleep(0.4)
    try:
        proc.kill()
    except Exception:
        pass
    raise RuntimeError('Installed Axx backend did not become ready')


def installed_exe_receipt():
    entry = {'path': str(EXE), 'bytes': EXE.stat().st_size if EXE.exists() else None, 'sha256': None}
    try:
        entry['sha256'] = sha256_file(EXE)
        entry['hash_source'] = 'direct_read'
    except OSError as exc:
        entry['hash_error'] = str(exc)
        for receipt in ('build/release-0.36.0/installed-runtime.json', 'build/release-0.35.0-2/installed-runtime.json'):
            try:
                runtime = json.loads((ROOT / receipt).read_text(encoding='utf-8-sig'))
                if runtime.get('executable_sha256') and runtime.get('source_commit'):
                    entry['sha256'] = runtime['executable_sha256']
                    entry['hash_source'] = receipt
                    break
            except Exception:
                continue
    return entry


def main():
    REPORT['installed_exe'] = installed_exe_receipt()
    proc = None
    try:
        proc, session, session_file = launch_installed()
        port, token = int(session['port']), str(session['token'])

        def api(method, path, body=None, timeout=90):
            return _http_json(port, token, method, path, body, timeout=timeout)

        status = api('GET', '/axx-api/status')
        REPORT['status'] = {k: status.get(k) for k in ('ready', 'version', 'pid', 'native', 'provider') if k in status}
        check('Installed Axx backend is ready', bool(status.get('ready')), REPORT['status'])

        # --- 1. Seeded owner profiles: SAVED, never auto-granted -------------
        profiles = api('GET', '/axx-api/authorization/profiles')
        personal = next((p for p in profiles.get('profiles', []) if p.get('profile_id') == 'personal'), None)
        REPORT['profiles_initial'] = {'active': (profiles.get('active_profile') or {}).get('profile_id'), 'personal': personal}
        check('Built-in AXX LIVE — PERSONAL profile is seeded as SAVED P6/I2 requiring owner acceptance',
              bool(personal) and personal.get('name') == 'AXX LIVE — PERSONAL'
              and personal.get('preset') == 'P6' and personal.get('initiative') == 'I2'
              and personal.get('status') == 'SAVED' and personal.get('accepted') is False
              and personal.get('requires_owner_acceptance') is True and profiles.get('active_profile') is None,
              {'personal': personal and {k: personal.get(k) for k in ('preset', 'initiative', 'status', 'accepted')}})
        limits = (personal or {}).get('limits', {})
        check('Personal profile preserves budget reserve, no auto-purchase and explicit microphone policy',
              limits.get('ax_connect_reserve_percent') == 30 and limits.get('auto_purchase_credits') is False
              and limits.get('microphone') == 'explicit_live_session'
              and limits.get('restore_microphone_on_restart') is False, limits)
        rules = {r.get('effect'): r.get('category') for r in (personal or {}).get('rules', [])}
        check('Personal profile rule matrix delegates routine and keeps high-impact ceilings',
              rules.get('navigate') == 'ALLOW_SCOPED' and rules.get('input') == 'ALLOW_SCOPED'
              and rules.get('external_communication') == 'ASK_EACH' and rules.get('publish') == 'ASK_EACH'
              and rules.get('delete') == 'ASK_EACH' and rules.get('system') == 'ASK_EACH'
              and rules.get('purchase') == 'DENY' and rules.get('security') == 'DENY', rules)

        # --- 2. LIVE default profile evidence --------------------------------
        evidence = api('GET', '/axx-api/live/profile')
        live_profile = evidence.get('profile') or {}
        REPORT['live_profile'] = {k: live_profile.get(k) for k in ('id', 'name', 'authorization', 'presence', 'budget')}
        check('LIVE profile keeps PCM 16 kHz / 20 ms, adaptive VAD, full-duplex and auto_grant=false',
              live_profile.get('authorization', {}).get('auto_grant') is False
              and live_profile.get('audio', {}).get('sample_rate') == 16000
              and live_profile.get('audio', {}).get('frame_ms') == 20
              and live_profile.get('audio', {}).get('full_duplex') is True
              and live_profile.get('audio', {}).get('vad', {}).get('speculative_ms') == 140
              and live_profile.get('audio', {}).get('vad', {}).get('endpoint_ms') == 300
              and live_profile.get('audio', {}).get('vad', {}).get('extended_endpoint_ms') == 600
              and live_profile.get('budget', {}).get('auto_purchase_credits') is False
              and live_profile.get('budget', {}).get('ax_connect_reserve_percent') == 30,
              REPORT['live_profile'])
        matrix = api('GET', '/axx-api/authorization/matrix')
        REPORT['matrix_levels'] = [row.get('id') for row in matrix.get('levels', [])]
        check('Authorization matrix exposes P0-P6, five categories and hard denies',
              REPORT['matrix_levels'] == ['P0', 'P1', 'P2', 'P3', 'P4', 'P5', 'P6']
              and len(matrix.get('categories', [])) == 5 and bool(matrix.get('hard_denied')), REPORT['matrix_levels'])

        # --- 3. Explicit owner acceptance and P6/I2 application --------------
        rejected = False
        try:
            api('POST', '/axx-api/authorization/profiles/activate',
                {'profile_id': 'personal', 'owner_confirmed': False, 'acceptance_ref': 'presence-acceptance'})
        except Exception:
            rejected = True
        check('Profile activation without owner_confirmed=true is rejected', rejected)
        activated = api('POST', '/axx-api/authorization/profiles/activate',
                        {'profile_id': 'personal', 'owner_confirmed': True, 'acceptance_ref': 'presence-acceptance'})
        check('Owner acceptance activates the profile without granting permissions',
              (activated.get('profile') or {}).get('status') == 'ACTIVE'
              and activated.get('permissions_granted') is False and activated.get('auto_grant') is False,
              {k: activated.get(k) for k in ('auto_grant', 'permissions_granted')})
        created = api('POST', '/axx-api/chat/create', {'title': 'PROJECT PRESENCE 0.36.0 acceptance'})
        cid = created['id']
        REPORT['conversation_id'] = cid
        active_evidence = api('GET', '/axx-api/live/profile')
        check('Active accepted profile is reflected by LIVE evidence as P6/I2 with auto_grant=false',
              active_evidence.get('profile', {}).get('authorization', {}).get('requested_level') == 'P6'
              and active_evidence.get('profile', {}).get('presence', {}).get('initiative_level') == 'I2'
              and active_evidence.get('profile', {}).get('authorization', {}).get('profile_id') == 'personal'
              and active_evidence.get('profile', {}).get('authorization', {}).get('auto_grant') is False,
              active_evidence.get('profile', {}).get('authorization'))
        check('Activating the profile alone still denies navigation (no auto-grant)',
              api('POST', '/axx-api/authorization/evaluate', {
                  'conversation_id': cid,
                  'request': {'effect': 'navigate', 'identity': {'app': 'chrome'}}})['decision'] == 'DENY')
        refused = False
        try:
            api('POST', '/axx-api/authorization/authorize', {
                'conversation_id': cid, 'profile_id': 'personal', 'scope': 'desktop',
                'duration_minutes': 60, 'auto_window': False})
        except Exception:
            refused = True
        check('Applying the profile to a conversation requires owner_confirmed=true', refused)
        permission = api('POST', '/axx-api/authorization/authorize', {
            'conversation_id': cid, 'profile_id': 'personal', 'owner_confirmed': True,
            'persistent': True, 'scope': 'desktop', 'auto_window': False,
            'live_context': False, 'computer_use': False})
        REPORT['permission'] = {k: permission.get('permission', {}).get(k) for k in
                                ('level', 'profile_id', 'initiative', 'active', 'persistent', 'expires_at', 'expires_in')}
        check('Explicit owner apply grants persistent P6 profile delegation with initiative I2 and exclusions',
              permission.get('permission', {}).get('level') == 'P6'
              and permission.get('permission', {}).get('profile_id') == 'personal'
              and permission.get('permission', {}).get('initiative') == 'I2'
              and permission.get('permission', {}).get('persistent') is True
              and permission.get('permission', {}).get('expires_at') is None
              and '1password' in permission.get('permission', {}).get('scope', {}).get('excluded_apps', []),
              REPORT['permission'])
        renewed = api('POST', '/axx-api/authorization/renew', {'conversation_id': cid, 'profile_id': 'personal'})
        check('Compatible persistent profile grant renews without another owner dialog',
              renewed.get('renewed') is True and renewed.get('requires_owner_dialog') is False
              and renewed.get('permission', {}).get('persistent') is True
              and renewed.get('permission', {}).get('profile_id') == 'personal',
              {k: renewed.get(k) for k in ('renewed', 'requires_owner_dialog')})
        expected = [
            ('navigate', {'app': 'chrome'}, 'ALLOW'),
            ('input', {'app': 'chrome'}, 'ALLOW'),
            ('navigate', {'app': '1password'}, 'DENY'),
            ('purchase', {'destination': 'store.example'}, 'DENY'),
            ('security', {'app': 'windows-security'}, 'DENY'),
            ('external_communication', {'destination': 'mail.example'}, 'ASK'),
            ('publish', {'destination': 'web.example'}, 'ASK'),
            ('delete', {'resource': 'C:/tmp/example.txt'}, 'ASK'),
        ]
        decisions = {}
        for effect, identity, wanted in expected:
            decided = api('POST', '/axx-api/authorization/evaluate', {
                'conversation_id': cid, 'request': {'effect': effect, 'identity': identity}})
            decisions[f'{effect}:{identity}'] = {'decision': decided.get('decision'), 'category': decided.get('category'),
                                                 'reason_code': decided.get('reason_code')}
        REPORT['decisions'] = decisions
        check('Installed authorization engine: routine allows, credential managers/purchase/security deny, high-impact ask',
              all(decisions[f'{e}:{i}']['decision'] == w for e, i, w in expected), decisions)
        missing_identity = api('POST', '/axx-api/authorization/evaluate', {
            'conversation_id': cid, 'request': {'effect': 'input'}})
        check('Missing structured target identity requires re-observation even under P6',
              missing_identity.get('decision') == 'REQUIRE_REOBSERVATION', missing_identity.get('decision'))

        # --- 4. LIVE session lifecycle on the installed backend --------------
        started = api('POST', '/axx-api/live/session/start', {
            'conversation_id': cid, 'client': {'aec_available': True}})
        sid = started['session']['live_session_id']
        REPORT['live_start'] = {'live_session_id': sid, 'level': started['session'].get('level'),
                                'ws_path': bool(started.get('ws_path'))}
        check('Installed LIVE session starts at P6 under the accepted profile with a one-time ticket',
              bool(started.get('ticket')) and started.get('ws_path') == '/axx-api/live/socket?ticket=' + started['ticket']
              and started['session'].get('level') == 'P6', REPORT['live_start'])
        text = api('POST', '/axx-api/live/session/text', {
            'live_session_id': sid, 'text': '¿Qué hora es?', 'source': 'text'})
        live_status = api('GET', f'/axx-api/live/status?live_session_id={sid}')
        check('LIVE text without an action stays conversational (no fabricated action)',
              bool(text.get('ok')) and any(f.get('text') == '¿Qué hora es?' for f in live_status.get('session', {}).get('followups', [])),
              {'ok': text.get('ok'), 'followups': len(live_status.get('session', {}).get('followups', []))})
        latency = api('GET', '/axx-api/live/latency')
        REPORT['latency'] = latency.get('latency')
        check('LIVE latency endpoint reports measured telemetry structure', isinstance(latency.get('latency'), dict))
        stop = api('POST', '/axx-api/live/session/stop', {'live_session_id': sid, 'reason': 'acceptance_done'})
        check('LIVE session stops cleanly', bool(stop.get('stopped')))

        # --- 5. Global stop pauses the profile; resume requires owner --------
        stopped = api('POST', '/axx-api/authorization/revoke-all', {})
        check('Global stop pauses the accepted profile and revokes modes/grants',
              stopped.get('revoked') is True and stopped.get('paused_profiles') == 1,
              {k: stopped.get(k) for k in ('revoked', 'revoked_modes', 'revoked_grants', 'paused_profiles')})
        check('After global stop navigation is denied',
              api('POST', '/axx-api/authorization/evaluate', {
                  'conversation_id': cid,
                  'request': {'effect': 'navigate', 'identity': {'app': 'chrome'}}})['decision'] == 'DENY')
        resumed = api('POST', '/axx-api/authorization/profiles/resume', {
            'profile_id': 'personal', 'owner_confirmed': True, 'acceptance_ref': 'presence-resume'})
        check('Owner resume reactivates the profile without re-granting the conversation',
              (resumed.get('active_profile') or {}).get('profile_id') == 'personal'
              and api('POST', '/axx-api/authorization/evaluate', {
                  'conversation_id': cid,
                  'request': {'effect': 'navigate', 'identity': {'app': 'chrome'}}})['decision'] == 'DENY')
        permission2 = api('POST', '/axx-api/authorization/authorize', {
            'conversation_id': cid, 'profile_id': 'personal', 'owner_confirmed': True,
            'scope': 'desktop', 'duration_minutes': 60, 'auto_window': False,
            'live_context': False, 'computer_use': False})
        check('Re-applying the resumed profile restores delegated P6',
              permission2.get('permission', {}).get('level') == 'P6'
              and api('POST', '/axx-api/authorization/evaluate', {
                  'conversation_id': cid,
                  'request': {'effect': 'navigate', 'identity': {'app': 'chrome'}}})['decision'] == 'ALLOW')

        # --- 6. Rendered surfaces inside the installed WebView2 -------------
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        browser = None
        try:
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{PORT_CDP}')
            page = next(p for ctx in browser.contexts for p in ctx.pages if 'Axx.html' in p.url)
            page.set_default_timeout(60000)
            page.wait_for_function("() => window.Axx && Axx.freefallLive && Axx.backendRequest && Axx.chatWorkspace?.ready", timeout=90000)
            page.wait_for_function("async () => (await Axx.nativeInvoke('native_status')).backendReady === true", timeout=90000)
            ui_version = page.evaluate("() => String(Axx.VERSION || '')")
            REPORT['ui_version'] = ui_version
            check('Installed Axx renderer reports version 0.36.0', ui_version == '0.36.0', ui_version)
            page.evaluate("""async id => {
              try { Axx.quickReply?.close?.(false, true); } catch (_) {}
              try { Axx.companion?.openChat?.(); } catch (_) {}
              await Axx.chatWorkspace.refresh?.(); await Axx.chatWorkspace.select?.(id);
            }""", cid)
            page.wait_for_function("id => Axx.chatWorkspace.active?.id === id", arg=cid, timeout=30000)
            page.evaluate("() => { const p = document.getElementById('panel'); if (p) { p.hidden = false; p.dataset.view = 'chat'; } }")
            page.wait_for_function("() => { const b = document.querySelector('#freefall-live-launch'); return b && b.getBoundingClientRect().width > 0; }", timeout=30000)
            page.wait_for_timeout(600)
            ui = {}
            ui['launchLabel'] = page.locator('#freefall-live-launch').inner_text().strip()
            page.evaluate("() => Axx.freefallLive.openAuthorizationCenter()")
            page.wait_for_function("() => { const c = document.getElementById('freefall-auth-center'); return c && !c.hidden && /AXX LIVE — PERSONAL/.test(c.innerText); }", timeout=30000)
            page.wait_for_timeout(400)
            auth_text = page.locator('#freefall-auth-center').inner_text()
            ui['authCenterShowsPersonal'] = 'AXX LIVE — PERSONAL' in auth_text
            ui['authCenterShowsActiveP6'] = 'P6' in auth_text and 'I2' in auth_text and 'ACTIVO' in auth_text
            ui['authProfilesCount'] = page.locator('#ffl-auth-profiles .ffl-auth-profile').count()
            ui['activeProfileCardText'] = page.locator('#ffl-auth-profiles .ffl-auth-profile.is-active').inner_text() if page.locator('#ffl-auth-profiles .ffl-auth-profile.is-active').count() else ''
            ui['firstProfileIsPersonal'] = page.locator('#ffl-auth-profiles .ffl-auth-profile').first.inner_text().find('AXX LIVE — PERSONAL') >= 0
            ui['policyEditorRows'] = page.locator('#ffl-auth-policy-editor .ffl-policy-row').count()
            ui['policySectionVisible'] = page.locator('#ffl-auth-policy-advanced').is_visible()
            auth_box = page.locator('#freefall-auth-center').bounding_box()
            viewport = page.evaluate("() => ({width: innerWidth, height: innerHeight})")
            ui['authCenterBox'] = auth_box
            ui['authCenterFitsViewport'] = bool(auth_box) and auth_box['x'] >= -1 and auth_box['y'] >= -1 and \
                auth_box['x'] + auth_box['width'] <= viewport['width'] + 1 and auth_box['y'] + auth_box['height'] <= viewport['height'] + 1
            page.screenshot(path=str(OUT / 'presence-01-auth-center.png'))
            check('Authorization center places the Personal profile first, compact, with the advanced per-category editor',
                  ui.get('firstProfileIsPersonal') is True and ui.get('policySectionVisible') is True
                  and ui.get('policyEditorRows', 0) >= 11 and ui.get('authCenterFitsViewport') is True,
                  {k: ui.get(k) for k in ('firstProfileIsPersonal', 'policySectionVisible', 'policyEditorRows', 'authCenterFitsViewport')})
            # Modify one advanced category through the real UI (owner confirm dialogs) and verify persistence/ceiling.
            policy_edit = {}
            try:
                page.once('dialog', lambda dialog: dialog.accept())
                page.locator('#ffl-auth-policy-advanced summary').click()
                page.locator('[data-policy-effect="publish"] select[data-policy-category]').select_option('ALLOW_SCOPED')
                page.locator('[data-policy-effect="publish"] input[data-policy-scope]').fill('docs.example')
                page.locator('#ffl-auth-policy-save').click()
                page.wait_for_function("() => /Política guardada/.test(document.getElementById('ffl-auth-msg')?.textContent || '')", timeout=20000)
                policy_edit['saved'] = True
                profiles_after_save = api('GET', '/axx-api/authorization/profiles')
                personal_saved = next(p for p in profiles_after_save.get('profiles', []) if p['profile_id'] == 'personal')
                policy_edit['status_after_save'] = personal_saved.get('status')
                publish_rule = next((r for r in personal_saved.get('rules', []) if r.get('effect') == 'publish'), {})
                policy_edit['publish_rule'] = {'category': publish_rule.get('category'), 'scope': publish_rule.get('scope')}
                page.once('dialog', lambda dialog: dialog.accept())
                page.locator('[data-profile-action="activate"][data-profile-id="personal"]').click()
                page.wait_for_function("() => /aceptado por el propietario/.test(document.getElementById('ffl-auth-msg')?.textContent || '')", timeout=20000)
                policy_edit['reactivated'] = True
                api('POST', '/axx-api/authorization/authorize', {
                    'conversation_id': cid, 'profile_id': 'personal', 'owner_confirmed': True,
                    'persistent': True, 'scope': 'desktop', 'auto_window': False,
                    'live_context': False, 'computer_use': False})
                allow_docs = api('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': cid, 'request': {'effect': 'publish', 'identity': {'destination': 'docs.example'}}})
                ask_other = api('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': cid, 'request': {'effect': 'publish', 'identity': {'destination': 'other.example'}}})
                policy_edit['docs_decision'] = allow_docs.get('decision')
                policy_edit['other_decision'] = ask_other.get('decision')
                policy_edit['still_purchase_deny'] = api('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': cid, 'request': {'effect': 'purchase', 'identity': {'destination': 'store.example'}}})['decision']
                page.screenshot(path=str(OUT / 'presence-01b-auth-center-after-policy.png'))
            except Exception as exc:
                policy_edit['error'] = str(exc)[:220]
            REPORT['policy_edit'] = policy_edit
            check('Advanced policy editor saves a concrete-scope publish ALLOW, forces re-acceptance and keeps purchase denied',
                  policy_edit.get('saved') is True and policy_edit.get('status_after_save') == 'SAVED'
                  and policy_edit.get('reactivated') is True and policy_edit.get('docs_decision') == 'ALLOW'
                  and policy_edit.get('other_decision') == 'ASK' and policy_edit.get('still_purchase_deny') == 'DENY',
                  policy_edit)
            page.evaluate("() => { const c = document.getElementById('freefall-auth-center'); if (c) c.hidden = true; }")
            page.wait_for_function("() => Axx.freefallLive.getActivePolicyProfile()?.profile_id === 'personal'", timeout=10000)
            ui['activePolicyProfile'] = page.evaluate("() => Axx.freefallLive.getActivePolicyProfile()?.profile_id")
            # Open LIVE from the real composer button (uses the real local microphone).
            live_started = False
            try:
                page.locator('#freefall-live-launch').click()
                page.wait_for_function("() => Axx.freefallLive.active && Axx.freefallLive.sessionId", timeout=25000)
                live_started = True
            except Exception as exc:
                ui['liveStartError'] = str(exc)[:200]
            page.wait_for_timeout(600)
            ui['liveActive'] = page.evaluate("() => Axx.freefallLive.active")
            ui['panelText'] = page.locator('#freefall-live-panel').inner_text()[:500]
            ui['stateLabel'] = page.locator('#ffl-state-label').inner_text()
            ui['authButtonLabel'] = page.locator('#ffl-auth-center-btn').get_attribute('title') or ''
            ui['duplexFull'] = page.evaluate("() => Axx.freefallLive.duplexFull")
            ui['aec'] = page.evaluate("() => Axx.freefallLive.aec")
            panel_box = page.locator('#freefall-live-panel').bounding_box()
            viewport2 = page.evaluate("() => ({width: innerWidth, height: innerHeight})")
            ui['livePanelBox'] = panel_box
            ui['livePanelVisibleInViewport'] = bool(panel_box) and panel_box['width'] >= 280 and \
                panel_box['x'] >= -1 and panel_box['y'] >= -1 and \
                panel_box['x'] + panel_box['width'] <= viewport2['width'] + 1 and \
                panel_box['y'] + panel_box['height'] <= viewport2['height'] + 1
            page.screenshot(path=str(OUT / 'presence-02-live-panel.png'))
            REPORT['ui'] = ui
            check('LIVE HUD is a compact floating panel fully visible inside the real viewport',
                  ui.get('livePanelVisibleInViewport') is True, {'box': panel_box, 'viewport': viewport2})
            check('Installed WebView2 renders owner profiles in the authorization center',
                  ui.get('authCenterShowsPersonal') and ui.get('authCenterShowsActiveP6') and ui.get('authProfilesCount', 0) >= 1,
                  {k: ui.get(k) for k in ('authCenterShowsPersonal', 'authCenterShowsActiveP6', 'authProfilesCount')})
            check('Installed LIVE client reflects the active Personal profile and starts a live session',
                  ui.get('activePolicyProfile') == 'personal' and live_started and ui.get('liveActive') is True
                  and ('P6' in ui.get('authButtonLabel', '') or 'Perfil' in ui.get('authButtonLabel', '')),
                  {k: ui.get(k) for k in ('activePolicyProfile', 'liveActive', 'stateLabel', 'authButtonLabel', 'liveStartError')})
            check('Installed LIVE panel shows AXX LIVE session state and profile label',
                  'AXX LIVE' in ui.get('panelText', '') and 'perfil aceptado' in ui.get('authButtonLabel', ''),
                  ui.get('panelText', '')[:160])
            if live_started:
                page.evaluate("() => Axx.freefallLive.stop('acceptance_done')")
                page.wait_for_function("() => !Axx.freefallLive.active", timeout=15000)
            REPORT['ui_pass'] = all(c['pass'] for c in REPORT['checks'])
        finally:
            try:
                if browser is not None:
                    browser.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass
    except Exception as exc:
        REPORT['error'] = f'{type(exc).__name__}: {exc}'
        check('Installed acceptance completed without unexpected error', False, REPORT['error'])
    finally:
        try:
            if proc is not None and proc.poll() is None:
                stop_installed()
        except Exception:
            pass
        REPORT['finished_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        REPORT['summary'] = {
            'total': len(REPORT['checks']),
            'passed': sum(1 for c in REPORT['checks'] if c['pass']),
            'failed': len(REPORT['failures']),
            'all_pass': not REPORT['failures'],
        }
        receipt = OUT / 'PRESENCE_ACCEPTANCE.json'
        receipt.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'receipt': str(receipt), 'summary': REPORT['summary']}, ensure_ascii=False), flush=True)
    return 0 if REPORT['summary']['all_pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
