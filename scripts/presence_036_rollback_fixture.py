"""Source fixture for the verified backup/rollback path from backup-mobile-upgrade.py.

Uses a temporary LOCALAPPDATA and synthetic data only; never reads or writes the
owner's real profile. Simulates an upgrade that mutates state and proves the
manifest-verified backup restores bytes and SQLite integrity.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/presence-0.36.0-rollback'
OUT.mkdir(parents=True, exist_ok=True)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_state(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute('CREATE TABLE axx_authorization_profiles(profile_id TEXT PRIMARY KEY, name TEXT, status TEXT, accepted_at REAL, acceptance_ref TEXT)')
    con.execute("INSERT INTO axx_authorization_profiles VALUES('personal','AXX LIVE — PERSONAL','SAVED',NULL,NULL)")
    con.execute('CREATE TABLE preferences(key TEXT PRIMARY KEY, value TEXT)')
    con.execute("INSERT INTO preferences VALUES('appearance.theme','dark')")
    con.commit()
    con.close()


def read_state(path: Path) -> dict:
    con = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    integrity = con.execute('PRAGMA integrity_check').fetchone()[0]
    profile = con.execute("SELECT status,accepted_at,acceptance_ref FROM axx_authorization_profiles WHERE profile_id='personal'").fetchone()
    theme = con.execute("SELECT value FROM preferences WHERE key='appearance.theme'").fetchone()
    con.close()
    return {'integrity': integrity, 'profile': profile, 'theme': theme[0] if theme else None}


def main() -> int:
    checks = []

    def check(name, ok, detail=None):
        checks.append({'name': name, 'pass': bool(ok), 'detail': detail})
        print(('PASS: ' if ok else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:220]))

    before_digests = {}
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        data = temp / 'Axx'
        webview = temp / 'com.axx.desktop'
        install = temp / 'Programs' / 'Axx'
        data.mkdir(parents=True)
        webview.mkdir(parents=True)
        install.mkdir(parents=True)
        make_state(data / 'state.db')
        (data / 'providers.json').write_text(json.dumps({'providers': [{'name': 'synthetic'}]}), encoding='utf-8')
        (data / 'credentials').mkdir()
        (data / 'credentials' / 'vault.dpapi').write_bytes(b'not-a-real-credential-fixture')
        (data / 'settings.json').write_text(json.dumps({'theme': 'dark', 'voice': 'selected'}), encoding='utf-8')
        (webview / 'Preferences').write_text('{"zoom":1}', encoding='utf-8')
        (install / 'Axx.exe').write_bytes(b'previous-installed-binary-fixture')
        for p in data.rglob('*'):
            if p.is_file():
                before_digests[str(p.relative_to(temp))] = sha(p)
        env = dict(os.environ, LOCALAPPDATA=str(temp))
        proc = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'scripts' / 'backup-mobile-upgrade.py')],
                              capture_output=True, text=True, env=env, timeout=120)
        backup_info = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.returncode == 0 else {}
        backup = Path(backup_info.get('backup', '')) if backup_info else Path()
        check('backup-mobile-upgrade.py succeeds on synthetic isolated profile', proc.returncode == 0 and backup.is_dir(), backup_info or proc.stderr[-200:])
        manifest_path = backup / 'manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.is_file() else {}
        check('backup manifest lists every copied synthetic file with matching SHA-256',
              len(manifest) >= 6 and all(sha(backup / rel) == digest for rel, digest in manifest.items()),
              {'files': len(manifest)})
        copied_state = backup / 'data' / 'state.db'
        check('backup SQLite is consistent and preserves personal SAVED', copied_state.is_file() and read_state(copied_state) == {'integrity': 'ok', 'profile': ('SAVED', None, None), 'theme': 'dark'}, read_state(copied_state) if copied_state.is_file() else None)
        check('excluded rebuildable directories are recorded', (backup / 'excluded-directories.json').is_file())
        # Simulate a destructive upgrade: mutate the DB, settings, vault and add a new file.
        con = sqlite3.connect(data / 'state.db')
        con.execute("UPDATE axx_authorization_profiles SET status='ACTIVE', accepted_at=1 WHERE profile_id='personal'")
        con.execute("UPDATE preferences SET value='light' WHERE key='appearance.theme'")
        con.commit()
        con.close()
        (data / 'settings.json').write_text('{"theme":"light","voice":"changed"}', encoding='utf-8')
        (data / 'credentials' / 'vault.dpapi').write_bytes(b'corrupted-after-upgrade')
        (data / 'upgrade-new-file.txt').write_text('new', encoding='utf-8')
        check('upgrade simulation actually changed the real-like state', read_state(data / 'state.db')['profile'] == ('ACTIVE', 1.0, None) and (data / 'credentials' / 'vault.dpapi').read_bytes() == b'corrupted-after-upgrade')
        # Roll back by restoring manifest entries into their original profile roots.
        roots = {'data': data, 'webview': webview, 'installation': install}
        def restore_target(rel: str) -> Path:
            parts = Path(rel).parts
            base = roots[parts[0]]
            return base.joinpath(*parts[1:]) if len(parts) > 1 else base
        for rel in manifest:
            source = backup / rel
            target = restore_target(rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        restored_ok = all(sha(restore_target(rel)) == digest for rel, digest in manifest.items()) and all(sha(temp / rel) == digest for rel, digest in before_digests.items() if not rel.endswith('state.db'))
        removed_new = not (data / 'upgrade-new-file.txt').exists()
        state = read_state(data / 'state.db')
        check('rollback restores original bytes and SQLite personal SAVED state', restored_ok and state == {'integrity': 'ok', 'profile': ('SAVED', None, None), 'theme': 'dark'}, state)
        check('unmanifested post-upgrade file is identifiable for operator cleanup (not silently deleted by backup)', not removed_new and (data / 'upgrade-new-file.txt').exists())
    result = 'PASS' if checks and all(c['pass'] for c in checks) else 'FAIL'
    receipt = {'kind': 'SOURCE_ROLLBACK_FIXTURE_036', 'version': '0.36.0', 'result': result,
               'scope': 'Synthetic temporary LOCALAPPDATA; does not claim installed upgrade rollback or touch the owner profile.',
               'executed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'checks': checks}
    (OUT / 'ROLLBACK_FIXTURE.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'result': result, 'checks': len(checks), 'passed': sum(1 for c in checks if c['pass'])}))
    return 0 if result == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
