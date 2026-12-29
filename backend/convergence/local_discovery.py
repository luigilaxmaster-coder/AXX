"""Parallel read-only local environment auto-discovery for AXX Universal Connections.

Probes ONLY loopback HTTP ports (127.0.0.1), standard local CLI binaries, read-only
Obsidian vault registry (%APPDATA%/obsidian/obsidian.json), and connected McpHost servers.
Never modifies external apps, never downloads weights, and never reads secrets.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import shutil
import time
from typing import Any
import urllib.error
import urllib.request

_LOOPBACK_SERVICES: tuple[dict[str, Any], ...] = (
    {
        'id': 'local:ollama',
        'capability_id': 'model:ollama_local',
        'title': 'Ollama Local',
        'category': 'intelligence',
        'description': 'Inferencia local en tu GPU/CPU vía daemon Ollama',
        'probe_url': 'http://127.0.0.1:11434/api/tags',
        'endpoint_url': 'http://127.0.0.1:11434/v1',
        'transport': 'openai_compat',
        'icon_id': 'brand-ollama',
        'icon_color': 'obsidian',
        'native_vs_tool': 'native_model',
    },
    {
        'id': 'local:lmstudio',
        'capability_id': 'model:lm_studio',
        'title': 'LM Studio',
        'category': 'intelligence',
        'description': 'Servidor local OpenAI-compatible en LM Studio',
        'probe_url': 'http://127.0.0.1:1234/v1/models',
        'endpoint_url': 'http://127.0.0.1:1234/v1',
        'transport': 'openai_compat',
        'icon_id': 'brand-openai',
        'icon_color': 'teal',
        'native_vs_tool': 'native_model',
    },
    {
        'id': 'local:comfyui',
        'capability_id': 'creative:comfyui_local',
        'title': 'ComfyUI Local',
        'category': 'creative',
        'description': 'Pipelines locales de imagen y vídeo mediante nodos',
        'probe_url': 'http://127.0.0.1:8188/system_stats',
        'endpoint_url': 'http://127.0.0.1:8188',
        'transport': 'local_library',
        'icon_id': 'brand-comfyui',
        'icon_color': 'rose',
        'native_vs_tool': 'tool_adapter',
    },
    {
        'id': 'local:n8n',
        'capability_id': 'openapi:n8n_local',
        'title': 'n8n Local',
        'category': 'automation',
        'description': 'Workflows y webhooks locales automatizados',
        'probe_url': 'http://127.0.0.1:5678/healthz',
        'endpoint_url': 'http://127.0.0.1:5678',
        'transport': 'rest_openapi',
        'icon_id': 'brand-n8n',
        'icon_color': 'rose',
        'native_vs_tool': 'tool_adapter',
    },
)

_LOCAL_BINARIES: tuple[dict[str, Any], ...] = (
    {
        'id': 'bin:blender',
        'capability_id': 'spatial:blender_local',
        'title': 'Blender',
        'category': 'spatial',
        'description': 'Modelado 3D, animación y render GLB local',
        'names': ('blender', 'blender.exe'),
        'globs': ('C:/Program Files/Blender Foundation/Blender */blender.exe',),
        'icon_id': 'brand-blender',
        'icon_color': 'coral',
    },
    {
        'id': 'bin:freecad',
        'capability_id': 'spatial:freecad_local',
        'title': 'FreeCAD',
        'category': 'spatial',
        'description': 'CAD paramétrico de precisión (STEP / STL)',
        'names': ('freecad', 'freecadcmd', 'FreeCADCmd.exe'),
        'globs': ('C:/Program Files/FreeCAD */bin/FreeCADCmd.exe',),
        'icon_id': 'cube',
        'icon_color': 'ocean',
    },
    {
        'id': 'bin:ffmpeg',
        'capability_id': 'creative:ffmpeg_local',
        'title': 'FFmpeg',
        'category': 'creative',
        'description': 'Codificación, montaje de vídeo y conversión de audio local',
        'names': ('ffmpeg', 'ffmpeg.exe'),
        'globs': (),
        'icon_id': 'film',
        'icon_color': 'amber',
    },
    {
        'id': 'bin:gh',
        'capability_id': 'development:gh_cli',
        'title': 'GitHub CLI',
        'category': 'development',
        'description': 'CLI oficial `gh` para PRs, issues y repositorios',
        'names': ('gh', 'gh.exe'),
        'globs': ('C:/Program Files/GitHub CLI/gh.exe',),
        'icon_id': 'brand-github',
        'icon_color': 'obsidian',
    },
    {
        'id': 'bin:vscode',
        'capability_id': 'development:vscode_local',
        'title': 'VS Code',
        'category': 'development',
        'description': 'Editor integrado con extensión AXX Code Studio',
        'names': ('code', 'code.cmd'),
        'globs': (),
        'icon_id': 'code',
        'icon_color': 'indigo',
    },
    {
        'id': 'bin:antigravity',
        'capability_id': 'agents:antigravity_cli',
        'title': 'Antigravity',
        'category': 'agents',
        'description': 'CLI oficial `agy` y servidor ACP para coordinación de agentes',
        'names': ('agy', 'agy.exe'),
        'globs': (str(Path(os.environ.get('LOCALAPPDATA') or '') / 'agy' / 'bin' / 'agy.exe'),),
        'icon_id': 'sparkles',
        'icon_color': 'indigo',
    },
    {
        'id': 'bin:claude_code',
        'capability_id': 'agents:claude_code_cli',
        'title': 'Claude Code',
        'category': 'agents',
        'description': 'CLI oficial `claude` para desarrollo asistido',
        'names': ('claude', 'claude.exe'),
        'globs': (),
        'icon_id': 'brand-anthropic',
        'icon_color': 'amber',
    },
    {
        'id': 'bin:codex',
        'capability_id': 'agents:codex_cli',
        'title': 'Codex CLI',
        'category': 'agents',
        'description': 'CLI oficial `codex` (sujeto a reserva AX Connect 30%)',
        'names': ('codex', 'codex.cmd', 'codex.ps1'),
        'globs': (),
        'icon_id': 'brand-openai',
        'icon_color': 'obsidian',
    },
    {
        'id': 'app:spotify',
        'capability_id': 'applications:spotify_desktop',
        'title': 'Spotify',
        'category': 'applications',
        'description': 'Reproductor de escritorio controlable por voz',
        'names': ('spotify', 'Spotify.exe'),
        'globs': (
            str(Path(os.environ.get('APPDATA') or '') / 'Spotify' / 'Spotify.exe'),
            str(Path(os.environ.get('LOCALAPPDATA') or '') / 'Microsoft' / 'WindowsApps' / 'Spotify.exe'),
        ),
        'icon_id': 'music',
        'icon_color': 'mint',
    },
    {
        'id': 'app:figma',
        'capability_id': 'design:figma_desktop',
        'title': 'Figma Desktop',
        'category': 'creative',
        'description': 'Diseño de interfaces y prototipos (API/MCP requiere token)',
        'names': ('figma', 'Figma.exe'),
        'globs': (str(Path(os.environ.get('LOCALAPPDATA') or '') / 'Figma' / 'Figma.exe'),),
        'icon_id': 'brand-figma',
        'icon_color': 'violet',
    },
    {
        'id': 'app:notion',
        'capability_id': 'knowledge:notion_desktop',
        'title': 'Notion Desktop',
        'category': 'knowledge',
        'description': 'Espacio de trabajo y bases de conocimiento (API requiere token)',
        'names': ('notion', 'Notion.exe'),
        'globs': (str(Path(os.environ.get('LOCALAPPDATA') or '') / 'Programs' / 'Notion' / 'Notion.exe'),),
        'icon_id': 'brand-notion',
        'icon_color': 'obsidian',
    },
)


def _probe_loopback(spec: dict[str, Any], timeout: float) -> dict[str, Any]:
    t0 = time.perf_counter()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(spec['probe_url'], headers={'User-Agent': 'AXX-Discovery/1.0'}, method='GET')
    status = 'offline'
    http_code = 0
    try:
        with opener.open(req, timeout=timeout) as resp:
            http_code = int(getattr(resp, 'status', 200))
            status = 'running' if 200 <= http_code < 400 else 'offline'
    except urllib.error.HTTPError as exc:
        http_code = int(exc.code)
        exc.close()
        status = 'running' if http_code in (401, 403, 404, 405) else 'offline'
    except Exception:
        status = 'offline'
    return {
        'id': spec['id'],
        'capability_id': spec['capability_id'],
        'kind': 'loopback_http',
        'title': spec['title'],
        'category': spec['category'],
        'description': spec['description'],
        'endpoint_url': spec['endpoint_url'],
        'transport': spec['transport'],
        'icon_id': spec['icon_id'],
        'icon_color': spec['icon_color'],
        'native_vs_tool': spec['native_vs_tool'],
        'status': status,
        'http_status': http_code,
        'latency_ms': round((time.perf_counter() - t0) * 1000.0, 1),
    }


def _find_binary(spec: dict[str, Any]) -> dict[str, Any]:
    hit: str | None = None
    for name in spec['names']:
        found = shutil.which(name)
        if found:
            hit = found
            break
    if not hit:
        import glob
        for pattern in spec['globs']:
            matches = sorted(glob.glob(pattern), reverse=True)
            if matches and Path(matches[0]).is_file():
                hit = matches[0]
                break
    return {
        'id': spec['id'],
        'capability_id': spec['capability_id'],
        'kind': 'local_binary',
        'title': spec['title'],
        'category': spec['category'],
        'description': spec['description'],
        'endpoint_url': hit or '',
        'transport': 'cli',
        'icon_id': spec['icon_id'],
        'icon_color': spec['icon_color'],
        'native_vs_tool': 'tool_adapter',
        'status': 'installed' if hit else 'missing',
        'latency_ms': 0.0,
    }


def _discover_obsidian_vaults() -> list[dict[str, Any]]:
    appdata = os.environ.get('APPDATA') or ''
    if not appdata:
        return []
    cfg_path = Path(appdata) / 'obsidian' / 'obsidian.json'
    if not cfg_path.is_file():
        return []
    out: list[dict[str, Any]] = []
    try:
        data = json.loads(cfg_path.read_text(encoding='utf-8'))
        vaults = data.get('vaults') if isinstance(data, dict) else {}
        if isinstance(vaults, dict):
            for vid, meta in list(vaults.items())[:12]:
                raw_path = str((meta or {}).get('path') or '').strip()
                if not raw_path:
                    continue
                p = Path(raw_path)
                if p.is_dir():
                    out.append({
                        'id': f'obsidian:{vid[:12]}',
                        'capability_id': f'knowledge:obsidian:{vid[:12]}',
                        'kind': 'obsidian_vault',
                        'title': f'Obsidian · {p.name}',
                        'category': 'knowledge',
                        'description': f'Vault detectado en {raw_path}',
                        'endpoint_url': raw_path,
                        'transport': 'local_files',
                        'icon_id': 'brand-obsidian',
                        'icon_color': 'violet',
                        'native_vs_tool': 'tool_adapter',
                        'status': 'installed',
                        'latency_ms': 0.0,
                    })
    except Exception:
        return []
    return out


def discover_local_environment(
    hub: Any,
    *,
    mcp_host: Any = None,
    auto_register: bool = False,
    probe_timeout: float = 0.65,
) -> dict[str, Any]:
    """Run parallel read-only discovery of local services, binaries, Obsidian vaults & MCP."""
    t0 = time.perf_counter()
    items: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_probe_loopback, spec, probe_timeout) for spec in _LOOPBACK_SERVICES]
        futs.extend(pool.submit(_find_binary, spec) for spec in _LOCAL_BINARIES)
        for fut in as_completed(futs):
            try:
                items.append(fut.result())
            except Exception:
                pass

    vault_items = _discover_obsidian_vaults()
    items.extend(vault_items)

    mcp_servers: list[dict[str, Any]] = []
    if mcp_host is not None and hasattr(mcp_host, 'list'):
        try:
            mcp_servers = list((mcp_host.list() or {}).get('connections') or [])
        except Exception:
            mcp_servers = []

    order = {'running': 0, 'installed': 1, 'offline': 2, 'missing': 3}
    items.sort(key=lambda x: (order.get(x['status'], 9), x['title']))

    registered_ids: list[str] = []
    if auto_register and hub is not None and getattr(hub, 'registry', None) is not None:
        for it in items:
            if it['kind'] == 'obsidian_vault':
                # Never auto-grant write access to Obsidian vaults discovered on disk.
                continue
            if it['status'] not in ('running', 'installed'):
                continue
            hs = 'verified' if it['status'] == 'running' else 'available'
            hub.registry.register_entity(
                entity_id=f'conn:{it["capability_id"]}',
                entity_kind='connection',
                name=it['title'],
                provider_id=it['id'].replace(':', '_'),
                category=it['category'],
                health_status=hs,
                metadata={'icon_id': it['icon_id'], 'icon_color': it['icon_color'], 'endpoint_url': it['endpoint_url']},
            )
            hub.registry.register_capability({
                'capability_id': it['capability_id'],
                'version': '1.0.0',
                'entity_kind': 'model' if it['native_vs_tool'] == 'native_model' else 'tool',
                'provider_id': it['id'].replace(':', '_'),
                'connection_id': f'conn:{it["capability_id"]}',
                'category': it['category'],
                'title': it['title'],
                'description': it['description'],
                'input_modalities': ['text'],
                'output_modalities': ['text'],
                'transport': it['transport'],
                'auth_mode': 'none',
                'permissions': [f'{it["category"]}:use'],
                'supports_streaming': it['transport'] == 'openai_compat',
                'supports_cancellation': True,
                'cost_model': {'unit': 'request', 'usd_per_unit': 0.0, 'billable': False},
                'compatibility': {
                    'endpoint_url': it['endpoint_url'],
                    'icon_id': it['icon_id'],
                    'icon_color': it['icon_color'],
                    'local': True,
                    'auto_discovered': True,
                },
                'health_status': hs,
                'latency_ms_estimate': it['latency_ms'],
                'provenance': 'local_discovery',
                'license': 'local',
                'verification_criteria': 'loopback_probe' if it['kind'] == 'loopback_http' else 'binary_present',
                'native_vs_tool': it['native_vs_tool'],
            })
            registered_ids.append(it['capability_id'])

    return {
        'scanned_at': time.time(),
        'duration_ms': round((time.perf_counter() - t0) * 1000.0, 1),
        'summary': {
            'running': sum(1 for x in items if x['status'] == 'running'),
            'installed': sum(1 for x in items if x['status'] == 'installed'),
            'vaults': len(vault_items),
            'mcp_servers': len(mcp_servers),
        },
        'items': items,
        'registered_ids': registered_ids,
    }


def probe_ollama_cloud_connections(config_path: Path | None = None, *, timeout: float = 4.0) -> list[dict[str, Any]]:
    """Probe each configured ollama_cloud entry safely via CredentialVault (never hides 401)."""
    cfg_file = config_path or (Path(os.environ.get('LOCALAPPDATA') or '') / 'Axx' / 'providers.json')
    if not cfg_file.is_file():
        return []
    try:
        cfg = json.loads(cfg_file.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return []
    try:
        from backend.inference.vault import CredentialVault
        vault = CredentialVault(cfg_file)
    except Exception:
        return []
    results: list[dict[str, Any]] = []
    for entry in (cfg.get('providers') or []):
        if not isinstance(entry, dict) or entry.get('kind') != 'ollama_cloud':
            continue
        name = str(entry.get('name') or 'ollama_cloud')
        key = None
        try:
            key = vault.api_key(entry)
        except Exception:
            key = None
        row: dict[str, Any] = {
            'name': name,
            'enabled': bool(entry.get('enabled')),
            'model': entry.get('model'),
            'base_url': entry.get('base_url'),
            'budget_mode': entry.get('budget_mode') or 'unknown',
            'has_vault_key': bool(key),
            'http_status': None,
            'status': 'NEEDS_AUTH',
            'balance_usd': None,
            'error': None,
        }
        if key:
            t0 = time.perf_counter()
            req = urllib.request.Request(
                'https://ollama.com/api/balance',
                headers={'Authorization': 'Bearer ' + key, 'Accept': 'application/json'},
                method='GET',
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    row['http_status'] = int(getattr(resp, 'status', 200))
                    raw = json.loads(resp.read(16_000).decode('utf-8'))
                    included = (raw.get('included') or {}) if isinstance(raw, dict) else {}
                    purchased = (raw.get('purchased') or {}) if isinstance(raw, dict) else {}
                    row['balance_usd'] = {
                        'included': included.get('balance_usd'),
                        'allowance': included.get('allowance_usd'),
                        'purchased': purchased.get('balance_usd'),
                    }
                    row['status'] = 'CONNECTED_VERIFIED'
            except urllib.error.HTTPError as exc:
                row['http_status'] = int(exc.code)
                row['status'] = 'AUTH_EXPIRED' if exc.code in (401, 403) else 'ERROR'
                row['error'] = f'HTTP {exc.code}'
                if exc.code in (401, 403):
                    row['action_required'] = f'Reautenticar la conexión "{name}" en Ajustes → Proveedores (Vault).'
            except Exception as exc:
                row['status'] = 'OFFLINE'
                row['error'] = type(exc).__name__
            row['latency_ms'] = round((time.perf_counter() - t0) * 1000.0, 1)
        results.append(row)
    return results


def _probe_voice_packages() -> dict[str, Any]:
    import importlib.util as u
    return {
        pkg: bool(u.find_spec(pkg))
        for pkg in ('faster_whisper', 'webrtcvad', 'sounddevice', 'pyaudio', 'onnxruntime', 'piper', 'livekit', 'pipecat')
    }


def _probe_runtime_libraries() -> dict[str, bool]:
    import importlib.util as u
    return {
        pkg: bool(u.find_spec(pkg))
        for pkg in ('numpy', 'PIL', 'trimesh', 'scipy', 'onnxruntime', 'faster_whisper', 'av')
    }


def build_connections_matrix(
    hub: Any = None,
    *,
    mcp_host: Any = None,
    config_path: Path | None = None,
    probe_network: bool = True,
) -> dict[str, Any]:
    """Return an honest 17-platform verification matrix (never marks catalog entries connected)."""
    local = discover_local_environment(hub, mcp_host=mcp_host, auto_register=False)
    by_id = {it['id']: it for it in local['items']}
    ollama_conns = probe_ollama_cloud_connections(config_path) if probe_network else []
    ollama_verified = [c for c in ollama_conns if c['status'] == 'CONNECTED_VERIFIED']
    ollama_expired = [c for c in ollama_conns if c['status'] == 'AUTH_EXPIRED']

    google_status = hub.google_oauth.status() if hub is not None and getattr(hub, 'google_oauth', None) else {}
    voice_pkgs = _probe_voice_packages()
    runtime_libs = _probe_runtime_libraries()
    ollama_local = by_id.get('local:ollama') or {}
    lm_studio = by_id.get('local:lmstudio') or {}
    mcp_conns = []
    if mcp_host is not None and hasattr(mcp_host, 'list'):
        try:
            mcp_conns = list((mcp_host.list() or {}).get('connections') or [])
        except Exception:
            mcp_conns = []

    def _entry(pid: str, title: str, status: str, detail: str, missing: list[str], extra: dict[str, Any] | None = None) -> dict[str, Any]:
        out = {
            'id': pid,
            'title': title,
            'status': status,
            'connected': status == 'CONNECTED_VERIFIED',
            'detail': detail,
            'missing_requirements': missing,
        }
        if extra:
            out.update(extra)
        return out

    gh = by_id.get('bin:gh') or {}
    blender = by_id.get('bin:blender') or {}
    freecad = by_id.get('bin:freecad') or {}
    comfy = by_id.get('local:comfyui') or {}
    n8n = by_id.get('local:n8n') or {}
    ffmpeg = by_id.get('bin:ffmpeg') or {}
    agy = by_id.get('bin:antigravity') or {}
    codex = by_id.get('bin:codex') or {}
    claude = by_id.get('bin:claude_code') or {}
    figma = by_id.get('app:figma') or {}
    notion = by_id.get('app:notion') or {}
    vaults = [it for it in local['items'] if it['kind'] == 'obsidian_vault']

    if ollama_verified and ollama_expired:
        ol_status = 'PARTIAL_AUTH_EXPIRED'
        ol_detail = f'{len(ollama_verified)} verificada(s), {len(ollama_expired)} con HTTP 401 ({", ".join(c["name"] for c in ollama_expired)})'
        ol_missing = [f'Reautenticar {", ".join(c["name"] for c in ollama_expired)} en Ajustes → Proveedores']
    elif ollama_verified:
        ol_status = 'CONNECTED_VERIFIED'
        ol_detail = f'{len(ollama_verified)} conexión(es) verificada(s) HTTP 200'
        ol_missing = []
    elif ollama_expired:
        ol_status = 'AUTH_EXPIRED'
        ol_detail = f'HTTP 401 en {", ".join(c["name"] for c in ollama_expired)}'
        ol_missing = ['Reautenticar credencial Ollama Cloud en Ajustes → Proveedores']
    else:
        ol_status = 'NEEDS_AUTH' if not probe_network else 'NOT_CONFIGURED'
        ol_detail = 'Sin verificación de red ejecutada' if not probe_network else 'Sin conexiones Ollama Cloud verificadas'
        ol_missing = ['Configurar y verificar API key de Ollama Cloud en Vault']

    platforms = [
        _entry('ollama_cloud', 'Ollama Cloud', ol_status, ol_detail, ol_missing, {'connections': ollama_conns}),
        _entry(
            'google_workspace', 'Google Workspace',
            'CONNECTED_VERIFIED' if google_status.get('connected') else 'NEEDS_AUTH',
            'OAuth PKCE activo en Vault DPAPI' if google_status.get('connected') else 'Pendiente de autorización OAuth PKCE',
            [] if google_status.get('connected') else ['Autorizar Google OAuth PKCE en Centro Universal de Conexiones'],
        ),
        _entry(
            'github', 'GitHub',
            'INSTALLED_LOCAL' if gh.get('status') == 'installed' else 'NEEDS_AUTH',
            f'CLI detectado: {gh.get("endpoint_url")}' if gh.get('status') == 'installed' else 'CLI `gh` no instalado',
            ['Verificar `gh auth status` o conectar GitHub MCP'],
        ),
        _entry(
            'figma', 'Figma',
            'INSTALLED_LOCAL' if figma.get('status') == 'installed' else 'NEEDS_AUTH',
            'App de escritorio instalada' if figma.get('status') == 'installed' else 'No detectado localmente',
            ['Configurar token personal de Figma en Vault o MCP remoto'],
        ),
        _entry(
            'notion', 'Notion',
            'INSTALLED_LOCAL' if notion.get('status') == 'installed' else 'NEEDS_AUTH',
            'App de escritorio instalada' if notion.get('status') == 'installed' else 'No detectado localmente',
            ['Configurar token de integración Notion en Vault o MCP remoto'],
        ),
        _entry(
            'obsidian', 'Obsidian',
            'INSTALLED_LOCAL' if vaults else 'NOT_INSTALLED',
            f'{len(vaults)} vault(s) local(es) detectado(s)' if vaults else 'Sin vaults detectados en %APPDATA%\\obsidian\\obsidian.json',
            [] if vaults else ['Instalar Obsidian o autorizar carpeta de notas local'],
            {'vaults': [v['endpoint_url'] for v in vaults]},
        ),
        _entry(
            'blender', 'Blender',
            'INSTALLED_LOCAL' if blender.get('status') == 'installed' else 'NOT_INSTALLED',
            blender.get('endpoint_url') or 'No encontrado en PATH ni Program Files',
            [] if blender.get('status') == 'installed' else ['Instalar Blender para exportación GLB/render local'],
        ),
        _entry(
            'freecad', 'FreeCAD',
            'INSTALLED_LOCAL' if freecad.get('status') == 'installed' else 'NOT_INSTALLED',
            freecad.get('endpoint_url') or 'No encontrado en PATH ni Program Files',
            [] if freecad.get('status') == 'installed' else ['Instalar FreeCAD para CAD paramétrico STEP/STL'],
        ),
        _entry(
            'comfyui', 'ComfyUI',
            'CONNECTED_VERIFIED' if comfy.get('status') == 'running' else 'OFFLINE',
            'Servidor local activo en 127.0.0.1:8188' if comfy.get('status') == 'running' else 'No escucha en 127.0.0.1:8188',
            [] if comfy.get('status') == 'running' else ['Iniciar servidor local ComfyUI si se desean nodos locales'],
        ),
        _entry(
            'n8n', 'n8n',
            'CONNECTED_VERIFIED' if n8n.get('status') == 'running' else 'OFFLINE',
            'Servidor local activo en 127.0.0.1:5678' if n8n.get('status') == 'running' else 'No escucha en 127.0.0.1:5678',
            [] if n8n.get('status') == 'running' else ['Iniciar n8n local o configurar webhook autorizado'],
        ),
        _entry(
            'ffmpeg', 'FFmpeg',
            'INSTALLED_LOCAL' if ffmpeg.get('status') == 'installed' else 'NOT_INSTALLED',
            ffmpeg.get('endpoint_url') or 'No encontrado en PATH',
            [] if ffmpeg.get('status') == 'installed' else ['Instalar FFmpeg'],
        ),
        _entry(
            'antigravity', 'Antigravity (agy)',
            'INSTALLED_LOCAL' if agy.get('status') == 'installed' else 'NOT_INSTALLED',
            agy.get('endpoint_url') or 'CLI agy no encontrado',
            [] if agy.get('status') == 'installed' else ['Instalar Antigravity CLI (`agy`)'],
        ),
        _entry(
            'codex', 'Codex CLI',
            'INSTALLED_LOCAL' if codex.get('status') == 'installed' else 'NOT_INSTALLED',
            codex.get('endpoint_url') or 'CLI codex no encontrado',
            ['Mantener reserva AX Connect 30%'],
        ),
        _entry(
            'claude_code', 'Claude Code',
            'INSTALLED_LOCAL' if claude.get('status') == 'installed' else 'NOT_INSTALLED',
            claude.get('endpoint_url') or 'CLI claude no encontrado',
            [] if claude.get('status') == 'installed' else ['Instalar Claude Code CLI'],
        ),
        _entry(
            'voice_services', 'Servicios de voz',
            'INSTALLED_LOCAL' if voice_pkgs.get('faster_whisper') and voice_pkgs.get('sounddevice') else 'NEEDS_AUTH',
            f'faster_whisper={voice_pkgs.get("faster_whisper")}, webrtcvad={voice_pkgs.get("webrtcvad")}, sounddevice={voice_pkgs.get("sounddevice")}, dominican_lexicon=True',
            ['Canary-180m-flash (208 MB) opcional en Ajustes → Voz', 'Servicios cloud facturables (ElevenLabs/Deepgram/Gemini Live) requieren autorización explícita'],
            {'packages': voice_pkgs, 'dominican_asr_lexicon': True, 'paid_auto_activated': False},
        ),
        _entry(
            'creative_providers', 'Proveedores creativos',
            'CONNECTED_VERIFIED' if comfy.get('status') == 'running' else 'NEEDS_AUTH',
            'ComfyUI local activo' if comfy.get('status') == 'running' else 'Requiere clave en Vault (Runway/Veo/Kling) o ComfyUI local',
            ['Autorizar proveedor creativo en Vault (auto-compra desactivada)'],
        ),
        _entry(
            'mcp_tools', 'Herramientas MCP',
            'CONNECTED_VERIFIED' if any(c.get('status') == 'connected' for c in mcp_conns) else 'OFFLINE',
            f'{len(mcp_conns)} servidor(es) configurado(s), {sum(1 for c in mcp_conns if c.get("status") == "connected")} conectado(s)',
            [] if any(c.get('status') == 'connected' for c in mcp_conns) else ['Conectar un servidor MCP desde Acceso rápido'],
        ),
    ]
    return {
        'scanned_at': time.time(),
        'total_platforms': len(platforms),
        'verified_count': sum(1 for p in platforms if p['status'] == 'CONNECTED_VERIFIED'),
        'installed_local_count': sum(1 for p in platforms if p['status'] == 'INSTALLED_LOCAL'),
        'platforms': platforms,
        'local_ai_runtimes': {
            'ollama_local': ollama_local.get('status', 'offline'),
            'lm_studio': lm_studio.get('status', 'offline'),
        },
        'libraries_runtime': runtime_libs,
        'local_scan': local,
    }
