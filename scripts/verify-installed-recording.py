"""Verify a real installed-binary recording against its manifest, checksums and ffprobe metadata."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    run_dir = args.run_dir.resolve()
    manifest_path = run_dir / 'manifest.json'
    checksums_path = run_dir / 'checksums.sha256'
    recording_path = run_dir / 'full-recording.mp4'
    if not (manifest_path.is_file() and checksums_path.is_file() and recording_path.is_file()):
        parser.error('Run directory is missing manifest, checksums or full-recording.mp4')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    recording_meta = manifest.get('recording_final') or {}
    executable = manifest.get('executable') or {}
    recorded = recording_meta.get('full_recording')
    expected_sha = None
    for line in checksums_path.read_text(encoding='utf-8').splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == 'full-recording.mp4':
            expected_sha = parts[0].lower()
            break
    digest = hashlib.sha256(recording_path.read_bytes()).hexdigest()
    ffprobe = shutil.which('ffprobe')
    probe = None
    if not ffprobe:
        parser.error('ffprobe is unavailable')
    output = subprocess.check_output([
        ffprobe, '-v', 'error', '-select_streams', 'v:0', '-count_frames',
        '-show_entries', 'stream=codec_name,width,height,nb_read_frames',
        '-show_entries', 'format=duration,size,format_name', '-of', 'json', str(recording_path),
    ], text=True)
    probe = json.loads(output)
    stream = (probe.get('streams') or [{}])[0]
    fmt = probe.get('format') or {}
    actual_frames = int(stream.get('nb_read_frames') or 0)
    duration = float(fmt.get('duration') or 0.0)
    size = int(fmt.get('size') or 0)
    checks = {
        'checksum_matches_manifest_checksums': bool(expected_sha and digest == expected_sha),
        'recording_path_matches_manifest': bool(recorded and Path(recorded).resolve() == recording_path),
        'bytes_match_manifest': size == int(recording_meta.get('full_bytes') or -1),
        'duration_matches_manifest': abs(duration - float(recording_meta.get('duration_sec') or -1)) < 0.05,
        'frames_match_manifest': actual_frames == int(recording_meta.get('frames') or -1),
        'codec_h264_1080p': stream.get('codec_name') == 'h264' and stream.get('width') == 1920 and stream.get('height') == 1080,
        'recorded_flag': recording_meta.get('recorded') is True,
    }
    receipt = {
        'kind': 'INSTALLED_RECORDING_VERIFICATION',
        'result': 'PASS' if all(checks.values()) else 'FAIL',
        'run_dir': str(run_dir),
        'recording_path': str(recording_path),
        'recording_sha256': digest,
        'expected_sha256': expected_sha,
        'bytes': size,
        'duration_sec': round(duration, 3),
        'frames': actual_frames,
        'codec': stream.get('codec_name'),
        'width': stream.get('width'),
        'height': stream.get('height'),
        'manifest_source_commit': manifest.get('commit'),
        'manifest_version': manifest.get('version'),
        'manifest_executable': executable,
        'checks': checks,
        'verified_utc': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ', __import__('time').gmtime()),
        'scope': 'verified real recording of installed binary acceptance (OMEGA V); not a Spaces-only recording',
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'output': str(args.output), 'sha256': digest,
                      'frames': actual_frames, 'duration_sec': round(duration, 3),
                      'checks': checks}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
