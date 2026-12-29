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
