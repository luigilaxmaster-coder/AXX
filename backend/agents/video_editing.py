"""Approved local editing of existing footage; never generates substitute UI activity."""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

from backend.inference.process_manager import spawn_managed_process, terminate_process_tree

MAX_SOURCE_BYTES = 512 * 1024 * 1024
MAX_OUTPUT_BYTES = 128 * 1024 * 1024


def _number(value, low, high, label):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{label} must be a finite number in {low}..{high}')
    return float(value)


def _sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _probe(executable, path):
    result = subprocess.run([executable, '-v', 'error', '-protocol_whitelist', 'file,pipe',
        '-show_entries', 'format=duration:stream=codec_type,width,height', '-of', 'json', str(path)],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=10,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode or len(result.stdout) > 128 * 1024:
        raise ValueError('Media readback failed')
    return json.loads(result.stdout)


def edit_video(service, *, clips, narration_path=None, music_path=None, music_gain=.12,
               width=1920, height=1080, fps=24, output_stem='edited', approved=False,
               allow_paid=False, run_id=None, act_id=None, cancelled=None):
    from .competitive_systems import _safe_resolve_under
    from .creative_studio import _validate_stem
    service._require_approval(approved, 'editing video footage')
    if allow_paid is not False:
        raise ValueError('Local video editing accepts no paid route')
    if not isinstance(clips, list) or not 1 <= len(clips) <= 32:
        raise ValueError('Video editing requires 1..32 exact clips')
    if type(width) is not int or type(height) is not int or not 64 <= width <= 1920 or not 64 <= height <= 1080 or width % 2 or height % 2:
        raise ValueError('Video size must be even and within 64x64..1920x1080')
    if type(fps) is not int or not 12 <= fps <= 60:
        raise ValueError('Video fps must be 12..60')
    gain = _number(music_gain, 0, .4, 'music_gain')
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        raise ValueError('The existing local FFmpeg and ffprobe installation is required')
    cancelled = cancelled or threading.Event()
    if cancelled.is_set():
        raise ValueError('Video edit cancelled before encoding')
    roots = [service.workspace_root, service.artifacts.root_dir]
    sources, total, manifest, source_bytes = [], 0.0, [], 0
    for clip in clips:
        if not isinstance(clip, dict) or set(clip) - {'path', 'start', 'duration'} or not {'path', 'duration'} <= set(clip):
            raise ValueError('Each clip requires only path, start and duration')
        if not isinstance(clip['path'], (str, Path)):
            raise ValueError('Clip path must identify an existing local file')
        path = _safe_resolve_under(clip['path'], roots)
        if not path.is_file() or not 0 < path.stat().st_size <= MAX_SOURCE_BYTES:
            raise ValueError('Clip is missing or exceeds the bounded source size')
        source_bytes += path.stat().st_size
        if source_bytes > 2 * 1024 * 1024 * 1024:
            raise ValueError('Video source set exceeds 2 GiB')
        start = _number(clip.get('start', 0), 0, 86400, 'clip start')
        duration = _number(clip['duration'], .2, 60, 'clip duration')
        probe = _probe(ffprobe, path)
        if not any(row.get('codec_type') == 'video' for row in probe.get('streams', [])):
            raise ValueError('Clip contains no video stream')
        source_duration = float(probe.get('format', {}).get('duration') or 0)
        if not math.isfinite(source_duration) or start + duration > source_duration + .08:
            raise ValueError('Clip trim exceeds its actual duration')
        total += duration
        if total > 180:
            raise ValueError('Edited timeline exceeds 180 seconds')
        sources.append(path)
        manifest.append({'path': str(path), 'sha256': _sha(path), 'start': start, 'duration': duration})
    audio = []
    for role, value in (('narration', narration_path), ('music', music_path)):
        if value is None:
            continue
        if not isinstance(value, (str, Path)):
            raise ValueError('Audio path must identify an existing local file')
        path = _safe_resolve_under(value, roots)
        if not path.is_file() or not 0 < path.stat().st_size <= MAX_SOURCE_BYTES:
            raise ValueError('Audio source is missing or too large')
        if not any(row.get('codec_type') == 'audio' for row in _probe(ffprobe, path).get('streams', [])):
            raise ValueError('Audio source contains no audio stream')
        audio.append({'role': role, 'path': str(path), 'sha256': _sha(path)})
    if cancelled.is_set():
        raise ValueError('Video edit cancelled before encoding')
    stem = _validate_stem(output_stem)
    target = service.artifacts.root_dir / f'{stem}_{uuid.uuid4().hex}.mp4'
    filters = []
    command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-threads', '2']
    for index, (path, clip) in enumerate(zip(sources, manifest)):
        command += ['-protocol_whitelist', 'file,pipe', '-ss', str(clip['start']), '-t', str(clip['duration']), '-i', str(path)]
        filters.append(f'[{index}:v]setpts=PTS-STARTPTS,scale={width}:{height}:force_original_aspect_ratio=decrease,'
                       f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[v{index}]')
    filters.append(''.join(f'[v{i}]' for i in range(len(sources))) + f'concat=n={len(sources)}:v=1:a=0[video]')
    for index, source in enumerate(audio, len(sources)):
        if source['role'] == 'music':
            command += ['-stream_loop', '-1']
        command += ['-protocol_whitelist', 'file,pipe', '-i', source['path']]
        volume = gain if source['role'] == 'music' else 1.0
        filters.append(f'[{index}:a]aresample=48000,asetpts=PTS-STARTPTS,volume={volume},apad,atrim=duration={total}[a{index}]')
    if audio:
        tracks = ''.join(f'[a{i}]' for i in range(len(sources), len(sources) + len(audio)))
        filters.append(tracks + f'amix=inputs={len(audio)}:duration=longest:normalize=0,alimiter=limit=0.95[audio]')
    command += ['-filter_complex_threads', '2', '-filter_complex', ';'.join(filters), '-map', '[video]']
    if audio:
        command += ['-map', '[audio]', '-c:a', 'aac', '-b:a', '160k', '-ac', '2']
    command += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p',
                '-t', str(total), '-map_metadata', '-1', '-movflags', '+faststart']
    with tempfile.TemporaryDirectory(prefix='axx-footage-edit-', dir=service.artifacts.root_dir) as tmp:
        pending = Path(tmp) / 'encoded.mp4'
        process, job = spawn_managed_process(command + [str(pending)], stdin=subprocess.DEVNULL,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 300
            while True:
                if cancelled.is_set():
                    raise ValueError('Video edit cancelled; no final artifact registered')
                if time.monotonic() > deadline:
                    raise ValueError('Bounded video encoding deadline exceeded')
                try:
                    _, stderr = process.communicate(timeout=.25)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if process.returncode:
                raise ValueError('Local video encoder failed: ' + stderr.decode('utf-8', errors='replace')[-400:])
        finally:
            terminate_process_tree(process, job)
        if not pending.is_file() or not 0 < pending.stat().st_size <= MAX_OUTPUT_BYTES:
            raise ValueError('Encoded video is empty or exceeds 128 MiB')
        readback = _probe(ffprobe, pending)
        encoded_duration = float(readback.get('format', {}).get('duration') or 0)
        if not math.isfinite(encoded_duration) or abs(encoded_duration - total) > max(.15, 2 / fps):
            raise ValueError('Encoded duration does not match the approved timeline')
        video = next((s for s in readback.get('streams', []) if s.get('codec_type') == 'video'), {})
        if video.get('width') != width or video.get('height') != height:
            raise ValueError('Encoded resolution does not match the requested output')
        if audio and not any(s.get('codec_type') == 'audio' for s in readback.get('streams', [])):
            raise ValueError('Encoded audio stream is missing')
        if cancelled.is_set() or any(_sha(Path(source['path'])) != source['sha256'] for source in [*manifest, *audio]):
            raise ValueError('Encoding cancelled or an input changed during editing')
        pending.replace(target)
    artifact = service.artifacts.register(path=target, modality='video_edit', artifact_kind='edited_footage_mp4',
        mime_type='video/mp4', provenance={'encoder_backend': 'ffmpeg:libx264', 'editing_operation_only': True,
            'input_authenticity': 'requires_source_capture_receipts',
            'source_clips': manifest, 'audio_sources': audio, 'duration_seconds': total, 'fps': fps,
            'width': width, 'height': height, 'source_audio_policy': 'explicit_owned_tracks_only'}, run_id=run_id, act_id=act_id)
    return {'status': 'completed', 'modality': 'video_edit', 'artifact': artifact,
            'readback': {'verified': True, 'verifier': 'ffprobe', **readback}, 'duration_seconds': total,
            'route': {'provider_id': 'local_ffmpeg', 'paid': False}}
