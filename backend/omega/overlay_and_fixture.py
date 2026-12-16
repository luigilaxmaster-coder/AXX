"""Real desktop HUD overlay, Magic Pen hollow highlight, and randomized-geometry Win32 test fixture."""
from __future__ import annotations

import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
from typing import Any

from backend.actions import windows_automation as uia
from backend.agents.profiles import CANONICAL_AXX_PALETTES

HUD_SCRIPT = r"""
import json, sys, time, tkinter as tk
from pathlib import Path

state_file = Path(sys.argv[1])
root = tk.Tk()
root.title('AXX OMEGA Telemetry HUD')
root.overrideredirect(True)
root.attributes('-topmost', True)
try:
    root.attributes('-alpha', 0.90)
except Exception:
    pass
root.configure(bg='#0b101b')
sw = root.winfo_screenwidth()
hud_w, hud_h = 460, 215
root.geometry(f'{hud_w}x{hud_h}+{max(12, sw - hud_w - 18)}+14')

header = tk.Label(root, text='AXX OMEGA LIVE EVIDENCE', fg='#58a6ff', bg='#0b101b', font=('Segoe UI', 10, 'bold'), anchor='w')
header.pack(fill='x', padx=10, pady=(6, 2))
meta_lbl = tk.Label(root, text='', fg='#cbd5e1', bg='#0b101b', font=('Consolas', 8), anchor='w', justify='left')
meta_lbl.pack(fill='x', padx=10)
act_lbl = tk.Label(root, text='', fg='#34d399', bg='#111827', font=('Segoe UI', 9, 'bold'), anchor='w', justify='left', padx=6, pady=4)
act_lbl.pack(fill='x', padx=10, pady=4)
detail_lbl = tk.Label(root, text='', fg='#e2e8f0', bg='#0b101b', font=('Consolas', 8), anchor='w', justify='left', wraplength=440)
detail_lbl.pack(fill='x', padx=10, pady=2)

# Magic Pen hollow highlight window + logical Act cursor badge
pen_win = tk.Toplevel(root)
pen_win.overrideredirect(True)
pen_win.attributes('-topmost', True)
pen_win.configure(bg='#010101')
try:
    pen_win.attributes('-transparentcolor', '#010101')
except Exception:
    pass
pen_canvas = tk.Canvas(pen_win, bg='#010101', highlightthickness=0)
pen_canvas.pack(fill='both', expand=True)
pen_win.withdraw()

badge_win = tk.Toplevel(root)
badge_win.overrideredirect(True)
badge_win.attributes('-topmost', True)
badge_win.configure(bg='#0f172a')
badge_lbl = tk.Label(badge_win, text='', fg='#f8fafc', bg='#0f172a', font=('Segoe UI', 8, 'bold'), padx=6, pady=2, bd=1, relief='solid')
badge_lbl.pack()
badge_win.withdraw()

def poll():
    try:
        if state_file.is_file():
            data = json.loads(state_file.read_text(encoding='utf-8'))
            if data.get('stop'):
                root.destroy()
                return
            meta_lbl.config(text=f"RUN: {data.get('run_id','')} | v{data.get('version','')} ({str(data.get('commit',''))[:7]}) | {data.get('elapsed_s',0):.1f}s")
            act_lbl.config(
                text=f"[{data.get('act_id','AXX')}] {data.get('exec_state','')} | {data.get('verdict','NOT_VERIFIED')}",
                fg=data.get('accent', '#34d399'),
            )
            detail_lbl.config(
                text=(
                    f"Mission: {data.get('mission_id','')}\n"
                    f"Action:  {str(data.get('action',''))[:68]}\n"
                    f"Model:   {data.get('model','none')} @ {data.get('provider','local')}\n"
                    f"Res/Inf: inf={data.get('inferences',0)} | {data.get('resources','CPU/RAM live')}"
                )
            )
            mp = data.get('magic_pen')
            if mp and mp.get('visible'):
                bx, by, bw, bh = int(mp['x']), int(mp['y']), max(20, int(mp['width'])), max(16, int(mp['height']))
                pad = 6
                gx, gy, gw, gh = max(0, bx - pad), max(0, by - pad), bw + pad * 2, bh + pad * 2
                pen_win.geometry(f'{gw}x{gh}+{gx}+{gy}')
                pen_canvas.delete('all')
                pen_canvas.create_rectangle(2, 2, gw - 2, gh - 2, outline='#38bdf8', width=3)
                pen_win.deiconify()
                badge_lbl.config(text=f"Magic Pen · {mp.get('label', 'target')} ({data.get('act_id','OPERATOR')})", fg='#38bdf8')
                badge_win.geometry(f'+{gx}+{max(0, gy - 26)}')
                badge_win.deiconify()
            else:
                pen_win.withdraw()
                lc = data.get('logical_cursor')
                if lc and lc.get('visible'):
                    badge_lbl.config(text=f"{lc.get('act_id','ACT')} · {lc.get('state','')}", fg=lc.get('accent','#fbbf24'))
                    badge_win.geometry(f"+{int(lc['x'])}+{int(lc['y'])}")
                    badge_win.deiconify()
                else:
                    badge_win.withdraw()
    except Exception:
        pass
    root.after(100, poll)

root.after(80, poll)
root.mainloop()
"""

