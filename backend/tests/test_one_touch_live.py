"""ONE TOUCH LIVE tests: setup wizard, readiness, modes and repairs (fixtures only)."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from backend.live import one_touch
from backend.live.service import LiveService
from backend.tests.test_freefall_live import FakeASR, FakeBroker, FakeClock, create_attached
from backend.tests.test_native_live_integration import (
    FakeNativeTransport,
    FakeSystemOne,
    make_native_service,
    native_profile_patch,
)


class FakeSpeechComponent:
    def __init__(self, available=True):
        self.available = available

    def status(self):
        return {'available': self.available, 'state': 'AVAILABLE' if self.available else 'MISSING'}


class FakeSpeech:
    def __init__(self, moss=True, piper=True):
        self.moss = FakeSpeechComponent(moss)
        self.piper = FakeSpeechComponent(piper)


class FakeProviderSettings:
    def __init__(self):
        self.calls = []

    def save(self, body, adapter, config_path):
        self.calls.append(copy.deepcopy(body))
        return {'ok': True, 'model': body['model'], 'message': 'Conexión guardada.'}


class ProfileBroker(FakeBroker):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._profiles = {'profiles': [
            {'profile_id': 'personal', 'name': 'AXX LIVE ? PERSONAL', 'preset': 'P6',
             'initiative': 'I2', 'status': 'SAVED', 'revision': 1}],
            'active_profile': None}

    def public_profiles(self):
        return copy.deepcopy(self._profiles)


class OneTouchSetupTests(unittest.TestCase):
    def test_default_setup_is_prepared_personal_pending_and_economical(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            try:
                setup = svc.setup_status()
                self.assertFalse(setup['completed'])
                recommended = setup['recommended']
                self.assertEqual(recommended['recommended_profile'], 'personal')
                self.assertEqual(recommended['recommended_profile_name'], 'AXX LIVE — PERSONAL')
                self.assertEqual(recommended['language'], 'es-DO')
                self.assertEqual(recommended['provider'], 'ollama_cloud')
                self.assertTrue(recommended['auto_model'])
                self.assertTrue(recommended['reflex'])
                self.assertEqual(recommended['fast_model'], 'deepseek-v4.1-flash:1214')
                self.assertEqual(recommended['reasoning_model'], 'mimo-v2.6-pro')
                self.assertEqual(recommended['voice'], 'moss')
                self.assertEqual(recommended['voice_fallback'], 'piper')
                self.assertEqual(recommended['initiative'], 'I2')
                self.assertEqual(recommended['authorization_preset'], 'P6')
                self.assertEqual(recommended['authorization_status'], 'PENDING_OWNER_ACCEPTANCE')
                self.assertTrue(recommended['features']['auto_window'])
                self.assertTrue(recommended['features']['live_context'])
                self.assertTrue(recommended['features']['magic_pen'])
                self.assertTrue(recommended['features']['adaptive_perception'])
                self.assertEqual(setup['profile']['id'], 'personal')
                self.assertEqual(setup['profile']['name'], 'AXX LIVE — PERSONAL')
                self.assertFalse(setup['profile']['auto_grant'])
                self.assertTrue(setup['profile']['owner_acceptance_required'])
                self.assertEqual([s['id'] for s in setup['steps']], ['inteligencia', 'voz_percepcion', 'autoridad'])
                self.assertEqual(svc.load_profile()['engine']['experience_mode'], 'automatic')
                self.assertEqual(one_touch.effective_engine_mode(svc.load_profile()), 'hybrid')
                self.assertIs(svc.load_profile()['budget']['auto_purchase_credits'], False)
                self.assertEqual(svc.load_profile()['budget']['ax_connect_reserve_percent'], 30)
            finally:
                svc.close()

    def test_three_step_setup_persists_without_granting_permissions_or_echoing_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = ProfileBroker()
            svc, broker, events, actions, transports, clock = make_native_service(tmp, broker=broker)
            try:
                with self.assertRaises(one_touch.SetupError):
                    svc.save_setup_step(1, {'api_key': 'AIza' + 'x' * 30})
                with self.assertRaises(ValueError):
                    svc.save_setup_step(1, {'provider': 'other'})
                with self.assertRaises(ValueError):
                    svc.save_setup_step(1, {'reflex': False})
                with self.assertRaises(ValueError):
                    svc.save_setup_step(4, {})

                first = svc.save_setup_step(1, {
                    'provider': 'ollama_cloud', 'auto_model': True, 'reflex': True,
                    'systemone_mode': 'laya', 'systemone_enabled': True,
                    'native_audiovisual': 'optional', 'native_enabled': True,
                    'fast_model': 'deepseek-v4.1-flash:1214', 'reasoning_model': 'mimo-v2.6-pro'})
                self.assertTrue(first['ok'])
                self.assertIn(1, first['setup_status']['setup']['completed_steps'])
                self.assertTrue(first['setup_status']['setup']['features']['auto_window'])
                self.assertTrue(svc.load_profile()['systemone']['enabled'])
                self.assertTrue(svc.load_profile()['native_live']['enabled'])
                # Enabling optional providers never connects or consumes: admission still blocks.
                self.assertFalse(svc.engine_status()['native_live']['admission']['allowed'])
                self.assertEqual(transports, [])

                second = svc.save_setup_step(2, {
                    'language': 'es-DO', 'voice': 'moss', 'voice_fallback': 'piper',
                    'input_device': 'Micrófono USB', 'output_device': 'Altavoces',
                    'aec_available': True, 'mic_verified': True, 'speaker_verified': True,
                    'voice_test_passed': True})
                setup = second['setup_status']['setup']
                self.assertTrue(setup['aec_verified'])
                self.assertTrue(setup['mic_verified'])
                self.assertTrue(setup['speaker_verified'])
                self.assertTrue(setup['voice_test_passed'])
                self.assertEqual(setup['input_device'], 'Micrófono USB')
                self.assertEqual(svc.load_profile()['tts']['voice'], 'moss')
                self.assertEqual(svc.load_profile()['tts']['fallback_voice'], 'piper')
                self.assertFalse(svc.load_profile()['native_live']['privacy']['consent_confirmed'])

                # Step 3 review never activates the broker profile or grants permissions.
                before_status = next((p['status'] for p in broker.public_profiles().get('profiles', [])
                                      if p.get('profile_id') == 'personal'), None)
                with self.assertRaises(one_touch.SetupError):
                    svc.save_setup_step(3, {'accept_personal': True})
                third = svc.save_setup_step(3, {
                    'owner_confirmed': True, 'accept_personal': True,
                    'acceptance_ref': 'owner-setup-review-2026-12-18',
                    'exclusions_ack': True, 'initiative': 'I2', 'session_minutes': 10})
                self.assertTrue(third['ok'])
                self.assertTrue(third['setup_status']['completed'])
                self.assertEqual(third['setup_status']['setup']['authorization_status'],
                                 'PENDING_OWNER_ACCEPTANCE')
                self.assertEqual(third['setup_status']['profile']['status'], before_status)
                self.assertEqual(before_status, third['setup_status']['profile']['status'])
                self.assertEqual(broker.requests, [])
                self.assertEqual(actions, [])
                self.assertNotIn('owner-setup-review-2026-12-18', json.dumps(actions, ensure_ascii=False))
            finally:
                svc.close()
            # Restart with the same state DB: setup survives, no re-onboarding.
            svc2, *_ = make_native_service(tmp)
            try:
                status = svc2.setup_status()
                self.assertTrue(status['completed'])
                self.assertEqual(status['setup']['voice'], 'moss')
                self.assertEqual(status['setup']['input_device'], 'Micrófono USB')
                self.assertEqual(status['setup']['authorization_status'], 'PENDING_OWNER_ACCEPTANCE')
            finally:
                svc2.close()

    def test_setup_initiative_is_owner_selectable_and_mirrors_presence(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            try:
                third = svc.save_setup_step(3, {'initiative': 'I3', 'exclusions_ack': True})
                self.assertTrue(third['ok'])
                profile = svc.load_profile()
                self.assertEqual(profile['setup']['initiative'], 'I3')
                self.assertEqual(profile['presence']['initiative_level'], 'I3')
                self.assertEqual(profile['setup']['authorization_preset'], 'P6')
                # Settings-center patch mirrors setup.initiative into the live presence policy.
                svc.update_profile({'setup': {'initiative': 'I1'}})
                profile = svc.load_profile()
                self.assertEqual(profile['presence']['initiative_level'], 'I1')
                with self.assertRaises(one_touch.SetupError):
                    one_touch.validate_setup({**one_touch.default_setup(), 'initiative': 'I9'})
                with self.assertRaises(one_touch.SetupError):
                    one_touch.validate_setup({**one_touch.default_setup(), 'authorization_preset': 'P0'})
            finally:
                svc.close()

    def test_screen_share_consent_is_explicit_and_does_not_force_vision_without_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            try:
                on = svc.save_setup_step(2, {'send_screen': True})
                profile = svc.load_profile()
                self.assertTrue(on['setup_status']['setup']['privacy']['screen_share_default'])
                self.assertTrue(profile['native_live']['privacy']['consent_confirmed'])
                self.assertTrue(profile['native_live']['privacy']['send_screen'])
                self.assertTrue(profile['native_live']['vision']['enabled'])
                off = svc.save_setup_step(2, {'send_screen': False})
                profile = svc.load_profile()
                self.assertFalse(off['setup_status']['setup']['privacy']['screen_share_default'])
                self.assertFalse(profile['native_live']['vision']['enabled'])
                self.assertFalse(profile['native_live']['privacy']['send_screen'])
            finally:
                svc.close()

    def test_gemini_vault_connection_uses_existing_provider_settings_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeProviderSettings()
            result = one_touch.connect_gemini_vault(
                adapter=object(), config_path=str(Path(tmp) / 'providers.json'),
                body={'api_key': 'AIza' + 'x' * 32, 'model': 'gemini-live-1', 'name': 'gemini'},
                provider_settings_module=fake)
            self.assertTrue(result['ok'])
            self.assertEqual(result['storage'], 'vault_dpapi')
            self.assertFalse(result['verified'])
            self.assertFalse(result['billing_verified'])
            self.assertEqual(fake.calls[0]['provider'], 'gemini')
            self.assertEqual(fake.calls[0]['name'], 'gemini')
            self.assertEqual(fake.calls[0]['model'], 'gemini-live-1')
            self.assertNotIn('AIza', json.dumps({k: v for k, v in result.items() if k != 'note'}))
            with self.assertRaises(one_touch.SetupError):
                one_touch.connect_gemini_vault(object(), str(Path(tmp) / 'x.json'),
                                               {'api_key': 'short', 'model': 'gemini-live-1'},
                                               provider_settings_module=fake)
            with self.assertRaises(one_touch.SetupError):
                one_touch.connect_gemini_vault(object(), str(Path(tmp) / 'x.json'),
                                               {'api_key': 'AIza' + 'x' * 32, 'model': 'gemini-live-1',
                                                'unexpected': 1}, provider_settings_module=fake)
            with self.assertRaises(one_touch.SetupError):
                one_touch.connect_gemini_vault(None, str(Path(tmp) / 'x.json'),
                                               {'api_key': 'AIza' + 'x' * 32, 'model': 'gemini-live-1'},
                                               provider_settings_module=fake)


class OneTouchReadinessTests(unittest.TestCase):
    def test_disabled_native_is_an_issue_when_selected_and_optional_when_hybrid(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            try:
                svc.set_engine_mode(None, 'native')
                readiness = svc.live_readiness()
                component = next(c for c in readiness['components'] if c['id'] == 'gemini_live')
                self.assertEqual(component['status'], 'NEEDS_ACTION')
                self.assertTrue(any(c['id'] == 'gemini_live' for c in readiness['issues']))
                self.assertEqual(readiness['overall'], 'DEGRADED')
                self.assertFalse(svc.load_profile()['native_live']['enabled'])
                svc.set_engine_mode(None, 'hybrid')
                readiness = svc.live_readiness()
                component = next(c for c in readiness['components'] if c['id'] == 'gemini_live')
                self.assertEqual(component['status'], 'DISABLED')
                self.assertFalse(any(c['id'] == 'gemini_live' for c in readiness['issues']))
            finally:
                svc.close()

    def test_readiness_reports_real_provider_asr_voice_permissions_hardware_and_issues(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(final='')
            asr.status = lambda: {'available': True, 'worker_active': True, 'model': 'faster-whisper-base',
                                  'mode': 'incremental_redecode_single_warm_worker'}
            svc, broker, events, actions, transports, clock = make_native_service(tmp, asr=asr)
            svc.speech_getter = lambda: FakeSpeech(moss=True, piper=True)
            try:
                sid = create_attached(svc, events, client={'aec_available': True, 'device_label': 'Micrófono de prueba',
                                                           'device_sample_rate': 48000})
                readiness = svc.live_readiness('c1')
                self.assertTrue(readiness['can_start'])
                self.assertFalse(readiness['setup_completed'])
                self.assertEqual(readiness['engine']['experience_mode'], 'automatic')
                self.assertEqual(readiness['engine']['effective_mode'], 'hybrid')
                by_id = {c['id']: c for c in readiness['components']}
                self.assertEqual(by_id['microphone']['status'], 'READY')
                self.assertEqual(by_id['echo_cancellation']['status'], 'READY')
                self.assertEqual(by_id['asr']['status'], 'READY')
                self.assertEqual(by_id['voice']['status'], 'READY')
                self.assertIn('MOSS: AVAILABLE', by_id['voice']['detail'])
                self.assertEqual(by_id['laya']['status'], 'DISABLED')
                self.assertEqual(by_id['permissions']['status'], 'READY')
                self.assertIn('PERSONAL: PENDING_OWNER_ACCEPTANCE', by_id['permissions']['detail'])
                self.assertEqual(readiness['personal_profile']['status'], 'PENDING_OWNER_ACCEPTANCE')
                self.assertEqual(by_id['budget']['detail'].count('30%'), 1)
                self.assertFalse(readiness['budget']['auto_purchase_credits'])
                self.assertIn('hardware', by_id)
                self.assertIn(readiness['monitors']['state'], ('AVAILABLE', 'UNKNOWN'))
                blob = json.dumps(readiness, ensure_ascii=False)
                self.assertNotIn('vault-test-key', blob)
                self.assertNotIn('api_key', blob)
                # Without providers, conversation is honestly DEGRADED, not fake green.
                self.assertEqual(readiness['overall'], 'DEGRADED')
                self.assertFalse(readiness['conversation_ready'])
                issues = {i['id']: i for i in readiness['issues']}
                self.assertIn('ollama_cloud', issues)
                self.assertTrue(issues['ollama_cloud']['remediation'])
            finally:
                svc.close()

    def test_readiness_marks_ready_with_ollama_and_reports_optional_laya_gemini(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = {'providers': [
                {'name': 'ollama-cloud', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
                 'model': 'deepseek-v4.1-flash:1214', 'enabled': True, 'free_confirmed': False,
                 'billing_allowed': True, 'auth_optional': True, 'allow_sensitive': False,
                 'capabilities': ['text', 'vision', 'tools'], 'tasks': ['chat', 'vision']}]}
            clock = FakeClock()
            svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=FakeASR(final=''),
                              broker_getter=lambda: FakeBroker(), config_getter=lambda: config,
                              clock=clock, wall_clock=clock.wall,
                              systemone=FakeSystemOne(), speech_getter=lambda: FakeSpeech())
            try:
                profile = svc.load_profile()
                self.assertIs(svc.engine_status()['native_live']['admission']['allowed'], False)
                readiness = svc.live_readiness()
                by_id = {c['id']: c for c in readiness['components']}
                self.assertEqual(by_id['ollama_cloud']['status'], 'READY')
                self.assertEqual(by_id['providers']['status'], 'READY')
                self.assertTrue(readiness['conversation_ready'])
                self.assertEqual(readiness['overall'], 'READY')
                self.assertEqual(by_id['laya']['status'], 'READY')
                self.assertIn('Credencial Vault:', by_id['gemini_live']['detail'])
                self.assertIn('Créditos GDP: unverified', by_id['gemini_live']['detail'])
            finally:
                svc.close()

    def test_readiness_keeps_missing_cloud_auth_and_silent_microphone_actionable(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = {'providers': [
                {'name': 'ollama-cloud', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
                 'model': 'deepseek-v4.1-flash:1214', 'enabled': True, 'candidate_only': False,
                 'native_only': False, 'auth_optional': False, 'api_key_env': 'AXX_API_OLLAMA_TEST',
                 'capabilities': ['text', 'tools'], 'tasks': ['chat']}]}
            svc, *_ = make_native_service(tmp)
            svc.config_getter = lambda: config
            try:
                readiness = svc.live_readiness(client_info={
                    'aec_available': False, 'mode': 'silent_no_microphone'})
                by_id = {component['id']: component for component in readiness['components']}

                # A configured remote profile with no protected credential is not a connected provider.
                self.assertEqual(by_id['ollama_cloud']['status'], 'NEEDS_ACTION')
                self.assertEqual(by_id['providers']['status'], 'NEEDS_ACTION')
                self.assertFalse(readiness['conversation_ready'])
                self.assertEqual(readiness['providers'][0]['vault_state'], 'VAULT_UNAVAILABLE')

                # AEC=false without a live track label is the client's silent-no-mic case, not mic-ready.
                self.assertEqual(by_id['microphone']['status'], 'NEEDS_ACTION')
                self.assertEqual(by_id['microphone']['detail'], 'El cliente no confirmó un micrófono activo.')
                self.assertEqual(by_id['echo_cancellation']['status'], 'CLIENT_CHECK_REQUIRED')
                self.assertIsNone(readiness['client']['device_label'])
                self.assertIs(readiness['client']['aec_available'], False)
                self.assertEqual(readiness['budget']['ax_connect_reserve_percent'], 30)
                self.assertFalse(readiness['budget']['auto_purchase_credits'])

                rendered = json.dumps(readiness, ensure_ascii=False)
                self.assertNotIn('AXX_API_OLLAMA_TEST', rendered)
                self.assertNotIn('api_key', rendered)
            finally:
                svc.close()


class OneTouchModeSwitchTests(unittest.TestCase):
    def test_automatic_selects_hybrid_unless_explicit_opt_in_and_native_admitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                self.assertEqual(one_touch.effective_engine_mode(svc.load_profile()), 'hybrid')
                status = svc.engine_status()
                self.assertEqual(status['experience_mode'], 'automatic')
                self.assertEqual(status['effective_mode'], 'hybrid')
                self.assertFalse(status['auto_native_opt_in'])
                # Opt-in alone (without enabled/admitted native) still uses Hybrid.
                svc.save_profile({'engine': {'auto_native_opt_in': True}})
                self.assertEqual(one_touch.effective_engine_mode(svc.load_profile()), 'hybrid')
                # Fully configured & admitted native + explicit opt-in => Automatic selects Native.
                patch = native_profile_patch()
                patch['engine']['experience_mode'] = 'automatic'
                patch['engine']['mode'] = 'hybrid'
                patch['engine']['auto_native_opt_in'] = True
                svc.save_profile(patch)
                profile = svc.load_profile()
                self.assertEqual(one_touch.effective_engine_mode(profile), 'native')
                self.assertEqual(svc.engine_status()['effective_mode'], 'native')
            finally:
                svc.close()

    def test_switch_modes_in_same_session_preserves_history_and_starts_or_stops_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                sid = create_attached(svc, events)
                svc.handle_text(sid, 'Abre Chrome')
                # Verify a real local effect was preserved.
                session = svc.session(sid)
                self.assertEqual(len(session.verified_effects), 1)
                mission_id = session.mission_id
                history_count = len(svc.events_export(sid))

                # Save native-ready settings without activating yet.
                patch = native_profile_patch()
                patch['engine'] = {'experience_mode': 'hybrid', 'mode': 'hybrid', 'label': 'Hybrid'}
                svc.save_profile(patch)
                self.assertEqual(transports, [])
                # Switch current active session to Native Live in the same session/authority.
                switched = svc.set_engine_mode(sid, 'native')
                self.assertTrue(switched['session_applied']['applied'])
                self.assertTrue(switched['session_applied']['native_started'])
                self.assertTrue(switched['session_applied']['history_preserved'])
                self.assertEqual(len(transports), 1)
                self.assertEqual(svc.session(sid).live_session_id, sid)
                self.assertEqual(svc.session(sid).mission_id, mission_id)
                self.assertEqual(len(svc.session(sid).verified_effects), 1)
                self.assertGreaterEqual(len(svc.events_export(sid)), history_count)
                self.assertTrue(any(e['type'] == 'engine.mode_changed' for e in events))
                # Same session can go back to Hybrid: Native stops, session stays alive.
                back = svc.set_engine_mode(sid, 'hybrid')
                self.assertTrue(back['session_applied']['native_stopped'])
                self.assertFalse(back['session_applied']['native_started'])
                self.assertIsNone(svc.session(sid).native_bridge)
                self.assertFalse(svc.session(sid).closed)
                self.assertEqual(svc.session(sid).mission_id, mission_id)
                self.assertEqual(len(svc.session(sid).verified_effects), 1)
                # Hybrid works again in the same session.
                svc.handle_text(sid, 'Abre Chrome')
                self.assertEqual(len(actions), 2)
            finally:
                svc.close()

    def test_duplex_requires_explicit_experimental_ack_and_updates_model_thinking(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                with self.assertRaises(ValueError):
                    svc.set_engine_mode(None, 'native', duplex=True)
                result = svc.set_engine_mode(None, 'native', duplex=True, experimental_ack=True)
                profile = svc.load_profile()
                self.assertEqual(profile['engine']['experience_mode'], 'native')
                self.assertEqual(profile['engine']['mode'], 'duplex_experimental')
                self.assertTrue(profile['engine']['duplex_experimental'])
                self.assertEqual(profile['native_live']['model'], 'gemini-live-duplex-1')
                self.assertEqual(profile['native_live']['thinking_level'], 'medium')
                self.assertTrue(profile['native_live']['duplex_experimental_ack'])
                self.assertEqual(result['profile']['engine']['label'], 'Native Live · Duplex experimental')
                # Back to live-1 restores the native model.
                svc.set_engine_mode(None, 'native')
                profile = svc.load_profile()
                self.assertEqual(profile['engine']['mode'], 'native')
                self.assertEqual(profile['native_live']['model'], 'gemini-live-1')
            finally:
                svc.close()

    def test_update_profile_applies_runtime_privacy_to_same_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                sid = create_attached(svc, events)
                updated = svc.update_profile({'tts': {'silent_mode': True}}, live_session_id=sid)
                self.assertTrue(updated['session_applied']['applied'])
                self.assertTrue(svc.session(sid).profile['tts']['silent_mode'])
                self.assertTrue(svc.load_profile()['tts']['silent_mode'])
            finally:
                svc.close()


class OneTouchRepairTests(unittest.TestCase):
    def test_repair_warms_asr_cleans_inactive_worker_and_reports_required_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = {'warm': 0, 'unload': 0}

            class RepairASR(FakeASR):
                def status(self):
                    return {'available': True, 'worker_active': calls['warm'] > 0}

                def warm(self):
                    calls['warm'] += 1

                def unload_model(self):
                    calls['unload'] += 1
                    return {'unloaded': True}

            asr = RepairASR(final='')
            svc, broker, events, actions, transports, clock = make_native_service(tmp, asr=asr)
            try:
                report = svc.repair_live()
                self.assertTrue(report['ok'])
                self.assertTrue(report['security_preserved']['auto_grant'] is False)
                self.assertTrue(report['security_preserved']['auto_purchase_credits'] is False)
                self.assertTrue(report['security_preserved']['defender_modified'] is False)
                by_check = {a['check']: a for a in report['actions']}
                self.assertEqual(by_check['profile']['result'], 'ok')
                self.assertEqual(by_check['asr_worker']['result'], 'repaired')
                self.assertGreaterEqual(calls['warm'], 1)
                self.assertIn('permissions', by_check)
                self.assertEqual(by_check['permissions']['result'], 'action_required')
                self.assertIn('PERSONAL', by_check['permissions']['detail'])
                self.assertGreaterEqual(report['summary']['repaired'], 1)
                self.assertGreaterEqual(report['summary']['action_required'], 1)
                # No fake green: readiness still reports missing providers/permissions.
                self.assertEqual(report['readiness']['overall'], 'DEGRADED')
                self.assertFalse(report['readiness']['conversation_ready'])
            finally:
                svc.close()

    def test_repair_reconnects_native_in_same_session_with_fake_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                svc.save_profile(native_profile_patch())
                sid = create_attached(svc, events)
                wait_count = 5
                while len(transports) < 1 and wait_count:
                    import time
                    time.sleep(0.01)
                    wait_count -= 1
                self.assertEqual(len(transports), 1)
                transport = transports[0]
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-repair'})
                # Simulate an unexpected native bridge detach while the session is active.
                svc.session(sid).native_bridge = None
                self.assertIsNone(svc.session(sid).native_bridge)
                report = svc.repair_live('c1', live_session_id=sid)
                by_check = {a['check']: a for a in report['actions']}
                self.assertEqual(by_check['native_session']['result'], 'repaired')
                self.assertEqual(len(transports), 2)
                self.assertIsNotNone(svc.session(sid).native_bridge)
                self.assertNotEqual(svc.session(sid).live_session_id, None)
            finally:
                svc.close()


if __name__ == '__main__':
    unittest.main()
