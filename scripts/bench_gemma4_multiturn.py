#!/usr/bin/env python3
"""Real multi-turn Dominican Spanish DIVE conversational benchmark for Ollama Cloud.

Compares:
- gemma4:31b (primary fast direct voice + vision candidate)
- mimo-v2.6-pro (R2 quality baseline)
- deepseek-v4.1-flash:1214 (fast fallback baseline)

Across an identical 6-turn stateful conversation:
- T1: Dominican greeting & conciseness ("Klk Axx...")
- T2: Voice-friendly 3-step explanation
- T3: Mid-conversation tool calling (open_application -> Spotify)
- T4: Tool-result integration + multi-turn recall of step 2 from T2
- T5: Topic pivot / barge-in recovery + technical reasoning
- T6: Strict spoken constraint (one short sentence, no markdown)

Safety:
- Reads %LOCALAPPDATA%\\Axx\\providers.json (`axx1.1`) via DPAPI CredentialVault.
- NEVER prints, logs, or writes any API key or token.
- Stops immediately on HTTP 401/402/429 or if estimated spend exceeds $0.05.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.inference.vault import CredentialVault  # noqa: E402

PROVIDERS_PATH = Path(os.environ["LOCALAPPDATA"]) / "Axx" / "providers.json"
OUT_PATH = REPO_ROOT / "build" / "dive-support" / "gemma4-multiturn-eval.json"
CHAT_URL = "https://ollama.com/v1/chat/completions"
BALANCE_URL = "https://ollama.com/api/balance"
MAX_SPEND_USD = 0.05

MODELS = (
    "gemma4:31b",
    "mimo-v2.6-pro",
    "deepseek-v4.1-flash:1214",
)

SYSTEM_PROMPT = (
    "Eres Axx, un asistente de voz en vivo para Windows que habla español natural "
    "(entiendes español dominicano como 'klk', 'un chin', 'pa'', 'espérate', 'ábreme'). "
    "Responde de forma breve, cálida, clara y lista para ser leída en voz alta. "
    "No uses markdown excesivo. Cuando el usuario pida abrir una app, llama la herramienta correspondiente."
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "open_application",
            "description": "Abre una aplicación instalada en Windows (por ejemplo Spotify, Chrome, Obsidian).",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "Nombre exacto de la aplicación."},
                },
                "required": ["app_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_notes",
            "description": "Busca notas autorizadas en Obsidian.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Texto a buscar."},
                },
                "required": ["query"],
            },
        },
    },
]

# Conservative upper-bound pricing estimates per 1M tokens for safety guard (USD).
PRICE_PER_M = {
    "gemma4:31b": (0.20, 0.40),
    "mimo-v2.6-pro": (0.60, 2.00),
    "deepseek-v4.1-flash:1214": (0.14, 0.28),
}


def _load_axx11_key() -> str:
    cfg = json.loads(PROVIDERS_PATH.read_text(encoding="utf-8-sig"))
    vault = CredentialVault(PROVIDERS_PATH)
    for entry in cfg.get("providers") or []:
        if isinstance(entry, dict) and entry.get("kind") == "ollama_cloud" and entry.get("name") == "axx1.1":
            key = vault.api_key(entry)
            if not key:
                raise RuntimeError("Vault key for axx1.1 is missing")
            return key
    raise RuntimeError("ollama_cloud connection 'axx1.1' not found in providers.json")


def _read_balance(client: httpx.Client, key: str) -> dict[str, Any] | None:
    try:
        r = client.get(BALANCE_URL, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"}, timeout=10.0)
        if r.status_code != 200:
            return None
        raw = r.json()
        inc = raw.get("included") or {}
        pur = raw.get("purchased") or {}
        return {
            "included_usd": inc.get("balance_usd"),
            "purchased_usd": pur.get("balance_usd"),
        }
    except Exception:
        return None


def _stream_turn(
    client: httpx.Client,
    key: str,
    model: str,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None = None,
    max_tokens: int = 320,
    temperature: float = 0.3,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": True,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream_options": {"include_usage": True},
    }
    if tools:
        payload["tools"] = tools

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }

    t0 = time.perf_counter()
    ttft_content_ms: float | None = None
    ttft_tool_ms: float | None = None
    ttft_any_ms: float | None = None
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    tool_calls_acc: dict[int, dict[str, str]] = {}
    usage: dict[str, Any] = {}
    finish_reason: str | None = None
    status_code = 0

    with client.stream("POST", CHAT_URL, headers=headers, json=payload, timeout=45.0) as resp:
        status_code = resp.status_code
        if status_code in (401, 402, 429):
            raise RuntimeError(f"Aborting: HTTP {status_code} from Ollama Cloud on model {model}")
        if status_code >= 400:
            body_preview = resp.read().decode("utf-8", errors="replace")[:240]
            return {
                "http_status": status_code,
                "error": body_preview,
                "ttft_content_ms": None,
                "total_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "content": "",
                "reasoning_chars": 0,
                "tool_calls": [],
                "usage": {},
            }

        for line in resp.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            try:
                chunk = json.loads(data_str)
            except ValueError:
                continue
            if isinstance(chunk.get("usage"), dict) and chunk["usage"]:
                usage = chunk["usage"]
            choices = chunk.get("choices") or []
            if not choices:
                continue
            choice = choices[0] or {}
            if choice.get("finish_reason"):
                finish_reason = choice["finish_reason"]
            delta = choice.get("delta") or {}
            reasoning = delta.get("reasoning") or delta.get("reasoning_content") or ""
            if reasoning:
                if ttft_any_ms is None:
                    ttft_any_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                reasoning_parts.append(str(reasoning))
            content = delta.get("content") or ""
            if content:
                now_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                if ttft_any_ms is None:
                    ttft_any_ms = now_ms
                if ttft_content_ms is None:
                    ttft_content_ms = now_ms
                content_parts.append(str(content))
            for tc in delta.get("tool_calls") or []:
                idx = int(tc.get("index", 0))
                if ttft_tool_ms is None:
                    ttft_tool_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                if ttft_any_ms is None:
                    ttft_any_ms = ttft_tool_ms
                slot = tool_calls_acc.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                if tc.get("id"):
                    slot["id"] = str(tc["id"])
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["name"] += str(fn["name"])
                if fn.get("arguments"):
                    slot["arguments"] += str(fn["arguments"])

    total_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    content_text = "".join(content_parts).strip()
    reasoning_text = "".join(reasoning_parts)
    parsed_tools: list[dict[str, Any]] = []
    for idx in sorted(tool_calls_acc):
        tc = tool_calls_acc[idx]
        parsed_args: Any = tc["arguments"]
        try:
            parsed_args = json.loads(tc["arguments"]) if tc["arguments"] else {}
        except ValueError:
            pass
        parsed_tools.append({
            "id": tc["id"] or f"call_{idx}",
            "name": tc["name"],
            "arguments_raw": tc["arguments"],
            "arguments": parsed_args,
        })

    in_tok = int(usage.get("prompt_tokens") or 0)
    out_tok = int(usage.get("completion_tokens") or max(1, (len(content_text) + len(reasoning_text)) // 4))
    p_in, p_out = PRICE_PER_M.get(model, (0.5, 1.5))
    est_usd = (in_tok * p_in + out_tok * p_out) / 1_000_000.0
    tps = round(out_tok / max(0.001, total_ms / 1000.0), 1) if out_tok > 0 else 0.0

    return {
        "http_status": status_code,
        "ttft_any_ms": ttft_any_ms,
        "ttft_content_ms": ttft_content_ms,
        "ttft_tool_ms": ttft_tool_ms,
        "total_ms": total_ms,
        "tokens_per_sec": tps,
        "content": content_text,
        "content_chars": len(content_text),
        "reasoning_chars": len(reasoning_text),
        "finish_reason": finish_reason,
        "empty_content_bug": (not content_text and not parsed_tools),
        "tool_calls": parsed_tools,
        "usage": usage,
        "est_usd": round(est_usd, 6),
    }


def _check_one_sentence_spoken_clean(text: str) -> bool:
    if not text:
        return False
    if any(tok in text for tok in ("**", "* ", "- ", "1.", "2.", "`", "#")):
        return False
    # Allow one sentence-ending punctuation mark (plus optional trailing quote/space).
    cleaned = text.strip()
    internal_stops = len(re.findall(r"[.!?]+(?=\s+\S)", cleaned))
    return internal_stops == 0 and len(cleaned) <= 260


def _check_recall_step2(t2_text: str, t4_text: str) -> bool:
    if not t2_text or not t4_text:
        return False
    t4_low = t4_text.lower()
    # Accept if T4 directly references step 2 content keywords from T2 (at least 2 non-stopword overlaps >= 5 chars).
    stops = {"paso", "para", "como", "con", "una", "uno", "unos", "unas", "sobre", "antes", "puede", "puedes", "hacer", "probar", "prueba", "que", "esto", "esta", "pero", "donde", "cuando", "porque", "también", "tener", "después", "segundo", "segunda", "dijiste", "dije"}
    # Try isolating the 2nd bullet/sentence from T2
    m = re.search(r"(?:^|\n)\s*2[.)\-:]\s*(.+?)(?=(?:\n\s*3[.)\-:])|\Z)", t2_text, re.S)
    seg = m.group(1) if m else t2_text
    words = {w for w in re.findall(r"[a-záéíóúñ]{5,}", seg.lower()) if w not in stops}
    hits = {w for w in words if w in t4_low}
    return len(hits) >= 2


def run_model(client: httpx.Client, key: str, model: str, spend_so_far: float) -> tuple[dict[str, Any], float]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    turns: list[dict[str, Any]] = []
    model_spend = 0.0

    script = [
        ("T1_dominican_greeting", "Klk Axx, estoy organizando el lanzamiento de mi app de escritorio hoy y tengo un reguero de ventanas abiertas. Dime en dos frases cómo me puedes ayudar ahora mismo.", False, 220),
        ("T2_three_steps_voice", "Dame tres pasos concretos para probar el audio y la latencia antes de publicar, sin usar jerga complicada.", False, 320),
        ("T3_tool_call_spotify", "Perfecto, ábreme Spotify pa' poner música suave mientras reviso el paso dos.", True, 200),
        ("T4_tool_followup_recall", "¿Qué era lo segundo que me dijiste que probara?", False, 220),
        ("T5_pivot_reasoning", "Espérate, olvídate de eso por un chin. Mejor dime por qué un modelo con tokens de razonamiento puede sentirse lento en voz en vivo.", False, 300),
        ("T6_one_sentence_spoken", "Resúmelo en una sola oración corta lista para leer en voz alta.", False, 140),
    ]

    t2_content = ""
    for turn_id, user_text, use_tools, max_tok in script:
        if spend_so_far + model_spend >= MAX_SPEND_USD:
            raise RuntimeError(f"Budget cap ${MAX_SPEND_USD:.2f} reached before {model}/{turn_id}")
        messages.append({"role": "user", "content": user_text})
        res = _stream_turn(
            client, key, model, messages,
            tools=TOOLS if use_tools else None,
            max_tokens=max_tok,
        )
        model_spend += float(res.get("est_usd") or 0.0)
        res["turn_id"] = turn_id
        res["user"] = user_text
        if turn_id == "T2_three_steps_voice":
            t2_content = res["content"]

        # Append assistant turn (and mock tool response on T3 for faithful T4 state).
        if res["tool_calls"]:
            tc = res["tool_calls"][0]
            messages.append({
                "role": "assistant",
                "content": res["content"] or "",
                "tool_calls": [{
                    "id": tc["id"],
                    "type": "function",
                    "function": {"name": tc["name"], "arguments": tc["arguments_raw"] or "{}"},
                }],
            })
            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps({"ok": True, "app": "Spotify", "window": "Spotify Free"}, ensure_ascii=False),
            })
            res["tool_call_valid"] = (
                tc["name"] == "open_application"
                and isinstance(tc["arguments"], dict)
                and "spotify" in str(tc["arguments"].get("app_name") or "").lower()
            )
        else:
            messages.append({"role": "assistant", "content": res["content"]})
            if turn_id == "T3_tool_call_spotify":
                res["tool_call_valid"] = False

        if turn_id == "T4_tool_followup_recall":
            res["recall_step2_ok"] = _check_recall_step2(t2_content, res["content"])
        if turn_id == "T6_one_sentence_spoken":
            res["one_sentence_spoken_clean"] = _check_one_sentence_spoken_clean(res["content"])

        turns.append(res)

    ttfts = [t["ttft_content_ms"] for t in turns if isinstance(t.get("ttft_content_ms"), (int, float))]
    totals = [t["total_ms"] for t in turns if isinstance(t.get("total_ms"), (int, float))]
    tps_vals = [t["tokens_per_sec"] for t in turns if t.get("tokens_per_sec", 0) > 0]
    t3 = next((t for t in turns if t["turn_id"] == "T3_tool_call_spotify"), {})
    t4 = next((t for t in turns if t["turn_id"] == "T4_tool_followup_recall"), {})
    t6 = next((t for t in turns if t["turn_id"] == "T6_one_sentence_spoken"), {})

    summary = {
        "model": model,
        "turns_completed": len(turns),
        "empty_content_bugs": sum(1 for t in turns if t.get("empty_content_bug")),
        "total_reasoning_chars": sum(int(t.get("reasoning_chars") or 0) for t in turns),
        "ttft_content_mean_ms": round(sum(ttfts) / len(ttfts), 1) if ttfts else None,
        "ttft_content_p50_ms": round(sorted(ttfts)[len(ttfts) // 2], 1) if ttfts else None,
        "turn_total_mean_ms": round(sum(totals) / len(totals), 1) if totals else None,
        "tokens_per_sec_mean": round(sum(tps_vals) / len(tps_vals), 1) if tps_vals else None,
        "t3_tool_call_valid": bool(t3.get("tool_call_valid")),
        "t3_tool_ttft_ms": t3.get("ttft_tool_ms"),
        "t4_recall_step2_ok": bool(t4.get("recall_step2_ok")),
        "t6_one_sentence_clean": bool(t6.get("one_sentence_spoken_clean")),
        "est_spend_usd": round(model_spend, 6),
        "turns": turns,
    }
    return summary, spend_so_far + model_spend


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    key = _load_axx11_key()
    spend = 0.0
    results: list[dict[str, Any]] = []

    with httpx.Client() as client:
        bal_before = _read_balance(client, key)
        for model in MODELS:
            print(f"Benchmarking {model} (6 turns)...", flush=True)
            res, spend = run_model(client, key, model, spend)
            results.append(res)
            print(
                f"  -> TTFT mean={res['ttft_content_mean_ms']}ms, "
                f"empty_bugs={res['empty_content_bugs']}, "
                f"reasoning_chars={res['total_reasoning_chars']}, "
                f"tool={res['t3_tool_call_valid']}, recall={res['t4_recall_step2_ok']}, "
                f"one_sent={res['t6_one_sentence_clean']}, est=${res['est_spend_usd']:.5f}",
                flush=True,
            )
        bal_after = _read_balance(client, key)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evidence_tier": "REAL_PROVIDER",
        "connection_used": "axx1.1",
        "budget_cap_usd": MAX_SPEND_USD,
        "total_est_spend_usd": round(spend, 6),
        "balance_before": bal_before,
        "balance_after": bal_after,
        "models_evaluated": list(MODELS),
        "results": results,
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved: {OUT_PATH} (total est spend: ${spend:.5f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