FIXTURE_SCRIPT = r"""
import ctypes as C
from ctypes import wintypes as W
import json, random, sys
from pathlib import Path

save_path = Path(sys.argv[1])
seed = int(sys.argv[2])
rng = random.Random(seed)
ox = rng.randint(80, 240)
oy = rng.randint(100, 220)
bx = rng.randint(18, 52)
by = rng.randint(95, 130)

user, kernel = C.windll.user32, C.windll.kernel32
try:
    user.SetThreadDpiAwarenessContext(C.c_void_p(-4))
except Exception:
    pass

WNDPROC = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
user.DefWindowProcW.argtypes = (W.HWND, W.UINT, W.WPARAM, W.LPARAM)
user.DefWindowProcW.restype = C.c_ssize_t
user.CreateWindowExW.restype = W.HWND
user.CreateWindowExW.argtypes = (W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int,
                                 W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
user.GetWindowTextW.argtypes = (W.HWND, W.LPWSTR, C.c_int)
user.SetWindowTextW.argtypes = (W.HWND, W.LPCWSTR)

SAVE_ID, APPLY1_ID, APPLY2_ID = 201, 202, 203
edit_hwnd = None
status_hwnd = None


class WNDCLASS(C.Structure):
    _fields_ = [('style', W.UINT), ('proc', WNDPROC), ('cls', C.c_int), ('wnd', C.c_int), ('instance', W.HINSTANCE),
                ('icon', W.HICON), ('cursor', W.HANDLE), ('background', W.HBRUSH), ('menu', W.LPCWSTR), ('name', W.LPCWSTR)]


@WNDPROC
def proc(hwnd, msg, wparam, lparam):
    if msg == 0x0111:  # WM_COMMAND
        cid = wparam & 0xFFFF
        if cid == SAVE_ID:
            buf = C.create_unicode_buffer(256)
            user.GetWindowTextW(edit_hwnd, buf, 256)
            val = buf.value.strip() or 'A-950'
            save_path.parent.mkdir(parents=True, exist_ok=True)
            save_path.write_text(json.dumps({'saved_value': val, 'seed': seed}), encoding='utf-8')
            user.SetWindowTextW(status_hwnd, f'GUARDADO OK: {val}')
            return 0
        if cid in (APPLY1_ID, APPLY2_ID):
            user.SetWindowTextW(status_hwnd, f'APLICADO_{cid}')
            return 0
    if msg == 0x0002:
        user.PostQuitMessage(0)
        return 0
    return user.DefWindowProcW(hwnd, msg, wparam, lparam)


instance = kernel.GetModuleHandleW(None)
cls = WNDCLASS(0, proc, 0, 0, instance, None, user.LoadCursorW(None, C.c_void_p(32512)), C.c_void_p(16), None, 'AxxOmegaWin32')
user.RegisterClassW(C.byref(cls))
main = user.CreateWindowExW(0x8, 'AxxOmegaWin32', 'AXX OMEGA Materials Console', 0x10CF0000, ox, oy, 540, 260, None, None, instance, None)
user.CreateWindowExW(0, 'STATIC', 'OMEGA Architectural Materials Entry', 0x50000000, bx, 16, 420, 24, main, None, instance, None)
edit_hwnd = user.CreateWindowExW(0x200, 'EDIT', 'A-950-OMEGA', 0x50810080, bx, 46, 360, 28, main, C.c_void_p(200), instance, None)
status_hwnd = user.CreateWindowExW(0, 'STATIC', 'READY', 0x50000000, bx, by + 48, 420, 26, main, None, instance, None)
user.CreateWindowExW(0, 'BUTTON', 'Guardar registro', 0x50010000, bx, by, 150, 36, main, C.c_void_p(SAVE_ID), instance, None)
user.CreateWindowExW(0, 'BUTTON', 'Aplicar', 0x50010000, bx + 165, by, 95, 36, main, C.c_void_p(APPLY1_ID), instance, None)
user.CreateWindowExW(0, 'BUTTON', 'Aplicar', 0x50010000, bx + 275, by, 95, 36, main, C.c_void_p(APPLY2_ID), instance, None)

msg = W.MSG()
while user.GetMessageW(C.byref(msg), None, 0, 0) > 0:
    user.TranslateMessage(C.byref(msg))
    user.DispatchMessageW(C.byref(msg))
"""

