import json
import re
import ssl
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from backend.mobile import widgets
from backend.mobile.gateway import MobileGateway

ROOT = Path(__file__).resolve().parents[3]
LEAK = '/Users/owner/.claude/settings.json sk-live-secret'


def subscription(provider, **extra):
    return {'provider': provider, 'plan': 'Max 5x', 'connection': 'connected', 'reason': LEAK, 'settings_file': LEAK,
            'checked_at': 1_900_000_000.0, 'stale': False, 'token': 'sk-live-secret',
            'windows': [{'label': '5h', 'window_minutes': 300, 'remaining_percent': 62.5, 'resets_at': 1_900_003_600, 'secret': 'x'},
                        {'label': 'x', 'window_minutes': 10080, 'remaining_amount': 1200},
                        {'label': 'bad', 'remaining_percent': 140},
                        {'label': 'bad', 'remaining_percent': float('nan')}], **extra}


class Desktop:
    def __init__(self, **overrides):
        self.calls, self.overrides = [], overrides

    def __call__(self, method, path, body):
        self.calls.append((method, path))
        for prefix, value in self.overrides.items():
            if prefix in path:
                if isinstance(value, Exception):
                    raise value
                return value
        if '/connect/subscriptions' in path:
            return subscription(re.search(r'provider=(\w+)', path)[1])
        if path.endswith('/telegram/status'):
            return {'state': 'configured', 'worker_running': True, 'messages': 'admitted', 'pc_commands': 'not_verified', 'conversation_message': 'private text'}
        if path.endswith('/telegram/desktop/status'):
            return {'app_configured': True, 'account': {'configured': True, 'enabled': True, 'owner_id': 777000, 'grants': {}},
                    'bot': {'configured': True, 'enabled': False, 'public_url': 'https://private.example', 'username': 'private_bot'}, 'qr': {'image': 'AAAA'}}
        raise AssertionError(path)


def board(desktop=None, pending=None, clock=None):
    return widgets.WidgetBoard(desktop or Desktop(), lambda: pending or [], lambda: 'Mi PC', clock or (lambda: 1_900_000_000.0))


