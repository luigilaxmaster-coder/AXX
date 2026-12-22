"""AXX Creative Studio S-011 — Guarded Multimodal Asset Generation & Artifact Store.

Provides strictly separated local deterministic creative synthesis (PBR texture maps,
PIL pixel image editing, storyboard composition, and real MP4/AVI video encoding via
cv2/ffmpeg or headless Blender) alongside fail-closed cloud generative adapters
(OpenAI Images, Google Imagen/Veo) gated by:
- Model Router / Modality Route Selection (`select_modality_route`)
- Permission Guard (`approved=True` required for any external call or file write)
- Budget & Paid-Provider Guard (`allow_paid`, `budget_approved`, `provider_authorized`, `budget_usd`)
- Credential Guard (real API key in environment or vault; never simulates image/video via LLM text)
- Content-addressed `ArtifactStore` (SHA-256, byte count, readback verification, provenance)
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from backend.actions.cli_blender import find_blender
from backend.agents.competitive_systems import (
    _atomic_write_bytes,
    _safe_resolve_under,
    _sha256_bytes,
    _utc_iso,
)

CREATIVE_MODALITIES = frozenset({
    'image_generate',
    'image_edit',
    'texture_map',
    'storyboard_render',
    'video_generate',
    'video_edit',
})

LOCAL_ZERO_COST_MODALITIES = frozenset({
    'image_edit',
    'texture_map',
    'storyboard_render',
    'video_edit',
})

CLOUD_PROVIDERS_CATALOG: dict[str, dict[str, Any]] = {
    'openai_images': {
        'name': 'openai_images',
        'kind': 'openai_images',
        'modalities': ['image_generate', 'image_edit'],
        'paid': True,
        'estimated_cost_usd': 0.04,
        'api_key_env': 'OPENAI_API_KEY',
        'endpoint': 'https://api.openai.com/v1/images/generations',
        'default_model': 'gpt-image-1',
    },
    'gemini_imagen': {
        'name': 'gemini_imagen',
        'kind': 'gemini_imagen',
        'modalities': ['image_generate'],
        'paid': True,
        'estimated_cost_usd': 0.03,
        'api_key_env': 'GEMINI_API_KEY',
        'endpoint': 'https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict',
        'default_model': 'imagen-3.0-generate-002',
    },
    'google_veo': {
        'name': 'google_veo',
        'kind': 'google_veo',
        'modalities': ['video_generate'],
        'paid': True,
        'estimated_cost_usd': 0.35,
        'api_key_env': 'GEMINI_API_KEY',
        'endpoint': 'https://generativelanguage.googleapis.com/v1beta/models/veo-2.0-generate-001:predictLongRunning',
        'default_model': 'veo-2.0-generate-001',
    },
}

DEFAULT_LOCAL_PROVIDERS: list[dict[str, Any]] = [
    {
        'name': 'local_pbr_synthesizer',
        'kind': 'local_pil_numpy',
        'modalities': ['texture_map'],
        'paid': False,
        'estimated_cost_usd': 0.0,
        'backend': 'local_pil_numpy',
    },
    {
        'name': 'local_pil_editor',
        'kind': 'local_pil_numpy',
        'modalities': ['image_edit'],
        'paid': False,
        'estimated_cost_usd': 0.0,
        'backend': 'local_pil_numpy',
    },
    {
        'name': 'local_storyboard_composer',
        'kind': 'local_pil_numpy',
        'modalities': ['storyboard_render'],
        'paid': False,
        'estimated_cost_usd': 0.0,
        'backend': 'local_pil_numpy',
    },
    {
        'name': 'local_video_encoder',
        'kind': 'local_video_encoder',
        'modalities': ['video_generate', 'video_edit'],
        'paid': False,
        'estimated_cost_usd': 0.0,
        'backend': 'local_video_encoder',
    },
]

_CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
_SAFE_STEM_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$')

# Fixed Blender Python script; inputs are read solely from JSON (never string-interpolated).
_BLENDER_TURNTABLE_SCRIPT = """
import bpy, json, math, sys
from pathlib import Path
req_path = Path(sys.argv[sys.argv.index('--') + 1])
cfg = json.loads(req_path.read_text(encoding='utf-8'))
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.render.resolution_x = int(cfg['width'])
scene.render.resolution_y = int(cfg['height'])
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1.0, location=(0.0, 0.0, 0.0))
subject = bpy.context.active_object
bpy.ops.object.light_add(type='SUN', location=(4.0, -4.0, 6.0))
bpy.ops.object.camera_add(location=(0.0, -4.2, 1.8), rotation=(math.radians(68.0), 0.0, 0.0))
cam = bpy.context.active_object
scene.camera = cam
out_dir = Path(cfg['frames_dir'])
out_dir.mkdir(parents=True, exist_ok=True)
n_frames = int(cfg['frame_count'])
for idx in range(n_frames):
    angle = (2.0 * math.pi * idx) / max(1, n_frames)
    subject.rotation_euler = (0.25 * math.sin(angle), 0.0, angle)
    scene.render.filepath = str(out_dir / f'frame_{idx:04d}.png')
    bpy.ops.render.render(write_still=True)
