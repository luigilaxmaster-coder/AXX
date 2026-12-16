"""Generate OMEGA II Interactive Report & Side-by-Side OMEGA I vs OMEGA II Comparison."""
from __future__ import annotations

import html
import json
from pathlib import Path


def build_report(run_dir: Path, *, omega1_run: Path | None = None) -> tuple[Path, Path]:
    run_dir = Path(run_dir).resolve()
    manifest = json.loads((run_dir / 'manifest_v2.json').read_text(encoding='utf-8'))
    acceptance = json.loads((run_dir / 'acceptance_v2.json').read_text(encoding='utf-8'))
    bench = json.loads((run_dir / 'benchmark_v2.json').read_text(encoding='utf-8'))

    o1_bench = {}
    if omega1_run is not None and (Path(omega1_run) / 'benchmark.json').is_file():
        o1_bench = json.loads((Path(omega1_run) / 'benchmark.json').read_text(encoding='utf-8'))

    o1_cloud = o1_bench.get('cloud_totals') or {}
    o2_cloud = bench.get('cloud_totals') or {}
    o1_tokens = (o1_cloud.get('total_input_tokens', 0) or 0) + (o1_cloud.get('total_output_tokens', 0) or 0)
    o2_tokens = (o2_cloud.get('total_input_tokens', 0) or 0) + (o2_cloud.get('total_output_tokens', 0) or 0)

    comparison_rows = [
        ('Modo de ejecución', 'Runner Python integrado (`EvolutionHttpRuntime` temporal)', 'Caja negra HTTP externo sobre `Axx.exe` + `axx-backend.exe` real'),
        ('Selección de modelos', 'OmegaCloudClient directo del evaluador', 'Model Router nativo (`InferenceAdapter`) de AXX'),
        ('Planificación / TaskGraph', 'Preconstruido por runner', 'Generado autónomamente por ATLAS vía Ollama Cloud'),
        ('Aislamiento de código generado', 'Temp dir + unittest', 'Win32 Job Object + env limpio + `sys.addaudithook`'),
        ('Scheduler automático (`file_change`)', 'Disparo desde runner', 'Hilo `axx-routine-scheduler` tras reinicio completo de `Axx.exe`'),
        ('Aprendizaje Nexus (`run2_skill_reused`)', 'Bandera simulada en runner', 'Registro + promoción sandbox + recuperación post-reinicio vía REFLEX (0 LLM)'),
        ('Integración visual', 'HUD Tkinter esquina superior derecha', 'Ambient Perimeter nativo Tauri + avatares metamórficos reales + 5 modos'),
        ('Tokens cloud totales (in+out)', str(o1_tokens or 'N/A'), str(o2_tokens)),
        ('Tokens de entrada (contexto)', str(o1_cloud.get('total_input_tokens', 'N/A')), str(o2_cloud.get('total_input_tokens', 'N/A'))),
        ('Coste cloud estimado (USD)', f"${o1_cloud.get('total_estimated_usd', 0.0):.6f}" if o1_cloud else 'N/A', f"${o2_cloud.get('total_estimated_usd', 0.0):.6f}"),
        ('Reinicio completo de Axx.exe probado', 'No', f"Sí (PID {manifest['runtime'].get('pid_before')} → {manifest['runtime'].get('pid_after_restart')})"),
    ]

    summary_lines = [
        f"# AXX PROJECT OMEGA II & AMBIENT EXPERIENCE — {manifest['run_id']}",
        '',
        f"- **Versión / Commit**: `v{manifest['runtime'].get('version')}` (`{manifest['runtime'].get('commit', '')[:12]}`)",
        f"- **Binario evaluado**: `{manifest['runtime'].get('executable')}` (`sha256:{manifest['runtime'].get('exe_sha256')}`)",
        f"- **Resumen OMEGA2-01..20**: `PASS={acceptance['summary']['PASS']}`, `FAIL={acceptance['summary']['FAIL']}`, `BLOCKED={acceptance['summary']['BLOCKED']}`, `NOT_VERIFIED={acceptance['summary']['NOT_VERIFIED']}`",
        f"- **Modelos Ollama Cloud (vía InferenceAdapter)**: `{o2_cloud.get('models_used')}` (`{o2_cloud.get('successful_calls')}/{o2_cloud.get('call_count')}` llamadas, `{o2_tokens}` tokens)",
        '',
        '## Comparativa OMEGA I (Componentes) vs OMEGA II (Autonomía Real + Ambient)',
        '| Dimensión | OMEGA I (v0.27.0) | OMEGA II + Ambient (v0.28.0) |',
        '|---|---|---|',
    ]
    for k, v1, v2 in comparison_rows:
        summary_lines.append(f'| {k} | {v1} | {v2} |')
    summary_lines.extend(['', '## Criterios OMEGA2-01..20'])
    for code, item in acceptance['criteria'].items():
        summary_lines.append(f"- **{code}** `{item['status']}`: {item['evidence']}")
    summary_lines.extend(['', '## Validaciones físicas explícitamente pendientes'])
    for k, v in acceptance.get('physical_validation_pending', {}).items():
        summary_lines.append(f'- `{k}`: {v}')

    summary_md = run_dir / 'SUMMARY_V2.md'
    summary_md.write_text('\n'.join(summary_lines) + '\n', encoding='utf-8')

    rows_html = ''.join(
        f'<tr><td><code>{html.escape(k)}</code></td><td>{html.escape(v["status"])}</td><td>{html.escape(v["evidence"])}</td></tr>'
        for k, v in acceptance['criteria'].items()
    )
    cmp_html = ''.join(
        f'<tr><td>{html.escape(k)}</td><td>{html.escape(v1)}</td><td>{html.escape(v2)}</td></tr>'
        for k, v1, v2 in comparison_rows
    )
    report_html = run_dir / 'REPORT_V2.html'
    report_html.write_text(
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        f'<title>AXX OMEGA II · {html.escape(manifest["run_id"])}</title>'
        '<style>body{font-family:Segoe UI,sans-serif;background:#0b101b;color:#e2e8f0;margin:28px auto;max-width:1080px;padding:0 18px;}'
        'table{width:100%;border-collapse:collapse;margin:16px 0;}th,td{border:1px solid #1e293b;padding:8px 10px;text-align:left;font-size:13px;}'
        'th{background:#111827;color:#93c5fd;}h1,h2{color:#60a5fa;}</style></head><body>'
        f'<h1>AXX PROJECT OMEGA II & AMBIENT EXPERIENCE · {html.escape(manifest["run_id"])}</h1>'
        f'<p>PASS: <strong>{acceptance["summary"]["PASS"]}</strong> · FAIL: <strong>{acceptance["summary"]["FAIL"]}</strong></p>'
        '<h2>OMEGA I vs OMEGA II (Autonomía + Eficiencia)</h2>'
        f'<table><tr><th>Dimensión</th><th>OMEGA I (v0.27.0)</th><th>OMEGA II + Ambient (v0.28.0)</th></tr>{cmp_html}</table>'
        '<h2>Criterios Estrictos OMEGA2-01..20</h2>'
        f'<table><tr><th>Criterio</th><th>Estado</th><th>Evidencia</th></tr>{rows_html}</table>'
        '</body></html>',
        encoding='utf-8',
    )
    return report_html, summary_md
