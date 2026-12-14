// Single QuickLiquid adapter entry. Core optics only; React subpath is never imported.
import { LiquidGlassEngine, DEFAULT_CONFIG, MATERIAL_PRESETS, QUALITY_PRESETS } from 'quick-liquid/core';

const api = {
  LiquidGlassEngine,
  DEFAULT_CONFIG,
  MATERIAL_PRESETS,
  QUALITY_PRESETS,
  metrics: () => LiquidGlassEngine.collectMetrics(),
  version: '0.2.0'
};

if (typeof globalThis !== 'undefined') {
  globalThis.AxxQuickLiquid = api;
}

export default api;
