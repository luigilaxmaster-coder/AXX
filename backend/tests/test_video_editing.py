"""Real local media encoding in an isolated workspace, not AXX feature acceptance."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
import wave

from backend.actions.executor import ActionExecutor
from backend.agents.creative_studio import CreativeStudioService, PermissionGuardError
from backend.commands import ApprovalRequired, CommandService


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Existing local FFmpeg installation required')
class VideoEditingTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.service = CreativeStudioService(root / 'workspace')
        self.addCleanup(self.service.artifacts.close)
        self.executor = ActionExecutor(root / 'state.db', self.service.workspace_root)
        self.addCleanup(self.executor.close)
        self.executor.creative_studio = self.service
        self.commands = CommandService(self.executor)
        self.addCleanup(self.commands.close)
        self.paths = []
        for index, color in enumerate(('red', 'blue')):
            path = self.service.workspace_root / f'codec-fixture-{index}.mp4'
            subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-nostdin', '-f', 'lavfi',
                '-i', f'color=c={color}:s=64x64:r=24:d=1', '-c:v', 'libx264', '-threads', '1', str(path)],
                stdin=subprocess.DEVNULL, check=True, capture_output=True, timeout=15,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self.paths.append(path)
        self.audio = self.service.workspace_root / 'owned-codec-fixture.wav'
        with wave.open(str(self.audio), 'wb') as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(48000)
            output.writeframes(b'\0\0' * 48000)

    def parameters(self):
        return {'clips': [{'path': str(path), 'start': .1, 'duration': .4} for path in self.paths],
                'narration_path': str(self.audio), 'width': 64, 'height': 64, 'fps': 24}

    def test_approved_edit_encodes_actual_clips_audio_and_idempotent_hash_receipt(self):
        hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in [*self.paths, self.audio]}
        prepared = self.commands.prepare('axx.creative.execute', {'action': 'video_edit', 'parameters': self.parameters()}, operation_id='owned-video-edit')
        self.assertTrue(prepared['requires_approval'])
        with self.assertRaises(ApprovalRequired):
            self.commands.execute('owned-video-edit')
        result = self.commands.execute('owned-video-edit', approved=True)
        self.assertEqual(result['state'], 'succeeded', result)
        self.assertTrue(result['postconditions_passed'])
        edited = result['output']['result']
        artifact = edited['artifact']
        self.assertTrue(self.service.artifacts.verify(artifact['artifact_id'])['verified'])
        self.assertEqual(artifact['sha256'], hashlib.sha256(Path(artifact['path']).read_bytes()).hexdigest())
        self.assertTrue(edited['readback']['verified'])
        self.assertTrue(any(s['codec_type'] == 'audio' for s in edited['readback']['streams']))
        self.assertAlmostEqual(float(edited['readback']['format']['duration']), .8, delta=.15)
        self.assertEqual(edited['route']['paid'], False)
        replay = self.commands.execute('owned-video-edit', approved=True)
        self.assertTrue(replay['replayed'])
        self.assertEqual(len(self.service.artifacts.list_artifacts()), 1)
        self.assertEqual(hashes, {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in [*self.paths, self.audio]})

    def test_path_escape_and_invalid_timeline_fail_without_creating_output(self):
        bad = self.parameters()
        bad['clips'][0]['path'] = str(Path(__file__).resolve())
        with self.assertRaises((PermissionError, ValueError)):
            self.service.video_edit(**bad, approved=True)
        bad = self.parameters(); bad['clips'][0]['duration'] = float('nan')
        with self.assertRaises(ValueError):
            self.service.video_edit(**bad, approved=True)
        bad = self.parameters(); bad['clips'][0]['start'] = 10
        with self.assertRaises(ValueError):
            self.service.video_edit(**bad, approved=True)
        self.assertEqual(self.service.artifacts.list_artifacts(), [])

    def test_no_approval_paid_route_or_cancel_never_creates_final_artifact(self):
        with self.assertRaises(PermissionGuardError):
            self.service.video_edit(**self.parameters())
        with self.assertRaises(ValueError):
            self.service.video_edit(**self.parameters(), approved=True, allow_paid=True)
        cancelled = threading.Event(); cancelled.set()
        with self.assertRaisesRegex(ValueError, 'cancelled'):
            self.service.video_edit(**self.parameters(), approved=True, cancelled=cancelled)
        self.assertEqual(self.service.artifacts.list_artifacts(), [])