class ProjectionTests(unittest.TestCase):
    def test_provider_usage_is_allowlisted_and_does_not_invent_account_balance(self):
        row = {'provider': 'Ollama Cloud', 'requests': 2, 'settled_requests': 1, 'released_requests': 0,
               'estimated_cost_usd': .02, 'held_or_uncertain_usd': .01, 'reported_input_tokens': 100,
               'reported_output_tokens': 25, 'last_request_at_ms': 1_900_000_000_000, 'secret': LEAK}
        raw = {'details': {'inference_budgets': {'provider_usage': {'state': 'available',
            'generated_at_ms': 1_900_000_000_000, 'account_balance': 999,
            'windows': {p: {'providers': [row, {**row, 'provider': LEAK}]} for p in ('day', 'week', 'month')}}}}}
        result = board(Desktop(**{'/axx-api/status': raw})).snapshot('phone')['provider_usage']
        self.assertEqual(result['state'], 'available')
        self.assertIsNone(result['account_balance'])
        self.assertEqual(result['windows']['day']['providers'][0]['estimated_cost_usd'], .02)
        self.assertEqual(len(result['windows']['day']['providers']), 1)
        self.assertNotIn(LEAK, json.dumps(result))
        self.assertEqual(widgets.project_provider_usage({'details': {}})['state'], 'not_configured')
        self.assertEqual(widgets.project_provider_usage(None)['state'], 'unavailable')

    def test_projection_keeps_only_allowlisted_valid_fields(self):
        snapshot = board().snapshot('phone')
        encoded = json.dumps(snapshot)
        for secret in ('sk-live-secret', '/Users/owner', 'private_bot', 'private.example', '777000', 'AAAA'):
            self.assertNotIn(secret, encoded)
        claude = next(a for a in snapshot['agents'] if a['provider'] == 'claude')
        self.assertEqual([w['label'] for w in claude['windows']], ['5 horas', 'Semanal'])
        self.assertEqual(claude['windows'][0]['remaining_percent'], 62.5)
        self.assertEqual(claude['windows'][1]['remaining_amount'], 1200)
        self.assertTrue(claude['available'])
        self.assertEqual(snapshot['telegram'], {'state': 'on', 'account_enabled': True, 'bot_enabled': False, 'worker_running': True, 'messages_admitted': True})
        self.assertNotIn('private text', encoded)
        self.assertEqual(snapshot['widgets_version'], 1)
        self.assertEqual({item['id'] for item in snapshot['catalog']},
                         {'agent:claude', 'agent:codex', 'agent:antigravity', 'agents', 'music', 'telegram', 'approvals', 'pc',
                          'ollama', 'spaces', 'acts', 'assistance'})

    def test_each_provider_has_its_own_colour_and_name(self):
        agents = {a['provider']: a for a in board().snapshot('phone')['agents']}
        self.assertEqual([agents[p]['color'] for p in widgets.PROVIDERS], ['#D97757', '#10A37F', '#4285F4'])
        self.assertEqual(len({a['color'] for a in agents.values()}), 3)
        self.assertEqual(agents['claude']['name'], 'Claude Code')

    def test_unreadable_provider_does_not_hide_the_others_or_invent_a_balance(self):
        desktop = Desktop(**{'provider=codex': RuntimeError('CLI offline')})
        agents = {a['provider']: a for a in board(desktop).snapshot('phone')['agents']}
        self.assertEqual(agents['codex']['windows'], [])
        self.assertFalse(agents['codex']['available'])
        self.assertTrue(agents['codex']['stale'])
        self.assertEqual(agents['codex']['connection'], 'unknown')
        self.assertTrue(agents['claude']['available'])

    def test_failed_refresh_keeps_last_real_balance_labelled_as_older(self):
        now = [1_900_000_000.0]
        desktop = Desktop()
        instance = board(desktop, clock=lambda: now[0])
        instance.snapshot('phone')
        desktop.overrides['provider=claude'] = {'error': {'code': 'X'}}
        now[0] += widgets.CACHE_SECONDS + 1
        claude = next(a for a in instance.snapshot('phone')['agents'] if a['provider'] == 'claude')
        self.assertTrue(claude['stale'])
        self.assertEqual(claude['windows'][0]['remaining_percent'], 62.5)

    def test_unknown_connection_and_bad_plan_are_normalised(self):
        row = widgets.project_agent('claude', subscription('claude', connection='<script>', plan='a<b>'))
        self.assertEqual((row['connection'], row['plan']), ('unknown', None))
        self.assertTrue(widgets.project_agent('claude', {'provider': 'codex'})['stale'])

    def test_telegram_states(self):
        self.assertEqual(widgets.project_telegram({'state': 'unavailable'})['state'], 'unavailable')
        self.assertEqual(widgets.project_telegram({'account': {'configured': True, 'enabled': False}, 'bot': {}})['state'], 'off')
        self.assertEqual(widgets.project_telegram({'account': {'configured': False}, 'bot': {'configured': False}})['state'], 'not_configured')
        self.assertEqual(widgets.project_telegram(None)['state'], 'unavailable')
        self.assertFalse(widgets.project_telegram({'account': {'enabled': True}}, {'worker_running': 'yes', 'messages': 'x'})['worker_running'])
        desktop = Desktop(); board(desktop).snapshot('phone')
        self.assertTrue(any(call[1] == '/axx-api/telegram/desktop/status' for call in desktop.calls))   # the one that carries account and bot

    def test_approvals_count_only_this_device(self):
        pending = [{'device_id': 'phone'}, {'device_id': 'other'}, {'device_id': 'phone'}, 'junk']
        self.assertEqual(board(pending=pending).snapshot('phone')['approvals'], {'pending': 2})

    def test_cache_and_forced_refresh_are_rate_limited(self):
        now = [1_900_000_000.0]
        desktop = Desktop()
        instance = board(desktop, clock=lambda: now[0])
        instance.snapshot('phone')
        first = len(desktop.calls)
        instance.snapshot('phone')
        self.assertEqual(len(desktop.calls), first)
        now[0] += widgets.REFRESH_SECONDS
        instance.snapshot('phone', refresh=True)
        self.assertEqual(len(desktop.calls), first * 2)
        self.assertEqual(sum('refresh=1' in path for _, path in desktop.calls), len(widgets.PROVIDERS) + 1)
        instance.snapshot('phone', refresh=True)
        self.assertEqual(len(desktop.calls), first * 2)


class MediaTests(unittest.TestCase):
    def test_media_states_expire_and_never_carry_more_than_title_app_and_flag(self):
        now = [1_900_000_000.0]
        instance = board(clock=lambda: now[0])
        self.assertEqual(instance.snapshot('phone')['media']['state'], 'unavailable')
        instance.set_media({'title': ' Canción ', 'app': 'Spotify', 'playing': True})
        media = instance.snapshot('phone')['media']
        self.assertEqual((media['state'], media['title'], media['app']), ('playing', 'Canción', 'Spotify'))
        instance.set_media({'title': 'Canción', 'app': 'Spotify', 'playing': False})
        self.assertEqual(instance.snapshot('phone')['media']['state'], 'paused')
        instance.set_media({'playing': False})
        self.assertEqual(instance.snapshot('phone')['media'], {'state': 'idle', 'title': None, 'app': None, 'updated_at': now[0]})
        instance.set_media({'title': 'Secreto', 'app': 'Spotify', 'playing': True, 'hidden': True})
        hidden = instance.snapshot('phone')['media']
        self.assertEqual((hidden['state'], hidden['title'], hidden['app']), ('hidden', None, None))
        self.assertNotIn('Secreto', json.dumps(instance.snapshot('phone')))
        now[0] += widgets.MEDIA_TTL + 1
        self.assertEqual(instance.snapshot('phone')['media']['state'], 'unavailable')

    def test_invalid_media_is_rejected_without_replacing_the_last_state(self):
        instance = board()
        instance.set_media({'title': 'Uno', 'playing': True})
        for bad in ({'title': 'x' * 121, 'playing': True}, {'title': 'x', 'playing': 'yes'}, {'title': 'x'}, {'playing': True, 'path': 'C:/x'},
                    {'title': '\x00', 'playing': True}, [], {'title': 5, 'playing': True}, {'playing': True, 'hidden': 1}):
            with self.assertRaises(ValueError):
                instance.set_media(bad)
        self.assertEqual(instance.snapshot('phone')['media']['title'], 'Uno')


