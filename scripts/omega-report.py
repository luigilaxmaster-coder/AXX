"""Generate interactive self-contained REPORT.html and SUMMARY.md for a PROJECT OMEGA run."""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def build_report(run_dir: Path) -> tuple[Path, Path]:
    run_dir = Path(run_dir).resolve()
    manifest = json.loads((run_dir / 'manifest.json').read_text(encoding='utf-8'))
    acceptance = json.loads((run_dir / 'acceptance.json').read_text(encoding='utf-8'))
    benchmark = json.loads((run_dir / 'benchmark.json').read_text(encoding='utf-8'))
    actions = _read_jsonl(run_dir / 'actions.jsonl')
    agent_events = _read_jsonl(run_dir / 'agent-events.jsonl')
    providers = _read_jsonl(run_dir / 'provider-usage.jsonl')

    chapters = manifest.get('chapters', [])
    criteria = acceptance.get('criteria', {})
    acts = manifest.get('acts', {})
    summary_counts = acceptance.get('summary', {})

    act_rows = '\n'.join(
        f"<tr><td><strong>{html.escape(k)}</strong></td>"
        f"<td><span class='badge {html.escape(str(v.get('status', 'unknown')))}'>{html.escape(str(v.get('status', 'unknown')))}</span></td>"
        f"<td><code>{html.escape(json.dumps({kk: vv for kk, vv in v.items() if kk != 'status'}, ensure_ascii=False)[:180])}</code></td></tr>"
        for k, v in acts.items()
    )
    crit_rows = '\n'.join(
        f"<tr><td><strong>{html.escape(code)}</strong></td>"
        f"<td><span class='badge {html.escape(info['status'])}'>{html.escape(info['status'])}</span></td>"
        f"<td>{html.escape(info.get('evidence', ''))}</td></tr>"
        for code, info in criteria.items()
    )
    cloud_rows = '\n'.join(
        f"<tr><td><strong>{html.escape(str(c.get('act_id')))}</strong></td>"
        f"<td><code>{html.escape(str(c.get('model')))}</code></td>"
        f"<td>{c.get('ttft_ms')} ms</td><td>{c.get('total_ms')} ms</td>"
        f"<td>{c.get('input_tokens')} / {c.get('output_tokens')}</td>"
        f"<td>${c.get('estimated_usd')}</td>"
        f"<td><span class='badge {'PASS' if c.get('ok') else 'FAIL'}'>{html.escape(str(c.get('status')))}</span></td></tr>"
        for c in (benchmark.get('cloud_calls') or [])
    )
    ct = benchmark.get('cloud_totals') or {}
    chap_buttons = '\n'.join(
        f"<button class='chap-btn' onclick='seekVideo({c['offset_ms'] / 1000.0:.2f})'>"
        f"{html.escape(c['title'])} ({c['offset_ms'] / 1000.0:.1f}s)</button>"
        for c in chapters
    )
    shots_html = '\n'.join(
        f"<figure><img src='screenshots/{html.escape(s['file'])}' loading='lazy'>"
        f"<figcaption>{html.escape(s['act_id'])} · {html.escape(s['file'])} ({s['video_offset_ms']/1000.0:.1f}s)</figcaption></figure>"
        for s in (manifest.get('recording_final') or {}).get('screenshots', [])
    )

    html_doc = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>AXX PROJECT OMEGA — {html.escape(manifest['run_id'])}</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; background: #090d16; color: #e2e8f0; margin: 0; padding: 24px; }}
  h1, h2 {{ color: #60a5fa; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin: 16px 0; }}
  .card {{ background: #111827; border: 1px solid #1f2937; border-radius: 10px; padding: 14px; }}
  .badge {{ padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
  .PASS, .completed {{ background: #064e3b; color: #6ee7b7; }}
  .FAIL, .failed {{ background: #7f1d1d; color: #fca5a5; }}
  .NOT_VERIFIED, .BLOCKED {{ background: #78350f; color: #fde68a; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; background: #111827; }}
  th, td {{ border-bottom: 1px solid #1f2937; padding: 8px 10px; text-align: left; font-size: 13px; }}
  .videos {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
  video {{ width: 100%; border-radius: 8px; background: #000; }}
  .chap-btn {{ background: #1e293b; color: #93c5fd; border: 1px solid #334155; padding: 6px 10px; border-radius: 6px; margin: 4px; cursor: pointer; }}
  .chap-btn:hover {{ background: #2563eb; color: #fff; }}
  .shots {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; }}
  .shots img {{ width: 100%; border-radius: 8px; border: 1px solid #334155; }}
</style>
</head>
<body>
<h1>AXX PROJECT OMEGA — Centro de Evidencias</h1>
<p><strong>Run:</strong> {html.escape(manifest['run_id'])} | <strong>Perfil:</strong> {html.escape(manifest['profile'])} |
<strong>Versión:</strong> v{html.escape(manifest['version'])} (<code>{html.escape(manifest['commit'][:10])}</code>) |
<strong>Binario:</strong> <code>{html.escape(str((manifest.get('executable') or {}).get('path', '')))}</code></p>

<div class="grid">
  <div class="card"><div>PASS / Total</div><h2>{summary_counts.get('PASS', 0)} / {len(criteria)}</h2></div>
  <div class="card"><div>FAIL</div><h2>{summary_counts.get('FAIL', 0)}</h2></div>
  <div class="card"><div>Solapamiento Concurrente</div><h2>{manifest.get('concurrency_overlap_ms', 0)} ms</h2></div>
  <div class="card"><div>Cancelación E2E</div><h2>{(manifest.get('faults') or {}).get('cancel_e2e_ms', 'N/A')} ms</h2></div>
</div>

<h2>Grabación Real del Escritorio &amp; Capítulos</h2>
<div>{chap_buttons}</div>
<div class="videos">
  <div class="card"><h3>Evidencia Completa</h3><video id="fullVid" controls src="full-recording.mp4"></video></div>
  <div class="card"><h3>Resumen (Highlight)</h3><video controls src="highlight.mp4"></video></div>
</div>

<h2>Los Doce Especialistas SYNDICATE</h2>
<table><thead><tr><th>Act</th><th>Estado</th><th>Evidencia / Métrica</th></tr></thead><tbody>{act_rows}</tbody></table>

<h2>Criterios OMEGA-01 .. OMEGA-27 (Evaluador Independiente)</h2>
<table><thead><tr><th>Código</th><th>Estado</th><th>Evidencia verificada</th></tr></thead><tbody>{crit_rows}</tbody></table>

<h2>Benchmark de Inteligencia Cloud (Ollama Cloud API)</h2>
<p><strong>Estado Cloud:</strong> {html.escape(str(manifest.get('cloud_status')))} |
<strong>Llamadas:</strong> {ct.get('successful_calls', 0)}/{ct.get('call_count', 0)} |
<strong>Tokens (In/Out):</strong> {ct.get('total_input_tokens', 0)} / {ct.get('total_output_tokens', 0)} |
<strong>Coste estimado:</strong> ${ct.get('total_estimated_usd', 0.0)} |
<strong>TTFT promedio:</strong> {ct.get('avg_ttft_ms')} ms</p>
<table><thead><tr><th>Act</th><th>Modelo Cloud</th><th>TTFT</th><th>Total</th><th>Tokens (In/Out)</th><th>Coste Est.</th><th>Estado</th></tr></thead><tbody>{cloud_rows}</tbody></table>

<h2>Capturas Reales</h2>
<div class="shots">{shots_html}</div>

<h2>Telemetría y Benchmark JSON</h2>
<pre>{html.escape(json.dumps({'benchmark': benchmark, 'providers': providers[-5:], 'agent_events_count': len(agent_events), 'actions_count': len(actions)}, indent=2, ensure_ascii=False))}</pre>

<script>
function seekVideo(sec) {{
  var v = document.getElementById('fullVid');
  if (v) {{ v.currentTime = sec; v.play(); }}
}}
</script>
</body>
</html>
"""
    report_path = run_dir / 'REPORT.html'
    report_path.write_text(html_doc, encoding='utf-8')

    md_lines = [
        f"# AXX PROJECT OMEGA — {manifest['run_id']}",
        '',
        f"- **Perfil**: `{manifest['profile']}`",
        f"- **Versión / Commit**: `v{manifest['version']}` (`{manifest['commit']}`)",
        f"- **Binario**: `{manifest.get('executable', {}).get('path')}` (`sha256:{manifest.get('executable', {}).get('sha256')}`)",
        f"- **Resumen OMEGA-01..27**: `PASS={summary_counts.get('PASS', 0)}`, `FAIL={summary_counts.get('FAIL', 0)}`, `NOT_VERIFIED={summary_counts.get('NOT_VERIFIED', 0)}`",
        f"- **Concurrencia real (FORGE/PRISM/LEDGER)**: `{manifest.get('concurrency_overlap_ms', 0)} ms` de solapamiento",
        f"- **Cancelación end-to-end**: `{(manifest.get('faults') or {}).get('cancel_e2e_ms')} ms`",
        f"- **Grabación**: `full-recording.mp4` ({(manifest.get('recording_final') or {}).get('duration_sec', 0)} s), `highlight.mp4`",
        '',
        '## Criterios',
    ]
    for code, info in criteria.items():
        md_lines.append(f"- **{code}** `{info['status']}`: {info.get('evidence', '')}")
    summary_path = run_dir / 'SUMMARY.md'
    summary_path.write_text('\n'.join(md_lines) + '\n', encoding='utf-8')
    return report_path, summary_path


def main() -> int:
    parser = argparse.ArgumentParser(description='Generate REPORT.html and SUMMARY.md for a PROJECT OMEGA run.')
    parser.add_argument('run_dir', type=Path)
    args = parser.parse_args()
    rep, sm = build_report(args.run_dir)
    print(json.dumps({'report_html': str(rep), 'summary_md': str(sm)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
