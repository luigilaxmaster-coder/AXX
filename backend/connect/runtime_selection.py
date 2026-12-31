"""Non-secret, app-local selection of an already installed Codex runtime."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def data_root():
    local = os.environ.get('LOCALAPPDATA')
    return (Path(local) if local and Path(local).is_absolute() else Path.home() / 'AppData/Local') / 'Axx'


def selected_runtime(explicit=None):
    from .provider import ProviderError, VERIFIED_CODEX_VERSIONS
    root = data_root()
    runtimes = (root / 'runtime').resolve()
    if explicit and not Path(explicit).resolve().is_relative_to(runtimes):
        return None
    manifest = root / 'connect/codex-runtime.json'
    if not manifest.is_file():
        return None
    try:
        record = json.loads(manifest.read_text(encoding='utf-8'))
        if not isinstance(record, dict):
            raise ValueError('Invalid runtime selection')
        version = record['version']
        if record.get('schema_version') != 1 or not isinstance(version, str):
            raise ValueError('Unsupported selection')
        if version not in VERIFIED_CODEX_VERSIONS:
            return None  # chosen by another Axx build; the automatic choice stays available
        path = (runtimes / ('codex-' + version) / 'codex.exe').resolve(strict=True)
        if not path.is_relative_to(runtimes) or str(path) != record['executable'] or sha256_file(path) != record['sha256']:
            raise ValueError('Runtime integrity mismatch')
        return path
    except (OSError, ValueError, KeyError, TypeError):
        raise ProviderError('RUNTIME_SELECTION_INVALID',
                            'El runtime elegido por Axx falta o ha cambiado. Revalida su selección; no se ha sustituido por otro.') from None