"""


class CreativeStudioError(RuntimeError):
    """Base error for Creative Studio failures carrying a structured error code."""

    def __init__(self, message: str, *, code: str = 'CREATIVE_STUDIO_ERROR') -> None:
        super().__init__(f'{code}: {message}')
        self.code = code
        self.detail = message


class PermissionGuardError(PermissionError):
    """Raised when an operation lacks explicit user approval (`approved=True`)."""

    def __init__(self, message: str, *, code: str = 'APPROVAL_REQUIRED') -> None:
        super().__init__(f'{code}: {message}')
        self.code = code
        self.detail = message


class PaymentApprovalRequiredError(PermissionError):
    """Raised when a paid cloud media provider is invoked without explicit authorization."""

    def __init__(self, message: str, *, code: str = 'PAYMENT_APPROVAL_REQUIRED') -> None:
        super().__init__(f'{code}: {message}')
        self.code = code
        self.detail = message


class CredentialRequiredError(PermissionError):
    """Raised when a cloud media provider lacks an authorized API key."""

    def __init__(self, message: str, *, code: str = 'CREDENTIAL_REQUIRED') -> None:
        super().__init__(f'{code}: {message}')
        self.code = code
        self.detail = message


class BudgetGuardError(ValueError):
    """Raised when estimated creative operation cost exceeds `budget_usd`."""

    def __init__(self, message: str, *, code: str = 'BUDGET_EXCEEDED') -> None:
        super().__init__(f'{code}: {message}')
        self.code = code
        self.detail = message


class CreativeRouteError(ValueError):
    """Raised when no compatible modality route exists for the requested operation."""

    def __init__(self, message: str, *, code: str = 'NO_ROUTE_AVAILABLE') -> None:
        super().__init__(f'{code}: {message}')
        self.code = code
        self.detail = message


def _normalize_providers(providers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None) -> list[dict[str, Any]]:
    if providers is None:
        return [dict(p) for p in DEFAULT_LOCAL_PROVIDERS] + [dict(v) for v in CLOUD_PROVIDERS_CATALOG.values()]
    if isinstance(providers, dict):
        items = []
        for name, cfg in providers.items():
            row = dict(cfg)
            row.setdefault('name', name)
            items.append(row)
        return items
    if isinstance(providers, (list, tuple)):
        return [dict(p) for p in providers if isinstance(p, dict)]
    raise CreativeRouteError('providers must be a list or dict of provider definitions', code='INVALID_PROVIDERS')


def _provider_supports_modality(provider: dict[str, Any], modality: str) -> bool:
    if provider.get('enabled', True) is False:
        return False
    # Never allow LLM text-only chat adapters to masquerade as image/video generators.
    kind = str(provider.get('kind') or '').strip().lower()
    if kind in ('ollama', 'ollama_cloud', 'text_llm', 'llm_chat') and not provider.get('image_video_capable'):
        return False
    declared = provider.get('modalities') or provider.get('capabilities') or []
    if isinstance(declared, str):
        declared = [declared]
    if modality in declared:
        return True
    if provider.get('modality') == modality:
        return True
    return False


def _provider_is_paid(provider: dict[str, Any]) -> bool:
    if 'paid' in provider:
        return bool(provider['paid'])
    cost = float(provider.get('estimated_cost_usd', 0.0) or 0.0)
    if cost > 0.0:
        return True
    kind = str(provider.get('kind') or provider.get('name') or '').strip().lower()
    return kind in CLOUD_PROVIDERS_CATALOG or kind.startswith(('openai', 'gemini', 'google_', 'fal', 'runway'))


def select_modality_route(
    providers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None,
    modality: str,
    budget_usd: float,
    allow_paid: bool = False,
    *,
    preferred_provider: str | None = None,
) -> dict[str, Any]:
    """Select an eligible local or paid modality route without silent paid fallback or LLM-text faking."""
    if modality not in CREATIVE_MODALITIES:
        raise CreativeRouteError(f'Unsupported modality {modality!r}', code='UNSUPPORTED_MODALITY')
    if type(budget_usd) not in (int, float) or isinstance(budget_usd, bool) or not math.isfinite(budget_usd) or budget_usd < 0:
        raise BudgetGuardError('budget_usd must be a non-negative finite number', code='INVALID_BUDGET')

    normalized = _normalize_providers(providers)
    matching = [p for p in normalized if _provider_supports_modality(p, modality)]
    if preferred_provider:
        preferred = [p for p in matching if p.get('name') == preferred_provider or p.get('kind') == preferred_provider]
        if not preferred:
            raise CreativeRouteError(
                f'Preferred provider {preferred_provider!r} does not support modality {modality!r}',
                code='NO_ROUTE_AVAILABLE',
            )
        matching = preferred

    if not matching:
        raise CreativeRouteError(
            f'No compatible provider supports modality {modality!r} (LLM text cannot simulate image/video)',
            code='NO_ROUTE_AVAILABLE',
        )

    free_local = [p for p in matching if not _provider_is_paid(p)]
    if free_local and not (preferred_provider and _provider_is_paid(free_local[0])):
        chosen = free_local[0]
        return {
            'provider_id': str(chosen.get('name') or chosen.get('kind') or 'local'),
            'kind': str(chosen.get('kind') or 'local_pil_numpy'),
            'modality': modality,
            'backend': str(chosen.get('backend') or chosen.get('kind') or 'local'),
            'is_paid': False,
            'estimated_cost_usd': 0.0,
            'requires_cloud_credentials': False,
            'api_key_env': None,
            'endpoint': None,
            'default_model': chosen.get('default_model'),
        }

    # Only paid cloud routes remain.
    if not allow_paid:
        raise PaymentApprovalRequiredError(
            f'Modality {modality!r} requires a paid provider, but allow_paid=False',
            code='PAYMENT_APPROVAL_REQUIRED',
        )

    within_budget = []
    for p in matching:
        cost = float(p.get('estimated_cost_usd', 0.0) or 0.0)
        if cost <= float(budget_usd):
            within_budget.append((cost, p))
    if not within_budget:
        min_cost = min(float(p.get('estimated_cost_usd', 0.0) or 0.0) for p in matching)
        raise BudgetGuardError(
            f'Estimated provider cost ${min_cost:.4f} exceeds budget_usd=${float(budget_usd):.4f}',
            code='BUDGET_EXCEEDED',
        )

    within_budget.sort(key=lambda item: item[0])
    est_cost, chosen = within_budget[0]
    kind = str(chosen.get('kind') or chosen.get('name') or '')
    catalog_defaults = CLOUD_PROVIDERS_CATALOG.get(kind, {})
    return {
        'provider_id': str(chosen.get('name') or kind),
        'kind': kind,
        'modality': modality,
        'backend': 'cloud_http',
        'is_paid': True,
        'estimated_cost_usd': float(est_cost),
        'requires_cloud_credentials': True,
        'api_key_env': chosen.get('api_key_env') or catalog_defaults.get('api_key_env'),
        'endpoint': chosen.get('endpoint') or catalog_defaults.get('endpoint'),
        'default_model': chosen.get('default_model') or catalog_defaults.get('default_model'),
    }


def build_cloud_media_request(
    *,
    provider_id: str,
    modality: str,
    prompt: str,
    api_key: str,
    model: str | None = None,
    width: int = 1024,
    height: int = 1024,
    duration_seconds: int = 5,
    endpoint_override: str | None = None,
) -> dict[str, Any]:
    """Construct a structured, ready-to-dispatch HTTP request for OpenAI Images or Google Imagen/Veo."""
    if not prompt or not str(prompt).strip():
        raise CreativeStudioError('Non-empty prompt is required for cloud media generation', code='INVALID_PROMPT')
    if not api_key or not str(api_key).strip():
        raise CredentialRequiredError('Cloud API key is required', code='CREDENTIAL_REQUIRED')

    pid = str(provider_id).strip().lower()
    if pid in ('openai_images', 'openai'):
        url = endpoint_override or CLOUD_PROVIDERS_CATALOG['openai_images']['endpoint']
        selected_model = model or CLOUD_PROVIDERS_CATALOG['openai_images']['default_model']
        size = f'{int(width)}x{int(height)}'
        payload = {
            'model': selected_model,
            'prompt': str(prompt).strip(),
            'n': 1,
            'size': size,
            'response_format': 'b64_json',
        }
        headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        }
    elif pid in ('gemini_imagen', 'google_imagen', 'imagen'):
        url = endpoint_override or CLOUD_PROVIDERS_CATALOG['gemini_imagen']['endpoint']
        selected_model = model or CLOUD_PROVIDERS_CATALOG['gemini_imagen']['default_model']
        payload = {
            'instances': [{'prompt': str(prompt).strip()}],
            'parameters': {'sampleCount': 1, 'aspectRatio': f'{int(width)}:{int(height)}'},
        }
        headers = {
            'x-goog-api-key': api_key,
            'Content-Type': 'application/json',
        }
    elif pid in ('google_veo', 'veo'):
        url = endpoint_override or CLOUD_PROVIDERS_CATALOG['google_veo']['endpoint']
        selected_model = model or CLOUD_PROVIDERS_CATALOG['google_veo']['default_model']
        payload = {
            'instances': [{'prompt': str(prompt).strip()}],
            'parameters': {'durationSeconds': max(1, int(duration_seconds))},
        }
        headers = {
            'x-goog-api-key': api_key,
            'Content-Type': 'application/json',
        }
    else:
        raise CreativeRouteError(f'Unsupported cloud media provider {provider_id!r}', code='UNSUPPORTED_PROVIDER')

    redacted_headers = {
        k: ('[REDACTED]' if k.lower() in ('authorization', 'x-goog-api-key') else v)
        for k, v in headers.items()
    }
    return {
        'provider_id': pid,
        'modality': modality,
        'model': selected_model,
        'method': 'POST',
        'url': url,
        'headers': headers,
        'redacted_headers': redacted_headers,
        'json': payload,
    }


class ArtifactStore:
    """Content-addressed local artifact registry recording SHA-256, byte count, and provenance."""

    def __init__(
        self,
        root_dir: str | Path,
        *,
        db_path: str | Path | None = None,
        registry: Any = None,
    ) -> None:
        self.root_dir = Path(root_dir).resolve(strict=False)
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = str(db_path) if db_path is not None else str(self.root_dir / 'creative_artifacts.sqlite3')
        self.registry = registry
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS creative_artifacts (
                    artifact_id TEXT PRIMARY KEY,
                    modality TEXT NOT NULL,
                    artifact_kind TEXT NOT NULL,
                    path TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    byte_count INTEGER NOT NULL,
                    provenance_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def register(
        self,
        *,
        path: str | Path,
        modality: str,
        artifact_kind: str,
        mime_type: str,
        provenance: dict[str, Any],
        run_id: str | None = None,
        act_id: str | None = None,
    ) -> dict[str, Any]:
        resolved = _safe_resolve_under(path, [self.root_dir])
        if not resolved.is_file():
            raise FileNotFoundError(f'Artifact does not exist on disk: {resolved}')
        raw = resolved.read_bytes()
        if not raw:
            raise ValueError(f'Artifact is empty: {resolved}')
        sha = _sha256_bytes(raw)
        byte_count = len(raw)
        artifact_id = f'art-{sha[:16]}-{uuid.uuid4().hex[:6]}'
        created_at = _utc_iso()
        clean_prov = dict(provenance or {})
        clean_prov.setdefault('registered_at_utc', created_at)

        with self._lock, self._db:
            self._db.execute(
                '''
                INSERT INTO creative_artifacts
                    (artifact_id, modality, artifact_kind, path, mime_type, sha256, byte_count, provenance_json, created_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    artifact_id,
                    modality,
                    artifact_kind,
                    str(resolved),
                    mime_type,
                    sha,
                    byte_count,
                    json.dumps(clean_prov, sort_keys=True, ensure_ascii=False),
                    created_at,
                ),
            )

        if self.registry is not None and hasattr(self.registry, 'record_artifact') and run_id and act_id:
            self.registry.record_artifact(
                artifact_id=artifact_id,
                run_id=run_id,
                act_id=act_id,
                artifact_type=artifact_kind,
                path_or_ref=str(resolved),
                sha256=sha,
                metadata={'byte_count': byte_count, 'mime_type': mime_type, 'provenance': clean_prov},
            )

        return {
            'artifact_id': artifact_id,
            'modality': modality,
            'artifact_kind': artifact_kind,
            'path': str(resolved),
            'mime_type': mime_type,
            'sha256': sha,
            'byte_count': byte_count,
            'provenance': clean_prov,
            'created_at_utc': created_at,
        }

    def get(self, artifact_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute('SELECT * FROM creative_artifacts WHERE artifact_id=?', (artifact_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def list_artifacts(self, *, modality: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if modality:
                rows = self._db.execute(
                    'SELECT * FROM creative_artifacts WHERE modality=? ORDER BY created_at_utc DESC',
                    (modality,),
                ).fetchall()
            else:
                rows = self._db.execute('SELECT * FROM creative_artifacts ORDER BY created_at_utc DESC LIMIT 200').fetchall()
        return [self._row_to_dict(r) for r in rows]

    def verify(self, artifact_id: str) -> dict[str, Any]:
        record = self.get(artifact_id)
        if not record:
            raise KeyError(f'Unknown artifact_id: {artifact_id}')
        target = Path(record['path'])
        if not target.is_file():
            return {**record, 'verified': False, 'reason': 'missing_file'}
        raw = target.read_bytes()
        actual_sha = _sha256_bytes(raw)
        actual_bytes = len(raw)
        ok = actual_sha == record['sha256'] and actual_bytes == record['byte_count']
        return {
            **record,
            'verified': ok,
            'actual_sha256': actual_sha,
            'actual_byte_count': actual_bytes,
        }

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'artifact_id': row['artifact_id'],
            'modality': row['modality'],
            'artifact_kind': row['artifact_kind'],
            'path': row['path'],
            'mime_type': row['mime_type'],
            'sha256': row['sha256'],
            'byte_count': int(row['byte_count']),
            'provenance': json.loads(row['provenance_json'] or '{}'),
            'created_at_utc': row['created_at_utc'],
        }


def _validate_stem(stem: str) -> str:
    clean = str(stem or '').strip()
    if not _SAFE_STEM_RE.fullmatch(clean):
        raise CreativeStudioError(f'Unsafe output stem: {stem!r}', code='INVALID_PATH')
    return clean


def _encode_png_bytes(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    return buf.getvalue()


def _verify_png_readback(path: Path, expected_size: tuple[int, int] | None = None) -> dict[str, Any]:
    with Image.open(path) as img:
        img.load()
        if img.format != 'PNG':
            raise CreativeStudioError(f'Expected PNG format at {path}, got {img.format}', code='READBACK_FAILED')
        if expected_size is not None and img.size != expected_size:
            raise CreativeStudioError(
                f'PNG size mismatch at {path}: expected {expected_size}, got {img.size}',
                code='READBACK_FAILED',
            )
        return {'format': img.format, 'mode': img.mode, 'width': img.size[0], 'height': img.size[1]}


def _video_codec():
    # Loading OpenCV also loads the numerical runtime. Only video jobs need it.
    try:
        import cv2
    except Exception:  # Optional codec. Keep the existing ffmpeg fallback.
        return None
    return cv2


def _verify_video_readback(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size < 64:
        raise CreativeStudioError(f'Video file missing or too small: {path}', code='READBACK_FAILED')
    info: dict[str, Any] = {'verified': False}
    cv2 = _video_codec()
    if cv2 is not None:
        cap = cv2.VideoCapture(str(path))
        try:
            if not cap.isOpened():
                raise CreativeStudioError(f'OpenCV failed to open generated video: {path}', code='READBACK_FAILED')
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            ok, first_frame = cap.read()
            if not ok or first_frame is None or width <= 0 or height <= 0:
                raise CreativeStudioError(f'Failed to decode frame from generated video: {path}', code='READBACK_FAILED')
            info.update({
                'verified': True,
                'verifier': 'cv2.VideoCapture',
                'frame_count': max(1, frame_count),
                'width': width,
                'height': height,
                'fps': fps,
            })
            return info
        finally:
            cap.release()
    ffprobe = shutil.which('ffprobe')
    if ffprobe:
        proc = subprocess.run(
            [ffprobe, '-v', 'error', '-show_entries', 'stream=width,height,nb_frames', '-of', 'json', str(path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=15,
            creationflags=_CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            raise CreativeStudioError(f'ffprobe failed to validate video: {path}', code='READBACK_FAILED')
        data = json.loads(proc.stdout.decode('utf-8', errors='replace'))
        streams = data.get('streams') or []
        if not streams:
            raise CreativeStudioError('Video has no streams', code='READBACK_FAILED')
        info.update({'verified': True, 'verifier': 'ffprobe', 'streams': streams})
        return info
    raise CreativeStudioError('Neither cv2 nor ffprobe is available to verify video readback', code='READBACK_FAILED')


class CreativeStudioService:
    """Orchestrates local procedural media and strictly gated cloud media generation."""

    def __init__(
        self,
        workspace_root: str | Path,
        *,
        artifact_store: ArtifactStore | None = None,
        providers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
        vault: dict[str, str] | Callable[[str], str | None] | None = None,
        http_dispatcher: Callable[[dict[str, Any]], bytes] | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve(strict=False)
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.artifacts = artifact_store or ArtifactStore(self.workspace_root / 'creative_artifacts')
        self.providers = providers
        self.vault = vault
        self.http_dispatcher = http_dispatcher or self._default_http_dispatch

    def _require_approval(self, approved: bool, action: str) -> None:
        if approved is not True:
            raise PermissionGuardError(
                f'Explicit user approval (approved=True) is required before {action}',
                code='APPROVAL_REQUIRED',
            )

    def _resolve_api_key(self, env_name: str | None) -> str:
        if not env_name:
            raise CredentialRequiredError('Provider does not declare an API key environment variable', code='CREDENTIAL_REQUIRED')
        key = ''
        if callable(self.vault):
            key = str(self.vault(env_name) or '').strip()
        elif isinstance(self.vault, dict):
            key = str(self.vault.get(env_name) or '').strip()
        if not key:
            key = str(os.environ.get(env_name, '')).strip()
        if not key or key.lower() in ('changeme', 'dummy', 'none', 'placeholder'):
            raise CredentialRequiredError(
                f'Missing authorized credential for {env_name} in environment or vault',
                code='CREDENTIAL_REQUIRED',
            )
        return key

    @staticmethod
    def _default_http_dispatch(req_spec: dict[str, Any]) -> bytes:
        body = json.dumps(req_spec['json']).encode('utf-8')
        req = urllib.request.Request(
            req_spec['url'],
            data=body,
            headers=req_spec['headers'],
            method=req_spec['method'],
        )
        try:
            with urllib.request.urlopen(req, timeout=60.0) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode('utf-8', errors='replace')[:400]
            raise CreativeStudioError(f'Cloud media HTTP {exc.code}: {detail}', code='CLOUD_HTTP_ERROR') from exc
        except urllib.error.URLError as exc:
            raise CreativeStudioError(f'Cloud media network error: {exc.reason}', code='CLOUD_NETWORK_ERROR') from exc

        payload = json.loads(raw.decode('utf-8'))
        # OpenAI Images format
        if isinstance(payload.get('data'), list) and payload['data']:
            first = payload['data'][0]
            if isinstance(first, dict) and first.get('b64_json'):
                return base64.b64decode(first['b64_json'])
        # Google Imagen predictions format
        if isinstance(payload.get('predictions'), list) and payload['predictions']:
            first = payload['predictions'][0]
            if isinstance(first, dict) and first.get('bytesBase64Encoded'):
                return base64.b64decode(first['bytesBase64Encoded'])
        raise CreativeStudioError('Cloud media response did not contain binary image bytes', code='INVALID_CLOUD_RESPONSE')

    def texture_map(
        self,
        *,
        material: str = 'brushed_metal',
        size: int = 256,
        seed: int = 42,
        output_stem: str = 'pbr_material',
        approved: bool = False,
        budget_usd: float = 0.0,
        allow_paid: bool = False,
        base_color_rgb: tuple[int, int, int] | None = None,
        run_id: str | None = None,
        act_id: str | None = None,
    ) -> dict[str, Any]:
        """Synthesize local procedural PBR albedo, tangent normal, and roughness PNG maps."""
        self._require_approval(approved, 'writing procedural PBR texture files')
        route = select_modality_route(self.providers, 'texture_map', budget_usd=budget_usd, allow_paid=allow_paid)
        stem = _validate_stem(output_stem)
        dim = max(32, min(2048, int(size)))
        import numpy as np

        rng = np.random.default_rng(int(seed))

        yy, xx = np.mgrid[0:dim, 0:dim].astype(np.float32)
        u = xx / float(dim)
        v = yy / float(dim)

        mat_key = str(material or 'brushed_metal').strip().lower()
        if mat_key == 'brushed_metal':
            row_streak = rng.normal(0.0, 1.0, size=(dim, 1)).astype(np.float32)
            micro = rng.normal(0.0, 0.15, size=(dim, dim)).astype(np.float32)
            height = np.clip(0.5 + 0.18 * row_streak + 0.08 * np.sin(2.0 * np.pi * 6.0 * v) + 0.05 * micro, 0.0, 1.0)
            default_rgb = (182, 188, 196)
            rough_base, rough_var = 0.28, 0.14
        elif mat_key == 'carbon_weave':
            cell_u = np.floor(u * 16.0).astype(np.int32)
            cell_v = np.floor(v * 16.0).astype(np.int32)
            parity = ((cell_u + cell_v) % 2).astype(np.float32)
            warp = 0.5 + 0.5 * np.sin(2.0 * np.pi * 16.0 * u)
            weft = 0.5 + 0.5 * np.sin(2.0 * np.pi * 16.0 * v)
            height = np.clip(0.25 + 0.65 * (parity * warp + (1.0 - parity) * weft), 0.0, 1.0)
            default_rgb = (38, 40, 44)
            rough_base, rough_var = 0.34, 0.16
        elif mat_key == 'pcb':
            traces = ((np.sin(2.0 * np.pi * 12.0 * u) > 0.72) | (np.sin(2.0 * np.pi * 12.0 * v) > 0.80)).astype(np.float32)
            pads = ((np.sin(2.0 * np.pi * 6.0 * u) > 0.92) & (np.sin(2.0 * np.pi * 6.0 * v) > 0.92)).astype(np.float32)
            height = np.clip(0.2 + 0.45 * traces + 0.35 * pads, 0.0, 1.0)
            default_rgb = (22, 92, 54)
            rough_base, rough_var = 0.42, 0.22
        else:
            # Generic procedural micro-grain / ceramic / anodized surface
            wave = 0.5 * np.sin(2.0 * np.pi * 4.0 * u) * np.cos(2.0 * np.pi * 4.0 * v)
            noise = rng.normal(0.0, 0.25, size=(dim, dim)).astype(np.float32)
            height = np.clip(0.5 + 0.25 * wave + 0.2 * noise, 0.0, 1.0)
            default_rgb = (140, 150, 165)
            rough_base, rough_var = 0.48, 0.18

        base_rgb = np.array(base_color_rgb or default_rgb, dtype=np.float32).reshape(1, 1, 3)
        albedo_arr = np.clip(base_rgb * (0.78 + 0.44 * height[..., None]), 0, 255).astype(np.uint8)

        # Compute tangent-space normal map from periodic heightfield gradients.
        grad_y, grad_x = np.gradient(height)
        strength = 2.5
        nx = -grad_x * strength
        ny = -grad_y * strength
        nz = np.ones_like(height, dtype=np.float32)
        norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
        normal_arr = np.stack([
            np.clip((nx / norm * 0.5 + 0.5) * 255.0, 0, 255),
            np.clip((ny / norm * 0.5 + 0.5) * 255.0, 0, 255),
            np.clip((nz / norm * 0.5 + 0.5) * 255.0, 0, 255),
        ], axis=-1).astype(np.uint8)

        rough_arr = np.clip((rough_base + rough_var * (1.0 - height)) * 255.0, 0, 255).astype(np.uint8)

        tex_dir = self.artifacts.root_dir / 'textures'
        tex_dir.mkdir(parents=True, exist_ok=True)
        channels = {
            'albedo': (Image.fromarray(albedo_arr, mode='RGB'), tex_dir / f'{stem}_albedo.png'),
            'normal': (Image.fromarray(normal_arr, mode='RGB'), tex_dir / f'{stem}_normal.png'),
            'roughness': (Image.fromarray(rough_arr, mode='L'), tex_dir / f'{stem}_roughness.png'),
        }

        registered: dict[str, Any] = {}
        for channel_name, (img, path) in channels.items():
            _atomic_write_bytes(path, _encode_png_bytes(img))
            readback = _verify_png_readback(path, expected_size=(dim, dim))
            registered[channel_name] = self.artifacts.register(
                path=path,
                modality='texture_map',
                artifact_kind=f'pbr_{channel_name}',
                mime_type='image/png',
                provenance={
                    'route': route,
                    'material': mat_key,
                    'seed': int(seed),
                    'size': dim,
                    'channel': channel_name,
                    'readback': readback,
                },
                run_id=run_id,
                act_id=act_id,
            )

        return {
            'status': 'completed',
            'modality': 'texture_map',
            'route': route,
            'material': mat_key,
            'size': dim,
            'maps': registered,
        }

    def image_edit(
        self,
        *,
        source_path: str | Path,
        operations: list[dict[str, Any]] | None = None,
        output_stem: str = 'edited_image',
        approved: bool = False,
        budget_usd: float = 0.0,
        allow_paid: bool = False,
        allowed_roots: list[Path] | None = None,
        run_id: str | None = None,
        act_id: str | None = None,
    ) -> dict[str, Any]:
        """Apply deterministic local PIL/numpy pixel operations and register verified PNG."""
        self._require_approval(approved, 'editing local image and writing PNG output')
        route = select_modality_route(self.providers, 'image_edit', budget_usd=budget_usd, allow_paid=allow_paid)
        src = _safe_resolve_under(source_path, allowed_roots or [self.workspace_root, self.artifacts.root_dir])
        if not src.is_file():
            raise FileNotFoundError(f'Source image not found: {src}')
        source_sha = _sha256_bytes(src.read_bytes())

        with Image.open(src) as opened:
            img = opened.convert('RGBA')

        applied_ops: list[str] = []
        for op in operations or []:
            kind = str(op.get('op') or '').strip().lower()
            if kind == 'resize':
                w = max(8, min(4096, int(op['width'])))
                h = max(8, min(4096, int(op['height'])))
                img = img.resize((w, h), Image.Resampling.LANCZOS)
            elif kind == 'crop':
                box = tuple(int(v) for v in op['box'])
                img = img.crop(box)
            elif kind == 'brightness':
                img = ImageEnhance.Brightness(img).enhance(float(op.get('factor', 1.0)))
            elif kind == 'contrast':
                img = ImageEnhance.Contrast(img).enhance(float(op.get('factor', 1.0)))
            elif kind == 'grayscale':
                alpha = img.getchannel('A')
                img = ImageOps.grayscale(img.convert('RGB')).convert('RGBA')
                img.putalpha(alpha)
            elif kind == 'blur':
                img = img.filter(ImageFilter.GaussianBlur(radius=max(0.1, float(op.get('radius', 1.5)))))
            elif kind == 'sharpen':
                img = img.filter(ImageFilter.SHARPEN)
            elif kind == 'rotate':
                img = img.rotate(float(op.get('angle_deg', 90.0)), expand=bool(op.get('expand', True)))
            elif kind == 'flip_horizontal':
                img = ImageOps.mirror(img)
            elif kind == 'tint':
                import numpy as np

                rgb = tuple(max(0, min(255, int(c))) for c in op.get('rgb', (255, 180, 90)))
                strength = max(0.0, min(1.0, float(op.get('strength', 0.25))))
                arr = np.array(img, dtype=np.float32)
                arr[..., :3] = arr[..., :3] * (1.0 - strength) + np.array(rgb, dtype=np.float32) * strength
                img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode='RGBA')
            elif kind == 'caption':
                draw = ImageDraw.Draw(img)
                text = str(op.get('text') or '')[:120]
                draw.rectangle([(0, img.height - 28), (img.width, img.height)], fill=(16, 20, 28, 200))
                draw.text((10, img.height - 20), text, fill=(240, 244, 248, 255))
            else:
                raise CreativeStudioError(f'Unsupported local image_edit operation {kind!r}', code='UNSUPPORTED_EDIT_OP')
            applied_ops.append(kind)

        out_dir = self.artifacts.root_dir / 'edits'
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f'{_validate_stem(output_stem)}.png'
        _atomic_write_bytes(out_path, _encode_png_bytes(img))
        readback = _verify_png_readback(out_path, expected_size=img.size)
        artifact = self.artifacts.register(
            path=out_path,
            modality='image_edit',
            artifact_kind='edited_png',
            mime_type='image/png',
            provenance={
                'route': route,
                'source_path': str(src),
                'source_sha256': source_sha,
                'operations': applied_ops,
                'readback': readback,
            },
            run_id=run_id,
            act_id=act_id,
        )
        return {'status': 'completed', 'modality': 'image_edit', 'route': route, 'artifact': artifact}

    def storyboard_render(
        self,
        *,
        panels: list[dict[str, Any]],
        title: str = 'Storyboard',
        columns: int = 2,
        panel_size: tuple[int, int] = (320, 180),
        output_stem: str = 'storyboard',
        export_panel_frames: bool = False,
        approved: bool = False,
        budget_usd: float = 0.0,
        allow_paid: bool = False,
        run_id: str | None = None,
        act_id: str | None = None,
    ) -> dict[str, Any]:
        """Compose a deterministic multi-panel storyboard PNG (and optional keyframe PNGs)."""
        self._require_approval(approved, 'composing and writing storyboard PNGs')
        if not isinstance(panels, list) or not (1 <= len(panels) <= 24):
            raise CreativeStudioError('panels must contain between 1 and 24 shot entries', code='INVALID_PANELS')
        route = select_modality_route(self.providers, 'storyboard_render', budget_usd=budget_usd, allow_paid=allow_paid)

        pw, ph = max(64, int(panel_size[0])), max(64, int(panel_size[1]))
        cols = max(1, min(4, int(columns)))
        rows = math.ceil(len(panels) / cols)
        pad = 20
        header_h = 44
        caption_h = 36
        sheet_w = pad + cols * (pw + pad)
        sheet_h = header_h + pad + rows * (ph + caption_h + pad)

        sheet = Image.new('RGB', (sheet_w, sheet_h), (18, 22, 29))
        sheet_draw = ImageDraw.Draw(sheet)
        sheet_draw.text((pad, 14), f'{title} ({len(panels)} shots)', fill=(235, 240, 248))

        frame_artifacts: list[dict[str, Any]] = []
        frames_dir = self.artifacts.root_dir / 'storyboard_frames'
        stem = _validate_stem(output_stem)

        for idx, panel in enumerate(panels):
            shot_title = str(panel.get('title') or f'Shot {idx + 1}')[:64]
            caption = str(panel.get('caption') or '')[:80]
            camera = str(panel.get('camera') or 'static')[:32]
            bg = tuple(int(c) for c in panel.get('bg_rgb', (34 + (idx * 29) % 120, 52 + (idx * 41) % 110, 88 + (idx * 19) % 120)))

            if panel.get('image_path'):
                src_panel = _safe_resolve_under(panel['image_path'], [self.workspace_root, self.artifacts.root_dir])
                with Image.open(src_panel) as opened:
                    panel_img = opened.convert('RGB').resize((pw, ph), Image.Resampling.LANCZOS)
            else:
                panel_img = Image.new('RGB', (pw, ph), bg)
                pdraw = ImageDraw.Draw(panel_img)
                # Geometric horizon/subject framing markers
                pdraw.line([(0, int(ph * 0.65)), (pw, int(ph * 0.65))], fill=(210, 220, 235), width=2)
                cx = int(pw * (0.25 + 0.5 * ((idx % 4) / 3.0)))
                cy = int(ph * 0.48)
                r = max(14, min(pw, ph) // 6)
                pdraw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], fill=(235, 190, 95), outline=(255, 255, 255), width=2)
                pdraw.rectangle([(6, 6), (pw - 6, ph - 6)], outline=(140, 165, 205), width=2)
                pdraw.text((12, 12), f'#{idx + 1} {shot_title}', fill=(250, 250, 255))
                pdraw.text((12, ph - 22), f'cam:{camera}', fill=(210, 225, 245))

            r_idx, c_idx = divmod(idx, cols)
            x0 = pad + c_idx * (pw + pad)
            y0 = header_h + pad + r_idx * (ph + caption_h + pad)
            sheet.paste(panel_img, (x0, y0))
            sheet_draw.rectangle([(x0, y0), (x0 + pw, y0 + ph)], outline=(95, 120, 155), width=2)
            sheet_draw.text((x0 + 4, y0 + ph + 6), f'Shot {idx + 1}: {caption or shot_title}', fill=(205, 215, 230))

            if export_panel_frames:
                frames_dir.mkdir(parents=True, exist_ok=True)
                fpath = frames_dir / f'{stem}_shot_{idx + 1:03d}.png'
                _atomic_write_bytes(fpath, _encode_png_bytes(panel_img))
                _verify_png_readback(fpath, expected_size=(pw, ph))
                frame_artifacts.append(
                    self.artifacts.register(
                        path=fpath,
                        modality='storyboard_render',
                        artifact_kind='storyboard_panel_png',
                        mime_type='image/png',
                        provenance={'route': route, 'shot_index': idx + 1, 'title': shot_title},
                        run_id=run_id,
                        act_id=act_id,
                    )
                )

        sb_dir = self.artifacts.root_dir / 'storyboards'
        sb_dir.mkdir(parents=True, exist_ok=True)
        out_path = sb_dir / f'{stem}.png'
        _atomic_write_bytes(out_path, _encode_png_bytes(sheet))
        readback = _verify_png_readback(out_path, expected_size=(sheet_w, sheet_h))
        artifact = self.artifacts.register(
            path=out_path,
            modality='storyboard_render',
            artifact_kind='storyboard_sheet_png',
            mime_type='image/png',
            provenance={'route': route, 'panel_count': len(panels), 'columns': cols, 'readback': readback},
            run_id=run_id,
            act_id=act_id,
        )
        return {
            'status': 'completed',
            'modality': 'storyboard_render',
            'route': route,
            'artifact': artifact,
            'panel_frames': frame_artifacts,
        }

    def image_generate(
        self,
        *,
        prompt: str,
        width: int = 1024,
        height: int = 1024,
        output_stem: str = 'generated_image',
        approved: bool = False,
        allow_paid: bool = False,
        provider_authorized: bool = False,
        budget_approved: bool = False,
        budget_usd: float = 0.0,
        preferred_provider: str | None = None,
        dry_run: bool = False,
        run_id: str | None = None,
        act_id: str | None = None,
    ) -> dict[str, Any]:
        """Strictly fail-closed cloud generative image adapter (never simulates images via LLM text)."""
        self._require_approval(approved, 'invoking generative image provider')
        route = select_modality_route(
            self.providers,
            'image_generate',
            budget_usd=budget_usd,
            allow_paid=allow_paid,
            preferred_provider=preferred_provider,
        )
        if route['is_paid'] and not (provider_authorized and budget_approved):
            raise PaymentApprovalRequiredError(
                'Paid cloud image generation requires explicit provider_authorized=True and budget_approved=True',
                code='PAYMENT_APPROVAL_REQUIRED',
            )
        if route['requires_cloud_credentials']:
            api_key = self._resolve_api_key(route.get('api_key_env'))
            req_spec = build_cloud_media_request(
                provider_id=route['provider_id'],
                modality='image_generate',
                prompt=prompt,
                api_key=api_key,
                model=route.get('default_model'),
                width=width,
                height=height,
                endpoint_override=route.get('endpoint'),
            )
        else:
            raise CreativeRouteError(
                'Local text models cannot simulate image_generate; an explicit image provider is required',
                code='NO_ROUTE_AVAILABLE',
            )

        if dry_run:
            return {
                'status': 'prepared_request_only',
                'modality': 'image_generate',
                'route': route,
                'request': {
                    'method': req_spec['method'],
                    'url': req_spec['url'],
                    'headers': req_spec['redacted_headers'],
                    'json': req_spec['json'],
                },
            }

        raw_img = self.http_dispatcher(req_spec)
        with Image.open(io.BytesIO(raw_img)) as opened:
            opened.load()
            png_bytes = _encode_png_bytes(opened.convert('RGBA'))
            size = opened.size
        out_dir = self.artifacts.root_dir / 'generated_images'
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f'{_validate_stem(output_stem)}.png'
        _atomic_write_bytes(out_path, png_bytes)
        readback = _verify_png_readback(out_path, expected_size=size)
        artifact = self.artifacts.register(
            path=out_path,
            modality='image_generate',
            artifact_kind='generated_image_png',
            mime_type='image/png',
            provenance={
                'route': route,
                'prompt_sha256': _sha256_bytes(prompt.encode('utf-8')),
                'readback': readback,
            },
            run_id=run_id,
            act_id=act_id,
        )
        return {'status': 'completed', 'modality': 'image_generate', 'route': route, 'artifact': artifact}

    def video_edit(self, **parameters) -> dict[str, Any]:
        """Edit approved existing footage locally and register verified output."""
        from .video_editing import edit_video
        return edit_video(self, **parameters)

    def video_generate(
        self,
        *,
        keyframes: list[str | Path] | None = None,
        storyboard_panels: list[dict[str, Any]] | None = None,
        prompt: str | None = None,
        backend: str = 'auto',
        fps: int = 12,
        frame_duration_frames: int = 6,
        width: int = 320,
        height: int = 180,
        output_stem: str = 'animation',
        approved: bool = False,
        allow_paid: bool = False,
        provider_authorized: bool = False,
        budget_approved: bool = False,
        budget_usd: float = 0.0,
        preferred_provider: str | None = None,
        dry_run: bool = False,
        run_id: str | None = None,
        act_id: str | None = None,
    ) -> dict[str, Any]:
        """Generate real MP4/AVI video locally (cv2/ffmpeg/blender) or fail-closed for paid cloud video."""
        self._require_approval(approved, 'generating video artifact')
        req_backend = str(backend or 'auto').strip().lower()

        if req_backend == 'cloud' or (preferred_provider and preferred_provider in CLOUD_PROVIDERS_CATALOG):
            route = select_modality_route(
                self.providers,
                'video_generate',
                budget_usd=budget_usd,
                allow_paid=allow_paid,
                preferred_provider=preferred_provider or 'google_veo',
            )
            if not (provider_authorized and budget_approved):
                raise PaymentApprovalRequiredError(
                    'Paid cloud video generation requires provider_authorized=True and budget_approved=True',
                    code='PAYMENT_APPROVAL_REQUIRED',
                )
            api_key = self._resolve_api_key(route.get('api_key_env'))
            req_spec = build_cloud_media_request(
                provider_id=route['provider_id'],
                modality='video_generate',
                prompt=str(prompt or ''),
                api_key=api_key,
                model=route.get('default_model'),
                endpoint_override=route.get('endpoint'),
            )
            if dry_run:
                return {
                    'status': 'prepared_request_only',
                    'modality': 'video_generate',
                    'route': route,
                    'request': {
                        'method': req_spec['method'],
                        'url': req_spec['url'],
                        'headers': req_spec['redacted_headers'],
                        'json': req_spec['json'],
                    },
                }
            raise CreativeStudioError(
                'Cloud long-running video polling is not enabled without an explicit async dispatcher',
                code='CLOUD_DISPATCH_UNCONFIGURED',
            )

        route = select_modality_route(self.providers, 'video_generate', budget_usd=budget_usd, allow_paid=allow_paid)
        stem = _validate_stem(output_stem)
        w = max(64, min(1920, int(width)))
        h = max(64, min(1080, int(height)))
        # Ensure even dimensions for YUV420p H.264 compatibility.
        w -= w % 2
        h -= h % 2
        fps_clean = max(1, min(60, int(fps)))

        out_dir = self.artifacts.root_dir / 'videos'
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f'{stem}.mp4'

        with tempfile.TemporaryDirectory(prefix='axx-video-') as tmp:
            tmp_dir = Path(tmp)
            frame_paths: list[Path] = []
            encoder_used = req_backend

            if req_backend == 'blender':
                blender_exe = find_blender()
                frames_dir = tmp_dir / 'blender_frames'
                n_frames = max(4, min(48, int(frame_duration_frames)))
                req_json = tmp_dir / 'blender_req.json'
                req_json.write_text(
                    json.dumps({'width': w, 'height': h, 'frame_count': n_frames, 'frames_dir': str(frames_dir)}),
                    encoding='utf-8',
                )
                script_path = tmp_dir / 'turntable.py'
                script_path.write_text(_BLENDER_TURNTABLE_SCRIPT, encoding='utf-8')
                proc = subprocess.run(
                    [
                        str(blender_exe),
                        '--background',
                        '--factory-startup',
                        '--disable-autoexec',
                        '--threads', '2',
                        '--python-exit-code', '9',
                        '--python', str(script_path),
                        '--', str(req_json),
                    ],
                    cwd=str(tmp_dir),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=90,
                    creationflags=_CREATE_NO_WINDOW,
                )
                if proc.returncode != 0:
                    err = proc.stderr.decode('utf-8', errors='replace')[-400:]
                    raise CreativeStudioError(f'Blender headless render failed: {err}', code='BLENDER_RENDER_FAILED')
                frame_paths = sorted(frames_dir.glob('frame_*.png'))
                if not frame_paths:
                    raise CreativeStudioError('Blender produced no frame PNGs', code='BLENDER_RENDER_FAILED')
                encoder_used = 'blender+ffmpeg' if shutil.which('ffmpeg') else 'blender+cv2'
            else:
                # Build frames from provided keyframes, storyboard panels, or deterministic animated frames.
                source_images: list[Image.Image] = []
                if keyframes:
                    for kf in keyframes:
                        kf_path = _safe_resolve_under(kf, [self.workspace_root, self.artifacts.root_dir])
                        with Image.open(kf_path) as opened:
                            source_images.append(opened.convert('RGB').resize((w, h), Image.Resampling.LANCZOS))
                elif storyboard_panels:
                    sb = self.storyboard_render(
                        panels=storyboard_panels,
                        panel_size=(w, h),
                        output_stem=f'{stem}_sb',
                        export_panel_frames=True,
                        approved=True,
                        budget_usd=budget_usd,
                        allow_paid=allow_paid,
                    )
                    for fr in sb['panel_frames']:
                        with Image.open(fr['path']) as opened:
                            source_images.append(opened.convert('RGB').resize((w, h), Image.Resampling.LANCZOS))
                else:
                    # Deterministic multi-keyframe animation (never fake text).
                    for idx in range(4):
                        img = Image.new('RGB', (w, h), (22 + idx * 14, 34 + idx * 12, 58 + idx * 16))
                        draw = ImageDraw.Draw(img)
                        cx = int(w * (0.2 + 0.2 * idx))
                        cy = h // 2
                        r = max(12, min(w, h) // 7)
                        draw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], fill=(235, 175, 70), outline=(255, 255, 255), width=2)
                        draw.text((12, 12), f'Keyframe {idx + 1}', fill=(240, 245, 255))
                        source_images.append(img)

                import numpy as np

                hold = max(1, int(frame_duration_frames))
                expanded: list[Image.Image] = []
                for idx, img in enumerate(source_images):
                    next_img = source_images[(idx + 1) % len(source_images)] if len(source_images) > 1 else img
                    a = np.asarray(img, dtype=np.float32)
                    b = np.asarray(next_img, dtype=np.float32)
                    for step in range(hold):
                        alpha = (step / float(hold)) * 0.5 if len(source_images) > 1 else 0.0
                        blended = np.clip((1.0 - alpha) * a + alpha * b, 0, 255).astype(np.uint8)
                        expanded.append(Image.fromarray(blended, mode='RGB'))

                frames_dir = tmp_dir / 'frames'
                frames_dir.mkdir(parents=True, exist_ok=True)
                for idx, frame_img in enumerate(expanded):
                    fp = frames_dir / f'frame_{idx:04d}.png'
                    frame_img.save(fp, format='PNG')
                    frame_paths.append(fp)

            ffmpeg_exe = shutil.which('ffmpeg')
            use_ffmpeg = (req_backend in ('auto', 'ffmpeg', 'blender', 'local') and ffmpeg_exe is not None)
            if use_ffmpeg and ffmpeg_exe:
                tmp_mp4 = tmp_dir / 'out.mp4'
                cmd = [
                    ffmpeg_exe,
                    '-y',
                    '-framerate', str(fps_clean),
                    '-i', str(frame_paths[0].parent / 'frame_%04d.png'),
                    '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p',
                    '-movflags', '+faststart',
                    str(tmp_mp4),
                ]
                proc = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=60,
                    creationflags=_CREATE_NO_WINDOW,
                )
                if proc.returncode != 0 or not tmp_mp4.is_file():
                    raise CreativeStudioError(
                        f'ffmpeg encoding failed: {proc.stderr.decode("utf-8", errors="replace")[-300:]}',
                        code='VIDEO_ENCODE_FAILED',
                    )
                _atomic_write_bytes(out_path, tmp_mp4.read_bytes())
                if req_backend != 'blender':
                    encoder_used = 'ffmpeg:libx264'
            else:
                cv2 = _video_codec()
                if cv2 is None:
                    raise CreativeStudioError('Neither ffmpeg nor cv2 is available for video encoding', code='ENCODER_MISSING')
                tmp_mp4 = tmp_dir / 'out.mp4'
                writer = cv2.VideoWriter(str(tmp_mp4), cv2.VideoWriter_fourcc(*'mp4v'), float(fps_clean), (w, h))
                if not writer.isOpened():
                    raise CreativeStudioError('cv2.VideoWriter failed to open MP4 output', code='VIDEO_ENCODE_FAILED')
                try:
                    for fp in frame_paths:
                        bgr = cv2.imread(str(fp))
                        if bgr is None:
                            raise CreativeStudioError(f'Failed to read frame {fp}', code='VIDEO_ENCODE_FAILED')
                        writer.write(bgr)
                finally:
                    writer.release()
                _atomic_write_bytes(out_path, tmp_mp4.read_bytes())
                if req_backend != 'blender':
                    encoder_used = 'cv2:mp4v'

        readback = _verify_video_readback(out_path)
        artifact = self.artifacts.register(
            path=out_path,
            modality='video_generate',
            artifact_kind='generated_video_mp4',
            mime_type='video/mp4',
            provenance={
                'route': route,
                'encoder_backend': encoder_used,
                'fps': fps_clean,
                'frame_count': len(frame_paths),
                'width': w,
                'height': h,
                'readback': readback,
            },
            run_id=run_id,
            act_id=act_id,
        )
        return {
            'status': 'completed',
            'modality': 'video_generate',
            'route': route,
            'encoder_backend': encoder_used,
            'artifact': artifact,
        }


__all__ = [
    'ArtifactStore',
    'BudgetGuardError',
    'CLOUD_PROVIDERS_CATALOG',
    'CREATIVE_MODALITIES',
    'CreativeRouteError',
    'CreativeStudioError',
    'CreativeStudioService',
    'CredentialRequiredError',
    'DEFAULT_LOCAL_PROVIDERS',
    'LOCAL_ZERO_COST_MODALITIES',
    'PaymentApprovalRequiredError',
    'PermissionGuardError',
    'build_cloud_media_request',
    'select_modality_route',
]
