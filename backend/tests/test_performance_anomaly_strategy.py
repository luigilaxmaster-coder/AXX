"""Tests for Evolution Performance & Memory Anomaly Strategy (inc-a1a944fdd545)."""
from __future__ import annotations

from backend.agents.performance_anomaly_strategy import (
    SOURCE_INCIDENT_ID,
    STRATEGY_ID,
    evaluate_telemetry_window,
)


def test_detects_historical_webview2_incident_and_generates_repair_task():
    report = evaluate_telemetry_window(
        gpu_peak_rss_mb=1486.45,
        renderer_uss_mb=449.6,
        renderer_sustained_cpu_pct=98.5,
        webview_handle_delta=590,
        correlated_3d_artifacts=9,
        backend_log_lines_per_hour=34126.0,
    )
    assert report.strategy_id == STRATEGY_ID
    assert report.source_incident_id == SOURCE_INCIDENT_ID
    assert report.promotion_stage == "pilot_candidate"
    assert report.has_anomalies
    codes = {a.code for a in report.anomalies}
    assert {
        "gpu_memory_spike",
        "renderer_memory_retention",
        "renderer_cpu_saturation",
        "abnormal_handle_growth",
        "excessive_backend_logging",
    }.issubset(codes)
    assert report.recommended_repair_task is not None
    assert report.recommended_repair_task["requires_human_approval_for_promotion"] is True


def test_healthy_optimized_window_produces_zero_false_positives():
    report = evaluate_telemetry_window(
        gpu_peak_rss_mb=320.0,
        renderer_uss_mb=195.0,
        renderer_idle_cpu_pct=6.2,
        renderer_sustained_cpu_pct=12.0,
        webview_handle_delta=24,
        graphics_live_resources=18,
        graphics_budget_violations=[],
        correlated_3d_artifacts=9,
        backend_log_lines_per_hour=180.0,
    )
    assert not report.has_anomalies
    assert report.recommended_repair_task is None
    assert report.promotion_stage == "pilot_candidate"


def test_independent_idle_cpu_and_graphics_budget_violation():
    report = evaluate_telemetry_window(
        renderer_idle_cpu_pct=24.5,
        graphics_live_resources=300,
        graphics_budget_violations=["geometries:300>256"],
    )
    codes = {a.code for a in report.anomalies}
    assert "excessive_idle_cpu" in codes
    assert "graphics_resource_accumulation" in codes
    assert report.recommended_repair_task["owner"] == "antigravity"