class LyricsTests(unittest.TestCase):
    SYNCED = {'state': 'synced', 'retry_after': 30, 'lines': [{'at': 1.0, 'text': 'Primera'}, {'at': 5.5, 'text': ' Segunda ' + 'x' * 400}, {'at': 4.0, 'text': 'fuera de orden'}]}

    def desktop(self, result=None):
        calls = []

        def call(method, path, body):
            calls.append((method, path, body))
            if path == '/axx-api/media/lyrics':
                return result if result is not None else self.SYNCED
            return Desktop()(method, path, body)
        call.calls = calls
        return call

    MEDIA = {'title': 'Canción', 'artist': 'Artista', 'album': 'Álbum', 'duration': 200, 'position': 10, 'rate': 1, 'advancing': True, 'lyrics': True, 'app': 'Spotify', 'playing': True}

    def test_only_a_playing_track_with_the_notch_switch_on_gets_lines_and_the_position_advances(self):
        now = [1_900_000_000.0]
        call = self.desktop()
        instance = board(call, clock=lambda: now[0])
        self.assertEqual(instance.lyrics('phone')['state'], 'no_media')
        instance.set_media({**self.MEDIA, 'lyrics': False})
        self.assertEqual(instance.lyrics('phone'), {'state': 'disabled'})
        self.assertFalse([c for c in call.calls if c[1] == '/axx-api/media/lyrics'])   # nothing is looked up while the owner's switch is off
        instance.set_media(self.MEDIA)
        now[0] += 4
        result = instance.lyrics('phone')
        self.assertEqual(result['state'], 'synced')
        self.assertEqual(result['position'], 14.0)   # reported position plus the time since it was reported
        self.assertEqual([line['at'] for line in result['lines']], [1.0, 5.5])   # an out-of-order line is dropped
        self.assertLessEqual(len(result['lines'][1]['text']), 160)
        self.assertEqual(call.calls[-1][2], {'title': 'Canción', 'artist': 'Artista', 'album': 'Álbum', 'duration': 200})   # nothing else reaches the lyrics service
        again = instance.lyrics('phone', have=result['track_key'])
        self.assertEqual((again['state'], 'lines' in again), ('same', False))
        self.assertEqual(len([c for c in call.calls if c[1] == '/axx-api/media/lyrics']), 1)   # cached: no second lookup
        instance.set_media({**self.MEDIA, 'playing': False})
        now[0] += 30
        self.assertEqual(instance.lyrics('phone')['position'], 10.0)   # paused: it does not move

    def test_privacy_curtain_missing_artist_and_transient_failures(self):
        now = [1_900_000_000.0]
        instance = board(self.desktop({'state': 'busy', 'retry_after': 9}), clock=lambda: now[0])
        instance.set_media({**self.MEDIA, 'hidden': True})
        self.assertEqual(instance.lyrics('phone'), {'state': 'hidden'})
        self.assertNotIn('Canción', json.dumps(instance.lyrics('phone')))
        instance.set_media({**self.MEDIA, 'artist': None})
        self.assertEqual(instance.lyrics('phone')['state'], 'metadata_required')
        instance.set_media(self.MEDIA)
        self.assertEqual(instance.lyrics('phone')['state'], 'busy')
        calls_before = len(instance._call.calls)
        instance.lyrics('phone')
        self.assertEqual(len(instance._call.calls), calls_before + 1)   # 'busy' is asked again, never cached
        instance._call = self.desktop(None)
        for hostile in ({'state': 'nonsense'}, {'state': 'synced', 'lines': [{'at': -1, 'text': 'x'}, 'x', {'at': 1, 'text': 5}]}):
            instance._lyrics_cache.clear()
            instance._call = self.desktop(hostile)
            self.assertIn(instance.lyrics('phone')['state'], ('unavailable', 'missing'))

    def test_media_input_stays_bounded_and_rejects_unknown_fields(self):
        for bad in ({**LyricsTests.MEDIA, 'duration': 99999}, {**LyricsTests.MEDIA, 'position': -1}, {**LyricsTests.MEDIA, 'rate': 99},
                    {**LyricsTests.MEDIA, 'lyrics': 'yes'}, {**LyricsTests.MEDIA, 'artist': 'x' * 301}, {**LyricsTests.MEDIA, 'path': 'C:/x'}):
            with self.assertRaises(ValueError):
                widgets.checked_media(bad)
        hidden = widgets.checked_media({**LyricsTests.MEDIA, 'hidden': True})
        self.assertEqual((hidden['title'], hidden['artist'], hidden['lyrics'], hidden['position']), (None, None, False, None))
        self.assertEqual(widgets.project_media(widgets.checked_media(LyricsTests.MEDIA), 1.0, 1.0)['title'], 'Canción')
        self.assertNotIn('Artista', json.dumps(widgets.project_media(widgets.checked_media(LyricsTests.MEDIA), 1.0, 1.0)))   # /v1/widgets stays as small as before


