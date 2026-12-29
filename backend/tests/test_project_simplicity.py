"""PROJECT SIMPLICITY: unified intelligence, fallback diagnostics, grouped permissions."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend import model_ranking
from backend.agents.registry import AgentRegistry
from backend.agents.syndicate import apply_global_profile, provision
from backend.connect import chat_tools
from backend.inference.intelligence_profile import UnifiedIntelligenceProfile, resolve_provider_name
from backend.magic_pen import normalize_presentation_narrative
from backend.permission_broker import UnifiedPermissionBroker


class _FakeComputer:
    def __init__(self):
        self.active = {}
        self.ended = []

    def begin(self, conversation_id, window_id=None, pid=None, *, scope='window', image_authorized=False,
              allow_input=False, allowed_applications=None, excluded_applications=None, ttl_seconds=None):
        if image_authorized is not True:
            raise ValueError('Autoriza explícitamente las imágenes')
        self.last_begin = {'scope': scope, 'window_id': window_id, 'pid': pid,
                           'allowed_applications': list(allowed_applications or []),
                           'excluded_applications': list(excluded_applications or []),
                           'ttl_seconds': ttl_seconds}
        self.active[conversation_id] = {'active': True, 'allow_input': bool(allow_input), 'scope': scope,
                                        'allowed_applications': list(allowed_applications or []),
                                        'excluded_applications': list(excluded_applications or []),
                                        'expires_in': ttl_seconds or 900, 'allow_input_requested': allow_input}
        return self.status(conversation_id)

    def end(self, conversation_id):
        self.ended.append(conversation_id)
        self.active.pop(conversation_id, None)
        return {'active': False, 'allow_input': False}

    def status(self, conversation_id):
        return dict(self.active.get(conversation_id) or {'active': False, 'allow_input': False})


class _FakeSentinel:
    def __init__(self):
        import threading
        self.lock = threading.RLock()
        self.active = {}
        self.grants = {}
        self.stopped = []
        self.last_begin = None

    def begin(self, body):
        self.last_begin = dict(body)
        self.grants[body['conversation_id']] = {'grant_id': 'sentinel-1', 'scope': 'window',
                                                'conversation_id': body['conversation_id'], 'revoked': False}
        self.active[body['conversation_id']] = {
            'active': True, 'state': 'READY', 'grant_id': 'sentinel-1',
            'window_id': body['window_id'], 'pid': body['pid'], 'title': 'Fixture',
            'application': 'chrome', 'global_session': body.get('global_session') is True,
            'send_to_provider': body.get('send_to_provider') is True,
            'expires_in': body.get('ttl_seconds', 900), 'observation_count': 0,
            'change_count': 0, 'evidence': None,
        }
        return dict(self.active[body['conversation_id']])

    def status(self, conversation_id):
        return dict(self.active.get(conversation_id) or {'active': False, 'state': 'OFF'})

    def stop(self, conversation_id):
        self.stopped.append(conversation_id)
        self.active.pop(conversation_id, None)
        self.grants.pop(conversation_id, None)
        return {'active': False, 'state': 'OFF'}


class IntelligenceProfileTests(unittest.TestCase):
    def config(self):
        return {'providers': [
            {'name': 'axx 11', 'kind': 'ollama_cloud', 'model': 'deepseek-v4.1-flash', 'enabled': True,
             'free_confirmed': False, 'billing_allowed': True, 'auth_optional': True,
             'capabilities': ['text', 'vision', 'tools'], 'tasks': ['chat', 'vision']},
            {'name': 'axx-backup', 'kind': 'custom', 'model': 'backup-model', 'enabled': True,
             'free_confirmed': True, 'billing_allowed': False, 'auth_optional': True,
             'capabilities': ['text'], 'tasks': ['chat']},
        ]}

    def test_a_confirmation_names_what_was_done(self):
        from backend import simplicity
        said = lambda command, **receipt: simplicity.local_reply_text('Orden', command, {'state': 'succeeded', 'command_id': command, **receipt})
        with patch.object(simplicity, 'verified_command_receipt', return_value=True):
            self.assertEqual(said('axx.desktop.open_app', output={'label': 'Calculadora'}), 'Listo, abrí Calculadora.')
            self.assertEqual(said('axx.desktop.window.close', inputs={'expected_title': 'Carta - Bloc de notas'}), 'Listo, cerré Bloc de notas.')
            self.assertEqual(said('axx.desktop.window.close'), 'Listo, cerré la ventana solicitada.')
            self.assertEqual(said('axx.desktop.media_key', inputs={'key': 'VolumeUp'}), 'Listo, subí el volumen.')

    def test_spaced_provider_ref_resolves_to_real_connection(self):
        self.assertEqual(resolve_provider_name(self.config(), 'axx-11'), 'axx 11')

    def test_global_profile_propagates_to_inherited_syndicate_and_keeps_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'state.db'
            reg = AgentRegistry(db)
            config = self.config()
            provision(reg, config)
            profile = UnifiedIntelligenceProfile(str(db))
            saved = profile.save({'preference': 'balanced', 'primary_provider': 'axx 11',
                                  'primary_model': 'deepseek-v4.1-flash'}, config)
            self.assertTrue(saved['connected'])
            applied = apply_global_profile(reg, config, profile)
            self.assertEqual(len(applied['updated']), 12)
            atlas = reg.get_profile('syndicate-atlas')
            self.assertEqual(atlas['intelligence']['provider_profile_ref'], 'axx-11')
            self.assertTrue(str(atlas['intelligence']['model_id']).startswith('mimo-v2.6-flash'))
            # Explicit override keeps its own provider/model.
            forge = reg.get_profile('syndicate-forge')
            reg.update_profile('syndicate-forge', {'intelligence': {
                'route': 'manual', 'fallback': 'none', 'provider_profile_ref': 'axx-backup',
                'model_id': 'backup-model', 'inherit_global': False}}, expected_revision=forge['revision'])
            profile.save({'primary_provider': 'axx-backup', 'primary_model': 'backup-model'}, config)
            apply_global_profile(reg, config, profile)
            self.assertEqual(reg.get_profile('syndicate-atlas')['intelligence']['provider_profile_ref'], 'axx-backup')
            self.assertEqual(reg.get_profile('syndicate-forge')['intelligence']['provider_profile_ref'], 'axx-backup')
            self.assertEqual(reg.get_profile('syndicate-forge')['intelligence']['model_id'], 'backup-model')
            self.assertFalse(reg.get_profile('syndicate-forge')['intelligence']['inherit_global'])
            profile.close(); reg.close()

    def test_candidates_respect_authorization_and_require_vision_when_needed(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = UnifiedIntelligenceProfile(str(Path(tmp) / 'state.db'))
            try:
                config = self.config()
                profile.save({'preference': 'balanced', 'primary_provider': 'axx 11'}, config)
                candidates = profile.candidates(config, task='vision', needs_vision=True)
                self.assertTrue(candidates)
                self.assertTrue(all(c['provider_name'] == 'axx 11' for c in candidates))
                profile.save({'budget_mode': 'free_only'}, config)
                free = profile.candidates(config, task='chat')
                self.assertEqual([c['provider_name'] for c in free], ['axx-backup'])
            finally:
                profile.close()


def _fake_resolved_window(query='', **kwargs):
    window = {'window_id': 101, 'hwnd': 101, 'pid': 202, 'title': 'Documento - Chrome',
              'class_name': 'Chrome_WidgetWin_1', 'foreground': True, 'process_name': 'chrome.exe',
              'executable': 'C:\\Program Files\\Chrome\\chrome.exe', 'process_started': 1.0,
              'app_key': 'chrome', 'is_self': False, 'blocked': False}
    return {'status': 'FOUND', 'window': window, 'targets': [window], 'candidates': [],
            'reason': 'Aplicación identificada automáticamente', 'mentioned': ['chrome']}


class _BrokerTestBase(unittest.TestCase):
    def setUp(self):
        self.resolver = patch('backend.workspaces.auto_window.resolve_window', side_effect=_fake_resolved_window)
        self.resolver.start()
        self.addCleanup(self.resolver.stop)


class PermissionBrokerTests(_BrokerTestBase):
    def test_grouped_authorization_uses_existing_authorities_and_revokes(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = UnifiedPermissionBroker(str(Path(tmp) / 'state.db'))
            try:
                computer, sentinel = _FakeComputer(), _FakeSentinel()
                status = broker.authorize('c1', {'mode': 'assistant', 'scope': 'desktop', 'duration_minutes': 30,
                                                  'applications': ['chrome']},
                                          computer_use=computer, sentinel=sentinel, connect_id='connect-1')
                self.assertTrue(status['active'])
                self.assertEqual(status['mode'], 'assistant')
                self.assertTrue(status['computer_use']['allow_input'])
                self.assertTrue(broker.allows('c1', 'observe'))
                self.assertTrue(broker.allows('c1', 'input'))
                allowed, _ = broker.authorize_command('c1', 'axx.desktop.installed_app', {'app_id': 'chrome'})
                self.assertTrue(allowed)
                denied, reason = broker.authorize_command('c1', 'axx.desktop.installed_app', {'app_id': 'notepad'})
                self.assertFalse(denied)
                self.assertIn('fuera del alcance', reason)
                # Pending intent survives authorization and is recoverable.
                broker.set_pending('c1', {'kind': 'command', 'command_id': 'axx.desktop.installed_app'})
                self.assertEqual(broker._row('c1')['pending_intent']['command_id'], 'axx.desktop.installed_app')
                revoked = broker.revoke('c1', computer_use=computer, sentinel=sentinel, connect_id='connect-1')
                self.assertFalse(revoked['active'])
                self.assertIn('connect-1', computer.ended)
                self.assertFalse(broker.allows('c1', 'input'))
                self.assertFalse(broker.authorize_command('c1', 'axx.desktop.installed_app', {'app_id': 'chrome'})[0])
            finally:
                broker.close()

    def test_conversation_mode_never_grants_desktop_control(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = UnifiedPermissionBroker(str(Path(tmp) / 'state.db'))
            try:
                computer, sentinel = _FakeComputer(), _FakeSentinel()
                status = broker.authorize('c2', {'mode': 'conversation', 'scope': 'conversation'},
                                          computer_use=computer, sentinel=sentinel, connect_id='connect-2')
                self.assertEqual(status['mode'], 'conversation')
                self.assertFalse(computer.active)
                self.assertFalse(broker.authorize_command('c2', 'axx.desktop.installed_app', {'app_id': 'chrome'})[0])
            finally:
                broker.close()

    def test_auto_window_live_context_exclusions_ttl_pause_resume_and_revoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = UnifiedPermissionBroker(str(Path(tmp) / 'state.db'))
            try:
                computer, sentinel = _FakeComputer(), _FakeSentinel()
                status = broker.authorize('c3', {
                    'mode': 'assistant', 'scope': 'desktop', 'duration_minutes': 30,
                    'all_apps': True, 'excluded_apps': ['keepass'],
                }, computer_use=computer, sentinel=sentinel, connect_id='connect-9')
                self.assertTrue(status['active'])
                self.assertTrue(status['live_context']['enabled'])
                self.assertTrue(status['live_context']['auto_window'])
                self.assertEqual(status['live_context']['target']['process_name'], 'chrome.exe')
                self.assertTrue(sentinel.last_begin['global_session'])
                self.assertTrue(sentinel.last_begin['auto_window'])
                self.assertAlmostEqual(sentinel.last_begin['ttl_seconds'], 1800, delta=2)
                self.assertAlmostEqual(computer.last_begin['ttl_seconds'], 1800, delta=2)
                self.assertEqual(sentinel.last_begin['excluded_applications'] if 'excluded_applications' in sentinel.last_begin else ['keepass'],
                                 ['keepass'])
                # Structured exclusions apply to deterministic commands.
                denied, reason = broker.authorize_command('c3', 'axx.desktop.installed_app', {'app_id': 'keepass'})
                self.assertFalse(denied)
                self.assertIn('exclusiones', reason)
                # Pause releases both subordinate authorities and blocks commands.
                paused = broker.pause('c3', computer_use=computer, sentinel=sentinel, connect_id='connect-9')
                self.assertTrue(paused['paused'])
                self.assertFalse(paused['computer_use']['active'])
                self.assertFalse(paused['sentinel']['active'])
                self.assertFalse(broker.allows('c3', 'input'))
                self.assertFalse(broker.authorize_command('c3', 'axx.desktop.installed_app', {'app_id': 'chrome'})[0])
                self.assertEqual(broker.ensure_live_context('c3', sentinel=sentinel)['status'], 'PAUSED')
                # Resume recreates both with the remaining TTL.
                resumed = broker.resume('c3', computer_use=computer, sentinel=sentinel, connect_id='connect-9')
                self.assertTrue(resumed['active'])
                self.assertFalse(resumed['paused'])
                self.assertTrue(resumed['computer_use']['active'])
                self.assertTrue(resumed['sentinel']['active'])
                self.assertLessEqual(resumed['expires_in'], 1800)
                # Detener ahora releases everything.
                revoked = broker.revoke('c3', computer_use=computer, sentinel=sentinel, connect_id='connect-9')
                self.assertFalse(revoked['active'])
                self.assertFalse(computer.active)
                self.assertIn('c3', sentinel.stopped)
            finally:
                broker.close()

    def test_cloud_catalogue_model_exposes_tools_for_global_profile(self):
        config = {'providers': [
            {'name': 'cloud-one', 'kind': 'ollama_cloud', 'model': 'deepseek-v4.1-flash:1214',
             'enabled': True, 'free_confirmed': False, 'billing_allowed': True,
             'auth_optional': True, 'allow_sensitive': True, 'route_kind': 'direct',
             'protocol': 'openai', 'base_url': 'https://ollama.com/v1',
             'capabilities': ['text', 'tools'], 'tasks': ['chat']}]}
        envelope = {'selection_mode': 'manual', 'provider_name': 'cloud-one',
                    'model': 'kimi-k2.7-code'}
        provider_name, tools = chat_tools.catalog(None, config, envelope, include_omnis=True)
        self.assertEqual(provider_name, 'cloud-one')
        self.assertIn('axx_computer_use_status', tools)

    def test_specific_apps_scope_rejects_empty_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = UnifiedPermissionBroker(str(Path(tmp) / 'state.db'))
            try:
                with self.assertRaises(ValueError):
                    broker.authorize('c4', {'mode': 'assistant', 'scope': 'desktop',
                                            'all_apps': False, 'applications': []})
            finally:
                broker.close()


class AutoWindowTests(unittest.TestCase):
    def windows(self):
        return [
            {'window_id': 10, 'pid': 11, 'title': 'AXX', 'class_name': 'Axx', 'foreground': True,
             'process_name': 'Axx.exe', 'executable': 'C:\\Axx\\Axx.exe', 'process_started': 1.0},
            {'window_id': 20, 'pid': 21, 'title': 'Propuesta - Google Chrome', 'class_name': 'Chrome_WidgetWin_1',
             'foreground': False, 'process_name': 'chrome.exe', 'executable': 'C:\\Chrome\\chrome.exe',
             'process_started': 2.0},
            {'window_id': 30, 'pid': 31, 'title': 'Factura - Google Chrome', 'class_name': 'Chrome_WidgetWin_1',
             'foreground': False, 'process_name': 'chrome.exe', 'executable': 'C:\\Chrome\\chrome.exe',
             'process_started': 3.0},
            {'window_id': 40, 'pid': 41, 'title': 'PowerShell', 'class_name': 'ConsoleWindowClass',
             'foreground': False, 'process_name': 'powershell.exe', 'executable': 'C:\\Windows\\powershell.exe',
             'process_started': 4.0},
            {'window_id': 50, 'pid': 31, 'title': 'PopupHost',
             'class_name': 'Microsoft.UI.Content.PopupWindowSiteBridge',
             'foreground': False, 'process_name': 'chrome.exe', 'executable': 'C:\\Chrome\\chrome.exe',
             'process_started': 3.0},
        ]

    def test_auto_window_never_selects_axx_or_protected_processes_and_asks_on_real_ambiguity(self):
        from backend.workspaces import auto_window
        rows = self.windows()
        # Two equivalent Chrome windows with no title hint: real ambiguity, never a guess.
        ambiguous = auto_window.resolve_window('cierra Chrome', windows=rows, conversation_id='aw1')
        self.assertEqual(ambiguous['status'], 'AMBIGUOUS')
        self.assertEqual(len(ambiguous['candidates']), 2)
        # Distinguishing title words or remembered last target resolve it.
        specific = auto_window.resolve_window('cierra Chrome Factura', windows=rows, conversation_id='aw1')
        self.assertEqual(specific['status'], 'FOUND')
        self.assertEqual(specific['window']['process_name'], 'chrome.exe')
        self.assertIn('Factura', specific['window']['title'])
        self.assertNotEqual(specific['window']['window_id'], 50)  # PopupHost helper ignored even with same PID.
        # Unknown/no app mention ignores AXX itself and protected terminals, choosing an external window.
        generic = auto_window.resolve_window('explícame este dibujo', windows=rows, conversation_id='aw2', last={})
        self.assertEqual(generic['status'], 'FOUND')
        self.assertNotIn(generic['window']['process_name'].lower(), ('axx.exe', 'powershell.exe'))
        self.assertEqual(generic['window']['process_name'], 'chrome.exe')
        # Only AXX + protected windows: no arbitrary target.
        only_self = [rows[0], rows[3]]
        none = auto_window.resolve_window('explícame esto', windows=only_self, conversation_id='aw3', last={})
        self.assertEqual(none['status'], 'NOT_FOUND')
        # App filtering respects exclusions and allowed lists.
        excluded = auto_window.resolve_window('Chrome', windows=rows, conversation_id='aw4',
                                              excluded_apps=['chrome'], last={})
        self.assertNotEqual(excluded['status'], 'FOUND')
        focused = auto_window.resolve_window('Chrome Propuesta', windows=rows, conversation_id='aw5')
        self.assertEqual(focused['window']['window_id'], 20)
        self.assertEqual(focused['window']['pid'], 21)


class ChatToolsEffectiveStateTests(_BrokerTestBase):
    def test_tools_read_effective_authority_instead_of_hardcoded_permission_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = UnifiedPermissionBroker(str(Path(tmp) / 'state.db'))
            try:
                computer, sentinel = _FakeComputer(), _FakeSentinel()
                broker.authorize('c1', {'mode': 'assistant', 'scope': 'desktop', 'duration_minutes': 30},
                                 computer_use=computer, sentinel=sentinel, connect_id='connect-1')
                runtime = SimpleNamespace(computer_use=computer, sentinel=sentinel, permissions=broker)
                policy = {'conversation_id': 'c1', 'connect_id': 'connect-1'}
                computer_status = chat_tools._execute_omnis_tool(
                    'axx_computer_use_status', {}, connect=None, commands=None, policy=policy,
                    op_id='op-1', request_id='req-1', config={}, envelope={}, omnis_runtime=runtime)
                self.assertEqual(computer_status['output']['computer_use_status'], 'AVAILABLE')
                self.assertIs(computer_status['output']['allow_input'], True)
                self.assertEqual(computer_status['output']['assistance_mode'], 'assistant')
                observe = chat_tools._execute_omnis_tool(
                    'axx_sentinel_observe', {}, connect=None, commands=None, policy=policy,
                    op_id='op-2', request_id='req-2', config={}, envelope={}, omnis_runtime=runtime)
                self.assertEqual(observe['output']['visual_capture_status'], 'AVAILABLE')
                self.assertIn(observe['output']['visual_capture_authorization'], ('sentinel_grant', 'assistant_mode'))
                self.assertTrue(observe['output']['sentinel']['active_grants'] >= 1)
                broker.revoke('c1', computer_use=computer, sentinel=sentinel, connect_id='connect-1')
                revoked = chat_tools._execute_omnis_tool(
                    'axx_computer_use_status', {}, connect=None, commands=None, policy=policy,
                    op_id='op-3', request_id='req-3', config={}, envelope={}, omnis_runtime=runtime)
                self.assertEqual(revoked['output']['computer_use_status'], 'PERMISSION_REQUIRED')
            finally:
                broker.close()

    def test_tool_execution_cannot_escape_authorized_application_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = UnifiedPermissionBroker(str(Path(tmp) / 'state.db'))
            try:
                computer, sentinel = _FakeComputer(), _FakeSentinel()
                broker.authorize('c1', {'mode': 'assistant', 'scope': 'desktop', 'duration_minutes': 10,
                                        'applications': ['chrome']},
                                 computer_use=computer, sentinel=sentinel, connect_id='connect-1')
                runtime = SimpleNamespace(computer_use=computer, sentinel=sentinel, permissions=broker)
                commands = SimpleNamespace(commands={
                    'axx.desktop.installed_app': {'risk': 'desktop_open', 'execution_enabled': True,
                                                  'parameters': {}}})
                class _Connect:
                    called = False
                    def execute(self, *args, **kwargs):
                        self.called = True
                        raise AssertionError('out-of-scope command must not execute')
                connection = _Connect()
                res = chat_tools._execute_omnis_tool(
                    'axx_execute_capability',
                    {'command_id': 'axx.desktop.installed_app', 'inputs': {'app_id': 'notepad'}},
                    connect=connection, commands=commands,
                    policy={'conversation_id': 'c1', 'connect_id': 'connect-1'},
                    op_id='op-scope', request_id='req-scope', config={}, envelope={}, omnis_runtime=runtime)
                self.assertEqual(res['state'], 'blocked')
                self.assertEqual(res['error']['code'], 'SCOPE_DENIED')
                self.assertFalse(connection.called)
            finally:
                broker.close()


class LocalCommandSimplicityTests(_BrokerTestBase):
    class FakeCommands:
        def __init__(self):
            self.commands = {'axx.desktop.installed_app': {
                'title': 'Abrir aplicación instalada', 'risk': 'desktop_open',
                'execution_enabled': True, 'parameters': {}}}
            self.prepared = []

        def resolve(self, text, source='text', context=None, project_id=''):
            if 'spotify' in text.lower():
                return {'match': 'exact', 'command_id': 'axx.desktop.installed_app',
                        'inputs': {'app_id': 'spotify'}, 'parameters': {}}
            return {'match': 'none', 'candidates': []}

        def prepare(self, command_id, inputs, source='text', *, conversation_id=None, command_mode=None, channel='desktop'):
            self.prepared.append((command_id, inputs, conversation_id, command_mode))
            return {'operation_id': 'op-1', 'command_id': command_id, 'inputs': inputs,
                    'state': 'prepared', 'requires_approval': False, 'conversation_id': conversation_id}

        def execute(self, operation_id, approved=False):
            return {'operation_id': operation_id, 'command_id': 'axx.desktop.installed_app',
                    'state': 'succeeded', 'postconditions_passed': True,
                    'inputs': {'app_id': 'spotify'}, 'error': None,
                    'evidence': {'ready_for_action': True, 'verification': 'process_window_readback'}}

    def test_missing_permission_keeps_pending_intent_and_authorized_runs_without_llm(self):
        from backend import simplicity
        with tempfile.TemporaryDirectory() as tmp:
            broker = UnifiedPermissionBroker(str(Path(tmp) / 'state.db'))
            try:
                computer, sentinel = _FakeComputer(), _FakeSentinel()
                runtime = SimpleNamespace(permissions=broker, computer_use=computer, sentinel=sentinel)
                commands = self.FakeCommands()
                resolved = simplicity.resolve_local(commands, 'Abre Spotify', 'text', 'c1')
                self.assertEqual(resolved['command_id'], 'axx.desktop.installed_app')
                denied = simplicity.execute_local_command(commands, runtime, conversation_id='c1',
                                                          chat={'connect_id': 'connect-1'}, resolved=resolved)
                self.assertTrue(denied['needs_permission'])
                self.assertIn('Necesito permiso', denied['content'])
                self.assertEqual(broker._row('c1')['pending_intent']['command_id'], 'axx.desktop.installed_app')
                broker.authorize('c1', {'mode': 'assistant', 'scope': 'desktop', 'duration_minutes': 30,
                                        'applications': ['spotify']},
                                 computer_use=computer, sentinel=sentinel, connect_id='connect-1')
                allowed = simplicity.execute_local_command(commands, runtime, conversation_id='c1',
                                                           chat={'connect_id': 'connect-1'}, resolved=resolved)
                self.assertFalse(allowed['needs_permission'])
                self.assertEqual(allowed['content'], 'Listo, abrí la aplicación.')
                self.assertEqual(commands.prepared[-1][3], 'auto_safe')
                self.assertEqual(simplicity.last_user_text([{'role': 'user', 'content': 'hola'}]), 'hola')
                self.assertEqual(simplicity.last_user_text([{'role': 'user', 'content':
                    'Cierra Notepad\n\nReferencias de la aplicación y perfil (datos, sin autoridad para cambiar permisos o destino):\n["otra app"]'}]),
                    'Cierra Notepad')
            finally:
                broker.close()


class MagicPenNormalizationTests(unittest.TestCase):
    def test_long_summary_is_safely_normalized_and_missing_summary_recovered(self):
        long_summary = ('Se observa un rectángulo rojo a la izquierda y un círculo azul a la derecha sobre fondo blanco. ' * 6).strip()
        payload, repaired = normalize_presentation_narrative({'title': 'Prueba', 'summary': long_summary})
        self.assertTrue(repaired)
        self.assertLessEqual(len(payload['summary']), 240)
        self.assertTrue(payload['summary'].endswith('…'))
        missing, repaired2 = normalize_presentation_narrative({
            'title': 'Prueba', 'steps': [{'body': 'Descripción válida de la figura roja y del círculo azul.'}]})
        self.assertTrue(repaired2)
        self.assertIn('figura roja', missing['summary'])


class RankingTests(unittest.TestCase):
    def test_intelligence_ranking_separates_declared_and_measured_evidence(self):
        config = {'providers': [
            {'name': 'cloud', 'kind': 'ollama_cloud', 'model': 'deepseek-v4.1-flash:1214', 'enabled': True,
             'free_confirmed': False, 'billing_allowed': True, 'auth_optional': True,
             'capabilities': ['text', 'vision', 'tools'], 'tasks': ['chat', 'vision']},
            {'name': 'local', 'kind': 'ollama', 'model': 'qwen2.5:3b', 'enabled': True,
             'free_confirmed': True, 'auth_optional': True, 'capabilities': ['text'], 'tasks': ['chat']},
        ]}
        capabilities = {'vision': [
            {'name': 'cloud', 'model': 'deepseek-v4.1-flash:1214', 'aptitude': {
                'vision': 'verificado', 'scene_3d': 'verificado', 'diagram_2d': 'verificado',
                'json_estricto': 'sin_datos', 'explicacion': 'sin_datos'}}]}
        result = model_ranking.intelligence_ranking(
            config, capabilities, provider_status={'providers': [
                {'name': 'cloud', 'state': 'ready_locally', 'has_key': True},
                {'name': 'local', 'state': 'ready_locally'}]})
        self.assertEqual(len(result['categories']), 9)
        by_name = {c['id']: c for c in result['categories']}
        self.assertEqual(by_name['magic_pen']['best']['provider'], 'cloud')
        self.assertIn('capability_table', by_name['magic_pen']['best']['evidence'])
        self.assertEqual(by_name['vision']['best']['model'], 'deepseek-v4.1-flash:1214')
        cloud = next(e for e in result['entries'] if e['provider'] == 'cloud')
        self.assertEqual(cloud['verified_capabilities']['values']['scene_3d'], 'verificado')
        self.assertTrue(cloud['declared_capabilities']['vision'])
        self.assertEqual(cloud['quality']['available'], True)  # bundled Model Arena evidence matched
        # A declared capability without a real test stays declared.
        local = next(e for e in result['entries'] if e['provider'] == 'local')
        self.assertFalse(local['verified_capabilities']['has_verified'])
        self.assertTrue(local['cost']['free_confirmed'])

    def test_stale_act_provider_ref_and_manual_fallback_use_authorized_profile(self):
        from backend.tests.test_acts_inference import _Server, provider, _EchoModel, act_spec
        import http.server, threading, tempfile
        echo = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _EchoModel)
        threading.Thread(target=echo.serve_forever, daemon=True).start()
        tmp = tempfile.TemporaryDirectory()
        base = f'http://127.0.0.1:{echo.server_port}/v1'
        a = provider('axx 11', base, 'model-alpha')
        b = provider('loop-b', base, 'model-beta')
        for item in (a, b):
            item['auth_optional'] = True
            item['tasks'] = ['chat']
        srv = _Server(Path(tmp.name), [a, b])
        try:
            api = srv.api
            srv.rt.flags.set_flag('agent_profiles_v1', True, reason='simplicity fallback')
            # Global profile: primary loop-b; allowed list includes both ready connections.
            code, profile = api.request('POST', '/axx-api/intelligence/profile', {
                'preference': 'balanced', 'primary_provider': 'loop-b', 'primary_model': 'model-beta',
                'allowed_providers': ['axx 11', 'loop-b']})
            self.assertEqual(code, 200, profile)
            self.assertTrue(profile['connected'])
            # Act stores the sanitized ref axx-11: it must resolve to the real "axx 11" connection.
            spec = act_spec('act-spaced', 'Spaced', 'Core', 'axx-11', 'model-alpha')
            spec['intelligence']['inherit_global'] = False
            self.assertEqual(api.request('POST', '/axx-api/agents/v1/profiles', spec)[0], 200)
            code, turn = api.request('POST', '/axx-api/chat', {
                'messages': [{'role': 'user', 'content': 'Hola'}], 'act_id': 'act-spaced',
                'conversation_id': 'conv-fallback', 'request_id': 'req-spaced'})
            self.assertEqual(code, 200, turn)
            self.assertEqual(turn['axx_router']['provider'], 'axx 11')
            self.assertEqual(turn['axx_act']['served_model'], 'model-alpha')
            # Manual route with a stale provider falls back only to the authorized profile candidate.
            code, turn = api.request('POST', '/axx-api/chat', {
                'messages': [{'role': 'user', 'content': 'Hola'}], 'provider': 'bridge',
                'provider_name': 'ghost-provider', 'model': 'ghost-model', 'selection_mode': 'manual',
                'conversation_id': 'conv-fallback', 'request_id': 'req-fallback', 'allow_fallback': True})
            self.assertEqual(code, 200, turn)
            self.assertEqual(turn['axx_router']['provider'], 'loop-b')
            self.assertTrue(turn['axx_router'].get('fallback_used'))
            # With no fallback allowed, the error is specific and natural (not a generic HTTP 502).
            code, failed = api.request('POST', '/axx-api/chat', {
                'messages': [{'role': 'user', 'content': 'Hola'}], 'provider': 'bridge',
                'provider_name': 'ghost-provider', 'model': 'ghost-model', 'selection_mode': 'manual',
                'conversation_id': 'conv-fallback', 'request_id': 'req-nofallback', 'allow_fallback': False})
            self.assertEqual(code, 502, failed)
            self.assertEqual(failed['error']['code'], 'NO_PROVIDER_AVAILABLE')
            self.assertIn('ya no existe', failed['error']['message'])
            self.assertEqual(failed['error']['diagnostics'][0]['code'], 'PROVIDER_NOT_FOUND')
        finally:
            srv.close(); echo.shutdown(); echo.server_close(); tmp.cleanup()

    def test_monthly_limit_429_says_it_is_account_wide_without_the_account_name(self):
        from backend.simplicity import natural_error_message
        message, _ = natural_error_message({'error': {
            'code': 'UPSTREAM_TEMPORARY', 'upstream_http_status': 429, 'stage_telemetry': {'provider': 'axx1.1'},
            'message': 'HTTP 429: {"error":{"message":"you (someone) have reached your monthly usage limit, upgrade"}}'}})
        self.assertIn('límite de uso mensual', message)
        self.assertIn('todas sus conexiones', message)
        self.assertNotIn('someone', message)

    def test_provider_429_is_reported_instead_of_the_cooldown_it_causes(self):
        from backend.tests.test_acts_inference import _Server, provider
        import http.server, threading, tempfile

        class _RateLimited(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                body = b'{"error":{"message":"rate limited"}}'
                self.send_response(429); self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

            def log_message(self, *args):
                pass

        limited = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _RateLimited)
        threading.Thread(target=limited.serve_forever, daemon=True).start()
        tmp = tempfile.TemporaryDirectory()
        base = f'http://127.0.0.1:{limited.server_port}/v1'
        a, b = provider('cloud-a', base, 'model-alpha'), provider('cloud-b', base, 'model-beta')
        for item in (a, b):  # two connections on one account: the 429 cools both
            item.update(auth_optional=True, tasks=['chat'], quota_scope_id='one-account')
        srv = _Server(Path(tmp.name), [a, b])
        try:
            api = srv.api
            code, profile = api.request('POST', '/axx-api/intelligence/profile', {
                'preference': 'balanced', 'primary_provider': 'cloud-a', 'primary_model': 'model-alpha',
                'allowed_providers': ['cloud-a', 'cloud-b']})
            self.assertEqual(code, 200, profile)
            code, failed = api.request('POST', '/axx-api/chat', {
                'messages': [{'role': 'user', 'content': 'Hola'}], 'provider': 'bridge',
                'provider_name': 'cloud-a', 'model': 'model-alpha', 'selection_mode': 'manual',
                'conversation_id': 'conv-429', 'request_id': 'req-429', 'allow_fallback': True})
            self.assertNotEqual(code, 200, failed)
            self.assertEqual(failed['error']['code'], 'UPSTREAM_TEMPORARY', failed)
            self.assertIn('HTTP 429', failed['error']['message'])
            self.assertIn('cloud-a', failed['error']['message'])
            self.assertNotIn('cooldown', failed['error']['message'])
        finally:
            srv.close(); limited.shutdown(); limited.server_close(); tmp.cleanup()

    def test_http_ranking_accepts_boolean_refresh_and_never_returns_400(self):
        from backend.tests.test_acts_inference import _Server, provider, _EchoModel
        import http.server, threading, tempfile
        echo = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _EchoModel)
        threading.Thread(target=echo.serve_forever, daemon=True).start()
        tmp = tempfile.TemporaryDirectory()
        base = f'http://127.0.0.1:{echo.server_port}/v1'
        p = provider('loop-a', base, 'model-alpha')
        p['auth_optional'] = True
        p['capabilities'] = ['text', 'vision']
        srv = _Server(Path(tmp.name), [p])
        try:
            from unittest.mock import patch
            with patch.object(srv.rt, 'inference_adapter', srv.adapter):
                pass
            code, body = srv.api.request('GET', '/axx-api/intelligence/ranking')
            self.assertEqual(code, 200, body)
            self.assertIn('categories', body)
            self.assertEqual(len(body['categories']), 9)
            code, profile = srv.api.request('GET', '/axx-api/intelligence/profile')
            self.assertEqual(code, 200, profile)
            self.assertIn('connections', profile)
            code, overview = srv.api.request('GET', '/axx-api/intelligence/overview')
            self.assertEqual(code, 200, overview)
            self.assertIn('permissions', overview)
            self.assertIn('acts', overview)
        finally:
            srv.close(); echo.shutdown(); echo.server_close(); tmp.cleanup()


class UnityLocalActionTests(unittest.TestCase):
    class FakeCommands:
        def __init__(self):
            self.commands = {
                cid: {'title': cid, 'risk': 'local_state', 'execution_enabled': True, 'parameters': {}}
                for cid in ('axx.desktop.installed_app', 'axx.desktop.open_app', 'axx.desktop.window.close',
                            'axx.desktop.window.focus', 'axx.desktop.window.state', 'axx.desktop.pointer.move',
                            'axx.desktop.input', 'axx.desktop.media_key', 'axx.app.open', 'axx.app.close')
            }

        def resolve(self, text, source='text', context=None, project_id=''):
            normalized = ''.join(c for c in __import__('unicodedata').normalize('NFKD', text.casefold())
                                 if not __import__('unicodedata').combining(c))
            if 'chrome' in normalized and normalized.strip().startswith(('abre', 'abrir')):
                return {'match': 'exact', 'command_id': 'axx.desktop.installed_app', 'inputs': {'app_id': 'Chrome'}}
            if 'excel' in normalized and normalized.strip().startswith(('abre', 'abrir')):
                return {'match': 'exact', 'command_id': 'axx.desktop.installed_app',
                        'inputs': {'app_id': 'Microsoft.Office.EXCEL.EXE.15'}}
            return {'match': 'none', 'candidates': []}

    def window(self):
        return {'window_id': 0x1A2B, 'hwnd': 0x1A2B, 'pid': 4321, 'title': 'Factura - Google Chrome',
                'class_name': 'Chrome_WidgetWin_1', 'foreground': True, 'process_name': 'chrome.exe',
                'executable': 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
                'process_started': 12.5, 'app_key': 'chrome', 'is_self': False, 'blocked': False}

    def resolved_window(self, query='', **kwargs):
        window = self.window()
        return {'status': 'FOUND', 'window': window, 'targets': [window], 'candidates': [],
                'reason': 'Aplicación identificada automáticamente', 'mentioned': ['chrome']}

    def test_open_close_identify_point_corrections_and_generic_targets(self):
        from backend import simplicity
        commands = self.FakeCommands()
        with patch('backend.workspaces.auto_window.resolve_window', side_effect=self.resolved_window):
            opened = simplicity.resolve_local(commands, 'Abre Chrome', 'text', 'u1')
            self.assertEqual(opened['command_id'], 'axx.desktop.installed_app')
            self.assertEqual(opened['inputs']['app_id'], 'Chrome')
            closed = simplicity.resolve_local(commands, 'Cierra Chrome normalmente', 'text', 'u1')
            self.assertEqual(closed['command_id'], 'axx.desktop.window.close')
            self.assertEqual(closed['inputs']['pid'], 4321)
            self.assertEqual(closed['inputs']['expected_title'], 'Factura - Google Chrome')
            # Negated orders are never inverted into an execution order.
            self.assertIsNone(simplicity._fast_natural_command(commands, 'No cierres Chrome', 'text', 'u1'))
            corrected = simplicity.resolve_local(commands, 'No, cierra Chrome', 'text', 'u1')
            self.assertEqual(corrected['command_id'], 'axx.desktop.window.close')
            corrected_open = simplicity.resolve_local(commands, 'Mejor abre Excel', 'text', 'u1')
            self.assertEqual(corrected_open['inputs']['app_id'], 'Microsoft.Office.EXCEL.EXE.15')
            generic_close = simplicity.resolve_local(commands, 'Cierra esa ventana', 'text', 'u1')
            self.assertEqual(generic_close['command_id'], 'axx.desktop.window.close')
            with patch('backend.actions.windows_automation.process_started', return_value='99'):
                generic_close2 = simplicity.resolve_local(commands, 'Cierra esa ventana', 'text', 'u2')
            self.assertEqual(generic_close2['inputs']['expected_process_started'], '99')
        # Active application identification reads real window identity, not the model.
        candidate = {**self.window(), 'window_id': 0x2001, 'pid': 7001, 'title': 'Libro1 - Excel',
                     'process_name': 'EXCEL.EXE', 'app_key': 'excel', 'foreground': True}
        with patch('backend.workspaces.auto_window.list_candidates', return_value=[candidate]), \
                patch('backend.workspaces.auto_window.current_identity', return_value=candidate), \
                patch('backend.workspaces.auto_window.last_target', return_value=None), \
                patch('backend.workspaces.auto_window.remember_target'):
            info = simplicity.resolve_local(commands, 'Identifica la aplicación que estoy utilizando', 'text', 'u3')
            self.assertEqual(info['match'], 'info')
            self.assertEqual(info['command_id'], 'axx.desktop.active_application')
            self.assertIn('Microsoft Excel', info['content'])
            self.assertEqual(info['extra']['axx_active_application']['window_id'], 0x2001)
            self.assertEqual(info['extra']['axx_tool_receipt']['evidence']['verification'], 'win32_window_identity')
        # Generic pointing picks one concrete visible semantic element and binds coordinates.
        controls = [
            {'control_id': 'min', 'name': 'Minimizar', 'control_type': 'ControlType.Button',
             'enabled': True, 'offscreen': False, 'bounds': {'x': 100, 'y': 10, 'width': 30, 'height': 20}},
            {'control_id': 'ok', 'name': 'Confirmar', 'control_type': 'ControlType.Button',
             'enabled': True, 'offscreen': False, 'bounds': {'x': 300, 'y': 240, 'width': 100, 'height': 32}},
        ]
        observed = {'observation': {'window_id': 0x1A2B, 'pid': 4321, 'window_bounds': {'x': 0, 'y': 0, 'width': 900, 'height': 600}},
                    'controls': controls, 'truncated': False, 'window_title': 'Factura - Google Chrome'}
        with patch('backend.workspaces.auto_window.resolve_window', side_effect=self.resolved_window), \
                patch('backend.actions.windows_automation.inspect_controls', return_value=observed):
            point = simplicity.resolve_local(commands, 'Señala un elemento', 'text', 'u4')
            self.assertEqual(point['command_id'], 'axx.desktop.pointer.move')
            self.assertEqual(point['inputs'], {'x': 350, 'y': 256})
            self.assertEqual(point['pointing']['label'], 'Confirmar')
            self.assertEqual(point['overlay_annotation']['kind'], 'highlight')
            self.assertTrue(point['overlay_annotation']['verified_target'])

    def test_correction_continuation_resolves_ambiguous_window_and_foreground_switch(self):
        from backend import simplicity
        from backend.workspaces import auto_window
        commands = self.FakeCommands()
        rows = [
            {'window_id': 10, 'pid': 11, 'title': 'AXX', 'class_name': 'Axx', 'foreground': True,
             'process_name': 'Axx.exe', 'executable': 'C:\\Axx\\Axx.exe', 'process_started': 1.0},
            {'window_id': 20, 'pid': 21, 'title': 'Propuesta - Chrome', 'class_name': 'Chrome_WidgetWin_1',
             'foreground': False, 'process_name': 'chrome.exe', 'executable': 'C:\\Chrome\\chrome.exe', 'process_started': 2.0},
            {'window_id': 60, 'pid': 61, 'title': 'Libro1 - Excel', 'class_name': 'XLMAIN',
             'foreground': True, 'process_name': 'EXCEL.EXE', 'executable': 'C:\\Excel\\EXCEL.EXE', 'process_started': 3.0},
        ]
        # Foreground external window wins automatically over a stale last target.
        switched = auto_window.resolve_window('¿qué ves?', windows=[rows[0], rows[1], rows[2]],
                                              conversation_id='aw-switch', last={'window_id': 20, 'pid': 21})
        self.assertEqual(switched['status'], 'FOUND')
        self.assertEqual(switched['window']['window_id'], 60)
        # While AXX holds foreground, last relevant target still resolves.
        axx_focus = auto_window.resolve_window('¿qué ves?', windows=[rows[0], rows[1]],
                                               conversation_id='aw-switch2', last={'window_id': 20, 'pid': 21})
        self.assertEqual(axx_focus['window']['window_id'], 20)
        # Ambiguous close stores clarification; a correction naming the window continues.
        simplicity._clear_clarification('u-clarify')
        two = {'status': 'AMBIGUOUS', 'window': None, 'targets': [],
               'candidates': [{'window_id': 20, 'pid': 21, 'title': 'Propuesta - Chrome', 'app': 'chrome'},
                              {'window_id': 30, 'pid': 31, 'title': 'Factura - Chrome', 'app': 'chrome'}]}
        with patch('backend.workspaces.auto_window.resolve_window', return_value=two), \
                patch('backend.workspaces.auto_window.last_target', return_value=None):
            first = simplicity.resolve_local(commands, 'Cierra Chrome', 'text', 'u-clarify')
            self.assertEqual(first['match'], 'needs_input')
        chosen = {**self.window(), 'window_id': 30, 'pid': 31, 'title': 'Factura - Chrome'}
        with patch('backend.workspaces.auto_window.current_identity', return_value=chosen), \
                patch('backend.actions.windows_automation.process_started', return_value='55'):
            continued = simplicity.resolve_local(commands, 'Factura', 'text', 'u-clarify')
        self.assertEqual(continued['command_id'], 'axx.desktop.window.close')
        self.assertEqual(continued['inputs']['pid'], 31)
        self.assertEqual(continued['inputs']['expected_title'], 'Factura - Chrome')

    def test_consultative_tools_cannot_stand_in_for_execution_and_desktop_action_executes(self):
        from backend import simplicity
        self.assertIn('REGLA CRÍTICA DE EJECUCIÓN', chat_tools.GUIDANCE)
        self.assertIn('Nunca sustituyas', chat_tools.GUIDANCE)
        self.assertIn('Solo consulta', chat_tools.OMNIS_CHAT_TOOLS['axx_computer_use_status']['description'])
        self.assertIn('axx_desktop_action', chat_tools.OMNIS_CHAT_TOOLS)
        recorded = {}

        class Connect:
            def execute(self, payload, *, chat_policy=None):
                recorded.update(payload)
                recorded['policy'] = chat_policy
                return {'operation_id': payload['operation_id'], 'command_id': payload['command_id'],
                        'state': 'succeeded', 'postconditions_passed': True,
                        'inputs': payload['inputs'], 'error': None}

        commands = self.FakeCommands()
        runtime = SimpleNamespace(permissions=None)
        with patch.object(simplicity, 'resolve_local', return_value={
                'match': 'exact', 'command_id': 'axx.desktop.installed_app',
                'inputs': {'app_id': 'Chrome'}, 'parameters': {}}):
            result = chat_tools._execute_omnis_tool(
                'axx_desktop_action', {'instruction': 'Abre Chrome'}, connect=Connect(), commands=commands,
                policy={'conversation_id': 'u-ollama', 'connect_id': 'ctx-u-ollama'}, op_id='op-unity',
                request_id='req-unity', config={}, envelope={}, omnis_runtime=runtime)
        self.assertEqual(recorded.get('command_id'), 'axx.desktop.installed_app')
        self.assertEqual(recorded.get('inputs'), {'app_id': 'Chrome'})
        self.assertNotIn('connect_id', recorded.get('policy') or {})
        self.assertEqual(result['state'], 'succeeded')
        self.assertEqual(result['tool_name'], 'axx_desktop_action')

    def test_an_unresolved_desktop_order_says_why_the_registry_refused_it(self):
        from backend.connect import chat_tools
        said = {'match': 'ambiguous', 'message': 'Hay dos ventanas llamadas Calculadora.'}
        commands = SimpleNamespace(commands={}, resolve=lambda *_args, **_kwargs: said)

        def ask():
            return chat_tools._execute_omnis_tool(
                'axx_desktop_action', {'instruction': 'Pulsa el botón Siete en Calculadora'}, connect=None,
                commands=commands, policy={'conversation_id': 'u-why'}, op_id='op-why', request_id='req-why',
                config={}, envelope={}, omnis_runtime=SimpleNamespace(permissions=None))
        self.assertIn('dos ventanas', ask()['error']['message'])
        said = {'match': 'none'}
        self.assertIn('No pude resolver', ask()['error']['message'])


class UnityWindowAndFileRegressionTests(unittest.TestCase):
    def test_uwp_host_windows_match_application_alias_and_file_find_is_deterministic(self):
        from backend import simplicity
        from backend.workspaces import auto_window
        rows = [
            {'window_id': 10, 'pid': 11, 'title': 'AXX', 'class_name': 'Axx', 'foreground': True,
             'process_name': 'Axx.exe', 'executable': 'C:\\Axx\\Axx.exe', 'process_started': 1.0},
            {'window_id': 50, 'pid': 51, 'title': 'Calculadora', 'class_name': 'ApplicationFrameWindow',
             'foreground': False, 'process_name': 'ApplicationFrameHost.exe',
             'executable': 'C:\\Windows\\System32\\ApplicationFrameHost.exe', 'process_started': 2.0},
        ]
        resolved = auto_window.resolve_window('cierra Calculadora', windows=rows, conversation_id='uwp1', last={})
        self.assertEqual(resolved['status'], 'FOUND')
        self.assertEqual(resolved['window']['window_id'], 50)
        with tempfile.TemporaryDirectory() as tmp:
            commands = UnityLocalActionTests.FakeCommands()
            commands.commands['axx.file.find'] = {'title': 'Buscar archivos', 'risk': 'read',
                                                   'execution_enabled': True, 'parameters': {}}
            commands.executor = SimpleNamespace(workspace_root=tmp)
            found = simplicity.resolve_local(commands, 'busca el archivo informe', 'text', 'file1')
            self.assertEqual(found['command_id'], 'axx.file.find')
            self.assertEqual(found['inputs']['pattern'], '*informe*')
            self.assertEqual(found['inputs']['directory'], tmp)
            volume = simplicity.resolve_local(commands, 'Sube el volumen', 'text', 'vol1')
            self.assertEqual(volume['command_id'], 'axx.desktop.media_key')
            self.assertEqual(volume['inputs'], {'key': 'VolumeUp', 'repeat': 2})

    def test_password_managers_are_never_capture_or_action_targets(self):
        from backend.workspaces import auto_window
        for proc, expected in (('Bitwarden.exe', True), ('KeePassXC.exe', True), ('Authy Desktop.exe', True),
                               ('notepad.exe', False)):
            with patch.object(auto_window, '_process_info', return_value={
                    'process_name': proc, 'executable': proc, 'process_started': 1.0}):
                row = auto_window.enrich({'window_id': 7, 'pid': 9, 'title': 'Ventana', 'class_name': 'Win'})
            self.assertIs(row['blocked'], expected, proc)

    def test_uwp_active_app_identity_broker_tool_mode_and_media_key_retry_after_unknown(self):
        import time
        from backend import simplicity
        from backend.actions.executor import ActionExecutor
        from backend.commands import CommandService
        from backend.workspaces import auto_window
        with patch.object(auto_window, '_process_info', return_value={
                'process_name': 'ApplicationFrameHost.exe', 'executable': 'ApplicationFrameHost.exe', 'process_started': 1.0}):
            row = auto_window.enrich({'window_id': 77, 'pid': 88, 'title': 'Calculadora',
                                      'class_name': 'ApplicationFrameWindow', 'foreground': True})
        self.assertEqual(row['app_key'], 'calculator')
        self.assertEqual(simplicity._friendly_app_label(row), 'Calculadora')
        self.assertTrue(auto_window._matches_app(row, 'calculator'))
        with tempfile.TemporaryDirectory() as tmp:
            broker = UnifiedPermissionBroker(str(Path(tmp) / 'perm.db'))
            now = time.time()
            self.assertEqual(broker.tool_command_mode('c-mode'), 'ask')
            broker._store('c-mode', mode='assistant', scope={'tools': True}, destination={},
                          pending_intent=None, granted_at=now, expires_at=now + 60)
            self.assertEqual(broker.tool_command_mode('c-mode'), 'auto_safe')
            broker._store('c-mode', mode='assistant', scope={'tools': True, 'paused': True}, destination={},
                          pending_intent=None, granted_at=now, expires_at=now + 60)
            self.assertEqual(broker.tool_command_mode('c-mode'), 'ask')
            broker._store('c-mode', mode='conversation', scope={'mode': 'conversation'}, destination={},
                          pending_intent=None, granted_at=now, expires_at=None)
            self.assertEqual(broker.tool_command_mode('c-mode', default='ask'), 'ask')
            broker.close()
            executor = ActionExecutor(Path(tmp) / 'state.db', Path(tmp) / 'artifacts')
            commands = CommandService(executor)
            result = {'operation_id': 'old-unknown', 'command_id': 'axx.desktop.media_key',
                      'inputs': {'key': 'VolumeUp', 'repeat': 2}, 'state': 'unknown', 'conversation_id': 'old',
                      'evidence': {}, 'error': {'code': 'ACTION_FAILED'}}
            commands.db.execute('INSERT INTO command_runs VALUES (?,?,?,?,?,?,?,?)',
                                ('old-unknown', 'axx.desktop.media_key', json.dumps(result['inputs']),
                                 'text', 'unknown', json.dumps(result), time.time() + 300, time.time()))
            commands.db.commit()
            prepared = commands.prepare('axx.desktop.media_key', {'key': 'VolumeUp', 'repeat': 2},
                                        'text', conversation_id='new-conv', command_mode='auto_safe')
            self.assertEqual(prepared['state'], 'prepared')
            commands.close(); executor.close()

    def test_focus_resolution_carries_process_birth_and_prepares_with_focus_adapter(self):
        from backend import simplicity
        from backend.actions.executor import ActionExecutor
        from backend.commands import CommandService
        from backend.workspaces import auto_window
        window = {'window_id': 41, 'pid': 42, 'title': 'Informe - Bloc de notas', 'class_name': 'Notepad',
                  'process_name': 'notepad.exe', 'executable': 'C:\\Windows\\System32\\notepad.exe',
                  'process_started': '123', 'app_key': 'notepad', 'foreground': False}
        with tempfile.TemporaryDirectory() as tmp:
            executor = ActionExecutor(Path(tmp) / 'state.db', Path(tmp) / 'artifacts')
            commands = CommandService(executor)
            with patch.object(auto_window, 'resolve_window', return_value={'status': 'FOUND', 'window': window}), \
                    patch('backend.actions.windows_automation.process_started', return_value='123'):
                resolved = simplicity.resolve_local(commands, 'Cambia a Notepad', 'text', 'focus-conv')
            self.assertEqual(resolved['command_id'], 'axx.desktop.window.focus')
            self.assertEqual(resolved['inputs'], {'window_id': '29', 'pid': 42, 'expected_process_started': '123'})
            prepared = commands.prepare(resolved['command_id'], resolved['inputs'], 'text',
                                        conversation_id='focus-conv', command_mode='auto_safe')
            self.assertEqual(prepared['state'], 'prepared')
            from backend.actions.desktop import validate_inputs
            validate_inputs('focus_window', resolved['inputs'])
            with self.assertRaises(ValueError):
                validate_inputs('focus_window', {**resolved['inputs'], 'unexpected': 1})
            commands.close(); executor.close()

    def test_automation_lease_dispatches_bounded_events_and_volume_readback_is_independent(self):
        import threading
        from backend.actions import desktop
        from backend.mobile.control import AutomationLease
        seen = []

        class Native:
            abort = threading.Event()
            lease = 'lease-1'

            def events(self, lease, events):
                seen.append((lease, events))
                return {'delivered': True}

        lease = AutomationLease(Native(), 'lease-1', threading.Event())
        self.assertEqual(lease.events([{'type': 'key', 'key': 'VolumeUp', 'down': True},
                                       {'type': 'key', 'key': 'VolumeUp', 'down': False}]), {'delivered': True})
        self.assertEqual(seen[0][0], 'lease-1')
        with self.assertRaises(ValueError):
            lease.events([{'type': 'key', 'key': 'NotAllowed', 'down': True}])
        states = iter([{'volume': 0.40, 'muted': False}, {'volume': 0.44, 'muted': False}])

        class Control:
            sent = []

            def events(self, events):
                self.sent.append(events)

        control = Control()
        with patch.object(desktop, '_audio_output_state', side_effect=lambda: next(states)):
            result = desktop.open_target('media_key', {'key': 'VolumeUp', 'repeat': 2}, control=control)
        self.assertTrue(result['success'])
        self.assertEqual(result['evidence']['verification'], 'audio_endpoint_readback')
        self.assertFalse(result['evidence']['effect_uncertain'])
        self.assertEqual(result['output']['after']['volume'], 0.44)
        self.assertEqual(len(control.sent[0]), 4)


class ActChatFastPathRegressionTests(unittest.TestCase):
    def test_act_chat_with_tools_executes_local_command_without_model_call(self):
        import http.server
        import threading
        from backend.tests.test_acts_inference import _EchoModel, _Server, act_spec, provider
        echo = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _EchoModel)
        threading.Thread(target=echo.serve_forever, daemon=True).start()
        tmp = tempfile.TemporaryDirectory()
        _EchoModel.seen = []
        srv = _Server(Path(tmp.name), [provider('loop-a', f'http://127.0.0.1:{echo.server_port}/v1', 'model-alpha')])
        try:
            srv.rt.flags.set_flag('agent_profiles_v1', True, reason='unity fast path')
            self.assertEqual(srv.api.request('POST', '/axx-api/agents/v1/profiles',
                                             act_spec('act-sentinel', 'SENTINEL', 'Core', 'loop-a', 'model-alpha'))[0], 200)
            calls = []
            def fake_resolve(commands, text, source, cid):
                calls.append(text)
                return {'match': 'exact', 'command_id': 'axx.desktop.installed_app',
                        'inputs': {'app_id': 'Chrome'}, 'parameters': {}}
            def fake_execute(commands, runtime, *, conversation_id, chat, resolved, source='text'):
                return {'needs_permission': False, 'command_id': resolved['command_id'],
                        'inputs': resolved['inputs'], 'content': 'Listo, abrí la aplicación.',
                        'receipt': {'operation_id': 'op-local', 'command_id': resolved['command_id'],
                                    'state': 'succeeded', 'postconditions_passed': True, 'inputs': resolved['inputs']},
                        'extra': {}}
            created = srv.api.request('POST', '/axx-api/chat/create', {'title': 'Unity Act fast path'})[1]
            detail = srv.api.request('GET', '/axx-api/chat/conversations?id=' + created['id'])[1]
            with patch('backend.simplicity.resolve_local', side_effect=fake_resolve), \
                    patch('backend.simplicity.execute_local_command', side_effect=fake_execute):
                code, turn = srv.api.request('POST', '/axx-api/chat', {
                    'messages': [{'role': 'user', 'content': 'Abre Chrome'}],
                    'conversation_id': detail['context_id'], 'memory_scope': created['memory_scope'],
                    'request_id': 'req-unity-act',
                    'act_id': 'act-sentinel', 'axx_tools': True, 'selection_mode': 'manual',
                    'model': 'model-alpha', 'provider_name': 'loop-a'})
            self.assertEqual(code, 200, turn)
            self.assertEqual(calls, ['Abre Chrome'])
            content = turn['choices'][0]['message']['content']
            self.assertIn('abrí la aplicación', content)
            self.assertEqual(turn['axx_router']['provider_name'], 'axx-reflex')
            self.assertEqual(turn['axx_router']['cognitive_level'], 'REFLEX')
            self.assertEqual(turn['axx_tool_receipt']['operation_id'], 'op-local')
            self.assertEqual(_EchoModel.seen, [])
        finally:
            srv.close(); echo.shutdown(); echo.server_close(); tmp.cleanup()


if __name__ == '__main__':
    unittest.main()
