"""AXX Evolution — Performance & Memory Anomaly Detection Strategy (Incremento 09).

Learned from real incident `inc-a1a944fdd545` (WebView2 GPU 1486.45 MB spike +
Renderer 98.5% CPU lock post-Magic-Pen + 273k-line /v1/lyrics log flood).

Detects:
  - Anomalous WebView2/GPU memory spikes & sustained post-session retention
  - Sustained renderer CPU saturation (>= 80% of 1 core) & excessive idle CPU
  - Graphics resource accumulation (geometries/textures/render targets)
  - Abnormal handle growth correlated with RSS
  - Correlation with 3D/Magic Pen artifacts
  - Excessive backend log growth

Prepares structured evidence + a diagnostic repair task candidate without
auto-promoting to a general Evolution strategy from a single incident.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


STRATEGY_ID = "candidate_perf_anomaly_detector_v1"
SOURCE_INCIDENT_ID = "inc-a1a944fdd545"


@dataclass
class AnomalyFinding:
    code: str
    severity: str
    summary: str
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass
class AnomalyReport:
    strategy_id: str
    source_incident_id: str
    promotion_stage: str  # "pilot_candidate" — NEVER auto-promoted to "general"
    anomalies: list[AnomalyFinding]
    recommended_repair_task: dict[str, Any] | None

    @property
    def has_anomalies(self) -> bool:
        return len(self.anomalies) > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy_id": self.strategy_id,
            "source_incident_id": self.source_incident_id,
            "promotion_stage": self.promotion_stage,
            "anomaly_count": len(self.anomalies),
            "anomalies": [
                {"code": a.code, "severity": a.severity, "summary": a.summary, "metrics": a.metrics}
                for a in self.anomalies
            ],
            "recommended_repair_task": self.recommended_repair_task,
        }


def evaluate_telemetry_window(
    *,
    gpu_peak_rss_mb: float = 0.0,
    renderer_uss_mb: float = 0.0,
    renderer_idle_cpu_pct: float = 0.0,
    renderer_sustained_cpu_pct: float = 0.0,
    webview_handle_delta: int = 0,
    graphics_live_resources: int = 0,
    graphics_budget_violations: list[str] | None = None,
    correlated_3d_artifacts: int = 0,
    backend_log_lines_per_hour: float = 0.0,
) -> AnomalyReport:
    findings: list[AnomalyFinding] = []
    violations = list(graphics_budget_violations or [])

    if gpu_peak_rss_mb >= 892.0:
        findings.append(AnomalyFinding(
            code="gpu_memory_spike",
            severity="high",
            summary=f"GPU process RSS peaked at {gpu_peak_rss_mb:.1f} MB (threshold 892 MB).",
            metrics={"gpu_peak_rss_mb": gpu_peak_rss_mb, "correlated_3d_artifacts": correlated_3d_artifacts},
        ))

    if renderer_uss_mb >= 400.0:
        findings.append(AnomalyFinding(
            code="renderer_memory_retention",
            severity="high",
            summary=f"Renderer Private Working Set (USS) retained at {renderer_uss_mb:.1f} MB (threshold 400 MB).",
            metrics={"renderer_uss_mb": renderer_uss_mb},
        ))

    if renderer_sustained_cpu_pct >= 80.0:
        findings.append(AnomalyFinding(
            code="renderer_cpu_saturation",
            severity="high",
            summary=f"Renderer CPU saturated at {renderer_sustained_cpu_pct:.1f}% of 1 core.",
            metrics={"renderer_sustained_cpu_pct": renderer_sustained_cpu_pct},
        ))
    elif renderer_idle_cpu_pct >= 18.0:
        findings.append(AnomalyFinding(
            code="excessive_idle_cpu",
            severity="medium",
            summary=f"Renderer idle CPU at {renderer_idle_cpu_pct:.1f}% (threshold 18%).",
            metrics={"renderer_idle_cpu_pct": renderer_idle_cpu_pct},
        ))

    if webview_handle_delta >= 400:
        findings.append(AnomalyFinding(
            code="abnormal_handle_growth",
            severity="medium",
            summary=f"WebView2 handles grew by +{webview_handle_delta} (threshold +400).",
            metrics={"webview_handle_delta": webview_handle_delta},
        ))

    if violations or graphics_live_resources > 256:
        findings.append(AnomalyFinding(
            code="graphics_resource_accumulation",
            severity="high",
            summary=f"Graphics resources exceeded budget (live={graphics_live_resources}, violations={violations}).",
            metrics={"graphics_live_resources": graphics_live_resources, "violations": violations},
        ))

    if backend_log_lines_per_hour >= 5000.0:
        findings.append(AnomalyFinding(
            code="excessive_backend_logging",
            severity="medium",
            summary=f"Backend logging rate {backend_log_lines_per_hour:.0f} lines/h exceeds 5,000 lines/h.",
            metrics={"backend_log_lines_per_hour": backend_log_lines_per_hour},
        ))

    repair_task = None
    if findings:
        codes = [f.code for f in findings]
        repair_task = {
            "title": f"Diagnose performance anomalies: {', '.join(codes[:3])}",
            "owner": "antigravity" if any(c != "excessive_backend_logging" for c in codes) else "codex",
            "priority": 10 if any(f.severity == "high" for f in findings) else 25,
            "evidence_codes": codes,
            "correlated_3d_artifacts": correlated_3d_artifacts,
            "requires_human_approval_for_promotion": True,
        }

    return AnomalyReport(
        strategy_id=STRATEGY_ID,
        source_incident_id=SOURCE_INCIDENT_ID,
        promotion_stage="pilot_candidate",
        anomalies=findings,
        recommended_repair_task=repair_task,
    )
