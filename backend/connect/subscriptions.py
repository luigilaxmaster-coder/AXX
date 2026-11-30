"""Subscription metadata only: official account status and opt-in CLI status lines.

Never reads credential stores, issues prompts or estimates allowances from time.
Status-line receipts are client reports, not proof of a billing entitlement.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime
import json
import logging
import math
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

from .session_transport import claude_environment, claude_executable, claude_usage

LOG = logging.getLogger(__name__)
PROVIDERS = ('codex', 'claude', 'antigravity')
MAX_BYTES = 65536
_SETUP_LOCK = threading.Lock()


def plan_name(value):
    if not isinstance(value, str) or not 0 < len(value) <= 60:
        return None
    return value.strip() if all(c.isalnum() or c in ' ._+-' for c in value) else None


def unknown(provider, reason):
    return dict(provider=provider, plan=None, connection='unknown', source=None,
                checked_at=None, windows=[], available=False, reason=reason, stale=False)


def mark_freshness(snapshot):
    """A reset boundary invalidates the last balance; never extrapolate a refill."""
    now=time.time()
    checked=snapshot.get('checked_at')
    stale=type(checked) not in (int,float) or not math.isfinite(checked) or now-checked>300
    windows=[]
    for item in snapshot.get('windows',[])[:20]:
        row=dict(item);reset=row.get('resets_at')
        row['expired']=type(reset) in (int,float) and math.isfinite(reset) and reset<=now
        stale=stale or row['expired'];windows.append(row)
    return dict(snapshot,windows=windows,stale=stale)


def balance_window(entry, label, checked_at):
    if not isinstance(entry,dict): return None
    fraction=entry.get('remaining_fraction');amount=entry.get('remaining_amount')
    percentage=round(fraction*100,2) if type(fraction) in (int,float) and math.isfinite(fraction) and 0<=fraction<=1 else None
    amount=amount if type(amount) in (int,float) and math.isfinite(amount) and 0<=amount<=10**15 else None
    if percentage is None and amount is None: return None
    reset=None
    try:
        stamp=datetime.fromisoformat(entry.get('reset_time','').replace('Z','+00:00'))
        if stamp.tzinfo is not None: reset=stamp.timestamp()
    except (ValueError,TypeError,AttributeError,OverflowError): pass
    delay=entry.get('reset_in_seconds')
    if reset is None and type(delay) in (int,float) and math.isfinite(delay) and 0<=delay<=366*86400:
        reset=checked_at+delay
    row=dict(label=label,window_minutes=10080 if 'weekly' in label else 300 if 'five-hour' in label or label.endswith('-5h') else None,
             resets_at=reset,disabled=entry.get('disabled') is True)
    if percentage is not None: row['remaining_percent']=percentage
    if amount is not None: row['remaining_amount']=amount
    return row


def statusline_snapshot(provider, payload):
    if provider not in ('claude', 'antigravity') or not isinstance(payload, dict):
        raise ValueError('Proveedor o salida de estado inválidos.')
    result = unknown(provider, 'El cliente no ha informado cuotas numéricas.')
    result.update(source=f'{provider} statusLine', checked_at=time.time(),
                  verification='client_report', connection='reported',
                  plan=plan_name(payload.get('plan_tier')))
    if provider == 'claude':
        result.update(windows=claude_usage(payload)['windows'])
    else:
        if payload.get('product') != 'antigravity':
            raise ValueError('La salida no pertenece a Antigravity.')
        quota = payload.get('quota', {})
        if not isinstance(quota, dict):
            raise ValueError('Cuotas inválidas.')
        for key, entry in list(quota.items())[:20]:
            if not isinstance(entry, dict) or not plan_name(key):
                continue
            window=balance_window(entry,key,result['checked_at'])
            if window: result['windows'].append(window)
    result['available'] = bool(result['windows'])
    return result


def save_statusline(directory, provider, payload):
    snapshot = statusline_snapshot(provider, payload)
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    # Atomic replacement prevents readers from seeing half a CLI event.
    fd, temporary = tempfile.mkstemp(prefix=provider + '-', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(snapshot, stream, allow_nan=False)
        os.replace(temporary, directory / f'{provider}.json')
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return snapshot


def read_statusline(directory, provider):
    path = Path(directory) / f'{provider}.json'
    try:
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return None
        value = json.loads(path.read_text(encoding='utf-8'))
        if value.get('provider') != provider or value.get('verification') != 'client_report':
            return None
        checked = value.get('checked_at')
        if type(checked) not in (int, float) or not math.isfinite(checked) or checked > time.time() + 60:
            return None
        # Re-project allowlisted fields. No account IDs, email or paths leave the adapter.
        windows = []
        for item in value.get('windows', [])[:20]:
            if not isinstance(item, dict):
                continue
            pct = item.get('remaining_percent');amount=item.get('remaining_amount')
            projected={}
            if type(pct) in (int,float) and math.isfinite(pct) and 0<=pct<=100: projected['remaining_percent']=pct
            if type(amount) in (int,float) and math.isfinite(amount) and 0<=amount<=10**15: projected['remaining_amount']=amount
            if not projected: continue
            reset=item.get('resets_at');minutes=item.get('window_minutes')
            projected.update(label=plan_name(item.get('label')),
                resets_at=reset if type(reset) in (int,float) and math.isfinite(reset) and reset>0 else None,
                window_minutes=minutes if type(minutes) in (int,float) and math.isfinite(minutes) and minutes>0 else None,
                disabled=item.get('disabled') is True)
            windows.append(projected)
        result=mark_freshness(dict(provider=provider, plan=plan_name(value.get('plan')), checked_at=checked,
                    windows=windows, source=f'{provider} statusLine', verification='client_report',
                    available=bool(windows)))
        result.update(connection='stale' if result['stale'] else 'reported',
                      reason='Último estado recibido del cliente; el saldo necesita sincronizarse.' if result['stale'] else '')
        return result
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def claude_subscription():
    result = unknown('claude', 'Claude Code CLI no está instalado.')
    executable = claude_executable()
    if not executable:
        return result
    try:
        # Official non-inference subcommand; temporary streams bound memory and avoid
        # logging PII. Only the explicitly projected plan/auth flags are returned.
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            completed = subprocess.run([executable, 'auth', 'status'], stdin=subprocess.DEVNULL,
                stdout=output, stderr=errors, env=claude_environment(), cwd=Path.home(),
                timeout=8, shell=False, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            output.seek(0); raw = output.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or completed.returncode not in (0, 1):
            raise ValueError('No status')
        value = json.loads(raw)
        authenticated = value.get('loggedIn') is True
        result.update(plan=plan_name(value.get('subscriptionType')), connection='connected' if authenticated else 'disconnected',
            checked_at=time.time(), source='claude auth status', verification='official_client',
            auth_method=value.get('authMethod') if value.get('authMethod') in ('claude.ai', 'oauth_token', 'api_key', 'api_key_helper', 'third_party', 'none') else None,
            reason='La CLI no expone saldo numérico aquí. Conecta su salida de estado para recibirlo.' if authenticated else 'Inicia sesión en la CLI oficial de Claude.')
        if result['auth_method'] not in ('claude.ai', 'oauth_token'):
            result['plan'] = None
            if authenticated:
                result['reason'] = 'La CLI usa acceso por API o de terceros; no confirma una suscripción de Claude.'
    except (OSError, ValueError, TypeError, AttributeError, subprocess.TimeoutExpired):
        LOG.info('Claude subscription status unavailable')
        result['reason'] = 'No se pudo consultar la CLI de Claude. Vuelve a actualizar.'
    return result


def _bridge_arguments(directory, provider):
    if provider not in ('claude', 'antigravity'):
        raise ValueError('Este proveedor no usa un puente de estado.')
    args = [sys.executable]
    args += ['--subscription-statusline', provider] if getattr(sys, 'frozen', False) else [str(Path(__file__).resolve().parents[2] / 'scripts' / 'subscription-statusline.py'), provider]
    args += ['--state-dir', str(Path(directory).resolve())]
    return args


def windows_statusline_command(args):
    """cmd /c callers such as Go escape embedded quotes as literal backslashes.

    Prefer a metacharacter-free command. Paths needing quoting use an encoded
    PowerShell program, so cmd receives no embedded quotes to misinterpret.
    JSON still reaches the helper through UTF-8 stdin, never the command line.
    """
    if not args or any(not isinstance(arg,str) or not arg or any(ord(c)<32 for c in arg) for arg in args):
        raise ValueError('Argumentos de estado inválidos.')
    safe=lambda value:re.fullmatch(r'[A-Za-z0-9_:\\./+-]+',value) is not None
    # Forward slashes also survive Claude Code's Git Bash status-line launcher.
    if all(safe(arg) for arg in args): return ' '.join(arg.replace('\\','/') for arg in args)
    shell=str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe').replace('\\','/')
    if not safe(shell): raise ValueError('La ruta de Windows requiere configurar el estado manualmente.')
    literal=lambda value:"'"+value.replace("'","''")+"'"
    script='$OutputEncoding=[System.Text.UTF8Encoding]::new($false); [Console]::InputEncoding=$OutputEncoding; [Console]::In.ReadToEnd() | & '+ ' '.join(literal(arg) for arg in args)+'; exit $LASTEXITCODE'
    encoded=base64.b64encode(script.encode('utf-16-le')).decode('ascii')
    return shell+' -NoLogo -NoProfile -NonInteractive -EncodedCommand '+encoded


def _legacy_windows_command(args):
    return ' '.join('"' + argument + '\\' * (len(argument) - len(argument.rstrip('\\'))) + '"' for argument in args)


def bridge_setup(directory, provider):
    args=_bridge_arguments(directory,provider)
    if os.name == 'nt':
        command=windows_statusline_command(args)
    else:
        import shlex
        command = shlex.join(args)
    return dict(provider=provider, configuration={'statusLine': {'type': 'command', 'command': command}},
        settings_file='~/.claude/settings.json' if provider == 'claude' else '~/.gemini/antigravity-cli/settings.json',
        documentation='https://code.claude.com/docs/en/statusline' if provider == 'claude' else 'https://antigravity.google/docs/cli/statusline/',
        instructions='Añade este bloque a los ajustes de la CLI. Conserva tu comando statusLine si ya tienes uno; no se ha modificado ningún archivo.',
        requires_running_client=True, configured=False)


def install_bridge(directory, provider, *, settings_path=None):
    """Called only by the explicit local UI action; preserve any existing statusLine."""
    setup = bridge_setup(directory, provider)
    target = Path(settings_path) if settings_path is not None else Path.home() / (
        '.claude/settings.json' if provider == 'claude' else '.gemini/antigravity-cli/settings.json')
    with _SETUP_LOCK:
        if target.is_symlink() or any(p.is_symlink() for p in (target.parent, target.parent.parent)):
            raise ValueError('La configuración enlazada requiere una revisión manual.')
        before = target.read_bytes() if target.exists() else None
        if before is not None and len(before) > 1024 * 1024:
            raise ValueError('La configuración es demasiado grande para modificarla aquí.')
        data = json.loads(before.decode('utf-8-sig')) if before is not None else {}
        if not isinstance(data, dict):
            raise ValueError('Los ajustes oficiales deben ser un objeto JSON.')
        desired = setup['configuration']['statusLine']
        existing = data.get('statusLine')
        owned=isinstance(existing,dict) and existing.get('type','command')=='command' and existing.get('command') in (
            desired['command'],_legacy_windows_command(_bridge_arguments(directory,provider)) if os.name=='nt' else desired['command'],
            ' '.join(_bridge_arguments(directory,provider)) if os.name=='nt' else desired['command'])
        if existing and not owned:
            return dict(setup, conflict=True, configured=False,
                        instructions='Ya existe un statusLine. Se ha conservado; integra el bloque desde Configuración avanzada.')
        migrated=owned and existing.get('command')!=desired['command']
        data['statusLine'] = {**(existing if isinstance(existing,dict) else {}),**desired}
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix='axx-status-', suffix='.tmp', dir=target.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2); stream.write('\n')
            current = target.read_bytes() if target.exists() else None
            if current != before:
                raise ValueError('La configuración cambió durante la conexión. Vuelve a intentarlo.')
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary): os.unlink(temporary)
    return dict(setup, configured=True, conflict=False, migrated_legacy=bool(migrated),
                instructions='Estado conectado. La CLI enviará su próximo estado al iniciar o actualizar una sesión interactiva; no se ha enviado ningún mensaje.')


def main(argv=None):
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    parser = argparse.ArgumentParser(description='Puente local de suscripción desde el statusLine oficial; no inicia inferencia.')
    parser.add_argument('provider', choices=('claude', 'antigravity'))
    parser.add_argument('--state-dir', required=True)
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('Estado demasiado grande.')
        snapshot = save_statusline(args.state_dir, args.provider, json.loads(raw))
        print('AXX | ' + (snapshot['plan'] or 'Estado sincronizado'))
        return 0
    except (ValueError, OSError, TypeError):
        print('AXX | estado no disponible')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
