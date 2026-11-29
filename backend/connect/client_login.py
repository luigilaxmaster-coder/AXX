"""Explicit official-client sign-in. No credentials or login output enter Axx logs."""
import subprocess
import threading
import time
from .session_transport import claude_executable, claude_environment

_lock = threading.Lock()
_attempts = {}


def status(provider):
    if provider not in ('claude', 'antigravity'):
        raise ValueError('Proveedor de autenticación no válido.')
    with _lock:
        return dict(_attempts.get(provider, {'provider': provider, 'state': 'idle'}))


def start(provider):
    if provider not in ('claude', 'antigravity'):
        raise ValueError('Proveedor de autenticación no válido.')
    with _lock:
        if (_attempts.get(provider) or {}).get('state') == 'authenticating':
            return dict(_attempts[provider])
        # Discovery has no sign-in side effects. Missing clients are never installed here.
        if provider == 'claude':
            executable = claude_executable()
        else:
            from .antigravity_transport import executable as discover
            executable = discover()
        if not executable:
            raise ValueError('Instala la CLI oficial de este proveedor y vuelve a conectar.')
        attempt = {'provider': provider, 'state': 'authenticating', 'started_at': time.time(),
                   'message': 'Completa el inicio de sesión en el navegador oficial y pulsa Comprobar conexión.'}
        _attempts[provider] = attempt

    def work():
        try:
            if provider == 'claude':
                # --claudeai keeps this flow on the user's subscription, not API billing.
                process = subprocess.Popen([executable, 'auth', 'login', '--claudeai'],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    env=claude_environment(), shell=False,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                try:
                    if process.wait(timeout=180) != 0:
                        raise RuntimeError('Sign-in did not complete')
                finally:
                    if process.poll() is None:
                        process.terminate()
                        try: process.wait(timeout=3)
                        except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=3)
            else:
                from .antigravity_transport import ACP
                client = ACP(deadline=time.monotonic() + 180)
                try:
                    methods = client.initialize().get('authMethods', [])
                    if not any(row.get('id') == 'oauth-personal' for row in methods if isinstance(row, dict)):
                        raise RuntimeError('Official browser authentication unavailable')
                    client.rpc('authenticate', {'methodId': 'oauth-personal'})
                finally:
                    client.close()
            final = {'state': 'completed', 'message': 'Inicio de sesión terminado. Comprueba la conexión y el proyecto.'}
        except (OSError, RuntimeError, ValueError, TimeoutError, subprocess.TimeoutExpired):
            final = {'state': 'failed', 'message': 'No se completó el inicio de sesión. Comprueba la CLI oficial y vuelve a intentarlo.'}
        with _lock:
            if _attempts.get(provider) is attempt:
                attempt.update(final, completed_at=time.time())

    threading.Thread(target=work, name='axx-client-signin-' + provider, daemon=True).start()
    return dict(attempt)
