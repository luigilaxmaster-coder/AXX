/* Axx.contextualProfiles — F14 Contextual Profiles with 1200ms hysteresis & per-surface inheritance.
 * Never grants permissions or auto-executes actions on profile change.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.contextualProfiles = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const HYSTERESIS_MS = 1200;
  const PROFILES = Object.freeze({
    default:      { label: 'Default',      density: 'comfortable', material: 'smoked-glass',  motion: 'spring' },
    coding:       { label: 'Coding',       density: 'compact',     material: 'solid',         motion: 'snappy' },
    creative:     { label: 'Creative',     density: 'comfortable', material: 'optical-glass', motion: 'spring' },
    focus:        { label: 'Focus',        density: 'spacious',    material: 'obsidian',      motion: 'reduced' },
    presentation: { label: 'Presentation', density: 'spacious',    material: 'crystal',       motion: 'gentle' },
  });

  let activeProfile = Axx.prefs?.get?.('profiles.active') || 'default';
  let manualOverride = Boolean(Axx.prefs?.get?.('profiles.manualOverride'));
  let lastSwitchAt = 0;
  let switchCount = 0;
  const listeners = new Set();

  function applyVisualProfile(id) {
    const p = PROFILES[id] || PROFILES.default;
    activeProfile = id in PROFILES ? id : 'default';
    document.documentElement?.setAttribute('data-axx-context-profile', activeProfile);
    Axx.prefs?.set?.('profiles.active', activeProfile, { recordHistory: false });
    if (!Axx.prefs?.get?.('appearance.presetId') && !Axx.prefs?.get?.('appearance.manual')) {
      Axx.appearance?.preview?.({ density: p.density });
      Axx.motionStudio?.applyPreset?.(p.motion, {persist:false});
    }
    for (const fn of listeners) { try { fn(activeProfile, p); } catch (_) {} }
    return activeProfile;
  }

  function requestContextSwitch(candidateId, nowMs = Date.now()) {
    if (Axx.designLabPreview) return { switched: false, reason: 'visual_preview', active: activeProfile };
    if (manualOverride) return { switched: false, reason: 'manual_override', active: activeProfile };
    if (!PROFILES[candidateId] || candidateId === activeProfile) {
      return { switched: false, reason: 'unchanged', active: activeProfile };
    }
    if (lastSwitchAt > 0 && (nowMs - lastSwitchAt) < HYSTERESIS_MS) {
      return { switched: false, reason: 'hysteresis', active: activeProfile };
    }
    lastSwitchAt = nowMs;
    switchCount++;
    applyVisualProfile(candidateId);
    return { switched: true, reason: 'context', active: activeProfile };
  }

  function setManualProfile(id) {
    manualOverride = true;
    Axx.prefs?.set?.('profiles.manualOverride', true);
    lastSwitchAt = Date.now();
    return applyVisualProfile(id);
  }

  function clearManualOverride() {
    manualOverride = false;
    Axx.prefs?.set?.('profiles.manualOverride', false);
  }

  // Selectors are owned by AXX. Portable profiles only name families.
  const families = Object.freeze({
    buttons: ['Botones','button:not([role=switch]),[role=button]:not(canvas)', 'color shape radius material size light motion fontFamily fontSize'],
    icons: ['Iconos','button > svg, [data-axx-icon-id], .axx-icon', 'color motion'],
    panels: ['Paneles','.p7-group,.panel-card,.axx-live-studio-card,.panel-view', 'radius light material fontFamily'],
    windows: ['Ventanas','#panel,.mp-window,.dl-workbench', 'radius light material fontFamily'],
    widgets: ['Widgets','.widget,.axx-widget,#mp-widget,[data-widget]', 'color radius light material fontFamily'],
    sliders: ['Deslizadores','input[type=range]', 'accent motion'],
    inputs: ['Campos','input:not([type=range],[type=hidden],[type=checkbox],[type=radio]),textarea,select', 'color radius fontFamily fontSize'],
    menus: ['Menús','[role=menu],.context-menu,.dock-shell', 'radius light material fontFamily'],
    indicators: ['Indicadores','[role=status],.status-dot,output', 'color motion fontSize'],
    radial: ['Controles radiales','.orbit-tool,.dock button', 'color shape radius light motion'],
    titles: ['Títulos','h1,h2,h3,h4,[role=heading],#panel-title', 'color fontFamily fontSize'],
    secondary: ['Texto secundario','small,.hint,.micro-copy,.p7-group > header p', 'color fontFamily fontSize'],
    scrollbars: ['Barras de desplazamiento','.panel-view,.dl-inspector,.dl-rail,.scrollable', 'accent'],
    dialogs: ['Diálogos','dialog,[role=dialog]', 'radius light material fontFamily'],
  });
  const supports = (id, name) => families[id]?.[2].split(' ').includes(name) || false;
  function describeElement(element, surfaceId) {
    const ids = Object.keys(families).filter(key=>element?.matches?.(families[key][1]));
    return {surfaceId, componentId:element?.id || element?.dataset?.action || null,
      groupId:ids.at(-1), groups:ids, componentType:element?.localName,
      actionId:element?.dataset?.action || element?.id || null, iconId:element?.dataset?.axxIconId || null};
  }
  function groupValues(source, surfaceId, ids) {
    const surface=source.surfaces?.[surfaceId] || {}, values={};
    for (const id of ids) Object.assign(values,source.groups?.[id]);
    for (const key of ['fontFamily','light','motion','material','accent']) {
      if (surface[key]!=null && surface[key]!=='inherit' && ids.some(id=>supports(id,key))) values[key]=surface[key];
    }
    for (const id of ids) Object.assign(values,surface.groups?.[id]);
    if (typeof values.motion==='string') values.motion=Axx.motionStudio?.PRESETS?.[values.motion]?.duration ?? 260;
    if (values.material==='inherit') delete values.material;
    return values;
  }
  function visitGroups(host, surfaceId, source, visit) {
    const surface = source.surfaces?.[surfaceId];
    const ids = Object.keys(families).filter(id=>source.groups?.[id] || surface?.groups?.[id]);
    if (!ids.length || !host) return;
    const selector=ids.map(id=>families[id][1]).join(',');
    const apply=element=>{
      const groups=ids.filter(id=>element.matches(families[id][1]));
      const values=groupValues(source,surfaceId,groups);
      if (Object.keys(values).length) visit(element, values);
    };
    if (host.matches?.(selector)) apply(host);
    for(const element of host.querySelectorAll(selector)) apply(element);
  }
  // The Lab and the resident panel must resolve the same window properties.
  // Keep component selectors out of the panel material signature.
  function windowStyle(source, surfaceId) {
    const local = source.surfaces?.[surfaceId] || {};
    const result = { ...source.groups?.windows };
    for (const key of ['material','accent','light','opacity','width','height','offsetX','offsetY','radius','motion','fontFamily']) {
      if (local[key] != null && local[key] !== 'inherit') result[key] = local[key];
    }
    return Object.assign(result, local.groups?.windows);
  }
  // QuickLiquid temporarily moves children into a content layer. A stored
  // component path belongs to the product DOM, regardless of optical quality.
  function componentTarget(view, selector) {
    if (!view || !selector) return null;
    try {
      const direct = view.ownerDocument.querySelector(selector);
      if (direct && view.contains(direct)) return direct;
      if (!selector.startsWith('#' + view.id + ' ')) return null;
      let parent = view;
      for (const part of selector.slice(view.id.length + 2).split(' > ')) {
        if (/^div\.ql-content(?::nth-of-type\(\d+\))?$/.test(part)) continue;
        const content = parent.querySelector(':scope > .ql-content') || parent;
        parent = content.querySelector(':scope > ' + part);
        if (!parent) return null;
      }
      return parent === view ? null : parent;
    } catch { return null; }
  }

  function resolveSurface(surfaceId) {
    const profile = PROFILES[activeProfile] || PROFILES.default;
    const globalMat = Axx.prefs?.get?.('materials.surfaceMaterial') || profile.material;
    const surfaceOverride = windowStyle(Axx.prefs?.get?.() || {}, surfaceId);
    const appearance = Axx.appearance?.get?.() || {};
    return {
      surfaceId,
      profile: activeProfile,
      material: surfaceOverride.material && surfaceOverride.material !== 'inherit' ? surfaceOverride.material : globalMat,
      density: surfaceOverride.density || appearance.density || profile.density,
      motion: surfaceOverride.motion || Axx.prefs?.get?.('motion.preset') || profile.motion,
      radius: surfaceOverride.radius || appearance.radius || 'md',
      fontFamily: surfaceOverride.fontFamily || Axx.prefs?.get?.('appearance.fontFamily'),
      accent: surfaceOverride.accent,
      light: surfaceOverride.light,
      opacity: surfaceOverride.opacity,
      offsetX: surfaceOverride.offsetX,
      offsetY: surfaceOverride.offsetY,
      width: surfaceOverride.width,
      height: surfaceOverride.height,
      components: surfaceOverride.components || {},
    };
  }

  // Layering stays in the existing preference and appearance authorities.
  // Missing component values inherit through the current surface and profile.
  function resolveComponent(surfaceId, componentId, element) {
    const surface = resolveSurface(surfaceId);
    const profile = PROFILES[surface.profile] || PROFILES.default;
    const globalAppearance = Axx.appearance?.get?.() || {};
    const surfaceValues = (Axx.prefs?.get?.(`surfaces.${surfaceId}`) || {});
    const component = surfaceValues.components?.[componentId] || {};
    const globalValues = {
      material: Axx.prefs?.get?.('materials.buttonMaterial') || profile.material,
      shape: Axx.prefs?.get?.('materials.buttonShape') || 'squircle',
      density: globalAppearance.density || profile.density,
      motion: Axx.prefs?.get?.('motion.preset') || profile.motion,
      color: globalAppearance.accent,
      light: Axx.prefs?.get?.('appearance.illumination') ?? 48,
    };
    const surfaceDefaults = {
      material: surface.material, density: surface.density, fontFamily: surface.fontFamily,
      light: surface.light ?? globalValues.light,
      motion: Axx.motionStudio?.PRESETS?.[surface.motion]?.duration ?? 260,
    };
    const groups = describeElement(element,surfaceId).groups;
    return { surfaceId, componentId, ...globalValues, ...surfaceDefaults,
      ...groupValues(Axx.prefs?.get?.() || {}, surfaceId, groups), ...component };
  }

  return {
    families, supports, describeElement, groupValues, visitGroups, windowStyle, componentTarget,
    HYSTERESIS_MS,
    PROFILES,
    getActive: () => activeProfile,
    isManualOverride: () => manualOverride,
    getSwitchCount: () => switchCount,
    requestContextSwitch,
    setManualProfile,
    clearManualOverride,
    resolveSurface,
    resolveComponent,
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
});