class ColourContractTests(unittest.TestCase):
    def test_notch_and_phone_css_mirror_backend_colours(self):
        for relative in ('1.AXX/scripts/notch/notch.css', 'mobile/css/widgets.css'):
            css = (ROOT / relative).read_text(encoding='utf-8').lower()
            for provider, style in widgets.PROVIDER_STYLE.items():
                block = re.search(r'\[data-provider="%s"\][^{]*\{[^}]*\}' % provider, css)
                self.assertIsNotNone(block, f'{relative} lacks a {provider} rule')
                self.assertIn(style['color'].lower(), block[0], f'{relative} {provider} colour drifted')


    def test_android_tiles_and_remote_keys_match_the_board_colours_and_allowlist(self):
        css = (ROOT / 'mobile/css/widgets.css').read_text(encoding='utf-8')
        base = ROOT / 'mobile/android/app/src/main'
        chat = (base / 'java/com/axx/mobile/AxxChatWidget.java').read_text(encoding='utf-8')
        self.assertEqual('#' + re.search(r'static final int ACCENT = 0xFF([0-9A-Fa-f]{6});', chat)[1].upper(),
                         re.search(r'\.widget\[data-kind="chat"\]\{--widget-color:(#[0-9A-Fa-f]{6})\}', css)[1].upper())
        accent = re.search(r'name="axx_key_accent">#FF([0-9A-Fa-f]{6})<', (base / 'res/values/axx_widget_colors.xml').read_text(encoding='utf-8'))[1].upper()
        self.assertEqual('#' + accent, re.search(r'\.widget\[data-kind="touchpad"\]\{--widget-color:(#[0-9A-Fa-f]{6})\}', css)[1].upper())
        # every operation a home-screen key can send must be one the receiver allowlists, and nothing else
        receiver = (base / 'java/com/axx/mobile/AxxRemoteReceiver.java').read_text(encoding='utf-8')
        allowed_keys = set(re.findall(r'"(\w+)"', re.search(r'KEYS = \{([^}]*)\}', receiver)[1]))
        combos = {m[0]: (m[1], m[2]) for m in re.findall(r'\{"([a-z+]+)", "(\w+)", "(\w+)"\}', re.search(r'COMBOS = \{(.*?)\};', receiver, re.S)[1])}
        ops = []
        op_pattern = r'"((?:mv|click|dbl|scroll|key|combo):[\w+]+)"'
        for name in ('AxxTouchpadWidget', 'AxxKeyboardWidget', 'AxxMediaWidget'):
            java = (base / f'java/com/axx/mobile/{name}.java').read_text(encoding='utf-8')
            op_block = re.search(r'String\[\] ops\(\) \{.*?\}', java, re.S)[0]
            ops += re.findall(op_pattern, op_block)
            ids = re.findall(r'R\.id\.(\w+)', re.search(r'int\[\] ids\(\) \{.*?\}', java, re.S)[0])
            self.assertEqual(len(ids), len(re.findall(op_pattern, op_block)), name)
            layout = (base / 'res/layout' / {'AxxTouchpadWidget': 'axx_remote_pad_widget.xml', 'AxxKeyboardWidget': 'axx_remote_keys_widget.xml', 'AxxMediaWidget': 'axx_remote_media_widget.xml'}[name]).read_text(encoding='utf-8')
            for view in ids + re.findall(r'R\.id\.(pad_full|key_type)', java):
                self.assertIn('@+id/' + view + '"', layout, f'{name} binds a view its layout lacks: {view}')
        self.assertTrue(ops)
        for op in ops:
            kind, value = op.split(':')
            if kind == 'key':
                self.assertIn(value, allowed_keys, op)
            if kind == 'combo':
                self.assertIn(value, combos, op)
        self.assertFalse({'Control', 'Alt', 'F4'} & allowed_keys, 'no shortcut-modifier keys are exposed alone on the home screen')
        self.assertNotIn('alt+f4', combos)
        self.assertNotIn('delete', {c.split('+')[-1] for c in combos if c.startswith('ctrl+alt')})
        for combo, (modifier, key) in combos.items():
            self.assertIn(modifier, ('Control', 'Alt', 'Meta'), combo)
        manifest = (base / 'AndroidManifest.xml').read_text(encoding='utf-8')
        for private in ('AxxRemoteReceiver', 'AxxRefreshReceiver'):
            self.assertIn('android:exported="false"', re.search(r'<receiver android:name=".%s"[^>]*>' % private, manifest)[0], private)
        self.assertIn('android:exported="false"', re.search(r'<activity android:name=".AxxQuickInputActivity"[^>]*', manifest, re.S)[0])
        for view in re.findall(r'R\.id\.(chat_\w+)', (base / 'java/com/axx/mobile/AxxChatWidget.java').read_text(encoding='utf-8')):
            self.assertIn('@+id/' + view + '"', (base / 'res/layout/axx_chat_panel_widget.xml').read_text(encoding='utf-8'), view)

    def test_home_screen_layouts_only_use_views_that_remoteviews_can_inflate(self):
        # A launcher inflates widgets with RemoteViews, which refuses any class outside this list (for example a plain <View>),
        # and the widget then shows "Problem loading widget".
        allowed = {'AdapterViewFlipper', 'FrameLayout', 'GridLayout', 'GridView', 'LinearLayout', 'ListView', 'RelativeLayout', 'StackView',
                   'ViewFlipper', 'AnalogClock', 'Button', 'Chronometer', 'ImageButton', 'ImageView', 'ProgressBar', 'TextClock', 'TextView'}
        base = ROOT / 'mobile/android/app/src/main'
        layouts = sorted((base / 'res/layout').glob('axx_*.xml'))
        self.assertGreaterEqual(len(layouts), 5)
        for layout in layouts:
            tags = set(re.findall(r'<([A-Za-z.]+)[\s/>]', layout.read_text(encoding='utf-8')))
            self.assertLessEqual(tags, allowed, f'{layout.name} uses {sorted(tags - allowed)}')
        strings = (base / 'res/values/widget_strings.xml').read_text(encoding='utf-8')
        for provider in sorted((base / 'res/xml').glob('axx_*_widget.xml')):
            text = provider.read_text(encoding='utf-8')
            for ref in re.findall(r'@layout/(\w+)', text):
                self.assertTrue((base / 'res/layout' / f'{ref}.xml').is_file(), f'{provider.name} points to a missing layout {ref}')
            for ref in re.findall(r'@string/(\w+)', text):
                self.assertIn(f'name="{ref}"', strings, f'{provider.name} points to a missing string {ref}')
        manifest = (base / 'AndroidManifest.xml').read_text(encoding='utf-8')
        for name in re.findall(r'<receiver android:name="\.(\w+)"', manifest):
            self.assertTrue((base / f'java/com/axx/mobile/{name}.java').is_file(), f'manifest receiver {name} has no class')
        for name in re.findall(r'android:resource="@xml/(\w+)"', manifest):
            if name.startswith('axx_'):
                self.assertTrue((base / f'res/xml/{name}.xml').is_file(), name)
        for drawable in ('axx_key_bg', 'axx_key_accent_bg'):
            text = (base / f'res/drawable/{drawable}.xml').read_text(encoding='utf-8')
            self.assertIn('state_pressed="true"', text, f'{drawable} shows no pressed feedback')
        for scheme in ('values', 'values-night'):
            colours = (base / f'res/{scheme}/axx_widget_colors.xml').read_text(encoding='utf-8')
            for needed in re.findall(r'@color/(axx_\w+)', ''.join(p.read_text(encoding='utf-8') for p in (base / 'res/drawable').glob('axx_*.xml'))):
                self.assertIn(f'name="{needed}"', colours, f'{scheme} lacks colour {needed}')
        self.assertIn('android.permission.VIBRATE', manifest)

    def test_avatar_widget_names_and_palettes_mirror_the_desktop_and_its_ids_exist(self):
        base = ROOT / 'mobile/android/app/src/main'
        java = (base / 'java/com/axx/mobile/AxxAvatarWidget.java').read_text(encoding='utf-8')
        desktop = (ROOT / '1.AXX/Axx.html').read_text(encoding='utf-8')
        forms = re.findall(r"detail: '([^']+)'", desktop[desktop.index('Axx.FORMS = ['):desktop.index('Axx.PALETTES = [')])
        palettes = re.findall(r"colors: \[([^\]]+)\]", desktop[desktop.index('Axx.PALETTES = ['):desktop.index('Axx.STATE_NAMES')])
        java_forms = re.findall(r'"([^"]+)"', re.search(r'FORMS = \{(.*?)\};', java, re.S)[1])
        java_colors = re.findall(r'\{("#[0-9a-f]{6}", "#[0-9a-f]{6}", "#[0-9a-f]{6}", "#[0-9a-f]{6}")\}', re.search(r'PALETTE_COLORS = \{(.*?)\};', java, re.S)[1])
        self.assertEqual(24, len(forms))
        self.assertEqual(forms, java_forms)
        self.assertEqual([re.sub(r"[' ]", '', row).replace(',', '|') for row in palettes], [re.sub(r'[" ]', '', row).replace(',', '|') for row in java_colors])
        self.assertEqual(9, len(java_colors))
        client = (base / 'java/com/axx/mobile/AxxAvatarClient.java').read_text(encoding='utf-8')
        self.assertIn('FORMS = 24, PALETTES = 9', client)
        # the PC accepts only these finishes and only one setting per request
        registry = (ROOT / 'backend/connect/registry.py').read_text(encoding='utf-8')
        self.assertIn("string(enum=['obsidian', 'prism', 'smoke'])", registry)
        self.assertEqual(['obsidian', 'prism', 'smoke'], re.findall(r'"(\w+)"', re.search(r'FINISHES = \{([^}]*)\}', client)[1]))
        stills = base / 'assets/avatar-forms'
        for form in range(24):
            for palette in range(9):
                for finish in ('obsidian', 'prism', 'smoke'):
                    still = stills / f'f{form}-p{palette}-{finish}.webp'
                    self.assertTrue(still.is_file() and still.read_bytes()[8:12] == b'WEBP', still.name)
        layout = (base / 'res/layout/axx_avatar_widget.xml').read_text(encoding='utf-8')
        for view in set(re.findall(r'R\.id\.(avatar_\w+)', java)):
            self.assertIn('@+id/' + view + '"', layout, view)
        status = (base / 'java/com/axx/mobile/AxxStatusWidget.java').read_text(encoding='utf-8')
        agents_layout = (base / 'res/layout/axx_agents_widget.xml').read_text(encoding='utf-8')
        for view in set(re.findall(r'R\.id\.(axx_agents_\w+)', status)):
            self.assertIn('@+id/' + view + '"', agents_layout, view)

    def test_forma_widget_picks_any_of_the_24_forms_directly_with_validated_absolute_steps(self):
        base = ROOT / 'mobile/android/app/src/main'
        service = (base / 'java/com/axx/mobile/AxxAvatarGridService.java').read_text(encoding='utf-8')
        self.assertIn('"form=" + position', service)
        self.assertIn('getCount() { return AxxAvatarClient.FORMS; }', service)
        client = (base / 'java/com/axx/mobile/AxxAvatarClient.java').read_text(encoding='utf-8')
        self.assertIn('static boolean validStep', client)
        receiver = (base / 'java/com/axx/mobile/AxxRefreshReceiver.java').read_text(encoding='utf-8')
        self.assertIn('AxxAvatarClient.validStep(step)', receiver)   # the receiver never forwards an unvalidated step
        widget = (base / 'java/com/axx/mobile/AxxAvatarWidget.java').read_text(encoding='utf-8')
        self.assertIn('setPendingIntentTemplate(R.id.avatar_grid', widget)
        self.assertIn('FLAG_MUTABLE', widget)   # the fill-in carries only the step; the component stays fixed
        layout = (base / 'res/layout/axx_avatar_widget.xml').read_text(encoding='utf-8')
        self.assertIn('<GridView android:id="@+id/avatar_grid"', layout)
        self.assertEqual(9, len(re.findall(r'@\+id/avatar_pal_\d"', layout)))

    def test_media_widget_only_sends_the_six_media_keys_and_the_pc_accepts_exactly_those(self):
        base = ROOT / 'mobile/android/app/src/main'
        media = (base / 'java/com/axx/mobile/AxxMediaWidget.java').read_text(encoding='utf-8')
        keys = set(re.findall(r'"key:(\w+)"', media))
        self.assertEqual({'MediaPrevious', 'MediaPlayPause', 'MediaNext', 'VolumeDown', 'VolumeMute', 'VolumeUp'}, keys)
        control = (ROOT / 'backend/mobile/control.py').read_text(encoding='utf-8')
        native = (ROOT / 'backend/mobile/windows_input.py').read_text(encoding='utf-8')
        for key in ('MediaPlayPause', 'MediaNext', 'MediaPrevious', 'VolumeUp', 'VolumeDown', 'VolumeMute'):
            self.assertIn(f"'{key}'", control)
            self.assertIn(f"'{key}':0x", native.replace(' ', ''))
        for forbidden in ('MediaStop', 'LaunchApp', 'Sleep', 'Power', 'BrowserBack'):
            self.assertNotIn(forbidden, control)

    def test_lyrics_widget_is_opt_in_private_and_never_wakes_the_device_to_repaint(self):
        base = ROOT / 'mobile/android/app/src/main'
        widget = (base / 'java/com/axx/mobile/AxxLyricsWidget.java').read_text(encoding='utf-8')
        self.assertIn('getBoolean(ENABLED, false)', widget)   # off until the owner turns it on
        self.assertIn('AxxLyricsStore.clear(context)', widget)   # turning it off deletes the held lyric
        store = (base / 'java/com/axx/mobile/AxxLyricsStore.java').read_text(encoding='utf-8')
        self.assertIn('MAX_TEXT = 160', store)
        self.assertIn('Unknown lyrics state', store)
        receiver = (base / 'java/com/axx/mobile/AxxRefreshReceiver.java').read_text(encoding='utf-8')
        chain = receiver[receiver.index('static void scheduleLyrics'):receiver.index('static int dynamicWidgets')]
        self.assertIn('AlarmManager.ELAPSED_REALTIME,', chain)   # not the _WAKEUP variant
        self.assertNotIn('WAKEUP', chain)
        self.assertNotIn('setExact', chain)
        self.assertIn('isInteractive()', chain)   # the chain sleeps with the screen
        self.assertIn('lyrics_tick', receiver)
        agents = (base / 'java/com/axx/mobile/AxxAgentsWidget.java').read_text(encoding='utf-8')
        self.assertIn('AxxLyricsStore.clear(context)', agents)   # forgetting the PC removes the lyric
        manifest = (base / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('android:exported="false"', re.search(r'<receiver android:name=".AxxLyricsWidget"[^>]*>', manifest)[0])
        plugin = (base / 'java/com/axx/mobile/AxxTransportPlugin.java').read_text(encoding='utf-8')
        self.assertIn('void setLyricsEnabled', plugin)
        self.assertIn('AxxLyricsWidget.class', plugin)

    def test_lyrics_widget_has_no_style_control_and_follows_the_look_chosen_in_the_app(self):
        base = ROOT / 'mobile/android/app/src/main'
        widget = (base / 'java/com/axx/mobile/AxxLyricsWidget.java').read_text(encoding='utf-8')
        self.assertFalse((base / 'res/layout/axx_lyrics_widget.xml').exists())   # image only: the style is changed from the app
        self.assertNotIn('lyrics-style', widget)
        plugin = (base / 'java/com/axx/mobile/AxxTransportPlugin.java').read_text(encoding='utf-8')
        self.assertNotIn('lyrics-style', plugin)
        self.assertIn('"lyricsLook"', plugin)
        self.assertIn('AxxLyricsWidget.enabled(getContext())', plugin)   # a look is only stored while the owner has the lyrics on
        store = (base / 'java/com/axx/mobile/AxxLyricsStore.java').read_text(encoding='utf-8')
        self.assertIn('sanitizeLook', store)
        self.assertIn('#[0-9a-fA-F]{6}', store)   # colours are validated, never trusted
        styles = re.findall(r'"([a-z-]+)"', re.search(r'LOOK_STYLES = \{(.*?)\}', store, re.S)[1])
        engine = (ROOT / 'mobile/js/lyric-motion.js').read_text(encoding='utf-8')
        for style in styles:
            self.assertTrue(style == 'adaptive' or re.search(r"'?%s'?:\s*\{[^}]*label" % re.escape(style), engine), style)   # native allows exactly the engine's styles

    def test_periodic_refresh_is_armed_by_every_dynamic_widget_and_survives_reboot_privately(self):
        base = ROOT / 'mobile/android/app/src/main'
        manifest = (base / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('android.permission.RECEIVE_BOOT_COMPLETED', manifest)
        receiver = re.search(r'<receiver android:name=".AxxRefreshReceiver".*?</receiver>', manifest, re.S)[0]
        self.assertIn('android:exported="false"', receiver)
        self.assertEqual({'android.intent.action.BOOT_COMPLETED', 'android.intent.action.MY_PACKAGE_REPLACED'}, set(re.findall(r'<action android:name="([^"]+)"', receiver)))
        for name in ('AxxAvatarWidget', 'AxxStatusWidget', 'AxxTelegramWidget', 'AxxMediaWidget'):
            self.assertIn('android:exported="false"', re.search(r'<receiver android:name=".%s"[^>]*>' % name, manifest)[0], name)
        service = re.search(r'<service android:name=".AxxAvatarGridService"[^>]*>', manifest)[0]
        self.assertIn('android:exported="false"', service)
        self.assertIn('android.permission.BIND_REMOTEVIEWS', service)   # only the system can bind the picker's adapter
        for name in ('AxxAgentsWidget', 'AxxChatWidget', 'AxxAvatarWidget', 'AxxStatusWidget', 'AxxTelegramWidget', 'AxxMediaWidget'):
            java = (base / f'java/com/axx/mobile/{name}.java').read_text(encoding='utf-8')
            self.assertIn('AxxRefreshReceiver.schedule(context', java, name)
            self.assertIn('onEnabled', java, name)
            self.assertIn('onDisabled', java, name)
        refresh = (base / 'java/com/axx/mobile/AxxRefreshReceiver.java').read_text(encoding='utf-8')
        self.assertIn('TICK_MS = 10L * 60_000L', refresh)
        self.assertIn('setAndAllowWhileIdle', refresh)   # inexact: needs no exact-alarm permission
        self.assertNotIn('setExact', refresh)
        agents = (base / 'java/com/axx/mobile/AxxAgentsWidget.java').read_text(encoding='utf-8')
        self.assertIn('STALE_MS = 20L * 60_000L', agents)   # two missed ticks mean the data is shown as older

    def test_widget_look_is_a_closed_preference_applied_to_every_widget_surface(self):
        base = ROOT / 'mobile/android/app/src/main'
        theme = (base / 'java/com/axx/mobile/AxxWidgetTheme.java').read_text(encoding='utf-8')
        self.assertEqual({'auto', 'light', 'dark'}, set(re.findall(r'(?:AUTO|LIGHT|DARK) = "(\w+)"', theme)))
        for name in ('axx_widget_bg_light', 'axx_widget_bg_dark', 'axx_key_bg_light', 'axx_key_bg_dark'):
            self.assertTrue((base / f'res/drawable/{name}.xml').is_file(), name)
        for layout in ('axx_remote_pad_widget', 'axx_remote_keys_widget', 'axx_chat_panel_widget', 'axx_avatar_widget'):
            self.assertIn('@+id/axx_root"', (base / f'res/layout/{layout}.xml').read_text(encoding='utf-8'), layout)
        for name in ('AxxRemoteWidget', 'AxxChatWidget', 'AxxAvatarWidget'):
            self.assertIn('AxxWidgetTheme.style(', (base / f'java/com/axx/mobile/{name}.java').read_text(encoding='utf-8'), name)
        for name in ('AxxAgentsWidget', 'AxxStatusWidget', 'AxxChatWidget', 'AxxAvatarWidget'):
            java = (base / f'java/com/axx/mobile/{name}.java').read_text(encoding='utf-8')
            self.assertIn('AxxWidgetTheme.dark(context)', java, name)
            self.assertNotIn('UI_MODE_NIGHT_YES;', java, name)   # no widget decides the look on its own
        plugin = (base / 'java/com/axx/mobile/AxxTransportPlugin.java').read_text(encoding='utf-8')
        self.assertIn('void setWidgetTheme', plugin)
        self.assertIn('void getWidgetTheme', plugin)

    def test_agent_widget_never_paints_a_restarted_window_as_current(self):
        java = (ROOT / 'mobile/android/app/src/main/java/com/axx/mobile/AxxAgentsWidget.java').read_text(encoding='utf-8')
        self.assertIn('"resets_at"', java)
        self.assertIn('static boolean finished(', java)
        self.assertIn('/v1/widgets?refresh=1', java)   # the PC re-reads the clients (it rate-limits this to every 15 s)
        self.assertIn('Reiniciada, sin dato', java)

    def test_android_widget_mirrors_backend_colours_and_providers(self):
        java = (ROOT / 'mobile/android/app/src/main/java/com/axx/mobile/AxxAgentsWidget.java').read_text(encoding='utf-8')
        colours = re.search(r'COLORS = \{([^}]*)\}', java)[1]
        self.assertEqual([c.strip().upper().replace('0XFF', '#') for c in colours.split(',')],
                         [widgets.PROVIDER_STYLE[p]['color'].upper() for p in widgets.PROVIDERS])
        providers = re.search(r'PROVIDERS = \{([^}]*)\}', java)[1]
        self.assertEqual(re.findall(r'"(\w+)"', providers), list(widgets.PROVIDERS))
        names = re.search(r'NAMES = \{([^}]*)\}', java)[1]
        self.assertEqual(re.findall(r'"([^"]+)"', names), [widgets.PROVIDER_STYLE[p]['name'] for p in widgets.PROVIDERS])


class RouteTests(unittest.TestCase):
    def test_desktop_media_route_validates_and_feeds_the_board(self):
        from backend.mobile.http_api import MobileHTTP
        with tempfile.TemporaryDirectory() as tmp:
            gateway = MobileGateway(Path(tmp) / 'state.db', tmp, Desktop())
            try:
                sent = []

                class Handler:
                    server = type('S', (), {'mobile': gateway})()
                    path = '/axx-api/mobile/media'

                    def _send_json(self, status, data):
                        sent.append((status, data))
                http = MobileHTTP(Handler())
                self.assertTrue(http.post('/axx-api/mobile/media', {'title': 'Pista', 'app': 'Spotify', 'playing': True}))
                self.assertEqual(sent, [(200, {'updated': True})])
                self.assertEqual(gateway.widgets.snapshot('phone')['media']['title'], 'Pista')
                with self.assertRaises(ValueError):
                    http.post('/axx-api/mobile/media', {'playing': True, 'file': 'C:/secret'})
            finally:
                gateway.close()

    def test_route_requires_a_paired_device_and_rejects_unknown_parameters(self):
        with tempfile.TemporaryDirectory() as tmp:
            gateway = MobileGateway(Path(tmp) / 'state.db', tmp, Desktop(), host_resolver=lambda: '127.0.0.1')
            try:
                info = gateway.start()
                device = gateway.store.consume_pairing(info['pairing_code'], 'Phone')
                context = ssl.create_default_context(cafile=str(gateway._identity[0]))

                def get(path, token=None):
                    request = urllib.request.Request(info['endpoint'] + path, headers={'Authorization': 'Bearer ' + token} if token else {})
                    with urllib.request.urlopen(request, context=context, timeout=10) as response:
                        return json.load(response)
                for token in (None, 'forged'):
                    with self.assertRaises(urllib.error.HTTPError) as denied:
                        get('/v1/widgets', token)
                    self.assertEqual(denied.exception.code, 403)
                    denied.exception.close()
                data = get('/v1/widgets', device['credential'])['data']
                self.assertEqual([a['provider'] for a in data['agents']], list(widgets.PROVIDERS))
                self.assertEqual(data['approvals'], {'pending': 0})
                self.assertTrue(get('/v1/widgets?refresh=1', device['credential'])['ok'])
                with self.assertRaises(urllib.error.HTTPError) as bad:
                    get('/v1/widgets?provider=claude', device['credential'])
                self.assertEqual(bad.exception.code, 400)
                bad.exception.close()
                self.assertTrue(get('/v1/snapshot', device['credential'])['data']['capabilities']['widgets'])
                self.assertTrue(get('/v1/snapshot', device['credential'])['data']['capabilities']['lyrics'])
                for token in (None, 'forged'):
                    with self.assertRaises(urllib.error.HTTPError) as denied:
                        get('/v1/lyrics', token)
                    self.assertEqual(denied.exception.code, 403)
                    denied.exception.close()
                self.assertEqual(get('/v1/lyrics', device['credential'])['data'], {'state': 'no_media'})
                for bad_query in ('?have=zz', '?have=0123456789abcdeg', '?x=1', '?have=0123456789abcdef&have=0123456789abcdef'):
                    with self.assertRaises(urllib.error.HTTPError) as bad:
                        get('/v1/lyrics' + bad_query, device['credential'])
                    self.assertEqual(bad.exception.code, 400)
                    bad.exception.close()
                gateway.widgets.set_media({**LyricsTests.MEDIA, 'hidden': True})
                self.assertEqual(get('/v1/lyrics', device['credential'])['data'], {'state': 'hidden'})
            finally:
                gateway.close()


if __name__ == '__main__':
    unittest.main()
