/* AXX Design Lab — edits real AXX surfaces through the existing visual authorities. */
(function (root) {
  'use strict';
  const Axx = root.Axx || (root.Axx = {});
  const HEX = /^#[0-9a-f]{6}$/i;
  const MATERIALS = () => Object.keys(Axx.materials?.MATERIALS || {});
  const SHAPES = () => Axx.buttonStudio?.SHAPES || ['circle', 'squircle', 'hexagon', 'capsule', 'organic'];
  const MATERIAL_LABELS = Object.freeze({ 'optical-glass': 'Vidrio óptico', 'smoked-glass': 'Vidrio ahumado', frosted: 'Vidrio esmerilado', obsidian: 'Obsidiana', metallic: 'Metal', titanium: 'Titanio satinado', matte: 'Mate', crystal: 'Cristal', outline: 'Contorno', transparent: 'Transparente' });
  const SHAPE_LABELS = Object.freeze({ circle: 'Círculo', squircle: 'Cuadrado redondeado', hexagon: 'Hexágono', capsule: 'Cápsula', organic: 'Orgánica' });
  const MOTION_LABELS = Object.freeze({ snappy: 'Ágil', spring: 'Elástica', gentle: 'Suave', reduced: 'Sin movimiento' });
  const RADIUS_LABELS = Object.freeze({ xs: 'Muy pequeño', sm: 'Pequeño', md: 'Medio', lg: 'Grande', xl: 'Muy grande', pill: 'Cápsula' });
  const labelled = (values, labels) => values.map((value) => ({ value, label: labels[value] || value }));
  const materialOptions = () => labelled(MATERIALS(), MATERIAL_LABELS);
  const shapeOptions = () => labelled(SHAPES(), SHAPE_LABELS);
  const motionOptions = () => labelled(Object.keys(Axx.motionStudio?.PRESETS || {}), MOTION_LABELS);
  const icons = () => Axx.icons?.listLoaded?.() || [];
  const hexRgb = (color) => HEX.test(String(color || '')) ? [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16)).join(', ') : null;
  let mounted = null;

  function mount(modal, options = {}) {
    if (!modal || !Axx.prefs || !Axx.companion || !Axx.graphics) return false;
    mounted?.destroy?.();
    const basePrefs = Axx.prefs.get();
    const baseAppearance = Axx.appearance?.get?.() || {};
    const baseAppearancePreviewing = Boolean(Axx.appearance?.isPreviewing);
    const transactionId = Axx.prefs.beginTransaction?.();
    Axx.designLabPreview = true;
    const byId = (id) => modal.querySelector(`#${id}`);
    const panel = options.panel || root.document.getElementById('panel');
    const slot = byId('dl-preview-slot');
    const surfaces = byId('dl-surface-list');
    const controls = byId('dl-controls');
    const output = byId('dl-output');
    const outline = byId('dl-selection-outline');
    const label = byId('dl-selection-label');
    const empty = byId('dl-preview-empty');
    const handles = new Map();
    const iconSnapshots = new Map();
    const visualTargets = new Map();
    const rootStyleKeys = ['--interface-font', '--interface-scale', '--widget-opacity', '--axx-light-intensity', '--axx-glass-blur', '--axx-dur-base', '--axx-ease-out', '--axx-accent', '--accent'];
    const rootStyleSnapshot = new Map(rootStyleKeys.map((key) => [key, root.document.documentElement.style.getPropertyValue(key)]));
    const originalPanelMaterial = panel?.getAttribute('data-axx-preview-material') ?? null;
    let activeFeature = null;
    let activeSurface = null;
    let selected = null;
    let selectedSelector = null;
    let selectedLabel = '';
    let scope = 'global';
    let compare = false;
    let observer = null;

    const status = (message) => {
      if (output) output.textContent = String(message || '');
      const headerStatus = byId('dl-status');
      if (headerStatus) headerStatus.textContent = activeSurface?.title || 'AXX · Personalización visual';
    };
    const surfaceKey = () => activeSurface ? `view-${activeSurface.view}` : '';
    const liveView = () => activeSurface && root.document.getElementById(`view-${activeSurface.view}`);
    const readSurface = () => Axx.contextualProfiles?.resolveSurface?.(surfaceKey()) || {};
    const readComponent = () => Axx.contextualProfiles?.resolveComponent?.(surfaceKey(), selectedSelector) || {};

    function resolveBaseSurface() {
      const key = surfaceKey();
      const surface = basePrefs.surfaces?.[key] || {};
      const profile = Axx.contextualProfiles?.PROFILES?.[basePrefs.profiles?.active || 'default'] || {};
      const appearance = baseAppearance;
      return {
        surfaceId: key,
        profile: basePrefs.profiles?.active || 'default',
        material: surface.material && surface.material !== 'inherit' ? surface.material : (basePrefs.materials?.surfaceMaterial || profile.material || 'smoked-glass'),
        density: surface.density || appearance.density || profile.density || 'comfortable',
        motion: surface.motion || basePrefs.motion?.preset || profile.motion || 'spring',
        radius: surface.radius || appearance.radius || 'md',
        accent: surface.accent,
        light: surface.light,
        opacity: surface.opacity,
        offsetX: surface.offsetX,
        offsetY: surface.offsetY,
        width: surface.width,
        height: surface.height,
        components: surface.components || {},
      };
    }

    function rememberVisualTarget(element) {
      if (!element || visualTargets.has(element)) return;
      visualTargets.set(element, new Map(['data-shape', 'data-material', 'data-axx-preview-material', 'data-axx-personal-material'].map((key) => [key, element.hasAttribute(key) ? element.getAttribute(key) : null])));
    }

    function applyVisual(element, values) {
      if (!element || !values) return false;
      rememberVisualTarget(element);
      return Axx.graphics.applyVisualStyle(element, values);
    }

    function restoreVisualTargets() {
      for (const [element, attrs] of visualTargets) {
        Axx.graphics.clearVisualStyle(element);
        for (const [key, value] of attrs) {
          if (value === null) element.removeAttribute(key);
          else element.setAttribute(key, value);
        }
      }
      for (const [element, originalIcon] of iconSnapshots) {
        const currentIcon = element.querySelector(':scope > svg');
        if (currentIcon) currentIcon.replaceWith(originalIcon);
      }
      if (panel) {
        if (originalPanelMaterial === null) panel.removeAttribute('data-axx-preview-material');
        else panel.setAttribute('data-axx-preview-material', originalPanelMaterial);
      }
      visualTargets.clear(); iconSnapshots.clear();
    }

    function previewAppearance(sourcePrefs = Axx.prefs.get(), appearanceValues = sourcePrefs.appearance || {}) {
      const values = { ...(sourcePrefs.appearance || {}), ...(appearanceValues || {}) };
      Axx.appearance?.preview?.({
        theme: values.theme || baseAppearance.theme || 'dark',
        accent: values.accent || baseAppearance.accent || '#b0baf0',
        density: values.density || baseAppearance.density || 'comfortable',
        radius: values.radius || baseAppearance.radius || 'md',
      });
      const font = values.fontFamily;
      const fontMap = { system: '"Segoe UI Variable", "Segoe UI", system-ui, sans-serif', rounded: '"Trebuchet MS", "Segoe UI", sans-serif', serif: 'Georgia, serif' };
      if (fontMap[font]) root.document.documentElement.style.setProperty('--interface-font', fontMap[font]);
      if (values.textScale) root.document.documentElement.style.setProperty('--interface-scale', values.textScale === 'large' ? '1.15' : '1');
      if (Number.isFinite(Number(values.opacity))) root.document.documentElement.style.setProperty('--widget-opacity', `${Math.max(40, Math.min(100, Number(values.opacity)))}%`);
      if (Number.isFinite(Number(values.illumination))) root.document.documentElement.style.setProperty('--axx-light-intensity', String(Math.max(0, Math.min(100, Number(values.illumination))) / 100));
      const motionPreset = sourcePrefs.motion?.preset || basePrefs.motion?.preset || 'spring';
      Axx.motionStudio?.applyPreset?.(motionPreset, { persist: false });
      const iconPack = sourcePrefs.icons?.pack || basePrefs.icons?.pack || 'axx';
      void Axx.icons?.setPack?.(iconPack, { persist: false }).catch?.(() => {});
      Axx.liveUiBridge?.applyLiveSurfaceMaterial?.(
        sourcePrefs.materials?.surfaceMaterial || basePrefs.materials?.surfaceMaterial,
        sourcePrefs.materials?.buttonShape || basePrefs.materials?.buttonShape,
        values.accent || baseAppearance.accent,
      );
    }

    function cancelEditing() {
      Axx.prefs.cancelTransaction?.(transactionId);
      if (baseAppearancePreviewing) Axx.appearance?.preview?.(baseAppearance);
      else Axx.appearance?.cancel?.();
      void Axx.icons?.setPack?.(basePrefs.icons?.pack || 'axx', { persist: false }).catch?.(() => {});
      Axx.motionStudio?.applyPreset?.(basePrefs.motion?.preset || 'spring', { persist: false });
      Axx.liveUiBridge?.applyLiveSurfaceMaterial?.(basePrefs.materials?.surfaceMaterial, basePrefs.materials?.buttonShape, baseAppearance.accent);
      for (const [key, value] of rootStyleSnapshot) {
        if (value) root.document.documentElement.style.setProperty(key, value);
        else root.document.documentElement.style.removeProperty(key);
      }
      restoreVisualTargets();
      Axx.liveUiBridge?.applySavedSurfaceStyles?.();
    }

    function safeSurfaces() {
      const seen = new Set();
      return (Axx.FEATURES || []).filter((feature) => {
        if (!feature?.id || !feature.view || ['focusNow', 'tour', 'reach', 'studio'].includes(feature.id)) return false;
        const id = `view-${feature.view}`;
        if (!root.document.getElementById(id) || seen.has(feature.view)) return false;
        seen.add(feature.view);
        return true;
      });
    }

    function appendOption(select, value, text) {
      const option = root.document.createElement('option');
      option.value = value;
      option.textContent = text;
      select.append(option);
    }

    function makeSelect(labelText, key, value, optionsList, onChange, disabled = false) {
      const wrap = root.document.createElement('label');
      wrap.className = 'dl-control';
      const title = root.document.createElement('span'); title.textContent = labelText;
      const select = root.document.createElement('select'); select.dataset.setting = key; select.disabled = disabled;
      for (const item of optionsList) appendOption(select, item.value, item.label);
      select.value = String(value ?? optionsList[0]?.value ?? '');
      select.addEventListener('change', () => onChange(select.value));
      wrap.append(title, select);
      return wrap;
    }

    function makeRange(labelText, key, value, min, max, step, suffix, onInput, disabled = false) {
      const wrap = root.document.createElement('label'); wrap.className = 'dl-control';
      const title = root.document.createElement('span'); title.textContent = labelText;
      const readout = root.document.createElement('output'); readout.className = 'dl-value';
      const input = root.document.createElement('input'); input.type = 'range'; input.min = min; input.max = max; input.step = step; input.value = Number(value ?? min); input.dataset.setting = key; input.disabled = disabled;
      const set = () => { readout.value = `${input.value}${suffix}`; readout.textContent = readout.value; onInput(Number(input.value)); };
      input.addEventListener('input', set);
      wrap.append(title, readout, input); readout.value = `${input.value}${suffix}`; readout.textContent = readout.value;
      return wrap;
    }

    function makeColor(labelText, key, value, onInput, disabled = false) {
      const wrap = root.document.createElement('label'); wrap.className = 'dl-control';
      const title = root.document.createElement('span'); title.textContent = labelText;
      const input = root.document.createElement('input'); input.type = 'color'; input.value = HEX.test(String(value || '')) ? value : '#b0baf0'; input.dataset.setting = key; input.disabled = disabled;
      input.addEventListener('input', () => onInput(input.value));
      wrap.append(title, input); return wrap;
    }

    function makeSection(title) {
      const heading = root.document.createElement('h2'); heading.className = 'dl-section-heading'; heading.textContent = title; controls.append(heading);
    }

    function setPrefs(path, value, recordHistory = true) {
      Axx.prefs.set(path, value, recordHistory ? undefined : { recordHistory: false });
    }

    function patchSurface(patch) {
      const key = surfaceKey(); if (!key) return;
      const current = Axx.prefs.get(`surfaces.${key}`) || {};
      setPrefs(`surfaces.${key}`, { ...current, ...patch });
      applySurface();
    }

    function patchComponent(patch) {
      const key = surfaceKey(); if (!key || !selectedSelector) return;
      const current = Axx.prefs.get(`surfaces.${key}`) || {};
      const components = { ...(current.components || {}), [selectedSelector]: { ...(current.components?.[selectedSelector] || {}), ...patch } };
      setPrefs(`surfaces.${key}`, { ...current, components });
      if (['material','shape','light','color'].some((name) => name in patch)) applySelectedMaterial();
      else applyComponent(selected, readComponent());
    }

    function setExistingControl(id, value, eventName = 'change') {
      const control = root.document.getElementById(id);
      if (!control) return false;
      control.value = String(value);
      control.dispatchEvent(new Event(eventName, { bubbles: true }));
      return true;
    }

    function selectSurface(feature) {
      if (!feature || !panel) return;
      disposeHandles();
      restoreVisualTargets();
      activeFeature = feature;
      activeSurface = feature;
      if (scope === 'component') scope = 'surface';
      selected = null; selectedSelector = null; selectedLabel = '';
      try { Axx.companion.openFeature(feature.id); }
      catch (error) { status(`No se pudo abrir ${feature.title}: ${error.message}`); return; }
      if (empty) empty.hidden = true;
      if (panel.parentElement !== slot) slot.append(panel);
      panel.classList.add('dl-preview-inert');
      renderSurfaces();
      byId('dl-surface-title').textContent = feature.title;
      byId('dl-selection-hint').textContent = 'Vista real · acciones pausadas mientras editas';
      applySurface();
      applySavedComponents();
      setScope(scope);
      status(`Superficie activa: ${feature.title}. Las acciones del canvas están inertes.`);
    }

    function renderSurfaces() {
      surfaces.replaceChildren();
      for (const feature of safeSurfaces()) {
        const button = root.document.createElement('button'); button.type = 'button'; button.className = 'dl-surface-item';
        button.dataset.feature = feature.id;
        button.dataset.view = feature.view;
        button.setAttribute('aria-current', String(feature.view === activeSurface?.view));
        const iconIds = icons();
        const iconId = iconIds.includes(`axx:${feature.id}`) ? `axx:${feature.id}` : iconIds.includes(`axx:${feature.view}`) ? `axx:${feature.view}` : null;
        const iconHolder = root.document.createElement('span');
        if (iconId) iconHolder.innerHTML = Axx.icons.renderSvg(iconId, 16);
        const text = root.document.createElement('span'); text.textContent = feature.title;
        button.append(iconHolder, text); button.addEventListener('click', () => selectSurface(feature)); surfaces.append(button);
      }
    }

    function selectorFor(element) {
      if (!element || !activeSurface) return null;
      if (element.id) return `#${root.CSS?.escape ? root.CSS.escape(element.id) : element.id}`;
      const view = liveView(); if (!view?.contains(element)) return null;
      const parts = [];
      for (let node = element; node && node !== view; node = node.parentElement) {
        const tag = node.tagName.toLowerCase();
        const classes = Array.from(node.classList || []).filter((name) => /^[a-zA-Z_-][\w-]*$/.test(name)).slice(0, 2).map((name) => `.${name}`).join('');
        const peers = node.parentElement ? Array.from(node.parentElement.children).filter((peer) => peer.tagName === node.tagName) : [];
        const nth = peers.length > 1 ? `:nth-of-type(${peers.indexOf(node) + 1})` : '';
        parts.unshift(`${tag}${classes}${nth}`);
      }
      return `#${view.id} ${parts.join(' > ')}`;
    }

    function describe(element) {
      const label = Array.from(element.labels || []).map((item) => item.textContent?.trim()).find(Boolean);
      const content = element.matches('button,[role="button"],a') ? element.innerText : element.textContent;
      const text = element.getAttribute('aria-label') || element.getAttribute('title') || label || content?.trim().replace(/\s+/g, ' ').slice(0, 38);
      if (text && !/^(?:[×·…⋯]+|\s*)$/.test(text)) return text;
      if (element.id) return element.id.replace(/[-_]+/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
      return element.tagName.toLowerCase();
    }

    function describeRole(element) {
      if (element.matches('button,[role="button"]')) return 'Botón';
      if (element.matches('input[type="range"]')) return 'Control deslizante';
      if (element.matches('input[type="checkbox"],input[type="radio"]')) return 'Opción';
      if (element.matches('input,textarea')) return 'Campo de texto';
      if (element.matches('select')) return 'Selector';
      if (element.matches('a')) return 'Enlace';
      if (element.matches('nav')) return 'Navegación';
      if (element.matches('section,article')) return 'Sección';
      return 'Elemento';
    }

    function updateOutline(element) {
      if (!element || !panel.contains(element) || !modal.contains(panel)) { outline.dataset.visible = 'false'; return; }
      const rect = element.getBoundingClientRect();
      if (!rect.width || !rect.height) { outline.dataset.visible = 'false'; return; }
      outline.style.left = `${Math.round(rect.left)}px`; outline.style.top = `${Math.round(rect.top)}px`;
      outline.style.width = `${Math.round(rect.width)}px`; outline.style.height = `${Math.round(rect.height)}px`;
      label.textContent = describe(element); outline.dataset.visible = 'true';
    }

    function applyComponent(element, values) {
      if (!element || !values) return;
      applyVisual(element, values);
      if (values.iconId && element.matches('button,[role="button"]')) {
        const oldIcon = element.querySelector(':scope > svg');
        if (oldIcon && Axx.icons && oldIcon.dataset.axxIconId !== values.iconId) {
          if (!iconSnapshots.has(element)) iconSnapshots.set(element, oldIcon.cloneNode(true));
          const holder = root.document.createElement('span'); holder.innerHTML = Axx.icons.renderSvg(values.iconId, 20);
          const next = holder.firstElementChild;
          if (next) { next.dataset.axxIconId = values.iconId; oldIcon.replaceWith(next); }
        }
      }
      if (selected === element) updateOutline(element);
    }

    function applySavedComponents() {
      const source = compare ? basePrefs : Axx.prefs.get();
      const surface = source.surfaces?.[surfaceKey()] || {};
      for (const [selector, values] of Object.entries(surface.components || {})) {
        try { const element = root.document.querySelector(selector); if (element && panel.contains(element)) applyComponent(element, values); } catch (_) { /* stale selector is ignored */ }
      }
    }

    function applySurface() {
      if (!activeSurface || !panel) return;
      const resolved = compare ? resolveBaseSurface() : readSurface();
      const radii = { xs: 8, sm: 12, md: 16, lg: 24, xl: 32, pill: 40 };
      applyVisual(panel, { ...resolved, radius: Number(resolved.radius) || radii[resolved.radius] || 24 });
      panel.dataset.axxPreviewMaterial = resolved.material || '';
      const source = compare ? basePrefs : Axx.prefs.get();
      const surfaceValues = source.surfaces?.[surfaceKey()] || {};
      const materialPatch = {};
      const surfaceTint = Object.prototype.hasOwnProperty.call(surfaceValues, 'accent') ? hexRgb(surfaceValues.accent) : null;
      if (surfaceTint) materialPatch.tint = surfaceTint;
      if (Object.prototype.hasOwnProperty.call(surfaceValues, 'light')) Object.assign(materialPatch, { specularStrength: Number(surfaceValues.light) / 100, blur: 10 + Number(surfaceValues.light) * 0.12 });
      const hasMaterialPatch = Object.keys(materialPatch).length > 0;
      let handle = handles.get(panel);
      if (!handle && Axx.materials?.create && resolved.material) {
        try { handle = Axx.materials.create({ element: panel, ownerId: 'design-lab-preview-surface', material: resolved.material, level: 'glass', radius: 24, patch: hasMaterialPatch ? materialPatch : null }); handles.set(panel, handle); } catch (_) {}
      }
      if (handle && resolved.material) Axx.materials?.update?.(handle, { material: resolved.material, ...(hasMaterialPatch ? { patch: materialPatch } : {}) });
      for (const button of modal.querySelectorAll('.dl-surface-item')) button.setAttribute('aria-current', String(button.dataset.view === activeSurface.view));
      updateOutline(selected);
    }

    function disposeHandles() {
      for (const [element, handle] of handles) {
        if (element.matches?.('button,[role="button"]')) Axx.buttonStudio?.disposeButton?.(element);
        else Axx.materials?.destroy?.(handle);
      }
      handles.clear();
    }

    function selectElement(element) {
      if (!panel?.contains(element)) return;
      let target = element;
      if (!target.matches('button,input,select,textarea,a,[role="button"],[data-material],section,article,header,nav,[tabindex]')) target = target.closest('button,input,select,textarea,a,[role="button"],[data-material],section,article,header,nav,[tabindex]') || target;
      if (target === panel || target.matches('#panel .panel-view')) target = target.matches('.panel-view') ? target : target.querySelector('.panel-view:not([hidden])') || target;
      selected = target;
      selectedSelector = selectorFor(target);
      selectedLabel = describe(target);
      byId('dl-selected-title').textContent = selectedLabel;
      byId('dl-selected-subtitle').textContent = `${describeRole(target)} · Elemento real de AXX`;
      byId('dl-selected-subtitle').title = selectedSelector || '';
      scope = 'component';
      modal.querySelectorAll('[data-scope]').forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.scope === scope)));
      updateOutline(target); renderInspector();
    }

    function saveGlobal(field, value) {
      if (field === 'theme' || field === 'density' || field === 'radius' || field === 'accent') {
        setPrefs(`appearance.${field}`, value);
        Axx.appearance?.preview?.({ [field]: value });
      } else if (field === 'material') {
        setPrefs('materials.surfaceMaterial', value); setPrefs('materials.buttonMaterial', value); Axx.liveUiBridge?.applyLiveSurfaceMaterial?.(value);
        applySurface(); if (selected) applySelectedMaterial();
      } else if (field === 'shape') {
        setPrefs('materials.buttonShape', value); panel?.querySelectorAll('button[data-shape]').forEach((button) => { rememberVisualTarget(button); try { Axx.buttonStudio?.applyButton?.(button, { shape: value }); } catch (_) {} });
        Axx.liveUiBridge?.applyLiveSurfaceMaterial?.(Axx.prefs.get('materials.surfaceMaterial'), value, Axx.appearance?.get?.().accent);
      } else if (field === 'motion') { setPrefs('motion.preset', value); Axx.motionStudio?.applyPreset?.(value, { persist: false }); }
      else if (field === 'radial') Axx.radialDesigner?.saveConfig?.({ radius: value });
      else if (field === 'light') {
        setPrefs('appearance.illumination', value);
        root.document.documentElement.style.setProperty('--axx-light-intensity', String(value / 100));
        root.document.documentElement.style.setProperty('--axx-glass-blur', `${10 + value * 0.12}px`);
      } else if (field === 'font') {
        setPrefs('appearance.fontFamily', value);
        const font = { system: '"Segoe UI Variable", "Segoe UI", system-ui, sans-serif', rounded: '"Trebuchet MS", "Segoe UI", sans-serif', serif: 'Georgia, serif' }[value];
        if (font) root.document.documentElement.style.setProperty('--interface-font', font);
      } else if (field === 'textScale') {
        setPrefs('appearance.textScale', value); root.document.documentElement.style.setProperty('--interface-scale', value === 'large' ? '1.15' : '1');
      } else if (field === 'opacity') {
        setPrefs('appearance.opacity', value); root.document.documentElement.style.setProperty('--widget-opacity', `${value}%`);
      } else if (field === 'iconPack') {
        setPrefs('icons.pack', value);
        void Axx.icons?.setPack?.(value, { persist: false }).then(() => { status(`Biblioteca lista para aplicar: ${value}.`); }).catch((error) => status(error.message));
      }
      status(`Vista previa actualizada: ${field}. Aplica los cambios para guardarlos.`);
    }

    function renderInspector() {
      if (!controls) return;
      controls.replaceChildren();
      const appearance = Axx.appearance?.get?.() || {};
      const prefs = Axx.prefs.get();
      const fontSelect = root.document.getElementById('axx-interface-font');
      const scaleSelect = root.document.getElementById('axx-interface-size');
      if (scope === 'global') {
        makeSection('Identidad');
        controls.append(
          makeSelect('Tema', 'theme', appearance.theme || prefs.appearance?.theme || 'dark', [{value:'dark',label:'Oscuro'},{value:'light',label:'Claro'}], (v) => saveGlobal('theme', v)),
          makeColor('Color de acento', 'accent', appearance.accent || '#b0baf0', (v) => saveGlobal('accent', v)),
          makeSelect('Densidad', 'density', appearance.density || 'comfortable', [{value:'compact',label:'Compacta'},{value:'comfortable',label:'Cómoda'},{value:'spacious',label:'Amplia'}], (v) => saveGlobal('density', v)),
          makeSelect('Radio de superficies', 'radius', appearance.radius || 'md', labelled(['xs','sm','md','lg','xl','pill'], RADIUS_LABELS), (v) => saveGlobal('radius', v))
        );
        makeSection('Materia y respuesta');
        controls.append(
          makeSelect('Material de superficie', 'material', prefs.materials?.surfaceMaterial || 'smoked-glass', materialOptions(), (v) => saveGlobal('material', v)),
          makeSelect('Geometría de control', 'shape', prefs.materials?.buttonShape || 'squircle', shapeOptions(), (v) => saveGlobal('shape', v)),
          makeSelect('Tipografía', 'font', prefs.appearance?.fontFamily || fontSelect?.value || 'system', [{value:'system',label:'Sistema'},{value:'rounded',label:'Redondeada'},{value:'serif',label:'Clásica'}], (v) => saveGlobal('font', v)),
          makeSelect('Escala de texto', 'textScale', prefs.appearance?.textScale || scaleSelect?.value || 'normal', [{value:'normal',label:'Normal'},{value:'large',label:'Grande'}], (v) => saveGlobal('textScale', v)),
          makeSelect('Biblioteca de iconos', 'iconPack', Axx.icons?.getPack?.() || 'axx', [{value:'axx',label:'AXX'},{value:'lucide',label:'Lucide'}], (v) => saveGlobal('iconPack', v)),
          makeSelect('Movimiento', 'motion', prefs.motion?.preset || 'spring', motionOptions(), (v) => saveGlobal('motion', v)),
          makeRange('Iluminación', 'light', prefs.appearance?.illumination ?? 48, 0, 100, 1, '%', (v) => saveGlobal('light', v)),
          makeRange('Opacidad de widgets', 'opacity', Number(prefs.appearance?.opacity ?? root.document.getElementById('axx-widget-opacity')?.value ?? 96), 40, 100, 1, '%', (v) => saveGlobal('opacity', v)),
          makeRange('Radio del menú radial', 'radial', prefs.radial?.radius || 96, 56, 180, 2, ' px', (v) => saveGlobal('radial', v))
        );
      } else if (scope === 'surface') {
        if (!activeSurface) { controls.textContent = 'Selecciona una superficie de AXX.'; return; }
        makeSection(activeSurface.title);
        const values = readSurface();
        controls.append(
          makeSelect('Material', 'material', values.material || 'smoked-glass', materialOptions(), (v) => patchSurface({material:v})),
          makeColor('Acento local', 'accent', values.accent || appearance.accent || '#b0baf0', (v) => patchSurface({accent:v})),
          makeSelect('Tipografía', 'fontFamily', values.fontFamily || 'system', [{value:'system',label:'Sistema'},{value:'rounded',label:'Redondeada'},{value:'serif',label:'Clásica'}], (v) => patchSurface({fontFamily:v})),
          makeRange('Iluminación', 'light', values.light ?? 48, 0, 100, 1, '%', (v) => patchSurface({light:v})),
          makeRange('Opacidad', 'opacity', Math.round((values.opacity ?? .94) * 100), 40, 100, 1, '%', (v) => patchSurface({opacity:v/100})),
          makeRange('Radio de superficie', 'radius', Number(values.radius) || 24, 8, 40, 1, ' px', (v) => patchSurface({radius:v})),
          makeRange('Ancho de vista', 'width', values.width || 500, 320, 680, 10, ' px', (v) => patchSurface({width:v})),
          makeRange('Alto de vista', 'height', values.height || 650, 360, 820, 10, ' px', (v) => patchSurface({height:v})),
          makeRange('Posición horizontal', 'offsetX', values.offsetX || 0, -80, 80, 1, ' px', (v) => patchSurface({offsetX:v})),
          makeRange('Posición vertical', 'offsetY', values.offsetY || 0, -80, 80, 1, ' px', (v) => patchSurface({offsetY:v})),
          makeSelect('Movimiento', 'motion', values.motion || Axx.prefs.get('motion.preset') || 'spring', motionOptions(), (v) => patchSurface({motion:v}))
        );
      } else {
        if (!selected || !selectedSelector) { controls.textContent = 'Selecciona directamente un elemento dentro del canvas.'; return; }
        const values = readComponent();
        makeSection('Elemento seleccionado');
        controls.append(
          makeSelect('Material', 'material', values.material || 'smoked-glass', materialOptions(), (v) => patchComponent({material:v})),
          makeSelect('Forma', 'shape', values.shape || 'squircle', shapeOptions(), (v) => patchComponent({shape:v}), !selected.matches('button,[role="button"]')),
          makeColor('Color de texto', 'color', values.color || appearance.accent || '#b0baf0', (v) => patchComponent({color:v})),
          makeSelect('Tipografía', 'fontFamily', values.fontFamily || 'system', [{value:'system',label:'Sistema'},{value:'rounded',label:'Redondeada'},{value:'serif',label:'Clásica'}], (v) => patchComponent({fontFamily:v})),
          makeRange('Tamaño del control', 'size', values.size || 44, 32, 80, 1, ' px', (v) => patchComponent({size:v}), !selected.matches('button,[role="button"]')),
          makeRange('Radio', 'radius', values.radius || 16, 4, 40, 1, ' px', (v) => patchComponent({radius:v})),
          makeRange('Tamaño de texto', 'fontSize', values.fontSize || 14, 9, 28, 1, ' px', (v) => patchComponent({fontSize:v})),
          makeRange('Luz especular', 'light', values.light ?? 48, 0, 100, 1, '%', (v) => patchComponent({light:v})),
          makeRange('Desplazamiento X', 'offsetX', values.offsetX || 0, -40, 40, 1, ' px', (v) => patchComponent({offsetX:v})),
          makeRange('Desplazamiento Y', 'offsetY', values.offsetY || 0, -40, 40, 1, ' px', (v) => patchComponent({offsetY:v})),
          makeRange('Duración', 'motion', values.motion || 260, 0, 800, 10, ' ms', (v) => patchComponent({motion:v}))
        );
        const iconList = icons();
        if (selected.matches('button,[role="button"]') && selected.querySelector(':scope > svg') && iconList.length) {
          controls.append(makeSelect('Icono', 'iconId', values.iconId || iconList[0], iconList.map((v) => ({value:v,label:v})), (v) => patchComponent({iconId:v})));
        }
      }
    }

    function renderRecipes() {
      const host = byId('dl-recipe-list'); host.replaceChildren();
      const recipes = Axx.liveUiBridge?.getRecipes?.() || [];
      for (const recipe of recipes) {
        const button = root.document.createElement('button'); button.type = 'button'; button.className = 'dl-recipe-item';
        const dot = root.document.createElement('i'); dot.className = 'dl-recipe-dot';
        const text = root.document.createElement('span'); text.textContent = recipe.label;
        button.append(dot, text); button.addEventListener('click', () => { Axx.liveUiBridge?.applyRecipe?.(recipe.id); renderInspector(); status(`Receta visual aplicada: ${recipe.label}.`); }); host.append(button);
      }
    }

    function onPointerMove(event) {
      const element = root.document.elementFromPoint(event.clientX, event.clientY);
      if (element && panel.contains(element)) updateOutline(element);
    }
    function onPointerDown(event) {
      const element = event.target;
      if (!panel.contains(element)) return;
      event.preventDefault(); event.stopImmediatePropagation();
      selectElement(element);
    }
    function onClick(event) { if (panel.contains(event.target)) { event.preventDefault(); event.stopImmediatePropagation(); } }
    function onKeyDown(event) {
      if (!panel.contains(event.target)) return;
      if (['Enter',' ','Spacebar'].includes(event.key)) { event.preventDefault(); event.stopImmediatePropagation(); selectElement(event.target); }
    }

    function applySelectedMaterial() {
      if (!selected) return;
      const values = readComponent();
      const surfaceValues = Axx.prefs.get(`surfaces.${surfaceKey()}`) || {};
      const componentValues = surfaceValues.components?.[selectedSelector] || {};
      const patch = {};
      if (Object.prototype.hasOwnProperty.call(componentValues, 'light')) patch.specularStrength = Number(componentValues.light) / 100;
      const componentTint = Object.prototype.hasOwnProperty.call(componentValues, 'color') ? hexRgb(componentValues.color) : null;
      if (componentTint) patch.tint = componentTint;
      if (selected.matches('button,[role="button"]')) {
        try { const handle = Axx.buttonStudio?.applyButton?.(selected, { ownerId: `design-lab-${surfaceKey()}-${selected.id || 'component'}`, shape: values.shape || 'squircle', material: values.material || Axx.prefs.get('materials.buttonMaterial'), level: 'glass', patch: Object.keys(patch).length ? patch : null }); if (handle) handles.set(selected, handle); } catch (_) {}
      } else {
        let handle = handles.get(selected);
        if (handle) Axx.materials?.update?.(handle, { material: values.material || 'smoked-glass', ...(Object.keys(patch).length ? { patch } : {}) });
        else if (Axx.materials?.create && selected.isConnected) {
          try { handle = Axx.materials.create({ element: selected, ownerId: `design-lab-${surfaceKey()}-${selected.id || 'component'}`, material: values.material || 'smoked-glass', level: 'glass', patch: Object.keys(patch).length ? patch : null }); handles.set(selected, handle); } catch (_) {}
        }
      }
      applyComponent(selected, values);
    }

    function setScope(next) {
      scope = next;
      modal.querySelectorAll('[data-scope]').forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.scope === scope)));
      byId('dl-selected-title').textContent = scope === 'global' ? 'AXX' : scope === 'surface' ? (activeSurface?.title || 'Superficie') : (selectedLabel || 'Elemento');
      byId('dl-selected-subtitle').textContent = scope === 'global' ? 'Preferencias visuales globales' : scope === 'surface' ? `Ajustes de ${activeSurface?.title || 'superficie'}` : (selected ? `${describeRole(selected)} · Elemento real de AXX` : 'Selecciona un elemento real');
      byId('dl-selected-subtitle').title = scope === 'component' ? (selectedSelector || '') : '';
      renderInspector();
    }

    function rollback() {
      if (scope === 'global') {
        for (const key of ['appearance', 'materials', 'motion', 'radial', 'icons']) {
          if (basePrefs[key] !== undefined) setPrefs(key, basePrefs[key]);
        }
        previewAppearance();
        if (activeSurface) { applySurface(); applySavedComponents(); }
      } else if (scope === 'surface' && activeSurface) {
        const current = Axx.prefs.get(`surfaces.${surfaceKey()}`) || {};
        const clean = { ...current }; for (const key of ['material','accent','light','opacity','width','height','offsetX','offsetY','motion','radius','components']) delete clean[key];
        setPrefs(`surfaces.${surfaceKey()}`, clean); applySurface();
      } else if (scope === 'component' && activeSurface && selectedSelector) {
        const current = Axx.prefs.get(`surfaces.${surfaceKey()}`) || {};
        const components = { ...(current.components || {}) }; delete components[selectedSelector];
        setPrefs(`surfaces.${surfaceKey()}`, { ...current, components });
        restoreVisualTargets(); disposeHandles();
        const inherited = basePrefs.surfaces?.[surfaceKey()]?.components?.[selectedSelector];
        if (inherited && Object.keys(inherited).length) applyComponent(selected, inherited);
        selected = null; selectedSelector = null; renderInspector();
      }
      status('Se restauró el ámbito seleccionado en la vista previa. Aplica para guardar.');
    }

    function applyChanges() {
      try {
        const draft = Axx.prefs.get();
        const appearanceChanged = JSON.stringify(Axx.appearance?.get?.() || {}) !== JSON.stringify(baseAppearance);
        if (appearanceChanged) Axx.appearance?.commit?.();
        else if (baseAppearancePreviewing) Axx.appearance?.preview?.(baseAppearance);
        else Axx.appearance?.cancel?.();
        const committed = Axx.prefs.commitTransaction?.(transactionId);
        if (!committed) throw new Error('No se pudo confirmar la transacción de preferencias visuales.');
        if (draft.appearance?.fontFamily) setExistingControl('axx-interface-font', draft.appearance.fontFamily, 'change');
        if (draft.appearance?.textScale) setExistingControl('axx-interface-size', draft.appearance.textScale, 'change');
        if (draft.appearance?.opacity !== undefined) setExistingControl('axx-widget-opacity', draft.appearance.opacity, 'input');
        void Axx.icons?.setPack?.(draft.icons?.pack || 'axx', { persist: false }).catch?.(() => {});
        Axx.motionStudio?.applyPreset?.(draft.motion?.preset || 'spring', { persist: false });
        Axx.liveUiBridge?.applyLiveSurfaceMaterial?.(draft.materials?.surfaceMaterial, draft.materials?.buttonShape, draft.appearance?.accent);
        status('Cambios visuales aplicados y guardados.');
        options.onClose?.({ applied: true });
        return true;
      } catch (error) {
        status(`No se pudieron aplicar los cambios: ${error.message}`);
        return false;
      }
    }

    function applyDefaultSurface() {
      const current = Axx.companion.currentFeature;
      const candidates = safeSurfaces();
      const feature = candidates.find((item) => item.id === current) || candidates.find((item) => item.id === 'settings') || candidates[0];
      if (feature) selectSurface(feature);
      else { renderSurfaces(); if (empty) empty.hidden = false; }
    }

    function bind() {
      modal.querySelectorAll('[data-scope]').forEach((button) => button.addEventListener('click', () => setScope(button.dataset.scope)));
      byId('dl-compare').addEventListener('click', (event) => {
        compare = !compare;
        modal.dataset.compare = compare ? 'before' : 'after';
        controls.inert = compare;
        event.currentTarget.setAttribute('aria-pressed', String(compare));
        event.currentTarget.textContent = compare ? 'Volver al borrador' : 'Comparar';
        disposeHandles(); restoreVisualTargets();
        previewAppearance(compare ? basePrefs : Axx.prefs.get(), compare ? baseAppearance : (Axx.prefs.get('appearance') || {}));
        applySurface(); applySavedComponents();
        byId('dl-selection-hint').textContent = compare ? 'Comparación · valores guardados' : 'Vista real · acciones pausadas mientras editas';
      });
      byId('dl-undo').addEventListener('click', () => { Axx.prefs.undo(); previewAppearance(); renderInspector(); applySurface(); applySavedComponents(); status('Se deshizo el último cambio visual.'); });
      byId('dl-redo').addEventListener('click', () => { Axx.prefs.redo(); previewAppearance(); renderInspector(); applySurface(); applySavedComponents(); status('Se rehizo el cambio visual.'); });
      byId('dl-rollback').addEventListener('click', rollback);
      byId('dl-close').addEventListener('click', () => options.onClose?.());
      byId('dl-cancel').addEventListener('click', () => options.onClose?.());
      byId('dl-apply').addEventListener('click', applyChanges);
      byId('dl-load-lucide').addEventListener('click', async () => {
        try { await Axx.icons?.setPack?.('lucide', { persist: false }); setPrefs('icons.pack', 'lucide'); renderInspector(); renderSurfaces(); status('Biblioteca local lista para aplicar.'); }
        catch (error) { status(`No se pudo cargar la biblioteca: ${error.message}`); }
      });
      byId('dl-svg-import').addEventListener('click', () => {
        try { const id = Axx.icons.importCustomSvg(byId('dl-svg-input').value); if (scope === 'component' && selectedSelector) patchComponent({iconId:id}); renderInspector(); status(`Icono SVG validado e importado: ${id}`); }
        catch (error) { status(`SVG rechazado: ${error.message}`); }
      });
      byId('dl-export').addEventListener('click', () => {
        try {
          const data = new Blob([Axx.prefs.exportConfig()], { type: 'application/json' });
          const url = URL.createObjectURL(data); const link = root.document.createElement('a');
          link.href = url; link.download = 'axx-preferencias-visuales.json'; link.click();
          setTimeout(() => URL.revokeObjectURL(url), 0);
          status('Archivo de preferencias visuales exportado.');
        } catch (error) { status(`No se pudo exportar: ${error.message}`); }
      });
      root.document.addEventListener('pointermove', onPointerMove, true);
      root.document.addEventListener('pointerdown', onPointerDown, true);
      root.document.addEventListener('click', onClick, true);
      root.document.addEventListener('keydown', onKeyDown, true);
      root.addEventListener('resize', () => updateOutline(selected));
      if (panel) {
        panel.classList.add('dl-preview-inert');
        observer = new MutationObserver(() => { if (activeSurface) applySavedComponents(); });
        observer.observe(panel, { childList: true, subtree: true });
      }
    }

    function destroy() {
      root.document.removeEventListener('pointermove', onPointerMove, true);
      root.document.removeEventListener('pointerdown', onPointerDown, true);
      root.document.removeEventListener('click', onClick, true);
      root.document.removeEventListener('keydown', onKeyDown, true);
      observer?.disconnect();
      const pendingChanges = Boolean(Axx.prefs.hasTransaction);
      disposeHandles();
      if (pendingChanges) cancelEditing();
      panel?.classList.remove('dl-preview-inert');
      outline.dataset.visible = 'false';
      Axx.designLabPreview = false;
      mounted = null;
    }

    bind(); renderRecipes(); applyDefaultSurface();
    mounted = { destroy, selectSurface, selectElement, renderInspector, refresh: renderSurfaces, apply: applyChanges };
    Axx.designLab = mounted;
    return mounted;
  }

  Axx.designLabModule = { mount };
  if (!Axx.companion) {
    const empty = root.document?.getElementById('dl-preview-empty');
    if (empty) {
      const title = empty.querySelector('strong'), copy = empty.querySelector('p');
      if (title) title.textContent = 'Abre el Design Lab desde AXX';
      if (copy) copy.textContent = 'Este editor necesita la superficie real y sus autoridades visuales de la aplicación.';
    }
  }
})(typeof globalThis !== 'undefined' ? globalThis : window);
