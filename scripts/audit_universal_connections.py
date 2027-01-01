"""Honest local & live probe for Axx's 17 universal integration targets.

Rules:
- Never print, log, store, or return any API key, token, cookie, header value,
  credential payload, or secret-bearing env var value.
- Never mark a platform connected merely because it appears in a catalog.
- Read-only probes only; never modifies credentials, processes, or configs.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

LOCAL_APPDATA = Path(os.environ.get("LOCALAPPDATA", ""))
APPDATA = Path(os.environ.get("APPDATA", ""))
USERPROFILE = Path(os.environ.get("USERPROFILE", ""))
AXX_DATA = LOCAL_APPDATA / "Axx"
PROVIDERS_PATH = AXX_DATA / "providers.json"
DEFAULT_OUTPUT = REPO_ROOT / "build" / "dive-support" / "connections-audit.json"

ALLOWED_STATUSES = {
    "CONNECTED_VERIFIED",
    "AUTH_EXPIRED",
    "INSTALLED_LOCAL",
    "NEEDS_AUTH",
    "NOT_INSTALLED",
    "OFFLINE",
}


def _ms(t0: float) -> float:
    return round(max(0.0, (time.perf_counter() - t0) * 1000.0), 1)


def _run_cmd(args: list[str], timeout: float = 6.0) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip(),
            "stderr": (proc.stderr or "").strip(),
            "latency_ms": _ms(t0),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": "timeout", "latency_ms": _ms(t0)}
    except FileNotFoundError:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": "not_found", "latency_ms": _ms(t0)}
    except Exception as exc:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": type(exc).__name__, "latency_ms": _ms(t0)}


def _http_probe(url: str, *, headers: dict[str, str] | None = None, timeout: float = 6.0) -> dict[str, Any]:
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(256 * 1024)
            return {
                "ok": 200 <= resp.status < 300,
                "http_status": resp.status,
                "bytes": len(raw),
                "body": raw,
                "error": None,
                "latency_ms": _ms(t0),
            }
    except urllib.error.HTTPError as exc:
        return {
            "ok": False,
            "http_status": exc.code,
            "bytes": 0,
            "body": b"",
            "error": f"HTTP {exc.code}",
            "latency_ms": _ms(t0),
        }
    except Exception as exc:
        return {
            "ok": False,
            "http_status": None,
            "bytes": 0,
            "body": b"",
            "error": type(exc).__name__,
            "latency_ms": _ms(t0),
        }


def _load_providers() -> list[dict[str, Any]]:
    if not PROVIDERS_PATH.is_file():
        return []
    try:
        data = json.loads(PROVIDERS_PATH.read_text(encoding="utf-8"))
        rows = data.get("providers", [])
        return [r for r in rows if isinstance(r, dict)]
    except Exception:
        return []


def _vault_check(entry: dict[str, Any]) -> tuple[str, str | None]:
    """Return (vault_state, secret_in_memory_only). Caller MUST NOT log secret."""
    ref = str(entry.get("api_key_env") or "")
    if not ref.startswith("AXX_API_"):
        return ("ENV_ONLY" if ref else "NO_REF", None)
    try:
        from backend.inference.vault import CredentialVault

        vault = CredentialVault(PROVIDERS_PATH)
        status = vault.status(entry)
        state = str(status.get("state") or "UNAVAILABLE")
        if state != "STORED_PROTECTED":
            return (state, None)
        return (state, vault.api_key(entry))
    except Exception:
        return ("UNAVAILABLE", None)


def _start_apps_matches(patterns: list[str]) -> list[str]:
    script = (
        "$p = @(" + ",".join(f"'{x}'" for x in patterns) + "); "
        "Get-StartApps | Where-Object { $n = $_.Name.ToLower(); "
        "($p | Where-Object { $n -like ('*' + $_ + '*') }).Count -gt 0 } | "
        "Select-Object -ExpandProperty Name"
    )
    res = _run_cmd(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=10.0)
    if not res["ok"]:
        return []
    return sorted({line.strip() for line in res["stdout"].splitlines() if line.strip()})


def _active_processes(names: list[str]) -> list[str]:
    script = (
        "Get-Process -ErrorAction SilentlyContinue | "
        "Select-Object -ExpandProperty ProcessName | Sort-Object -Unique"
    )
    res = _run_cmd(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=6.0)
    if not res["ok"]:
        return []
    found = []
    procs = {line.strip().lower() for line in res["stdout"].splitlines() if line.strip()}
    for name in names:
        needle = name.lower()
        if any(needle in p for p in procs):
            found.append(name)
    return found


def _read_mcp_server_names(path: Path) -> list[str]:
    """Extract ONLY MCP server keys from a JSON config; never read env/headers/tokens."""
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return []
    names: set[str] = set()
    if isinstance(data, dict):
        for key in ("mcpServers", "mcp_servers", "servers"):
            sub = data.get(key)
            if isinstance(sub, dict):
                names.update(str(k) for k in sub.keys() if isinstance(k, str))
    return sorted(names)


def _all_mcp_names() -> dict[str, list[str]]:
    candidates = {
        "gemini_config": USERPROFILE / ".gemini" / "config" / "mcp_config.json",
        "gemini_ide": USERPROFILE / ".gemini" / "antigravity-ide" / "mcp_config.json",
        "gemini_backup": USERPROFILE / ".gemini" / "antigravity-backup" / "mcp_config.json",
        "claude_json": USERPROFILE / ".claude.json",
        "claude_settings": USERPROFILE / ".claude" / "settings.json",
        "codex_config": USERPROFILE / ".codex" / "config.toml",
    }
    out: dict[str, list[str]] = {}
    for label, path in candidates.items():
        if not path.is_file():
            continue
        if path.suffix == ".json":
            names = _read_mcp_server_names(path)
            if names:
                out[label] = names
        elif path.suffix == ".toml":
            # Parse only section headers [mcp_servers.<name>]
            names = []
            try:
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    s = line.strip()
                    if s.startswith("[mcp_servers.") and s.endswith("]"):
                        sec = s[len("[mcp_servers.") : -1].split(".")[0].strip().strip('"')
                        if sec and sec not in names:
                            names.append(sec)
            except Exception:
                pass
            if names:
                out[label] = sorted(names)
    return out


def _mcp_hits(mcp_map: dict[str, list[str]], keywords: tuple[str, ...]) -> list[str]:
    hits = set()
    for src, names in mcp_map.items():
        for name in names:
            low = name.lower()
            if any(k in low for k in keywords):
                hits.add(f"{src}:{name}")
    return sorted(hits)


def _record(
    platform_id: str,
    status: str,
    latency_ms: float,
    details: dict[str, Any],
    missing_requirements: list[str],
) -> dict[str, Any]:
    if status not in ALLOWED_STATUSES:
        raise ValueError(f"Invalid status: {status}")
    return {
        "platform": platform_id,
        "status": status,
        "latency_ms": round(latency_ms, 1),
        "details": details,
        "missing_requirements": missing_requirements,
    }


def _existing_paths(paths: list[Path]) -> list[str]:
    return [str(p) for p in paths if p.exists()]


# ---------------------------------------------------------------------------
# Probes (17 platforms)
# ---------------------------------------------------------------------------


def probe_ollama_cloud(providers: list[dict[str, Any]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    cloud_entries = [
        p for p in providers
        if p.get("kind") == "ollama_cloud" or "ollama.com" in str(p.get("base_url") or "")
    ]
    results = []
    verified_count = 0
    expired_count = 0
    for entry in cloud_entries:
        name = str(entry.get("name") or "")
        vault_state, secret = _vault_check(entry)
        row: dict[str, Any] = {
            "name": name,
            "model": entry.get("model"),
            "enabled": entry.get("enabled") is True,
            "vault_state": vault_state,
            "api_balance_status": None,
            "v1_models_status": None,
            "v1_models_count": None,
            "entry_status": "NEEDS_AUTH",
        }
        if secret:
            headers = {"Authorization": "Bearer " + secret, "Accept": "application/json"}
            bal = _http_probe("https://ollama.com/api/balance", headers=headers, timeout=8.0)
            mod = _http_probe("https://ollama.com/v1/models", headers=headers, timeout=8.0)
            row["api_balance_status"] = bal["http_status"]
            row["api_balance_latency_ms"] = bal["latency_ms"]
            row["v1_models_status"] = mod["http_status"]
            row["v1_models_latency_ms"] = mod["latency_ms"]
            if mod["ok"]:
                try:
                    payload = json.loads(mod["body"].decode("utf-8", errors="replace"))
                    items = payload.get("data")
                    if isinstance(items, list):
                        row["v1_models_count"] = len(items)
                except Exception:
                    pass
            if bal["http_status"] == 200:
                row["entry_status"] = "CONNECTED_VERIFIED"
                verified_count += 1
            elif bal["http_status"] in (401, 403):
                row["entry_status"] = "AUTH_EXPIRED"
                expired_count += 1
            elif mod["http_status"] == 200:
                row["entry_status"] = "NEEDS_AUTH"
            else:
                row["entry_status"] = "OFFLINE"
            # Release secret reference immediately
            del secret
        elif vault_state == "INVALID_CREDENTIAL":
            row["entry_status"] = "AUTH_EXPIRED"
            expired_count += 1
        results.append(row)

    missing = []
    if not cloud_entries:
        status = "NOT_INSTALLED"
        missing.append("No ollama_cloud entry in %LOCALAPPDATA%\\Axx\\providers.json")
    elif verified_count > 0:
        status = "CONNECTED_VERIFIED"
        for r in results:
            if r["entry_status"] == "AUTH_EXPIRED":
                missing.append(
                    f"Entry '{r['name']}' returned HTTP {r['api_balance_status']} on /api/balance; rotate or disable so it does not shadow verified entries"
                )
    elif expired_count > 0:
        status = "AUTH_EXPIRED"
        missing.append("All configured ollama_cloud keys returned 401/403; rotate API key in ollama.com/settings/keys")
    else:
        status = "NEEDS_AUTH"
        missing.append("Configure a valid ollama_cloud API key in CredentialVault")

    first_enabled = next((r["name"] for r in results if r["enabled"]), None)
    return _record(
        "ollama_cloud",
        status,
        _ms(t0),
        {
            "entries": results,
            "verified_count": verified_count,
            "expired_count": expired_count,
            "first_enabled_entry": first_enabled,
            "shadowing_risk": bool(
                results
                and first_enabled
                and any(r["name"] == first_enabled and r["entry_status"] == "AUTH_EXPIRED" for r in results)
                and verified_count > 0
            ),
        },
        missing,
    )


def probe_google_workspace(providers: list[dict[str, Any]], mcp_map: dict[str, list[str]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    cred_dir = AXX_DATA / "credentials"
    oauth_files = sorted(p.name for p in cred_dir.glob("AXX_OAUTH_*.bin")) if cred_dir.is_dir() else []
    google_files = []
    if AXX_DATA.is_dir():
        for pat in ("*google*", "*workspace*", "*gdrive*", "*gmail*", "*oauth*"):
            for p in AXX_DATA.glob(pat):
                google_files.append(p.name)
    gemini_entries = [
        {
            "name": p.get("name"),
            "model": p.get("model"),
            "enabled": p.get("enabled") is True,
            "native_only": p.get("native_only") is True,
            "vault_state": _vault_check(p)[0],
        }
        for p in providers
        if p.get("kind") == "gemini"
    ]
    mcp_hits = _mcp_hits(mcp_map, ("google", "gmail", "drive", "calendar", "sheets", "docs", "workspace"))
    if oauth_files:
        status = "NEEDS_AUTH"
        missing = ["OAuth DPAPI blob present; live token validity/refresh probe not executed without explicit user session"]
    elif mcp_hits:
        status = "NEEDS_AUTH"
        missing = ["MCP server references found; Google Workspace OAuth DPAPI record missing in %LOCALAPPDATA%\\Axx\\credentials"]
    else:
        status = "NEEDS_AUTH" if gemini_entries else "NOT_INSTALLED"
        missing = [
            "No AXX_OAUTH_* DPAPI entry in %LOCALAPPDATA%\\Axx\\credentials",
            "No local Google Workspace OAuth client config found in %LOCALAPPDATA%\\Axx",
        ]
        if gemini_entries:
            missing.append("Gemini API key in Vault does not grant Google Workspace (Gmail/Drive/Calendar) OAuth access")
    return _record(
        "google_workspace",
        status,
        _ms(t0),
        {
            "oauth_vault_entries": oauth_files,
            "axx_google_config_files": sorted(set(google_files)),
            "gemini_vault_entries_separate": gemini_entries,
            "mcp_references": mcp_hits,
        },
        missing,
    )


def probe_github(mcp_map: dict[str, list[str]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    gh_path = shutil.which("gh")
    auth_ok = False
    auth_state = "not_checked"
    version = None
    if gh_path:
        ver = _run_cmd([gh_path, "--version"], timeout=4.0)
        version = ver["stdout"].splitlines()[0].strip() if ver["ok"] and ver["stdout"] else None
        auth = _run_cmd([gh_path, "auth", "status"], timeout=6.0)
        auth_ok = auth["ok"]
        combined = (auth["stdout"] + "\n" + auth["stderr"]).lower()
        if auth_ok:
            auth_state = "authenticated"
        elif "not logged in" in combined or "no oauth token" in combined or "token is invalid" in combined:
            auth_state = "not_authenticated"
        else:
            auth_state = f"exit_{auth['returncode']}"
    env_present = {k: bool(os.environ.get(k)) for k in ("GITHUB_TOKEN", "GH_TOKEN")}
    cred_dir = AXX_DATA / "credentials"
    vault_github = sorted(p.name for p in cred_dir.glob("*GITHUB*")) if cred_dir.is_dir() else []
    mcp_hits = _mcp_hits(mcp_map, ("github",))
    missing = []
    if auth_ok:
        status = "CONNECTED_VERIFIED"
    elif gh_path:
        status = "NEEDS_AUTH"
        missing.append("Run 'gh auth login' or configure a scoped GitHub token in Vault")
    elif any(env_present.values()) or vault_github:
        status = "NEEDS_AUTH"
        missing.append("Install gh CLI or verify token validity via GitHub API")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install GitHub CLI (gh) and authenticate with 'gh auth login'")
    return _record(
        "github",
        status,
        _ms(t0),
        {
            "gh_path": gh_path,
            "gh_version": version,
            "gh_auth_state": auth_state,
            "env_token_present": env_present,
            "vault_github_files": vault_github,
            "mcp_references": mcp_hits,
        },
        missing,
    )


def probe_figma(start_apps: list[str], mcp_map: dict[str, list[str]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    paths = _existing_paths([
        LOCAL_APPDATA / "Figma" / "Figma.exe",
        LOCAL_APPDATA / "Figma",
        APPDATA / "Figma",
    ])
    app_hits = [a for a in start_apps if "figma" in a.lower()]
    cred_dir = AXX_DATA / "credentials"
    vault_hits = sorted(p.name for p in cred_dir.glob("*FIGMA*")) if cred_dir.is_dir() else []
    env_present = bool(os.environ.get("FIGMA_ACCESS_TOKEN") or os.environ.get("FIGMA_TOKEN"))
    mcp_hits = _mcp_hits(mcp_map, ("figma",))
    missing = []
    if paths or app_hits:
        status = "INSTALLED_LOCAL"
        if not (vault_hits or env_present or mcp_hits):
            missing.append("Configure Figma Personal Access Token or Figma MCP server for API control")
    elif mcp_hits or vault_hits or env_present:
        status = "NEEDS_AUTH"
        missing.append("Verify Figma token/MCP live access")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install Figma desktop app or configure Figma MCP server + token")
    return _record(
        "figma",
        status,
        _ms(t0),
        {"paths": paths, "start_apps": app_hits, "vault_files": vault_hits, "env_token_present": env_present, "mcp_references": mcp_hits},
        missing,
    )


def probe_notion(start_apps: list[str], mcp_map: dict[str, list[str]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    paths = _existing_paths([
        LOCAL_APPDATA / "Programs" / "Notion" / "Notion.exe",
        LOCAL_APPDATA / "Programs" / "Notion",
        APPDATA / "Notion",
    ])
    app_hits = [a for a in start_apps if "notion" in a.lower()]
    cred_dir = AXX_DATA / "credentials"
    vault_hits = sorted(p.name for p in cred_dir.glob("*NOTION*")) if cred_dir.is_dir() else []
    env_present = bool(os.environ.get("NOTION_API_KEY") or os.environ.get("NOTION_TOKEN"))
    mcp_hits = _mcp_hits(mcp_map, ("notion",))
    missing = []
    if paths or app_hits:
        status = "INSTALLED_LOCAL"
        if not (vault_hits or env_present or mcp_hits):
            missing.append("Configure Notion integration token or Notion MCP server for API access")
    elif mcp_hits or vault_hits or env_present:
        status = "NEEDS_AUTH"
        missing.append("Verify Notion integration token/MCP live access")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install Notion desktop app or configure Notion MCP server + integration token")
    return _record(
        "notion",
        status,
        _ms(t0),
        {"paths": paths, "start_apps": app_hits, "vault_files": vault_hits, "env_token_present": env_present, "mcp_references": mcp_hits},
        missing,
    )


def probe_obsidian(start_apps: list[str], mcp_map: dict[str, list[str]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    cfg = APPDATA / "obsidian" / "obsidian.json"
    vaults = []
    if cfg.is_file():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8", errors="replace"))
            raw_vaults = data.get("vaults") or {}
            if isinstance(raw_vaults, dict):
                for vid, info in raw_vaults.items():
                    if isinstance(info, dict):
                        vpath = Path(str(info.get("path") or ""))
                        vaults.append({
                            "id": str(vid)[:12],
                            "name": vpath.name,
                            "exists": vpath.is_dir(),
                            "open": bool(info.get("open")),
                        })
        except Exception:
            pass
    paths = _existing_paths([
        LOCAL_APPDATA / "Programs" / "obsidian" / "Obsidian.exe",
        LOCAL_APPDATA / "Obsidian" / "Obsidian.exe",
        Path("C:/Program Files/Obsidian/Obsidian.exe"),
    ])
    app_hits = [a for a in start_apps if "obsidian" in a.lower()]
    mcp_hits = _mcp_hits(mcp_map, ("obsidian",))
    existing_vaults = [v for v in vaults if v["exists"]]
    missing = []
    if existing_vaults and (paths or app_hits):
        status = "INSTALLED_LOCAL"
        missing.append("Optional: enable Obsidian Local REST API or MCP server if programmatic live editing is desired")
    elif paths or app_hits:
        status = "INSTALLED_LOCAL"
        missing.append("No existing Obsidian vault folder registered in %APPDATA%\\obsidian\\obsidian.json")
    elif existing_vaults:
        status = "INSTALLED_LOCAL"
        missing.append("Obsidian vault folder(s) exist, but desktop executable was not found in standard paths")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install Obsidian and create/open a vault")
    return _record(
        "obsidian",
        status,
        _ms(t0),
        {
            "config_exists": cfg.is_file(),
            "vault_count": len(vaults),
            "existing_vault_count": len(existing_vaults),
            "vaults": vaults,
            "paths": paths,
            "start_apps": app_hits,
            "mcp_references": mcp_hits,
        },
        missing,
    )


def probe_blender() -> dict[str, Any]:
    t0 = time.perf_counter()
    exe = shutil.which("blender")
    found_paths: list[str] = [exe] if exe else []
    bf = Path("C:/Program Files/Blender Foundation")
    if bf.is_dir():
        for p in sorted(bf.glob("Blender*/blender.exe")):
            if str(p) not in found_paths:
                found_paths.append(str(p))
    version = None
    if found_paths:
        ver = _run_cmd([found_paths[0], "--version"], timeout=8.0)
        version = ver["stdout"].splitlines()[0].strip() if ver["ok"] and ver["stdout"] else None
        status = "INSTALLED_LOCAL"
        missing: list[str] = []
    else:
        status = "NOT_INSTALLED"
        missing = ["Install Blender (blender.exe not found on PATH or C:\\Program Files\\Blender Foundation)"]
    return _record("blender", status, _ms(t0), {"paths": found_paths, "version": version}, missing)


def probe_freecad() -> dict[str, Any]:
    t0 = time.perf_counter()
    exe = shutil.which("FreeCADCmd") or shutil.which("freecadcmd") or shutil.which("FreeCAD")
    found_paths: list[str] = [exe] if exe else []
    pf = Path("C:/Program Files")
    if pf.is_dir():
        for d in sorted(pf.glob("FreeCAD*")):
            for cand in (d / "bin" / "FreeCADCmd.exe", d / "bin" / "freecadcmd.exe", d / "bin" / "FreeCAD.exe"):
                if cand.is_file() and str(cand) not in found_paths:
                    found_paths.append(str(cand))
    if found_paths:
        status = "INSTALLED_LOCAL"
        missing: list[str] = []
    else:
        status = "NOT_INSTALLED"
        missing = ["Install FreeCAD (FreeCADCmd.exe not found on PATH or C:\\Program Files\\FreeCAD*)"]
    return _record("freecad", status, _ms(t0), {"paths": found_paths}, missing)


def probe_comfyui() -> dict[str, Any]:
    t0 = time.perf_counter()
    http = _http_probe("http://127.0.0.1:8188/system_stats", timeout=2.5)
    common_paths = _existing_paths([
        USERPROFILE / "ComfyUI",
        USERPROFILE / "Desktop" / "ComfyUI",
        Path("C:/ComfyUI"),
        Path("C:/ComfyUI_windows_portable"),
        LOCAL_APPDATA / "Programs" / "ComfyUI",
        LOCAL_APPDATA / "Programs" / "@comfyorgcomfyui-electron",
    ])
    missing = []
    if http["ok"]:
        status = "CONNECTED_VERIFIED"
    elif common_paths:
        status = "OFFLINE"
        missing.append("ComfyUI files found locally, but http://127.0.0.1:8188/system_stats is not responding; start ComfyUI server")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install ComfyUI and run local server on 127.0.0.1:8188")
    return _record(
        "comfyui",
        status,
        _ms(t0),
        {"endpoint": "http://127.0.0.1:8188/system_stats", "http_status": http["http_status"], "error": http["error"], "paths": common_paths},
        missing,
    )


def probe_n8n() -> dict[str, Any]:
    t0 = time.perf_counter()
    http = _http_probe("http://127.0.0.1:5678/healthz", timeout=2.5)
    cli = shutil.which("n8n")
    version = None
    if cli:
        ver = _run_cmd([cli, "--version"], timeout=5.0)
        version = ver["stdout"].splitlines()[0].strip() if ver["ok"] and ver["stdout"] else None
    missing = []
    if http["ok"]:
        status = "CONNECTED_VERIFIED"
    elif cli:
        status = "OFFLINE"
        missing.append("n8n CLI installed, but http://127.0.0.1:5678/healthz is not responding; start n8n")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install n8n CLI/Docker or point Axx to a running n8n instance on port 5678")
    return _record(
        "n8n",
        status,
        _ms(t0),
        {"endpoint": "http://127.0.0.1:5678/healthz", "http_status": http["http_status"], "error": http["error"], "cli_path": cli, "version": version},
        missing,
    )


def probe_ffmpeg() -> dict[str, Any]:
    t0 = time.perf_counter()
    exe = shutil.which("ffmpeg")
    version = None
    if exe:
        ver = _run_cmd([exe, "-version"], timeout=4.0)
        version = ver["stdout"].splitlines()[0].strip() if ver["ok"] and ver["stdout"] else None
        status = "INSTALLED_LOCAL"
        missing: list[str] = []
    else:
        status = "NOT_INSTALLED"
        missing = ["Install ffmpeg and add ffmpeg.exe to PATH"]
    return _record("ffmpeg", status, _ms(t0), {"path": exe, "version": version}, missing)


def probe_antigravity(procs: list[str]) -> dict[str, Any]:
    t0 = time.perf_counter()
    exe = shutil.which("agy") or shutil.which("agy.exe")
    if not exe:
        fallback = LOCAL_APPDATA / "Programs" / "Antigravity" / "bin" / "agy.cmd"
        if fallback.is_file():
            exe = str(fallback)
    version = None
    models_count = None
    models_ok = None
    mcp_ok = None
    mcp_lines: list[str] = []
    if exe:
        v = _run_cmd([exe, "--version"], timeout=6.0)
        if v["ok"] and v["stdout"]:
            version = v["stdout"].splitlines()[0].strip()
        m = _run_cmd([exe, "models"], timeout=8.0)
        models_ok = m["ok"]
        if m["ok"] and m["stdout"]:
            models_count = len([l for l in m["stdout"].splitlines() if l.strip()])
        mc = _run_cmd([exe, "mcp", "list"], timeout=8.0)
        mcp_ok = mc["ok"]
        if mc["ok"] and mc["stdout"]:
            # Keep only server identifier token (first whitespace-separated column / before colon)
            for line in mc["stdout"].splitlines():
                s = line.strip()
                if s and not s.lower().startswith(("no ", "checking")):
                    mcp_lines.append(s[:80])
    active = [p for p in procs if p in ("antigravity", "agy")]
    missing = []
    if exe and (models_ok or mcp_ok):
        status = "CONNECTED_VERIFIED"
    elif exe:
        status = "INSTALLED_LOCAL"
        missing.append("agy CLI found, but 'agy models' / 'agy mcp list' did not return ok")
    elif active:
        status = "INSTALLED_LOCAL"
        missing.append("Antigravity process detected, but agy CLI not found on PATH")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install Antigravity CLI (agy.exe) on PATH")
    return _record(
        "antigravity",
        status,
        _ms(t0),
        {
            "cli_path": exe,
            "version": version,
            "models_ok": models_ok,
            "models_count": models_count,
            "mcp_list_ok": mcp_ok,
            "mcp_list_preview": mcp_lines[:20],
            "active_processes": active,
        },
        missing,
    )


def probe_codex(procs: list[str]) -> dict[str, Any]:
    t0 = time.perf_counter()
    exe = shutil.which("codex") or shutil.which("codex.cmd") or shutil.which("codex.exe")
    version = None
    if exe:
        v = _run_cmd([exe, "--version"], timeout=6.0)
        version = v["stdout"].splitlines()[0].strip() if v["ok"] and v["stdout"] else None
    active = [p for p in procs if p == "codex"]
    missing = []
    if exe and version:
        status = "INSTALLED_LOCAL"
        missing.append("CLI installed; live auth/inference probe not executed to avoid consuming credits")
    elif exe:
        status = "INSTALLED_LOCAL"
        missing.append("codex binary found, but '--version' did not succeed")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install OpenAI Codex CLI on PATH")
    return _record("codex", status, _ms(t0), {"cli_path": exe, "version": version, "active_processes": active}, missing)


def probe_claude_code(procs: list[str]) -> dict[str, Any]:
    t0 = time.perf_counter()
    exe = shutil.which("claude") or shutil.which("claude.cmd") or shutil.which("claude.exe")
    version = None
    if exe:
        v = _run_cmd([exe, "--version"], timeout=6.0)
        version = v["stdout"].splitlines()[0].strip() if v["ok"] and v["stdout"] else None
    active = [p for p in procs if p == "claude"]
    missing = []
    if exe and version:
        status = "INSTALLED_LOCAL"
        missing.append("CLI installed; live auth/inference probe not executed to avoid consuming credits")
    elif exe:
        status = "INSTALLED_LOCAL"
        missing.append("claude binary found, but '--version' did not succeed")
    else:
        status = "NOT_INSTALLED"
        missing.append("Install Claude Code CLI on PATH")
    return _record("claude_code", status, _ms(t0), {"cli_path": exe, "version": version, "active_processes": active}, missing)


def probe_voice_services() -> dict[str, Any]:
    t0 = time.perf_counter()
    modules: dict[str, bool] = {}
    for mod in ("faster_whisper", "webrtcvad", "sounddevice", "piper", "onnxruntime"):
        try:
            __import__(mod)
            modules[mod] = True
        except Exception:
            modules[mod] = False

    speech_dir = AXX_DATA / "speech"
    models_dir = AXX_DATA / "models"
    cached_whisper = []
    cached_piper = []
    cached_moss = []
    for base in (speech_dir, models_dir, USERPROFILE / ".cache" / "huggingface" / "hub"):
        if not base.is_dir():
            continue
        try:
            for item in base.iterdir():
                low = item.name.lower()
                if "whisper" in low:
                    cached_whisper.append(item.name)
                if "piper" in low:
                    cached_piper.append(item.name)
                if "moss" in low:
                    cached_moss.append(item.name)
        except Exception:
            pass
    # Also check deeper under speech/
    if speech_dir.is_dir():
        for sub in speech_dir.iterdir():
            if sub.is_dir():
                low = sub.name.lower()
                if "whisper" in low and sub.name not in cached_whisper:
                    cached_whisper.append(sub.name)
                if "piper" in low and sub.name not in cached_piper:
                    cached_piper.append(sub.name)
                if "moss" in low and sub.name not in cached_moss:
                    cached_moss.append(sub.name)

    sapi_res = _run_cmd(
        [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            "Add-Type -AssemblyName System.Speech; "
            "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() | "
            "ForEach-Object { $_.VoiceInfo.Name + ' [' + $_.VoiceInfo.Culture.Name + ']' }",
        ],
        timeout=8.0,
    )
    sapi_voices = [l.strip() for l in sapi_res["stdout"].splitlines() if l.strip()] if sapi_res["ok"] else []

    cred_dir = AXX_DATA / "credentials"
    eleven_vault = sorted(p.name for p in cred_dir.glob("*ELEVEN*")) if cred_dir.is_dir() else []
    eleven_env = bool(os.environ.get("ELEVENLABS_API_KEY"))

    missing = []
    if not modules.get("faster_whisper"):
        missing.append("Python package faster_whisper not importable in current interpreter")
    if not modules.get("webrtcvad"):
        missing.append("Python package webrtcvad not importable in current interpreter")
    if not modules.get("sounddevice"):
        missing.append("Python package sounddevice not importable in current interpreter")
    if not (eleven_vault or eleven_env):
        missing.append("ElevenLabs API key not configured (optional cloud TTS)")

    has_local = any(modules.values()) or bool(sapi_voices) or bool(cached_whisper or cached_piper or cached_moss)
    status = "INSTALLED_LOCAL" if has_local else "NOT_INSTALLED"
    return _record(
        "voice_services",
        status,
        _ms(t0),
        {
            "python_modules": modules,
            "cached_whisper": sorted(set(cached_whisper))[:12],
            "cached_piper": sorted(set(cached_piper))[:12],
            "cached_moss": sorted(set(cached_moss))[:12],
            "sapi_voices": sapi_voices[:20],
            "elevenlabs_vault_files": eleven_vault,
            "elevenlabs_env_present": eleven_env,
        },
        missing,
    )


def probe_creative_providers(providers: list[dict[str, Any]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    summary_by_kind: dict[str, dict[str, Any]] = {}
    for p in providers:
        kind = str(p.get("kind") or "legacy_unknown")
        bucket = summary_by_kind.setdefault(kind, {"count": 0, "enabled": 0, "vault_protected": 0, "vault_invalid": 0, "no_vault": 0})
        bucket["count"] += 1
        if p.get("enabled") is True:
            bucket["enabled"] += 1
        ref = str(p.get("api_key_env") or "")
        if ref.startswith("AXX_API_"):
            vstate, _ = _vault_check(p)
            if vstate == "STORED_PROTECTED":
                bucket["vault_protected"] += 1
            elif vstate in ("INVALID_CREDENTIAL", "UNAVAILABLE"):
                bucket["vault_invalid"] += 1
            else:
                bucket["no_vault"] += 1
        else:
            bucket["no_vault"] += 1

    local_tools = {
        tool: shutil.which(tool)
        for tool in ("gimp", "krita", "inkscape", "audacity", "obs64", "magick")
    }
    installed_tools = {k: v for k, v in local_tools.items() if v}
    creative_env = {
        k: bool(os.environ.get(k))
        for k in ("OPENAI_API_KEY", "REPLICATE_API_TOKEN", "FAL_KEY", "RUNWAYML_API_SECRET", "SUNO_API_KEY")
    }
    missing = []
    if not installed_tools:
        missing.append("No optional creative desktop CLI tools found on PATH (gimp, krita, inkscape, audacity, obs64, magick)")
    if not any(creative_env.values()):
        missing.append("No dedicated image/video/audio generation API keys set in env (OPENAI/REPLICATE/FAL/RUNWAY/SUNO)")
    status = "INSTALLED_LOCAL" if (summary_by_kind or installed_tools) else "NOT_INSTALLED"
    return _record(
        "creative_providers",
        status,
        _ms(t0),
        {
            "providers_by_kind": summary_by_kind,
            "local_creative_tools": installed_tools,
            "creative_env_present": creative_env,
        },
        missing,
    )


def probe_mcp_tools(mcp_map: dict[str, list[str]], agy_record: dict[str, Any]) -> dict[str, Any]:
    t0 = time.perf_counter()
    axx_mcp_files = _existing_paths([
        AXX_DATA / "mcp-connections.dpapi",
        AXX_DATA / "anythingmcp",
        AXX_DATA / "gateways",
    ])
    agy_preview = agy_record.get("details", {}).get("mcp_list_preview") or []
    agy_ok = agy_record.get("details", {}).get("mcp_list_ok")
    missing = []
    if agy_ok and agy_preview:
        status = "CONNECTED_VERIFIED"
    elif axx_mcp_files or mcp_map:
        status = "INSTALLED_LOCAL"
        missing.append("MCP config files found; runtime handshake not verified for non-agy servers")
    else:
        status = "NOT_INSTALLED"
        missing.append("No MCP configurations found in %LOCALAPPDATA%\\Axx or user agent configs")
    if (AXX_DATA / "mcp-connections.dpapi").is_file():
        missing.append("Axx mcp-connections.dpapi exists (encrypted; not decrypted by this read-only audit)")
    return _record(
        "mcp_tools",
        status,
        _ms(t0),
        {
            "axx_mcp_paths": axx_mcp_files,
            "agent_mcp_server_names": mcp_map,
            "agy_mcp_list_ok": agy_ok,
            "agy_mcp_list_preview": agy_preview,
        },
        missing,
    )


def main() -> int:
    t_all = time.perf_counter()
    providers = _load_providers()
    mcp_map = _all_mcp_names()
    start_apps = _start_apps_matches(["figma", "notion", "obsidian"])
    procs = _active_processes(["antigravity", "agy", "codex", "claude"])

    agy_rec = probe_antigravity(procs)
    records = [
        probe_ollama_cloud(providers),
        probe_google_workspace(providers, mcp_map),
        probe_github(mcp_map),
        probe_figma(start_apps, mcp_map),
        probe_notion(start_apps, mcp_map),
        probe_obsidian(start_apps, mcp_map),
        probe_blender(),
        probe_freecad(),
        probe_comfyui(),
        probe_n8n(),
        probe_ffmpeg(),
        agy_rec,
        probe_codex(procs),
        probe_claude_code(procs),
        probe_voice_services(),
        probe_creative_providers(providers),
        probe_mcp_tools(mcp_map, agy_rec),
    ]

    counts: dict[str, int] = {}
    for rec in records:
        counts[rec["status"]] = counts.get(rec["status"], 0) + 1

    report = {
        "schema_version": 1,
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host": {
            "os": platform.system(),
            "release": platform.release(),
            "python": platform.python_version(),
        },
        "summary": {
            "total_platforms": len(records),
            "status_counts": counts,
            "total_latency_ms": _ms(t_all),
        },
        "platforms": records,
    }

    DEFAULT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {DEFAULT_OUTPUT} ({len(records)} platforms in {report['summary']['total_latency_ms']} ms)")
    for rec in records:
        print(f"  {rec['platform']:20s} {rec['status']:20s} {rec['latency_ms']:7.1f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