ACT_ORDER = ['ATLAS', 'FORGE', 'PRISM', 'SCOUT', 'LEDGER', 'CHRONOS', 'SENTINEL', 'ARCHIVE', 'OPERATOR', 'PULSE', 'MUSE', 'FLOW']


class OmegaOverlayProcess:
    """Real Win32 transparent telemetry HUD + Magic Pen highlight overlay driven strictly by runtime events."""

    def __init__(self, run_dir: Path, run_id: str, mission_id: str, version: str, commit: str, *, enabled: bool = False, diagnostic_hud: bool | None = None):
        self.run_dir = Path(run_dir).resolve()
        diag = diagnostic_hud if diagnostic_hud is not None else (os.environ.get('AXX_OMEGA_DIAGNOSTIC_HUD') == '1')
        # Keep the legacy Tkinter corner HUD strictly opt-in for explicit diagnostic mode.
        self.enabled = bool(enabled and diag and os.name == 'nt')
        self.state_file = self.run_dir / '_overlay_state.json'
        self.script_file = self.run_dir / '_omega_hud.py'
        self.proc: subprocess.Popen | None = None
        self.t0 = time.monotonic()
        self.inferences = 0
        self.state: dict[str, Any] = {
            'run_id': run_id,
            'mission_id': mission_id,
            'version': version,
            'commit': commit,
            'elapsed_s': 0.0,
            'act_id': 'AXX',
            'accent': '#58a6ff',
            'exec_state': 'inicializando',
            'verdict': 'NOT_VERIFIED',
            'action': 'Iniciando entorno OMEGA',
            'model': 'none',
            'provider': 'local',
            'inferences': 0,
            'resources': 'CPU/RAM live',
            'magic_pen': None,
            'logical_cursor': None,
            'stop': False,
        }

    def start(self) -> None:
        if not self.enabled:
            return
        self.script_file.write_text(HUD_SCRIPT, encoding='utf-8')
        self._flush()
        self.proc = subprocess.Popen(
            [sys.executable, str(self.script_file), str(self.state_file)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(0.35)

    def update(self, **fields: Any) -> None:
        act = fields.get('act_id', self.state['act_id'])
        if act in ACT_ORDER:
            pal = CANONICAL_AXX_PALETTES[ACT_ORDER.index(act) % len(CANONICAL_AXX_PALETTES)]
            fields.setdefault('accent', pal['accent'])
        self.state.update(fields)
        self.state['elapsed_s'] = round(time.monotonic() - self.t0, 2)
        self._flush()

    def _flush(self) -> None:
        if not self.enabled:
            return
        tmp = self.state_file.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.state, ensure_ascii=False), encoding='utf-8')
        os.replace(tmp, self.state_file)

    def stop(self) -> None:
        if not self.enabled:
            return
        self.state['stop'] = True
        try:
            self._flush()
        except OSError:
            pass
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        for f in (self.state_file, self.script_file):
            f.unlink(missing_ok=True)


class OmegaMaterialsFixtureApp:
    """Real Win32 desktop GUI target app with randomized button geometry per launch."""

    def __init__(self, run_dir: Path, save_path: Path, seed: int | None = None):
        self.run_dir = Path(run_dir).resolve()
        self.save_path = Path(save_path).resolve()
        self.seed = seed if seed is not None else random.randint(100, 999999)
        self.script_path = self.run_dir / '_omega_fixture_app.py'
        self.proc: subprocess.Popen | None = None
        self.window_row: dict | None = None

    def launch(self, timeout_s: float = 10.0) -> dict:
        self.script_path.write_text(FIXTURE_SCRIPT, encoding='utf-8')
        self.proc = subprocess.Popen(
            [sys.executable, str(self.script_path), str(self.save_path), str(self.seed)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            for row in uia.list_windows():
                if row['pid'] == self.proc.pid and 'AXX OMEGA Materials Console' in row.get('title', ''):
                    self.window_row = row
                    return row
            time.sleep(0.05)
        self.close()
        raise RuntimeError('AXX OMEGA Materials Console window did not appear')

    def close(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            try:
                self.proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                pass
        self.script_path.unlink(missing_ok=True)
