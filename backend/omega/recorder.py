"""Evidence Recorder reusing AXX ScreenRecordingService, native_capture, and ffmpeg for highlights."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import time

from backend.actions.native_capture import capture_region_image
from backend.screen_recording import ScreenRecordingService, desktop_bounds


def _primary_monitor_region() -> dict:
    """Select an even-dimensioned primary monitor region clamped to desktop bounds (1920x1080 or host monitor)."""
    bx, by, bw, bh = desktop_bounds()
    # Default to primary screen starting at (0, 0) up to 1920x1080, bounded by actual physical desktop.
    import ctypes
    user = ctypes.WinDLL('user32', use_last_error=True)
    try:
        user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    pw = int(user.GetSystemMetrics(0)) or bw
    ph = int(user.GetSystemMetrics(1)) or bh
    x = max(bx, 0)
    y = max(by, 0)
    w = min(pw, bx + bw - x, 1920)
    h = min(ph, by + bh - y, 1080)
    w -= w % 2
    h -= h % 2
    return {'x': x, 'y': y, 'width': max(640, w), 'height': max(480, h)}


class OmegaEvidenceRecorder:
    """Synchronized full-desktop MP4 recording + milestone screenshots + unedited highlight reel."""

    def __init__(self, run_dir: Path, telemetry, *, enabled: bool = True, fps: int = 30):
        self.run_dir = Path(run_dir).resolve()
        self.telemetry = telemetry
        self.enabled = bool(enabled and os.name == 'nt')
        self.fps = fps
        self.region = _primary_monitor_region() if os.name == 'nt' else {'x': 0, 'y': 0, 'width': 1280, 'height': 720}
        self.service = ScreenRecordingService(self.run_dir / '_rec_tmp') if self.enabled else None
        self.recording_id = ''
        self.full_video_path = self.run_dir / 'full-recording.mp4'
        self.highlight_path = self.run_dir / 'highlight.mp4'
        self.screenshots: list[dict] = []
        self.clips: list[dict] = []
        self.recording_error: str | None = None

    def start(self) -> dict:
        if not self.enabled or self.service is None:
            return {'enabled': False, 'status': 'disabled'}
        try:
            started = self.service.start({
                'region': self.region,
                'fps': self.fps,
                'quality': 'balanced',
                'countdown': 0,
                'maxMinutes': 15,
            })
            self.recording_id = started['id']
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                st = self.service.status()
                if st.get('state') == 'running':
                    self.telemetry.mark_recording_started()
                    return {'enabled': True, 'status': 'running', 'region': self.region, 'fps': self.fps, 'id': self.recording_id}
                if st.get('state') == 'error':
                    self.recording_error = st.get('error')
                    return {'enabled': True, 'status': 'error', 'error': self.recording_error}
                time.sleep(0.05)
            self.recording_error = 'timeout_starting_screen_recorder'
            return {'enabled': True, 'status': 'error', 'error': self.recording_error}
        except Exception as exc:
            self.recording_error = str(exc)
            return {'enabled': True, 'status': 'error', 'error': self.recording_error}

    def snap(self, name: str, *, act_id: str = 'AXX') -> str | None:
        if os.name != 'nt':
            return None
        try:
            out = self.run_dir / 'screenshots' / f'{len(self.screenshots) + 1:02d}_{name}.png'
            img, _ = capture_region_image(self.region['x'], self.region['y'], self.region['width'], self.region['height'])
            img.save(out, format='PNG')
            self.screenshots.append({
                'file': out.name,
                'path': str(out),
                'act_id': act_id,
                'video_offset_ms': self.telemetry.video_offset_ms(),
            })
            return str(out)
        except Exception as exc:
            self.telemetry.log_execution(
                act_id=act_id,
                event_type='screenshot.failed',
                execution_status='failed',
                verification_status='NOT_VERIFIED',
                details={'name': name, 'error': str(exc)},
            )
            return None

    def stop_and_finalize(self) -> dict:
        if not self.enabled or self.service is None:
            return {'recorded': False, 'reason': 'disabled'}
        status = {}
        try:
            if self.recording_id:
                try:
                    self.service.control(self.recording_id, 'stop')
                except ValueError:
                    pass
                deadline = time.monotonic() + 20.0
                while time.monotonic() < deadline:
                    status = self.service.status()
                    if status.get('state') in ('finished', 'error', 'ready'):
                        break
                    time.sleep(0.1)
        finally:
            self.service.close()

        status = self.service.status()
        raw_path = Path(status.get('path') or '')
        if status.get('state') != 'finished' or not raw_path.is_file():
            self.recording_error = status.get('error') or 'recording_did_not_finish'
            return {'recorded': False, 'error': self.recording_error, 'status': status}

        shutil.move(str(raw_path), str(self.full_video_path))
        shutil.rmtree(self.run_dir / '_rec_tmp', ignore_errors=True)
        ffmpeg = shutil.which('ffmpeg')
        duration_sec = 0.0
        try:
            import av
            with av.open(str(self.full_video_path)) as container:
                v = next((s for s in container.streams if s.type == 'video'), None)
                if v and v.duration and v.time_base:
                    duration_sec = float(v.duration * v.time_base)
                elif container.duration:
                    duration_sec = float(container.duration) / 1_000_000.0
        except Exception:
            duration_sec = float(status.get('elapsedMs', 0)) / 1000.0

        # Extract real key chapter clips & build highlight reel using ffmpeg (no fabricated frames).
        if ffmpeg and duration_sec > 0.5 and self.telemetry.chapters:
            self._build_clips_and_highlight(ffmpeg, duration_sec)
        elif self.full_video_path.is_file():
            shutil.copy2(self.full_video_path, self.highlight_path)

        return {
            'recorded': True,
            'full_recording': str(self.full_video_path),
            'full_bytes': self.full_video_path.stat().st_size,
            'duration_sec': round(duration_sec, 2),
            'frames': int(status.get('frames', 0)),
            'highlight': str(self.highlight_path) if self.highlight_path.is_file() else None,
            'clips': self.clips,
            'screenshots': self.screenshots,
        }

    def _build_clips_and_highlight(self, ffmpeg: str, total_dur: float) -> None:
        clips_dir = self.run_dir / 'clips'
        concat_entries = []
        chapters = self.telemetry.chapters
        for idx, chap in enumerate(chapters):
            start_s = max(0.0, chap['offset_ms'] / 1000.0)
            next_s = (chapters[idx + 1]['offset_ms'] / 1000.0) if idx + 1 < len(chapters) else total_dur
            clip_dur = min(3.5, max(1.0, next_s - start_s))
            if start_s + 0.5 >= total_dur:
                continue
            clip_path = clips_dir / f'{idx + 1:02d}_{chap["act_id"]}.mp4'
            proc = subprocess.run(
                [
                    ffmpeg, '-y', '-loglevel', 'error',
                    '-ss', f'{start_s:.2f}', '-i', str(self.full_video_path),
                    '-t', f'{clip_dur:.2f}', '-c', 'copy', '-avoid_negative_ts', 'make_zero',
                    str(clip_path),
                ],
                capture_output=True, text=True, timeout=30,
            )
            if proc.returncode == 0 and clip_path.is_file() and clip_path.stat().st_size > 1000:
                self.clips.append({'title': chap['title'], 'act_id': chap['act_id'], 'path': str(clip_path), 'start_s': round(start_s, 2)})
                concat_entries.append(f"file '{clip_path.as_posix()}'")
        if concat_entries:
            list_file = clips_dir / 'concat.txt'
            list_file.write_text('\n'.join(concat_entries) + '\n', encoding='utf-8')
            subprocess.run(
                [
                    ffmpeg, '-y', '-loglevel', 'error',
                    '-f', 'concat', '-safe', '0', '-i', str(list_file),
                    '-c', 'copy', str(self.highlight_path),
                ],
                capture_output=True, text=True, timeout=45,
            )
            list_file.unlink(missing_ok=True)
        if not self.highlight_path.is_file() and self.full_video_path.is_file():
            shutil.copy2(self.full_video_path, self.highlight_path)
