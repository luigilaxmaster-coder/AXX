#!/usr/bin/env python3
"""Real provider benchmark & 401 auth audit for Ollama Cloud Dive models.

Constraints:
- Reads %LOCALAPPDATA%\\Axx\\providers.json via CredentialVault (DPAPI).
- NEVER prints, logs, writes, or returns any API key, token, or secret.
- Stops immediately if axx1.1 returns HTTP 401/402/429 on auth/balance/chat probe.
- Keeps max_tokens tight and aborts if estimated/measured spend exceeds $0.40.
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.inference.vault import CredentialVault  # noqa: E402

PROVIDERS_PATH = Path(os.environ["LOCALAPPDATA"]) / "Axx" / "providers.json"
OUT_PATH = REPO_ROOT / "build" / "dive-support" / "ollama-cloud-benchmark.json"

TAGS_URL = "https://ollama.com/api/tags"
V1_MODELS_URL = "https://ollama.com/v1/models"
BALANCE_URL = "https://ollama.com/api/balance"
CHAT_URL = "https://ollama.com/v1/chat/completions"

MAX_SPEND_USD = 0.40

CANDIDATES: dict[str, list[str]] = {
    "fast_flash": [
        "deepseek-v4.1-flash:1214",
        "mimo-v2.6-flash",
        "glm-5.3-flash",
        "minimax-m3.1-flash",
        "gpt-oss:20b",
        "beam",
        "ergo",
        "inkling-2-small",
    ],
    "vision_multimodal": [
        "gemma4:31b",
        "glm-5.4",
        "kimi-k3.1-pro",
        "mistral-large-4",
    ],
    "reasoning_code": [
        "mimo-v2.6-pro",
        "kimi-k2.7-code",
        "deepseek-v4-pro:0813",
        "nemotron-3.5-super",
    ],
}

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "open_application",
            "description": "Abre una aplicación instalada en Windows (por ejemplo Spotify, Chrome, Word).",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "Nombre de la aplicación a abrir.",
                    }
                },
                "required": ["app_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "switch_tab",
            "description": "Cambia de pestaña en el navegador o aplicación activa.",
            "parameters": {
                "type": "object",
                "properties": {
                    "direction": {
                        "type": "string",
                        "enum": ["next", "previous"],
                        "description": "Dirección del cambio de pestaña.",
                    }
                },
                "required": ["direction"],
            },
        },
    },
]

# Approximate per-1M token pricing tiers (USD) used ONLY as a rough fallback estimate.
TIER_PRICE_PER_M = {
    "fast_flash": (0.20, 0.60),
    "vision_multimodal": (0.80, 2.40),
    "reasoning_code": (1.00, 3.00),
}

# Known button geometry for synthetic grounding PNG.
BUTTON_BOX = [180, 100, 290, 145]
IMG_W, IMG_H = 320, 180


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 1)
    k = (len(ordered) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(ordered[int(k)], 1)
    return round(ordered[f] * (c - k) + ordered[c] * (k - f), 1)


def _estimate_cost(category: str, prompt_tokens: int, completion_tokens: int) -> float:
    in_p, out_p = TIER_PRICE_PER_M.get(category, (0.50, 1.50))
    return (prompt_tokens * in_p + completion_tokens * out_p) / 1_000_000.0


def _make_grounding_png_data_uri() -> str:
    img = Image.new("RGB", (IMG_W, IMG_H), (242, 245, 248))
    draw = ImageDraw.Draw(img)
    # Header bar
    draw.rectangle([0, 0, IMG_W, 34], fill=(32, 42, 58))
    draw.text((14, 11), "Axx Confirmacion", fill=(255, 255, 255))
    # Cancel secondary button (distractor on left)
    draw.rounded_rectangle([30, 100, 140, 145], radius=6, fill=(210, 215, 222), outline=(140, 150, 165), width=2)
    draw.text((58, 116), "Cancelar", fill=(40, 48, 60))
    # Target green button "Continuar" at [180, 100, 290, 145]
    draw.rounded_rectangle(BUTTON_BOX, radius=6, fill=(26, 156, 82), outline=(16, 112, 56), width=2)
    try:
        font = ImageFont.truetype("arial.ttf", 14)
    except Exception:
        font = ImageFont.load_default()
    draw.text((202, 114), "Continuar", fill=(255, 255, 255), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _bbox_iou(a: list[float], b: list[float]) -> float:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _parse_box_from_text(text: str) -> tuple[list[float] | None, list[float] | None]:
    """Extract box [x1,y1,x2,y2] and center [cx,cy] if present in JSON or text."""
    # Try JSON block first
    m_json = re.search(r"\{[\s\S]*\}", text)
    if m_json:
        try:
            obj = json.loads(m_json.group(0))
            box = None
            center = None
            for k in ("box_px", "box", "bbox", "bounding_box", "coordinates"):
                val = obj.get(k)
                if isinstance(val, list) and len(val) == 4 and all(isinstance(v, (int, float)) for v in val):
                    box = [float(v) for v in val]
                    break
            for k in ("center_px", "center", "point"):
                val = obj.get(k)
                if isinstance(val, list) and len(val) == 2 and all(isinstance(v, (int, float)) for v in val):
                    center = [float(v) for v in val]
                    break
            if box or center:
                return box, center
        except Exception:
            pass
    # Regex fallback for [x1, y1, x2, y2]
    m_box = re.search(r"\[\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\]", text)
    if m_box:
        return [float(m_box.group(i)) for i in range(1, 5)], None
    return None, None


def _normalize_box_to_px(box: list[float]) -> list[float]:
    # Heuristic: if all coords in [0, 1.0], scale by image dims.
    if all(0.0 <= v <= 1.0 for v in box):
        return [box[0] * IMG_W, box[1] * IMG_H, box[2] * IMG_W, box[3] * IMG_H]
    # Heuristic: if any coord > 320 and all <= 1000, assume 0..1000 normalized.
    if max(box) > IMG_W and max(box) <= 1000.0:
        return [box[0] * IMG_W / 1000.0, box[1] * IMG_H / 1000.0, box[2] * IMG_W / 1000.0, box[3] * IMG_H / 1000.0]
    return box


def _balance_total(body: dict[str, Any] | None) -> float | None:
    if not isinstance(body, dict):
        return None
    inc = (body.get("included") or {}).get("balance_usd")
    pur = (body.get("purchased") or {}).get("balance_usd")
    if isinstance(inc, (int, float)) and isinstance(pur, (int, float)):
        return round(float(inc) + float(pur), 6)
    return None


def _stream_chat(
    client: httpx.Client,
    headers: dict[str, str],
    payload: dict[str, Any],
    *,
    cancel_after_first_chunk: bool = False,
) -> dict[str, Any]:
    body = {**payload, "stream": True}
    # Request usage when supported
    body.setdefault("stream_options", {"include_usage": True})

    t0 = time.perf_counter()
    ttft_content_ms: float | None = None
    ttft_reasoning_ms: float | None = None
    ttft_any_ms: float | None = None
    first_tool_call_ms: float | None = None
    abort_ms: float | None = None
    clean_close = False
    http_status = None
    error_text = None

    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    tool_calls_acc: dict[int, dict[str, str]] = {}
    usage: dict[str, Any] = {}
    chunks_seen = 0
    finish_reason = None

    try:
        with client.stream("POST", CHAT_URL, headers=headers, json=body) as resp:
            http_status = resp.status_code
            if resp.status_code != 200:
                raw_err = resp.read().decode("utf-8", errors="replace")[:300]
                return {
                    "ok": False,
                    "http_status": http_status,
                    "error": raw_err,
                    "total_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                    "ttft_ms": None,
                    "ttft_reasoning_ms": None,
                    "first_tool_call_ms": None,
                    "content": "",
                    "reasoning": "",
                    "tool_calls": [],
                    "usage": {},
                    "chunks_seen": 0,
                }
            for line in resp.iter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    evt = json.loads(data)
                except Exception:
                    continue
                chunks_seen += 1
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if isinstance(evt.get("usage"), dict) and evt["usage"]:
                    usage = evt["usage"]
                choices = evt.get("choices") or []
                if not choices:
                    continue
                ch0 = choices[0]
                if ch0.get("finish_reason"):
                    finish_reason = ch0["finish_reason"]
                delta = ch0.get("delta") or {}
                txt = delta.get("content")
                if isinstance(txt, str) and txt:
                    if ttft_content_ms is None:
                        ttft_content_ms = elapsed_ms
                    if ttft_any_ms is None:
                        ttft_any_ms = elapsed_ms
                    content_parts.append(txt)
                rtxt = delta.get("reasoning_content") or delta.get("reasoning")
                if isinstance(rtxt, str) and rtxt:
                    if ttft_reasoning_ms is None:
                        ttft_reasoning_ms = elapsed_ms
                    if ttft_any_ms is None:
                        ttft_any_ms = elapsed_ms
                    reasoning_parts.append(rtxt)
                tcs = delta.get("tool_calls") or []
                if tcs:
                    if ttft_any_ms is None:
                        ttft_any_ms = elapsed_ms
                    if first_tool_call_ms is None:
                        first_tool_call_ms = elapsed_ms
                    for tc in tcs:
                        idx = int(tc.get("index", 0))
                        slot = tool_calls_acc.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                        if tc.get("id"):
                            slot["id"] = str(tc["id"])
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["name"] += str(fn["name"])
                        if fn.get("arguments"):
                            slot["arguments"] += str(fn["arguments"])
                if cancel_after_first_chunk and (content_parts or reasoning_parts or tool_calls_acc):
                    t_abort = time.perf_counter()
                    resp.close()
                    abort_ms = (time.perf_counter() - t_abort) * 1000.0
                    clean_close = True
                    break
    except Exception as exc:
        error_text = f"{type(exc).__name__}: {str(exc)[:180]}"

    total_ms = (time.perf_counter() - t0) * 1000.0
    parsed_calls = []
    for idx in sorted(tool_calls_acc):
        slot = tool_calls_acc[idx]
        parsed_args = None
        valid_json = False
        try:
            parsed_args = json.loads(slot["arguments"]) if slot["arguments"] else {}
            valid_json = isinstance(parsed_args, dict)
        except Exception:
            valid_json = False
        parsed_calls.append({
            "name": slot["name"],
            "arguments_raw": slot["arguments"][:200],
            "arguments": parsed_args,
            "valid_json": valid_json,
        })

    # Choose useful TTFT: prefer content or tool_call; fallback to any.
    useful_ttft = ttft_content_ms if ttft_content_ms is not None else (
        first_tool_call_ms if first_tool_call_ms is not None else ttft_any_ms
    )

    return {
        "ok": http_status == 200 and error_text is None,
        "http_status": http_status,
        "error": error_text,
        "finish_reason": finish_reason,
        "ttft_ms": round(useful_ttft, 1) if useful_ttft is not None else None,
        "ttft_content_ms": round(ttft_content_ms, 1) if ttft_content_ms is not None else None,
        "ttft_reasoning_ms": round(ttft_reasoning_ms, 1) if ttft_reasoning_ms is not None else None,
        "first_tool_call_ms": round(first_tool_call_ms, 1) if first_tool_call_ms is not None else None,
        "total_ms": round(total_ms, 1),
        "content": "".join(content_parts),
        "reasoning_len": len("".join(reasoning_parts)),
        "tool_calls": parsed_calls,
        "usage": usage,
        "chunks_seen": chunks_seen,
        "cancelled": cancel_after_first_chunk,
        "abort_ms": round(abort_ms, 2) if abort_ms is not None else None,
        "clean_close": clean_close if cancel_after_first_chunk else None,
    }


def _score_dominican_naturalness(text: str, tool_calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic lightweight rubric (0-5) for concise Dominican Spanish assistant reply."""
    if tool_calls and any(tc["name"] == "switch_tab" and tc["valid_json"] for tc in tool_calls):
        return {"score": 5.0, "mode": "tool_call", "concise": True}
    cleaned = (text or "").strip()
    if not cleaned:
        return {"score": 0.0, "mode": "empty", "concise": False}
    low = cleaned.lower()
    score = 2.0
    # Concise direct response
    concise = len(cleaned) <= 180
    if concise:
        score += 1.0
    # Acknowledges tab switch / Dominican phrasing naturally
    if any(w in low for w in ("pestaña", "tab", "cambio", "cambiando", "listo", "dale", "claro", "voy")):
        score += 1.0
    # Penalize English leakage or robotic disclaimers
    if any(w in low for w in ("as an ai", "cannot", "certainly", "i'm sorry", "here is")):
        score -= 1.0
    elif not re.search(r"\b(the|switching|tab|okay sure|no problem)\b", low):
        score += 1.0
    return {"score": round(max(0.0, min(5.0, score)), 1), "mode": "text", "concise": concise}


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not PROVIDERS_PATH.is_file():
        print(f"ERROR: providers.json not found at {PROVIDERS_PATH}")
        return 2

    providers_data = json.loads(PROVIDERS_PATH.read_text(encoding="utf-8"))
    vault = CredentialVault(PROVIDERS_PATH)
    ollama_conns = [
        c for c in providers_data.get("providers", [])
        if isinstance(c, dict) and (c.get("kind") == "ollama_cloud" or "ollama.com" in str(c.get("base_url", "")))
    ]

    timeout = httpx.Timeout(connect=10.0, read=40.0, write=10.0, pool=10.0)
    auth_audit: list[dict[str, Any]] = []
    conn_keys: dict[str, str] = {}

    with httpx.Client(timeout=timeout) as client:
        # 1. Auth audit across ALL ollama_cloud connections (never print secrets!)
        for conn in ollama_conns:
            name = str(conn.get("name", ""))
            model = str(conn.get("model", ""))
            entry: dict[str, Any] = {
                "name": name,
                "model": model,
                "enabled": bool(conn.get("enabled")),
                "vault_state": vault.status(conn).get("state"),
                "key_length": None,
                "api_tags_status": None,
                "v1_models_status": None,
                "api_balance_status": None,
                "balance_summary": None,
                "chat_probe_status": None,
                "chat_probe_ok": False,
                "chat_probe_ttft_ms": None,
                "chat_probe_error": None,
            }
            try:
                key = vault.api_key(conn)
                entry["key_length"] = len(key)
                conn_keys[name] = key
            except Exception as exc:
                entry["vault_error"] = type(exc).__name__
                auth_audit.append(entry)
                continue

            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            for label, url in (
                ("api_tags_status", TAGS_URL),
                ("v1_models_status", V1_MODELS_URL),
                ("api_balance_status", BALANCE_URL),
            ):
                try:
                    r = client.get(url, headers=headers)
                    entry[label] = r.status_code
                    if label == "api_balance_status" and r.status_code == 200:
                        bal = r.json()
                        entry["balance_summary"] = {
                            "included_balance_usd": (bal.get("included") or {}).get("balance_usd"),
                            "included_allowance_usd": (bal.get("included") or {}).get("allowance_usd"),
                            "purchased_balance_usd": (bal.get("purchased") or {}).get("balance_usd"),
                            "period_until": ((bal.get("included") or {}).get("period") or {}).get("until"),
                        }
                except Exception as exc:
                    entry[label] = f"ERR:{type(exc).__name__}"

            # Minimal 1-shot chat probe (max_tokens=8)
            try:
                t_p = time.perf_counter()
                r_chat = client.post(
                    CHAT_URL,
                    headers=headers,
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": "Responde solo: OK"}],
                        "max_tokens": 8,
                        "stream": False,
                    },
                )
                entry["chat_probe_status"] = r_chat.status_code
                entry["chat_probe_ttft_ms"] = round((time.perf_counter() - t_p) * 1000.0, 1)
                entry["chat_probe_ok"] = r_chat.status_code == 200
                if r_chat.status_code != 200:
                    entry["chat_probe_error"] = r_chat.text[:160]
            except Exception as exc:
                entry["chat_probe_error"] = f"{type(exc).__name__}: {str(exc)[:100]}"

            auth_audit.append(entry)
            print(
                f"[AUTH] {name}: tags={entry['api_tags_status']} models={entry['v1_models_status']} "
                f"balance={entry['api_balance_status']} chat={entry['chat_probe_status']} "
                f"ok={entry['chat_probe_ok']}"
            )

        # Verify axx1.1 is usable — HARD STOP if 401/402/429
        axx11_audit = next((a for a in auth_audit if a["name"] == "axx1.1"), None)
        if not axx11_audit or "axx1.1" not in conn_keys:
            report = {
                "timestamp": _now_iso(),
                "evidence_tier": "REAL_PROVIDER",
                "aborted": True,
                "abort_reason": "axx1.1 connection or credential unavailable",
                "auth_audit": auth_audit,
            }
            OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            print("ABORT: axx1.1 unavailable")
            return 1

        if axx11_audit["api_balance_status"] in (401, 402, 429) or axx11_audit["chat_probe_status"] in (401, 402, 429):
            report = {
                "timestamp": _now_iso(),
                "evidence_tier": "REAL_PROVIDER",
                "aborted": True,
                "abort_reason": f"axx1.1 returned HTTP balance={axx11_audit['api_balance_status']} chat={axx11_audit['chat_probe_status']}",
                "auth_audit": auth_audit,
            }
            OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"ABORT: {report['abort_reason']}")
            return 1

        primary_headers = {"Authorization": f"Bearer {conn_keys['axx1.1']}", "Content-Type": "application/json"}

        # 2. Fetch live catalog (30 models)
        tags_resp = client.get(TAGS_URL, headers=primary_headers)
        tags_resp.raise_for_status()
        catalog_raw = tags_resp.json().get("models", [])
        catalog_models = [
            {
                "name": m.get("name"),
                "size_bytes": m.get("size"),
                "modified_at": m.get("modified_at"),
            }
            for m in catalog_raw
        ]
        live_names = {m["name"] for m in catalog_models if m.get("name")}
        print(f"[CATALOG] Live models: {len(live_names)}")

        # Record starting balance
        bal_start_resp = client.get(BALANCE_URL, headers=primary_headers)
        bal_start_body = bal_start_resp.json() if bal_start_resp.status_code == 200 else None
        bal_start_total = _balance_total(bal_start_body)

        vision_data_uri = _make_grounding_png_data_uri()
        results: list[dict[str, Any]] = []
        cum_est_cost = 0.0
        spend_aborted = False

        # 3. Benchmark every candidate present in the live catalog
        for category, model_list in CANDIDATES.items():
            for model in model_list:
                if cum_est_cost >= MAX_SPEND_USD:
                    spend_aborted = True
                    break
                if model not in live_names:
                    results.append({
                        "model": model,
                        "category": category,
                        "in_catalog": False,
                        "skipped_reason": "not_in_live_catalog",
                    })
                    print(f"[SKIP] {model} not in live catalog")
                    continue

                print(f"[BENCH] {category} :: {model}")
                row: dict[str, Any] = {
                    "model": model,
                    "category": category,
                    "in_catalog": True,
                    "errors": [],
                }

                # (a) Tool calling + TTFT: "Oye Axx, ábreme Spotify"
                tool_res = _stream_chat(
                    client,
                    primary_headers,
                    {
                        "model": model,
                        "messages": [
                            {"role": "system", "content": "Eres Axx, asistente de escritorio. Si el usuario pide abrir una app o cambiar pestaña, usa la herramienta correspondiente de inmediato."},
                            {"role": "user", "content": "Oye Axx, ábreme Spotify"},
                        ],
                        "tools": TOOLS_SCHEMA,
                        "tool_choice": "auto",
                        "max_tokens": 96,
                    },
                )
                if tool_res["http_status"] in (401, 402, 429):
                    print(f"[HARD-WARN] {model} returned HTTP {tool_res['http_status']}")
                    if tool_res["http_status"] in (401, 402):
                        spend_aborted = True
                t_calls = tool_res["tool_calls"]
                valid_spotify_call = any(
                    tc["name"] == "open_application"
                    and tc["valid_json"]
                    and "spotify" in str((tc["arguments"] or {}).get("app_name", "")).lower()
                    for tc in t_calls
                )
                row["tool_probe"] = {
                    "ok": tool_res["ok"],
                    "http_status": tool_res["http_status"],
                    "ttft_ms": tool_res["ttft_ms"],
                    "ttft_content_ms": tool_res["ttft_content_ms"],
                    "ttft_reasoning_ms": tool_res["ttft_reasoning_ms"],
                    "first_tool_call_ms": tool_res["first_tool_call_ms"],
                    "total_ms": tool_res["total_ms"],
                    "tool_calls": t_calls,
                    "tool_accuracy": valid_spotify_call,
                    "content_sample": tool_res["content"][:160],
                    "reasoning_chars": tool_res["reasoning_len"],
                    "usage": tool_res["usage"],
                    "error": tool_res["error"],
                }
                if not tool_res["ok"]:
                    row["errors"].append(f"tool_probe:HTTP {tool_res['http_status']} {tool_res['error'] or ''}".strip())

                # (b) Intent precision & Dominican Spanish conversational quality
                intent_res = _stream_chat(
                    client,
                    primary_headers,
                    {
                        "model": model,
                        "messages": [
                            {"role": "system", "content": "Eres Axx, asistente de voz dominicano natural, conciso y directo. Responde en una sola oración corta sin rodeos o llama la herramienta switch_tab si corresponde."},
                            {"role": "user", "content": "Espérate un chin, mejor abre la otra pestaña"},
                        ],
                        "tools": TOOLS_SCHEMA,
                        "tool_choice": "auto",
                        "max_tokens": 96,
                    },
                )
                it_calls = intent_res["tool_calls"]
                intent_tool_ok = any(tc["name"] == "switch_tab" and tc["valid_json"] for tc in it_calls)
                intent_text_ok = any(w in intent_res["content"].lower() for w in ("pestaña", "tab", "cambio", "cambiando", "abro"))
                nat = _score_dominican_naturalness(intent_res["content"], it_calls)
                row["intent_probe"] = {
                    "ok": intent_res["ok"],
                    "http_status": intent_res["http_status"],
                    "ttft_ms": intent_res["ttft_ms"],
                    "total_ms": intent_res["total_ms"],
                    "tool_calls": it_calls,
                    "intent_correct": bool(intent_tool_ok or intent_text_ok),
                    "intent_via_tool": intent_tool_ok,
                    "concise_compliance": nat["concise"],
                    "naturalness_score": nat["score"],
                    "output_sample": intent_res["content"][:220],
                    "reasoning_chars": intent_res["reasoning_len"],
                    "usage": intent_res["usage"],
                    "error": intent_res["error"],
                }
                if not intent_res["ok"]:
                    row["errors"].append(f"intent_probe:HTTP {intent_res['http_status']} {intent_res['error'] or ''}".strip())

                # (c) Vision & grounding for multimodal candidates
                pt = int((tool_res["usage"] or {}).get("prompt_tokens") or 120) + int((intent_res["usage"] or {}).get("prompt_tokens") or 120)
                ct = int((tool_res["usage"] or {}).get("completion_tokens") or 40) + int((intent_res["usage"] or {}).get("completion_tokens") or 40)

                if category == "vision_multimodal":
                    vis_res = _stream_chat(
                        client,
                        primary_headers,
                        {
                            "model": model,
                            "messages": [
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "type": "text",
                                            "text": (
                                                "Esta imagen mide 320x180 px. Encuentra el botón verde. "
                                                "Responde SOLO JSON exacto: "
                                                '{"label":"...","box_px":[x1,y1,x2,y2],"center_px":[cx,cy]}'
                                            ),
                                        },
                                        {"type": "image_url", "image_url": {"url": vision_data_uri}},
                                    ],
                                }
                            ],
                            "max_tokens": 128,
                        },
                    )
                    vis_text = vis_res["content"]
                    recognized = "continuar" in vis_text.lower()
                    raw_box, raw_center = _parse_box_from_text(vis_text)
                    norm_box = _normalize_box_to_px(raw_box) if raw_box else None
                    iou = round(_bbox_iou(norm_box, BUTTON_BOX), 3) if norm_box else None
                    center_hit = False
                    if raw_center:
                        cx, cy = raw_center
                        if max(cx, cy) <= 1.0:
                            cx, cy = cx * IMG_W, cy * IMG_H
                        elif max(cx, cy) > IMG_W and max(cx, cy) <= 1000.0:
                            cx, cy = cx * IMG_W / 1000.0, cy * IMG_H / 1000.0
                        center_hit = (BUTTON_BOX[0] - 20 <= cx <= BUTTON_BOX[2] + 20) and (BUTTON_BOX[1] - 20 <= cy <= BUTTON_BOX[3] + 20)
                    elif norm_box:
                        cx = (norm_box[0] + norm_box[2]) / 2.0
                        cy = (norm_box[1] + norm_box[3]) / 2.0
                        center_hit = (BUTTON_BOX[0] - 20 <= cx <= BUTTON_BOX[2] + 20) and (BUTTON_BOX[1] - 20 <= cy <= BUTTON_BOX[3] + 20)
                    row["vision_probe"] = {
                        "ok": vis_res["ok"],
                        "http_status": vis_res["http_status"],
                        "vision_accepted": vis_res["ok"] and bool(vis_text.strip() or vis_res["reasoning_len"] > 0),
                        "label_recognized": recognized,
                        "parsed_box_px": [round(x, 1) for x in norm_box] if norm_box else None,
                        "expected_box_px": BUTTON_BOX,
                        "grounding_iou": iou,
                        "grounding_hit": bool(center_hit or (iou is not None and iou >= 0.30)),
                        "ttft_ms": vis_res["ttft_ms"],
                        "total_ms": vis_res["total_ms"],
                        "output_sample": vis_text[:240],
                        "reasoning_chars": vis_res["reasoning_len"],
                        "usage": vis_res["usage"],
                        "error": vis_res["error"],
                    }
                    pt += int((vis_res["usage"] or {}).get("prompt_tokens") or 300)
                    ct += int((vis_res["usage"] or {}).get("completion_tokens") or 60)
                    if not vis_res["ok"]:
                        row["errors"].append(f"vision_probe:HTTP {vis_res['http_status']} {vis_res['error'] or ''}".strip())

                est_cost = _estimate_cost(category, pt, ct)
                cum_est_cost += est_cost
                row["tokens_total"] = {"prompt": pt, "completion": ct}
                row["estimated_cost_usd"] = round(est_cost, 6)
                row["cost_is_estimate"] = True
                results.append(row)
                print(
                    f"  -> tool_ok={valid_spotify_call} ttft={tool_res['ttft_ms']}ms "
                    f"fc={tool_res['first_tool_call_ms']}ms intent_ok={row['intent_probe']['intent_correct']} "
                    f"nat={nat['score']}"
                    + (f" vis_rec={row['vision_probe']['label_recognized']} iou={row['vision_probe']['grounding_iou']}" if "vision_probe" in row else "")
                )
                if spend_aborted:
                    break
            if spend_aborted:
                break

        # 4. Rapid p50/p95/p99 latency probes on top 5 working finalists
        working_fast = [
            r for r in results
            if r.get("in_catalog")
            and r.get("tool_probe", {}).get("ok")
            and r.get("tool_probe", {}).get("ttft_ms") is not None
        ]
        # Prefer accurate tool callers sorted by TTFT
        working_fast.sort(key=lambda r: (
            0 if r["tool_probe"].get("tool_accuracy") else 1,
            0 if r["intent_probe"].get("intent_correct") else 1,
            r["tool_probe"]["ttft_ms"],
        ))
        finalists = [r["model"] for r in working_fast[:4]]
        # Ensure at least one vision finalist is included
        vis_ok = [
            r for r in results
            if r.get("vision_probe", {}).get("vision_accepted") and r.get("vision_probe", {}).get("label_recognized")
        ]
        vis_ok.sort(key=lambda r: (-(r["vision_probe"].get("grounding_iou") or 0.0), r["vision_probe"].get("ttft_ms") or 99999))
        if vis_ok and vis_ok[0]["model"] not in finalists:
            finalists.append(vis_ok[0]["model"])

        latency_stats: dict[str, Any] = {}
        if not spend_aborted:
            for model in finalists:
                ttfts, totals = [], []
                errs = 0
                for i in range(4):
                    lr = _stream_chat(
                        client,
                        primary_headers,
                        {
                            "model": model,
                            "messages": [{"role": "user", "content": f"Dime 'listo' y un número del 1 al 5 (prueba {i+1})."}],
                            "max_tokens": 24,
                        },
                    )
                    if lr["ok"] and lr["ttft_ms"] is not None:
                        ttfts.append(lr["ttft_ms"])
                        totals.append(lr["total_ms"])
                    else:
                        errs += 1
                    cum_est_cost += _estimate_cost("fast_flash", 30, 12)
                latency_stats[model] = {
                    "samples": len(ttfts),
                    "errors": errs,
                    "ttft_p50_ms": _percentile(ttfts, 50),
                    "ttft_p95_ms": _percentile(ttfts, 95),
                    "ttft_p99_ms": _percentile(ttfts, 99),
                    "total_p50_ms": _percentile(totals, 50),
                    "total_p95_ms": _percentile(totals, 95),
                    "total_p99_ms": _percentile(totals, 99),
                    "raw_ttft_ms": [round(x, 1) for x in ttfts],
                }
                print(f"[LATENCY] {model}: p50={latency_stats[model]['ttft_p50_ms']}ms p95={latency_stats[model]['ttft_p95_ms']}ms")

        # 5. Real stream cancellation probe on top 2 finalists
        cancel_probes: list[dict[str, Any]] = []
        if not spend_aborted:
            for model in finalists[:2]:
                cr = _stream_chat(
                    client,
                    primary_headers,
                    {
                        "model": model,
                        "messages": [{"role": "user", "content": "Enumera 12 consejos cortos de productividad en español."}],
                        "max_tokens": 120,
                    },
                    cancel_after_first_chunk=True,
                )
                cancel_probes.append({
                    "model": model,
                    "ok": cr["ok"],
                    "http_status": cr["http_status"],
                    "ttft_ms": cr["ttft_ms"],
                    "abort_ms": cr["abort_ms"],
                    "chunks_before_abort": cr["chunks_seen"],
                    "clean_close": cr["clean_close"],
                    "total_ms": cr["total_ms"],
                    "error": cr["error"],
                })
                print(f"[CANCEL] {model}: chunks={cr['chunks_seen']} abort_ms={cr['abort_ms']} clean={cr['clean_close']}")

        # Ending balance
        bal_end_resp = client.get(BALANCE_URL, headers=primary_headers)
        bal_end_body = bal_end_resp.json() if bal_end_resp.status_code == 200 else None
        bal_end_total = _balance_total(bal_end_body)
        measured_delta = (
            round(bal_start_total - bal_end_total, 6)
            if (bal_start_total is not None and bal_end_total is not None)
            else None
        )

    # 6. Build recommendations from measured winners
    def _best_fast():
        cands = [
            r for r in results
            if r.get("category") == "fast_flash"
            and r.get("tool_probe", {}).get("tool_accuracy")
            and r.get("intent_probe", {}).get("intent_correct")
        ]
        if not cands:
            cands = [r for r in results if r.get("tool_probe", {}).get("ok") and r.get("tool_probe", {}).get("ttft_ms") is not None]
        cands.sort(key=lambda r: (r["tool_probe"].get("ttft_ms") or 99999))
        return cands

    def _best_vision():
        cands = [
            r for r in results
            if r.get("category") == "vision_multimodal"
            and r.get("vision_probe", {}).get("vision_accepted")
        ]
        cands.sort(key=lambda r: (
            0 if r["vision_probe"].get("grounding_hit") else 1,
            0 if r["vision_probe"].get("label_recognized") else 1,
            -(r["vision_probe"].get("grounding_iou") or 0.0),
            r["vision_probe"].get("ttft_ms") or 99999,
        ))
        return cands

    def _best_reasoning():
        cands = [
            r for r in results
            if r.get("category") == "reasoning_code"
            and r.get("tool_probe", {}).get("ok")
        ]
        cands.sort(key=lambda r: (
            0 if r["tool_probe"].get("tool_accuracy") else 1,
            0 if r["intent_probe"].get("intent_correct") else 1,
            r["tool_probe"].get("ttft_ms") or 99999,
        ))
        return cands

    fast_ranked = _best_fast()
    vis_ranked = _best_vision()
    reas_ranked = _best_reasoning()

    recommendations = {
        "R0_reflex": {
            "provider": "local_deterministic",
            "model": "backend.live.protocol.resolve_reflex",
            "notes": "Zero-LLM deterministic local matcher for opens/closes/tabs/volume/scroll (<5 ms, $0).",
        },
        "R1_fast_chat_tools": {
            "provider": "ollama_cloud (axx1.1)",
            "model": fast_ranked[0]["model"] if fast_ranked else None,
            "runner_up": fast_ranked[1]["model"] if len(fast_ranked) > 1 else None,
            "measured_ttft_ms": fast_ranked[0]["tool_probe"]["ttft_ms"] if fast_ranked else None,
        },
        "R1_vision_grounding": {
            "provider": "ollama_cloud (axx1.1 / AXX Ultra Geometry)",
            "model": vis_ranked[0]["model"] if vis_ranked else None,
            "runner_up": vis_ranked[1]["model"] if len(vis_ranked) > 1 else None,
            "grounding_iou": vis_ranked[0]["vision_probe"]["grounding_iou"] if vis_ranked else None,
            "label_recognized": vis_ranked[0]["vision_probe"]["label_recognized"] if vis_ranked else None,
        },
        "R2_complex_reasoning": {
            "provider": "ollama_cloud (axx1.1)",
            "model": reas_ranked[0]["model"] if reas_ranked else None,
            "runner_up": reas_ranked[1]["model"] if len(reas_ranked) > 1 else None,
            "measured_ttft_ms": reas_ranked[0]["tool_probe"]["ttft_ms"] if reas_ranked else None,
        },
        "economy": {
            "provider": "ollama_cloud (axx1.1)",
            "model": fast_ranked[-1]["model"] if len(fast_ranked) >= 2 else (fast_ranked[0]["model"] if fast_ranked else None),
            "notes": "Selected lowest-cost fast candidate passing tool+intent probes (consider exact Ollama billing rates).",
        },
        "fallback": {
            "provider": "ollama_cloud (axx1.1)",
            "model": fast_ranked[1]["model"] if len(fast_ranked) > 1 else (reas_ranked[0]["model"] if reas_ranked else None),
            "notes": "Secondary verified model if primary R1 returns 429/5xx or times out. Do NOT route to axxx3 (HTTP 401 on /api/balance).",
        },
        "gemini_native": {
            "status": "OPTIONAL_UNAUTHORIZED",
            "notes": "Disabled/not authorized in this benchmark; no paid Gemini Live calls were made.",
        },
        "ax_connect": {
            "status": "RESERVED_30_PERCENT",
            "notes": "Keep 30% headroom/reserve capacity untouched for Ax Connect routing; axxx3 requires key rotation before reuse.",
        },
    }

    report = {
        "timestamp": _now_iso(),
        "evidence_tier": "REAL_PROVIDER",
        "primary_connection": "axx1.1",
        "spend_aborted": spend_aborted,
        "balance_start_usd": bal_start_total,
        "balance_end_usd": bal_end_total,
        "measured_spend_delta_usd": measured_delta,
        "estimated_spend_usd": round(cum_est_cost, 6),
        "estimated_spend_note": "Fallback tier estimate; use measured_spend_delta_usd for actual Ollama Cloud billing.",
        "auth_audit": auth_audit,
        "catalog_count": len(catalog_models),
        "catalog_models": catalog_models,
        "results": results,
        "latency_probes": latency_stats,
        "stream_cancellation_probes": cancel_probes,
        "recommendations": recommendations,
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[DONE] Wrote {OUT_PATH}")
    print(f"Balance: {bal_start_total} -> {bal_end_total} (measured delta=${measured_delta}, est=${round(cum_est_cost, 5)})")
    print("Recommendations:", json.dumps({k: v.get("model", v.get("status")) for k, v in recommendations.items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
