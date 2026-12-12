"""Bounded hashing of explicitly selected local files, without shell evaluation."""
import ctypes
import hashlib
import os
from pathlib import Path
import threading

MAX_BYTES = 512 * 1024 * 1024


def validate_path(raw):
    from .tools import artifact_path_error
    error = artifact_path_error(raw)
    if error:
        raise ValueError(error)
    path = Path(raw)
    if not path.is_absolute() or not path.is_file():
        raise ValueError('Indica la ruta absoluta de un archivo local existente.')
    info = path.stat()
    if getattr(info, 'st_file_attributes', 0) & (0x1000 | 0x40000 | 0x400000):
        raise ValueError('El archivo debe estar disponible localmente antes de leerlo.')
    if info.st_size > MAX_BYTES:
        raise ValueError('El archivo supera el límite de 512 MiB.')
    return path


def fingerprint(info):
    # Windows path-stat and handle-stat can report different creation/change
    # timestamps. Identity, content length and modification time agree.
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def hash_file(raw, cancelled):
    path = validate_path(raw)
    before = path.stat()
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as stream:
        if fingerprint(os.fstat(stream.fileno())) != fingerprint(before):
            raise ValueError('El archivo cambió antes de la lectura.')
        while chunk := stream.read(1024 * 1024):
            if cancelled.is_set():
                raise ValueError('Lectura cancelada.')
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError('El archivo creció por encima del límite de lectura.')
            digest.update(chunk)
        if fingerprint(os.fstat(stream.fileno())) != fingerprint(before):
            raise ValueError('El archivo cambió durante la lectura; el hash no es válido.')
    if fingerprint(path.stat()) != fingerprint(before) or size != before.st_size:
        raise ValueError('El archivo fue sustituido durante la lectura.')
    return {'path': str(path), 'sha256': digest.hexdigest(), 'bytes': size}


def inspect_files(inputs, cancelled=None):
    cancelled = cancelled or threading.Event()
    files = [hash_file(inputs['path'], cancelled)]
    if 'other_path' in inputs:
        files.append(hash_file(inputs['other_path'], cancelled))
    return {'files': files, **({'equal': files[0]['sha256'] == files[1]['sha256']} if len(files) == 2 else {})}


def read_workspace_snapshot(raw, workspace, cancelled, *, max_bytes=1024 * 1024):
    """Check the opened Win32 handle before reading; path prechecks alone race."""
    from .tools import artifact_path_error
    if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_BYTES:
        raise ValueError('Invalid approved read limit')
    if os.name!='nt':
        raise ValueError('Protected local File reader currently requires Windows')
    path=Path(raw)
    root=Path(os.path.abspath(workspace))
    if artifact_path_error(str(root)) or artifact_path_error(raw) or not path.is_relative_to(root):
        raise ValueError('File must be a direct file in the executor workspace without linked parents')
    if cancelled.is_set():raise ValueError('File read cancelled')
    with path.open('rb') as stream:
        import msvcrt
        from ctypes import wintypes
        k32=ctypes.WinDLL('kernel32',use_last_error=True)
        final=k32.GetFinalPathNameByHandleW
        final.argtypes=[wintypes.HANDLE,wintypes.LPWSTR,wintypes.DWORD,wintypes.DWORD]
        final.restype=wintypes.DWORD
        buf=ctypes.create_unicode_buffer(32768)
        size=final(wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno())),buf,len(buf),0)
        if not 0<size<len(buf):raise OSError('Cannot establish opened File identity')
        opened=buf.value
        if opened.startswith('\\\\?\\'):opened=opened[4:]
        if os.path.normcase(opened)!=os.path.normcase(os.path.abspath(path)) or not Path(opened).is_relative_to(root):
            raise PermissionError('Opened File escaped its approved workspace path')
        before=os.fstat(stream.fileno())
        if before.st_size>max_bytes:raise ValueError('File exceeds the approved read limit')
        data=stream.read(max_bytes+1)
        if len(data)>max_bytes or fingerprint(os.fstat(stream.fileno()))!=fingerprint(before):
            raise ValueError('File changed during read')
    if cancelled.is_set() or fingerprint(path.stat())!=fingerprint(before):
        raise ValueError('File cancelled or replaced')
    return data,{'path':str(path),'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}

