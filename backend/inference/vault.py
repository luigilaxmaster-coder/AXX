"""Versioned DPAPI records in the existing private credentials directory.

Internal backend API only. No HTTP/IPC method returns secrets. Legacy encrypted
API-key blobs remain readable; new writes bind ciphertext to a connection,
without binding to its selected model. No plaintext fallback on other systems.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid
from backend.auth.chatgpt_auth import _dpapi_encrypt, _dpapi_decrypt

MAGIC = b'AXXVAULT1\x00'
PORTABLE_VERSION = 1
PORTABLE_KDF_ITERATIONS = 600_000
LOCK = threading.RLock()
REFERENCE = re.compile(r'AXX_(?:API|OAUTH)_[A-Za-z0-9_]{1,100}')


def connection_binding(entry):
    # A model change can reuse its key; a new server/protocol cannot.
    return hashlib.sha256(json.dumps({k: entry.get(k) for k in
        ('name', 'kind', 'base_url', 'protocol', 'api_key_env')}, sort_keys=True).encode()).hexdigest()


class CredentialVault:
    def __init__(self, config_path):
        self.root = Path(config_path).resolve().parent / 'credentials'

    def _path(self, reference):
        if not isinstance(reference, str) or not REFERENCE.fullmatch(reference):
            raise ValueError('Invalid opaque credential reference')
        if self.root.is_symlink() or getattr(self.root, 'is_junction', lambda: False)():
            raise ValueError('Credential directory must not be a link')
        path = self.root / (reference + '.bin')
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise ValueError('Credential record must not be a link')
        return path

    def _decode(self, raw, reference, binding):
        if os.name != 'nt': raise ValueError('Windows user DPAPI is required; no plaintext fallback')
        if len(raw) > 128 * 1024: raise ValueError('Credential record exceeds its limit')
        try:
            if raw.startswith(MAGIC):
                record = json.loads(_dpapi_decrypt(raw[len(MAGIC):]).decode('utf-8'))
                if (not isinstance(record, dict) or set(record) != {'version', 'reference', 'binding', 'secret'}
                        or type(record['version']) is not int or record['version'] != 1
                        or record['reference'] != reference or record['binding'] != binding
                        or not isinstance(record['secret'], dict)):
                    raise ValueError('Invalid encrypted credential envelope')
                return record['secret']
            # Compatibility read only. Do not rewrite/migrate the stable profile
            # merely by starting an experimental source backend.
            if not reference.startswith('AXX_API_'): raise ValueError('Unsupported legacy credential type')
            value = _dpapi_decrypt(raw).decode('utf-8')
            if not value or len(value) > 8192 or any(ord(c) < 32 for c in value):
                raise ValueError('Invalid legacy credential')
            return {'api_key': value}
        except Exception:
            raise ValueError('Protected credential is unavailable or its binding changed') from None

    def get(self, reference, binding):
        with LOCK:
            path = self._path(reference)
            if not path.is_file(): raise ValueError('Credential is not configured')
            return self._decode(path.read_bytes(), reference, binding)

    def _protect_directory(self):
        if os.name != 'nt': raise ValueError('Windows user DPAPI is required; no plaintext fallback')
        self.root.mkdir(parents=True, exist_ok=True)
        import win32api
        import win32con
        import win32security
        import ntsecuritycon
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
        try: user = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        finally: token.Close()
        system = win32security.CreateWellKnownSid(win32security.WinLocalSystemSid, None)
        acl = win32security.ACL()
        inheritance = win32con.OBJECT_INHERIT_ACE | win32con.CONTAINER_INHERIT_ACE
        for sid in (user, system):
            acl.AddAccessAllowedAceEx(win32security.ACL_REVISION_DS, inheritance, ntsecuritycon.FILE_ALL_ACCESS, sid)
        descriptor = win32security.SECURITY_DESCRIPTOR()
        descriptor.SetSecurityDescriptorDacl(True, acl, False)
        win32security.SetFileSecurity(str(self.root),
            win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION, descriptor)

    def put(self, reference, secret, binding):
        with LOCK:
            path = self._path(reference)
            if (not isinstance(secret, dict) or not secret or not isinstance(binding, str)
                    or not re.fullmatch(r'[0-9a-f]{64}', binding)):
                raise ValueError('A bounded secret and exact connection binding are required')
            raw = json.dumps({'version': 1, 'reference': reference, 'binding': binding, 'secret': secret},
                ensure_ascii=False, allow_nan=False).encode('utf-8')
            if len(raw) > 64 * 1024: raise ValueError('Credential exceeds its limit')
            self._protect_directory()
            encrypted = MAGIC + _dpapi_encrypt(raw)
            if self._decode(encrypted, reference, binding) != secret: raise ValueError('Credential encryption readback failed')
            temporary = self.root / (reference + '.' + uuid.uuid4().hex + '.tmp')
            try:
                with temporary.open('xb') as stream:
                    stream.write(encrypted); stream.flush(); os.fsync(stream.fileno())
                if self._decode(temporary.read_bytes(), reference, binding) != secret:
                    raise ValueError('Credential disk readback failed')
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)

    def api_key(self, entry):
        value = self.get(entry['api_key_env'], connection_binding(entry)).get('api_key')
        if not isinstance(value, str) or not value or len(value) > 8192 or any(ord(c) < 32 for c in value):
            raise ValueError('Protected API credential is unavailable')
        return value

    def status(self, entry):
        try:
            path = self._path(entry['api_key_env'])
            if not path.is_file(): return {'state': 'NOT_CONFIGURED', 'stored': False}
            self.api_key(entry)
            return {'state': 'STORED_PROTECTED', 'stored': True, 'connection_verified': False}
        except (ValueError, OSError, KeyError):
            return {'state': 'INVALID_CREDENTIAL', 'stored': True, 'connection_verified': False}

    def revoke(self, reference):
        """Remove a stored credential record cleanly without exposing its contents."""
        with LOCK:
            path = self._path(reference)
            existed = path.is_file()
            if existed:
                path.unlink()
            return {'revoked': existed, 'reference': reference}

    def quarantine_corrupt(self, entry):
        """Move an unreadable credential record aside for explicit recovery without deleting forensics."""
        with LOCK:
            reference = entry['api_key_env']
            path = self._path(reference)
            if not path.is_file():
                return {'quarantined': False, 'reason': 'NOT_CONFIGURED'}
            try:
                self.api_key(entry)
                return {'quarantined': False, 'reason': 'VALID'}
            except ValueError:
                quarantine = self.root / f'{reference}.corrupt.{int(time.time())}.bin'
                path.replace(quarantine)
                return {'quarantined': True, 'quarantine_name': quarantine.name}

    @staticmethod
    def _derive_portable_key(passphrase: str, salt: bytes) -> bytes:
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        from cryptography.hazmat.primitives import hashes
        if not isinstance(passphrase, str) or len(passphrase) < 12:
            raise ValueError('Portable vault export requires a passphrase of at least 12 characters')
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=PORTABLE_KDF_ITERATIONS,
        )
        return kdf.derive(passphrase.encode('utf-8'))

    def export_portable(self, entries: list[dict], passphrase: str) -> dict:
        """Export DPAPI-protected credentials into a password-encrypted portable bundle (AES-256-GCM)."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        with LOCK:
            records = []
            for entry in entries:
                ref = entry.get('api_key_env')
                if not ref or not REFERENCE.fullmatch(ref):
                    continue
                if not self._path(ref).is_file():
                    continue
                secret = self.get(ref, connection_binding(entry))
                records.append({
                    'name': entry.get('name'),
                    'kind': entry.get('kind'),
                    'base_url': entry.get('base_url'),
                    'protocol': entry.get('protocol'),
                    'secret': secret,
                })
            salt = os.urandom(16)
            nonce = os.urandom(12)
            key = self._derive_portable_key(passphrase, salt)
            plaintext = json.dumps({'version': PORTABLE_VERSION, 'records': records}, ensure_ascii=False).encode('utf-8')
            ciphertext = AESGCM(key).encrypt(nonce, plaintext, b'AXXPORTABLE1')
            return {
                'format': 'AXXPORTABLE1',
                'version': PORTABLE_VERSION,
                'kdf': 'PBKDF2-HMAC-SHA256',
                'iterations': PORTABLE_KDF_ITERATIONS,
                'salt_b64': base64.b64encode(salt).decode('ascii'),
                'nonce_b64': base64.b64encode(nonce).decode('ascii'),
                'ciphertext_b64': base64.b64encode(ciphertext).decode('ascii'),
                'count': len(records),
            }

    def import_portable(self, bundle: dict, passphrase: str, entries: list[dict]) -> dict:
        """Import a portable AES-256-GCM bundle and re-encrypt each matching connection into local DPAPI."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if not isinstance(bundle, dict) or bundle.get('format') != 'AXXPORTABLE1' or bundle.get('version') != PORTABLE_VERSION:
            raise ValueError('Unsupported portable vault bundle')
        salt = base64.b64decode(bundle['salt_b64'])
        nonce = base64.b64decode(bundle['nonce_b64'])
        ciphertext = base64.b64decode(bundle['ciphertext_b64'])
        key = self._derive_portable_key(passphrase, salt)
        try:
            plaintext = AESGCM(key).decrypt(nonce, ciphertext, b'AXXPORTABLE1')
        except Exception:
            raise ValueError('Invalid passphrase or corrupted portable vault bundle') from None
        payload = json.loads(plaintext.decode('utf-8'))
        imported, skipped = [], []
        by_key = {(e.get('name'), e.get('base_url'), e.get('protocol')): e for e in entries}
        for rec in payload.get('records', []):
            match = by_key.get((rec.get('name'), rec.get('base_url'), rec.get('protocol')))
            if not match or not match.get('api_key_env'):
                skipped.append(rec.get('name'))
                continue
            self.put(match['api_key_env'], rec['secret'], connection_binding(match))
            imported.append(match['name'])
        return {'imported': imported, 'skipped': skipped}
