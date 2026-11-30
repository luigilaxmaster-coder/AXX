import io
import json
import unittest
import urllib.error
import urllib.request

from backend import media_lyrics as lyrics

META = {'title': 'Midnight Synthwave', 'artist': 'AXX Radio', 'album': 'Neon', 'duration': 210}
RECORD = {'id': 7, 'trackName': 'midnight  synthwave', 'artistName': 'Axx Radio', 'duration': 211.2,
          'syncedLyrics': '[offset:+500]\n[00:10.00] Primera\n[00:20.50][01:00.5] Segunda\nsin tiempo\n[99:99] mala', 'plainLyrics': 'Primera\nSegunda'}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def http_error(code, retry_after=None):
    headers = {'Retry-After': retry_after} if retry_after else {}
    return urllib.error.HTTPError('https://lrclib.net', code, 'x', headers, io.BytesIO(b''))


class ParseTests(unittest.TestCase):
    def test_lrc_offsets_repeated_tags_ordering_and_limits(self):
        lines = lyrics.parse_lrc(RECORD['syncedLyrics'])
        self.assertEqual([(l['at'], l['text']) for l in lines], [(10.5, 'Primera'), (21.0, 'Segunda'), (61.0, 'Segunda')])
        self.assertEqual(lyrics.parse_lrc('[00:05]a\n[00:01]b')[0]['text'], 'b')
        self.assertEqual(lyrics.parse_lrc(None), [])
        self.assertEqual(lyrics.parse_lrc('x' * 180001), [])
        self.assertEqual(len(lyrics.parse_lrc('\n'.join('[00:%02d]l' % (i % 60) for i in range(9000)))), 4000)

    def test_signature_rejects_unknown_keys_controls_and_bad_durations(self):
        self.assertEqual(lyrics.signature({'title': ' A ', 'duration': 12.345})['duration'], 12.35)
        for bad in ([], {'title': 'a', 'path': 'C:/x'}, {'title': 'a' + chr(0)}, {'title': 'x' * 301}, {'duration': -1}, {'duration': 3601},
                    {'duration': float('nan')}, {'duration': True}, {'artist': 5}):
            with self.assertRaises(ValueError):
                lyrics.signature(bad)

    def test_projection_refuses_other_recordings_instead_of_showing_a_wrong_lyric(self):
        meta = lyrics.signature(META)
        synced = lyrics.project(RECORD, meta)
        self.assertEqual((synced['state'], synced['record_id'], synced['plain']), ('synced', 7, ''))
        self.assertEqual(lyrics.project({**RECORD, 'artistName': 'Otro'}, meta)['state'], 'missing')
        self.assertEqual(lyrics.project({**RECORD, 'trackName': 'Otra'}, meta)['state'], 'missing')
        self.assertEqual(lyrics.project({**RECORD, 'duration': 300}, meta)['state'], 'missing')
        self.assertEqual(lyrics.project({**RECORD, 'syncedLyrics': None}, meta)['state'], 'plain')
        self.assertEqual(lyrics.project({**RECORD, 'syncedLyrics': None, 'plainLyrics': ''}, meta)['state'], 'missing')
        self.assertEqual(lyrics.project({**RECORD, 'instrumental': True}, meta)['state'], 'instrumental')
        with self.assertRaises(ValueError):
            lyrics.project([], meta)

    def test_redirects_are_never_followed(self):
        handler = lyrics.NoRedirect()
        self.assertIsNone(handler.redirect_request(urllib.request.Request('https://lrclib.net'), None, 302, 'x', {}, 'http://169.254.169.254/'))


class ServiceTests(unittest.TestCase):
    def service(self, outcome):
        self.clock, self.calls = Clock(), []

        def fetch(metadata):
            self.calls.append(metadata)
            value = outcome() if callable(outcome) else outcome
            if isinstance(value, Exception):
                raise value
            return value
        return lyrics.LyricsService(fetch, self.clock)

    def test_hit_is_cached_and_cache_does_not_share_mutable_state(self):
        service = self.service(RECORD)
        first = service.lookup(META)
        first['lines'].clear()
        second = service.lookup(META)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(second['lines']), 3)
        self.assertEqual(second['source'], 'LRCLIB')
        self.clock.now += 21600 + 1
        service.lookup(META)
        self.assertEqual(len(self.calls), 2)

    def test_missing_artist_or_title_makes_no_network_call(self):
        service = self.service(RECORD)
        self.assertEqual(service.lookup({'title': 'Solo título'})['state'], 'metadata_required')
        self.assertEqual(service.lookup({'artist': 'Solo artista'})['state'], 'metadata_required')
        self.assertEqual(self.calls, [])

    def test_404_is_a_short_lived_missing_not_an_error(self):
        service = self.service(http_error(404))
        self.assertEqual(service.lookup(META)['state'], 'missing')
        service.lookup(META)
        self.assertEqual(len(self.calls), 1)

    def test_server_errors_start_a_bounded_cooldown_honouring_retry_after(self):
        service = self.service(http_error(429, '120'))
        result = service.lookup(META)
        self.assertEqual((result['state'], result['retry_after']), ('unavailable', 120))
        other = dict(META, title='Otra', artist='Otro')
        busy = service.lookup(other)
        self.assertEqual(busy['state'], 'busy')
        self.assertTrue(2 <= busy['retry_after'] <= 300)
        self.assertEqual(len(self.calls), 1)
        self.clock.now += 121
        service.lookup(other)
        self.assertEqual(len(self.calls), 2)
        capped = self.service(http_error(503, '999999')).lookup(META)
        self.assertEqual(capped['retry_after'], 3600)

    def test_network_garbage_and_oversize_degrade_to_unavailable(self):
        for failure in (OSError('offline'), ValueError('Unexpected lyrics content type'), UnicodeError('x')):
            self.assertEqual(self.service(failure).lookup(META)['state'], 'unavailable')
        self.assertEqual(self.service([]).lookup(META)['state'], 'unavailable')

    def test_requests_are_spaced(self):
        service = self.service(RECORD)
        service.lookup(META)
        self.assertEqual(service.lookup(dict(META, title='B', artist='C'))['state'], 'busy')
        self.clock.now += 1.1
        self.assertNotEqual(service.lookup(dict(META, title='B', artist='C')).get('state'), 'busy')

    def test_cache_is_bounded(self):
        service = self.service(http_error(404))
        for index in range(80):
            self.clock.now += 2
            service.lookup(dict(META, title=f'Canción {index}'))
        self.assertLessEqual(len(service._cache), 64)

    def test_request_url_is_fixed_to_lrclib_and_encodes_metadata(self):
        captured = {}

        class Response:
            headers = type('H', (), {'get_content_type': lambda self: 'application/json'})()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                return json.dumps(RECORD).encode()

        class Opener:
            def open(self, request, timeout):
                captured['url'], captured['timeout'] = request.full_url, timeout
                return Response()
        original = urllib.request.build_opener
        urllib.request.build_opener = lambda *handlers: Opener()
        try:
            lyrics.LyricsService._request(lyrics.signature({'title': 'A&B=C', 'artist': 'Ñandú', 'album': '', 'duration': 12}))
        finally:
            urllib.request.build_opener = original
        self.assertTrue(captured['url'].startswith('https://lrclib.net/api/get?'))
        self.assertIn('track_name=A%26B%3DC', captured['url'])
        self.assertNotIn('album_name', captured['url'])
        self.assertEqual(captured['timeout'], 10)


if __name__ == '__main__':
    unittest.main()
