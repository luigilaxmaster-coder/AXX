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
    const studioView = root.document.getElementById('view-agent');
    const studios = [
      ['acts', 'axx-acts-active', studioView?.querySelector('.axx-acts-studio')],
      ['codestudio', 'axx-code-active', studioView?.querySelector('.axx-code-studio')],
    ].filter(([, , node]) => node).map(([id, cls, node]) => ({
      id, cls, node, hidden: node.hidden, active: studioView.classList.contains(cls),
    }));
    const panelLayout = new Map(['left','top','width','height','max-height','min-width','min-height','transform'].map(key =>
      [key, [panel.style.getPropertyValue(key), panel.style.getPropertyPriority(key)]]));
    const handles = new Map();
    const iconSnapshots = new Map();
    const visualTargets = new Map();
    const rootStyleKeys = ['--interface-font', '--interface-scale', '--widget-opacity', '--axx-light-intensity', '--axx-glass-blur', '--axx-dur-base', '--axx-ease-out', '--axx-accent', '--accent'];
    const rootStyleSnapshot = new Map(rootStyleKeys.map((key) => [key, root.document.documentElement.style.getPropertyValue(key)]));
    const originalPanelMaterial = panel?.getAttribute('data-axx-preview-material') ?? null;
    let closed = false;
    let importRequest = 0;
    let gesture = null;
    let activeSurface = null;
    let selected = null;
    let selectedSelector = null;
    let selectedLabel = '';
    let scope = 'global', disposeGallery;
    modal.dataset.axxRevision = String(Axx.prefs.revision);
    let compare = false;
    let observer = null;

    const status = (message) => {
      if (output) output.textContent = String(message || '');
      const headerStatus = byId('dl-status');
      if (headerStatus) headerStatus.textContent = activeSurface?.title || 'AXX · Personalización visual';
    };
    const routeKey = feature => studios.some(studio => studio.id === feature.id) ? feature.id : feature.view;
    const surfaceKey = () => activeSurface ? 'view-' + routeKey(activeSurface) : '';
    const liveView = () => activeSurface && root.document.getElementById(activeSurface.id === 'spaces' ? 'axx-spaces-studio' : `view-${activeSurface.view}`);
    const readSurface = () => Axx.contextualProfiles?.resolveSurface?.(surfaceKey()) || {};
    const readComponent = () => Axx.contextualProfiles?.resolveComponent?.(surfaceKey(), selectedSelector, selected) || {};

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
        fontFamily: surface.fontFamily || basePrefs.appearance.fontFamily,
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
      visualTargets.set(element, new Map(['data-shape', 'data-material', 'data-material-level', 'data-optics', 'data-axx-preview-material', 'data-axx-personal-material'].map((key) => [key, element.hasAttribute(key) ? element.getAttribute(key) : null])));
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
      const palette = !compare && values.palette !== basePrefs.appearance.palette ? values.palette : null;
      const explicitAccent = !compare && (palette || values.accent !== basePrefs.appearance.accent);
      if (!baseAppearancePreviewing) Axx.appearance?.cancel?.();
      for (const [key, value] of rootStyleSnapshot) {
        if (value) root.document.documentElement.style.setProperty(key, value);
        else root.document.documentElement.style.removeProperty(key);
      }
      Axx.appearance?.preview?.({
        theme: values.theme || baseAppearance.theme || 'dark',
        ...(explicitAccent ? { accent: values.accent } : {}),
        density: values.density || baseAppearance.density || 'comfortable',
        radius: values.radius || baseAppearance.radius || 'md',
      });
      if (palette) Axx.interfaceTheme?.previewPalette?.(palette, values.theme);
      const font = values.fontFamily;
      const fontMap = { system: '"Segoe UI Variable", "Segoe UI", system-ui, sans-serif', rounded: '"Trebuchet MS", "Segoe UI", sans-serif', serif: 'Georgia, serif' };
      if (fontMap[font]) root.document.documentElement.style.setProperty('--interface-font', fontMap[font]);
      if (values.textScale) root.document.documentElement.style.setProperty('--interface-scale', values.textScale === 'large' ? '1.15' : '1');
      if (Number.isFinite(Number(values.opacity))) root.document.documentElement.style.setProperty('--widget-opacity', `${Math.max(40, Math.min(100, Number(values.opacity)))}%`);
      if (Number.isFinite(Number(values.illumination))) root.document.documentElement.style.setProperty('--axx-light-intensity', String(Math.max(0, Math.min(100, Number(values.illumination))) / 100));
      Axx.liveUiBridge?.paintTokens?.(sourcePrefs);
      const motionPreset = sourcePrefs.motion?.preset || basePrefs.motion?.preset || 'spring';
      Axx.motionStudio?.applyPreset?.(motionPreset, { persist: false });
      const iconPack = sourcePrefs.icons?.pack || basePrefs.icons?.pack || 'axx';
      void Axx.icons?.setPack?.(iconPack, { persist: false }).catch?.(() => {});
      Axx.liveUiBridge?.applyLiveSurfaceMaterial?.(
        sourcePrefs.materials?.surfaceMaterial || basePrefs.materials?.surfaceMaterial,
        sourcePrefs.materials?.buttonShape || basePrefs.materials?.buttonShape,
        Axx.interfaceTheme?.accent || baseAppearance.accent,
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
        if (!root.document.getElementById(id) || seen.has(routeKey(feature))) return false;
        seen.add(routeKey(feature));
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
      const wrap = root.document.createElement(scope === 'global' ? 'label' : 'div');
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
      const wrap = root.document.createElement(scope === 'global' ? 'label' : 'div'); wrap.className = 'dl-control';
      const title = root.document.createElement('span'); title.textContent = labelText;
      const readout = root.document.createElement('output'); readout.className = 'dl-value';
      const input = root.document.createElement('input'); input.type = 'range'; input.min = min; input.max = max; input.step = step; input.value = Number(value ?? min); input.dataset.setting = key; input.disabled = disabled;
      const set = () => { readout.value = `${input.value}${suffix}`; readout.textContent = readout.value; onInput(Number(input.value)); };
      input.addEventListener('pointerdown', () => { gesture = { recorded: false }; });
      const finish = () => { gesture = null; };
      for (const type of ['change', 'pointercancel', 'blur', 'pointerup']) input.addEventListener(type, finish);
      input.addEventListener('input', set);
      wrap.append(title, readout, input); readout.value = `${input.value}${suffix}`; readout.textContent = readout.value;
      return wrap;
    }

    function makeColor(labelText, key, value, onInput, disabled = false) {
      const wrap = root.document.createElement('div'); wrap.className = 'dl-control dl-color';
      const title = root.document.createElement('span'); title.textContent = labelText;
      const input = root.document.createElement('input');
      input.type = 'color'; input.dataset.setting = key; input.disabled = disabled;
      input.setAttribute('aria-label', labelText);
      const hex = root.document.createElement('input');
      hex.type = 'text'; hex.maxLength = 7; hex.spellcheck = false;
      hex.setAttribute('aria-label', labelText + ' hexadecimal');
      hex.pattern = '#?[0-9a-fA-F]{6}';
      const swatches = root.document.createElement('div');
      swatches.className = 'dl-colors';
      function paint(color) {
        input.value = color;
        hex.value = color.toUpperCase();
        for (const swatch of swatches.children) swatch.setAttribute('aria-pressed', String(swatch.dataset.color === input.value));
      }
      const theme = Axx.interfaceTheme?.value || 'dark';
      for (const palette of Axx.interfaceTheme?.presets || []) {
        const button = root.document.createElement('button');
        const color = palette[theme].icons;
        button.type = 'button'; button.title = palette.label + ' · ' + color.toUpperCase();
        button.setAttribute('aria-label', labelText + ' · ' + palette.label);
        button.dataset.color = color;
        button.style.setProperty('--swatch', color);
        button.addEventListener('click', () => { paint(color); onInput(color); });
        swatches.append(button);
      }
      paint(HEX.test(value) ? value : '#b0baf0');
      input.addEventListener('input', () => { paint(input.value); onInput(input.value); });
      hex.addEventListener('change', () => {
        const next = '#' + hex.value.trim().replace(/^#/, '');
        if (HEX.test(next)) { paint(next); onInput(input.value); }
        else { paint(input.value); status('El color necesita seis dígitos hexadecimales.'); }
      });
      hex.addEventListener('keydown', (event) => { if (event.key === 'Enter') hex.blur(); });
      wrap.append(title, input, hex, swatches);
      return wrap;
    }

    function makeSection(title) {
      const heading = root.document.createElement('h2'); heading.className = 'dl-section-heading'; heading.textContent = title; controls.append(heading);
    }

    function setPrefs(path, value, recordHistory = true) {
      if (gesture?.recorded) recordHistory = false;
      Axx.prefs.set(path, value, { recordHistory });
      if (gesture) gesture.recorded = true;
      syncHistory();
    }

    function patchSurface(patch) {
      const key = surfaceKey(); if (!key) return;
      const current = Axx.prefs.get(`surfaces.${key}`) || {};
      setPrefs(`surfaces.${key}`, { ...current, ...patch });
      applySurface();
      markOverrides();
    }

    function patchComponent(patch) {
      const key = surfaceKey(); if (!key || !selectedSelector) return;
      const current = Axx.prefs.get(`surfaces.${key}`) || {};
      const components = { ...(current.components || {}) };
      for(const [id,node] of selection) {
        const next={...components[id]};
        for(const [key,value] of Object.entries(patch)){
          if ((key==='shape'||key==='size') && !node.matches('button,[role=button]')) continue;
          if(key==='iconId'&&!node.querySelector(':scope > svg')) continue;
          next[key]=value;
        }
        components[id]=next;
      }
      setPrefs('surfaces.'+key, { ...current, components });
      for(const [id,node] of selection) applyComponent(node,components[id]);
      if ('material' in patch || handles.has(selected)) applySelectedMaterial();
      markOverrides();
    }

    function setExistingControl(id, value, eventName = 'change') {
      const control = root.document.getElementById(id);
      if (!control) return false;
      control.value = String(value);
      control.dispatchEvent(new Event(eventName, { bubbles: true }));
      return true;
    }

    // Magic Pen normally sits above the desktop. Borrow the original nodes
    // only while idle, without starting capture or touching the drawing.
    let penHost = null;
    let releaseSpaces = null;
    function releasePen() {
      if (!penHost) return;
      const { node, marker, hidden, viewHidden } = penHost;
      node.hidden = hidden;
      node.querySelector('#view-magicpen').hidden = viewHidden;
      marker.replaceWith(node);
      penHost = null;
    }

    function selectSurface(feature) {
      if (!feature || !panel) return;
      if (feature.id === 'spaces' && Axx.spacesStudio?.state.busy) {
        status('Espera a que termine la operación de Spaces antes de personalizarlo.');
        return;
      }
      const pen = root.document.getElementById('mp-desktop');
      if (feature.id === 'magicpen' && (!pen?.querySelector('#mp-toolbar') || Axx.magicPen?.isOpen?.())) {
        status('Cierra Magic Pen antes de editar su barra de herramientas.');
        return;
      }
      disposeHandles();
      restoreVisualTargets();
      releasePen();
      activeSurface = feature;
      if (scope === 'component') scope = 'surface';
      selection.clear();
      selected = null; selectedSelector = null; selectedLabel = '';
      try { Axx.companion.openFeature(feature.id); }
      catch (error) { status(`No se pudo abrir ${feature.title}: ${error.message}`); return; }
      if (feature.id === 'spaces' && !releaseSpaces) {
        try { releaseSpaces = Axx.spacesStudio.preview(root.document.getElementById('view-spaces')); }
        catch (error) { status(error.message); return; }
      }
      if (feature.id === 'magicpen') {
        const marker = root.document.createComment('Magic Pen');
        const view = pen.querySelector('#view-magicpen');
        penHost = {node: pen, marker, hidden: pen.hidden, viewHidden: view.hidden};
        pen.before(marker);
        panel.append(pen);
        pen.hidden = false;
        view.hidden = false;
      }
      // Reveal only existing studio DOM. Opening its service-backed entry
      // here would fetch projects or close another studio's unsaved editor.
      if (feature.view === 'agent') {
        for (const studio of studios) {
          studio.node.hidden = feature.id !== studio.id;
          studioView.classList.toggle(studio.cls, !studio.node.hidden);
        }
        Axx.syncStudioTitle?.();
      }
      for (const key of panelLayout.keys()) panel.style.removeProperty(key);
      if (empty) empty.hidden = true;
      if (panel.parentElement !== slot) slot.append(panel);
      panel.classList.add('dl-preview-inert');
      if (!surfaces.childElementCount) renderSurfaces();
      byId('dl-surface-title').textContent = feature.title;
      byId('dl-selection-hint').textContent = 'Vista real · acciones pausadas mientras editas';
      applySurface();
      applySavedComponents();
      setScope(scope);
      status(`Superficie activa: ${feature.title}. Las acciones del canvas están inertes.`);
    }

    function renderSurfaces() {
      const fold = (text) => text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '');
      const query = fold(byId('dl-filter').value.trim());
      const groups = new Map();
      const categories = {
        actions: ['Herramientas', 'acts'], settings: ['Preferencias', 'settings'],
        matter: ['Aspecto', 'magicpen'], focus: ['Concentración', 'timer'], states: ['Estados', 'ai'],
      };
      for (const feature of safeSurfaces()) {
        const group = Object.hasOwn(categories, feature.family) ? feature.family : 'actions';
        if (!fold(feature.title + ' ' + categories[group][0]).includes(query)) continue;
        if (!groups.has(group)) groups.set(group, []);
        groups.get(group).push(feature);
      }
      surfaces.replaceChildren();
      for (const [group, items] of groups) {
        const [title, icon] = categories[group];
        const heading = root.document.createElement('h3');
        heading.innerHTML = Axx.icons.renderSvg('axx:' + icon, 16);
        heading.append(title);
        surfaces.append(heading);
        for (const feature of items) {
          const button = root.document.createElement('button');
          button.type = 'button'; button.className = 'dl-surface-item';
          button.dataset.feature = feature.id;
          button.dataset.view = feature.view;
          button.setAttribute('aria-current', feature.id === activeSurface?.id ? 'page' : 'false');
          button.textContent = feature.title;
          button.addEventListener('click', () => selectSurface(feature));
          surfaces.append(button);
        }
      }
      if (!query) {
        const current = surfaces.querySelector('[aria-current="page"]');
        current?.scrollIntoView({block: 'nearest', inline: 'nearest'});
        // Land on a complete row when opening a section deep in the library.
        if (current && surfaces.scrollTop > 0) {
          const top = surfaces.getBoundingClientRect().top;
          for (const row of surfaces.children) {
            const rect = row.getBoundingClientRect();
            if (rect.bottom <= top) continue;
            if (rect.top < top && row !== current) {
              surfaces.scrollTop += rect.bottom - top;
            }
            break;
          }
        }
      }
      if (!groups.size) surfaces.textContent = 'Sin coincidencias';
    }

    function selectorFor(element) {
      if (!element || !activeSurface) return null;
      const view = liveView(); if (!view?.contains(element)) return null;
      if (/^[a-zA-Z_][\w-]*$/.test(element.id)) return '#' + element.id;
      for (const selector of Object.keys(Axx.prefs.get('surfaces.' + surfaceKey())?.components || {})) {
        if (Axx.contextualProfiles.componentTarget(view, selector) === element) return selector;
      }
      // A tab or card may move between containers when Personalizar is rebuilt.
      for (const cls of ['p7-tabs','axx-live-studio-card']) {
        if (element.classList.contains(cls) && view.querySelectorAll('.' + cls).length === 1)
          return '#' + view.id + ' ' + element.localName + '.' + cls;
      }
      for (const key of ['action','view','feature','tab','setting','scope','preset','code','sub','p7-tab','live-recipe']) {
        const value = element.getAttribute('data-' + key);
        if (!value || !/^[\w-]+$/.test(value)) continue;
        const selector = element.localName + '[data-' + key + '="' + value + '"]';
        if (view.querySelectorAll(selector).length === 1) return '#' + view.id + ' ' + selector;
      }
      const parts = [];
      for (let node = element; node && node !== view; node = node.parentElement) {
        if (node.classList?.contains('ql-content')) continue;
        const tag = node.tagName.toLowerCase();
        const classes = Array.from(node.classList || []).filter((name) => !/^(active|selected|open|is-|has-)/.test(name) && /^[a-zA-Z_-][\w-]*$/.test(name)).slice(0, 2).map((name) => `.${name}`).join('');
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
      const canvas = byId('dl-preview-area').getBoundingClientRect();
      const bounds = panel.getBoundingClientRect();
      const left = Math.max(rect.left, canvas.left, bounds.left);
      const top = Math.max(rect.top, canvas.top, bounds.top);
      const width = Math.min(rect.right, canvas.right, bounds.right) - left;
      const height = Math.min(rect.bottom, canvas.bottom, bounds.bottom) - top;
      if (width < 1 || height < 1) { outline.dataset.visible = 'false'; return; }
      Object.assign(outline.style, { left: left + 'px', top: top + 'px', width: width + 'px', height: height + 'px' });
      const full = width >= rect.width - 1 && height >= rect.height - 1;
      outline.style.borderRadius = full ? root.getComputedStyle(element).borderRadius : '';
      label.hidden = element === selected || top - canvas.top < 26 || canvas.right - left < 60;
      label.style.maxWidth = Math.max(0, canvas.right - left - 6) + 'px';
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
      const edits = new Map();
      Axx.contextualProfiles?.visitGroups?.(liveView(), surfaceKey(), source, (el,v)=>edits.set(el,v));
      for (const [selector, values] of Object.entries(surface.components || {})) {
        const element = Axx.contextualProfiles.componentTarget(liveView(), selector);
        if (element) edits.set(element,{...edits.get(element),...values});
      }
      for (const [el,v] of edits) applyComponent(el,v);
    }

    function applySurface() {
      if (!activeSurface || !panel) return;
      const resolved = compare ? resolveBaseSurface() : readSurface();
      const source = compare ? basePrefs : Axx.prefs.get();
      const surfaceValues = Axx.contextualProfiles.windowStyle(source, surfaceKey());
      const host = penHost?.node.querySelector('#mp-toolbar') || (activeSurface.id === 'spaces' && liveView()?.querySelector('#axx-spaces-studio')) || panel;
      applyVisual(host, surfaceValues);
      // Native panels use the CSS surface when only the global finish is set.
      // Mounting another optical layer here used to hide the selected color.
      if (host === panel && !surfaceValues.material) host.dataset.material = resolved.material;
      panel.dataset.axxPreviewMaterial = resolved.material || '';
      const materialPatch = {};
      const surfaceTint = Object.prototype.hasOwnProperty.call(surfaceValues, 'accent') ? hexRgb(surfaceValues.accent) : null;
      if (surfaceTint) materialPatch.tint = surfaceTint;
      if (Object.prototype.hasOwnProperty.call(surfaceValues, 'light')) Object.assign(materialPatch, { specularStrength: Number(surfaceValues.light) / 100, blur: 10 + Number(surfaceValues.light) * 0.12 });
      const hasMaterialPatch = Object.keys(materialPatch).length > 0;
      let handle = handles.get(host);
      if (!handle && Axx.materials?.create && resolved.material && (host !== panel || surfaceValues.material)) {
        try { handle = Axx.materials.create({ element: host, ownerId: 'design-lab-preview-surface', material: resolved.material, level: 'glass', radius: 24, patch: hasMaterialPatch ? materialPatch : null }); handles.set(host, handle); } catch (_) {}
      }
      if (handle && resolved.material) Axx.materials?.update?.(handle, { material: resolved.material, replacePatch: true, patch: hasMaterialPatch ? materialPatch : null });
      for (const button of modal.querySelectorAll('.dl-surface-item')) button.setAttribute('aria-current', button.dataset.feature === activeSurface.id ? 'page' : 'false');
      updateOutline(selected);
    }

    function disposeHandles() {
      for (const [element, handle] of handles) {
        if (element.matches?.('button,[role="button"]')) Axx.buttonStudio?.disposeButton?.(element);
        else Axx.materials?.destroy?.(handle);
      }
      handles.clear();
    }

    function selectElement(element, additive = false) {
      if (!panel?.contains(element)) return;
      let target = element;
      if (!target.matches('button,input,select,textarea,a,[role="button"],[data-material],section,article,header,nav,[tabindex]')) target = target.closest('button,input,select,textarea,a,[role="button"],[data-material],section,article,header,nav,[tabindex]') || target;
      if (target === panel || target.matches('#panel .panel-view')) target = target.matches('.panel-view') ? target : target.querySelector('.panel-view:not([hidden])') || target;
      selectedSelector = selectorFor(target);
      if (!selectedSelector) { selected = null; setScope('surface'); return; }
      if (!additive) selection.clear();
      selection.set(selectedSelector,target);
      selected = target;
      selectedLabel = selection.size>1 ? selection.size+' elementos' : describe(target);
      byId('dl-selected-title').textContent = selectedLabel;
      byId('dl-selected-subtitle').textContent = `${describeRole(target)} · Elemento real de AXX`;
      byId('dl-selected-subtitle').title = selectedSelector || '';
      scope = 'component';
      mode('advanced');
      modal.querySelectorAll('[data-scope]').forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.scope === scope)));
      updateOutline(target); renderInspector();
    }

    function saveGlobal(field, value) {
      if (field === 'theme' || field === 'density' || field === 'radius' || field === 'accent') {
        const a=Axx.prefs.get('appearance');
        const patch = { [field]:value };
        if (field === 'accent') {
          patch.explicitAccent = a.theme;
          patch.colors = { ...a.colors, [a.theme]: { ...Axx.interfaceTheme.colorsFor(a.theme), ...a.colors?.[a.theme], icons:value } };
        }
        if (field === 'theme') {
          patch.palette = 'custom';
          patch.explicitAccent = value;
          patch.accent = a.colors?.[value]?.icons || Axx.interfaceTheme.colorsFor(value).icons;
        }
        setPrefs('appearance',{...a,...patch,manual:true});
        Axx.appearance?.preview?.(patch);
        if (field === 'theme') renderInspector();
      } else if (field === 'material') {
        Axx.prefs.batch(() => {
          Axx.prefs.set('materials', { ...Axx.prefs.get('materials'), surfaceMaterial: value, buttonMaterial: value });
          Axx.prefs.set('appearance.manual', true);
        });
        Axx.liveUiBridge?.applyLiveSurfaceMaterial?.(value);
        applySurface(); if (selected) applySelectedMaterial();
      } else if (field === 'shape') {
        Axx.prefs.batch(()=>{
          Axx.prefs.set('materials.buttonShape', value);
          Axx.prefs.set('appearance.shapeEdited',true);
        });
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
        setPrefs('appearance', {...Axx.prefs.get('appearance'), textScale:value, fontScale:value === 'large' ? 1.15 : 1});
      } else if (field === 'opacity') {
        setPrefs('appearance.opacity', value); root.document.documentElement.style.setProperty('--widget-opacity', `${value}%`);
      } else if (field === 'iconPack') {
        setPrefs('icons.pack', value);
        void Axx.icons?.setPack?.(value, { persist: false }).then(() => { status(`Biblioteca lista para aplicar: ${value}.`); }).catch((error) => status(error.message));
      }
      if(['iconScale','iconWeight','spacing','fontScale','shadow','scrollbar'].includes(field))
        setPrefs('appearance',{...Axx.prefs.get('appearance'),manual:true,[field]:value});
      Axx.liveUiBridge.paintTokens(Axx.prefs.get());
      syncHistory();
      status('Vista previa actualizada. Pulsa Aplicar cambios para guardar.');
    }

    const registry = Axx.contextualProfiles;
    const selectedViews = new Set(), selection = new Map();
    let family = 'buttons', clipboard = null, repaint = 0;
    const familyPaths = () => selectedViews.size
      ? [...selectedViews].map(id=>'surfaces.' + id + '.groups.' + family) : ['groups.' + family];
    const familyData = () => familyPaths().map(path => Axx.prefs.get(path) || {});
    const familyNames = () => Object.entries(registry.families).map(([value,[label]])=>({value,label}));
    const optionLabel = name => ({color:'Color',accent:'Acento',shape:'Forma',material:'Material',size:'Tamaño',
      fontFamily:'Tipografía',fontSize:'Texto',radius:'Radio',light:'Luz',motion:'Duración'})[name] || name;
    function groupPreview() {
      if (repaint) return;
      repaint = requestAnimationFrame(()=>{
        repaint=0;
        if (closed || compare) return;
        applySavedComponents();
      });
    }
    function writeGroup(patch,remove=false) {
      Axx.prefs.batch(()=>{
        for(const path of familyPaths()) {
          const next=Axx.prefs.get(path) || {};
          for(const [name,value] of Object.entries(patch)) {
            if (!registry.supports(family,name)) continue;
            if(remove) delete next[name]; else next[name]=value;
          }
          Axx.prefs.set(path,next);
        }
      },{recordHistory:!gesture?.recorded});
      if(gesture)gesture.recorded=true;
      if (remove) redraw(); else groupPreview();
      syncHistory();
      status('Borrador · '+ registry.families[family][0]+' en '+(selectedViews.size ? selectedViews.size+' superficies':'todo AXX'));
    }
    function groupInspector(){
      controls.append(makeSelect('Familia','family',family,familyNames(),v=>{family=v;renderInspector();}));
      const area=root.document.createElement('details');
      area.className='dl-bulk';
      const summary=root.document.createElement('summary');
      summary.textContent=selectedViews.size ? selectedViews.size+' superficies seleccionadas' : 'Todo AXX · limitar por superficie';
      area.append(summary);
      const list=root.document.createElement('div');list.className='dl-target-list';
      const targets = new Map(safeSurfaces().map(f=>['view-'+routeKey(f),f.title]));
      targets.set('view-notch','Notch');targets.set('view-radial','Radial');targets.set('view-widgets','Widgets');
      for(const [id,name] of targets) {
        const label=root.document.createElement('label'), input=root.document.createElement('input');
        input.type='checkbox';input.dataset.groupView=id;input.checked=selectedViews.has(id);
        input.onchange=()=>{
          const pos=list.scrollTop;
          if(input.checked) selectedViews.add(id); else selectedViews.delete(id);
          renderInspector();
          const details=controls.querySelector('.dl-bulk');details.open=true;
          details.querySelector('.dl-target-list').scrollTop=pos;
          controls.querySelector('[data-group-view="'+id+'"]').focus({preventScroll:true});
        };
        label.append(input,name);list.append(label);
      }
      area.append(list);controls.append(area);
      const entries=familyData(), global=Axx.prefs.get('groups.'+family)||{};
      const ranges={size:[44,80,1,' px',44],radius:[4,40,1,' px',16],light:[0,100,1,'%',48],fontSize:[9,28,1,' px',14],motion:[0,800,10,' ms',200]};
      for(const key of registry.families[family][2].split(' ')){
        const values=entries.map((e,i)=>e[key] ?? (selectedViews.size ? Axx.prefs.get('surfaces.'+[...selectedViews][i])?.[key] : null) ?? global[key]);
        const mixed=new Set(values).size>1;
        const label=optionLabel(key), change=v=>writeGroup({[key]:v});
        const own=entries.some(e=>Object.hasOwn(e,key));
        let row;
        if(key==='color'||key==='accent')row=makeColor(label,key,values[0]||Axx.interfaceTheme.accent,change);
        else if(key in ranges){
          const [lo,hi,step,unit,fallback]=ranges[key];
          row=makeRange(label,key,Number.isFinite(values[0])?values[0]:fallback,lo,hi,step,unit,change);
        }else {
          const choices=key==='shape'?shapeOptions():key==='material'?materialOptions():
            labelled(['system','rounded','serif'],{system:'Sistema',rounded:'Redondeada',serif:'Clásica'});
          row=makeSelect(label,key,mixed?'':values[0]||'', [{value:'',label:mixed?'Mixto':'Heredado'},...choices],value=>value?change(value):writeGroup({[key]:0},true));
        }
        const input=row.querySelector('[data-setting]');
        input.id='dl-family-'+key;input.setAttribute('aria-label',label);
        const button=root.document.createElement('button');
        button.type='button';button.className='dl-reset';button.disabled=!own;
        button.textContent=mixed?'Mixto':own?'Heredar':'Heredado';
        if(mixed && row.querySelector('output'))row.querySelector('output').textContent='Mixto';
        button.onclick=()=>writeGroup({[key]:0},true);
        row.addEventListener('input',()=>{button.disabled=false;button.textContent='Heredar';});
        row.addEventListener('change',()=>{button.disabled=false;button.textContent='Heredar';});
        row.addEventListener('click',e=>{if(e.target.dataset.color){button.disabled=false;button.textContent='Heredar';}});
        row.insertBefore(button,input);
        controls.append(row);
      }
    }
    // Return only the lower-level keys addressed by this edit. Stale
    // component paths are left alone unless their family can be established.
    function exceptions() {
      const draft=Axx.prefs.get(), hits=[];
      const changed=(now={},before={})=>Object.keys(now).filter(k=>now[k]!==before?.[k]);
      const global=new Set([...changed(draft.appearance,basePrefs.appearance),...changed(draft.materials,basePrefs.materials),...changed(draft.motion,basePrefs.motion)]
        .map(k=>({buttonShape:'shape',buttonMaterial:'material',surfaceMaterial:'material',illumination:'light',preset:'motion'})[k]||k));
      const add=(record,keys,location)=>{
        for (const key of keys) if(record && Object.hasOwn(record,key))hits.push({record,key,location});
      };
      const changes={};
      for(const [id,values] of Object.entries(draft.groups||{})){
        add(values,global,'Grupo · '+registry.families[id]?.[0]);
        changes[id]=changed(values,basePrefs.groups?.[id]);
      }
      for(const [id,surface] of Object.entries(draft.surfaces||{})){
        if(!id.startsWith('view-'))continue;
        const name=id.slice(5), base=basePrefs.surfaces?.[id];
        add(surface,global,name);
        const inherited=new Set([...global,...changed(surface,base).filter(k=>!['groups','components'].includes(k))]);
        const groupKeys={};
        for(const [type,definition] of Object.entries(registry.families)){
          const record=surface.groups?.[type];
          add(record,new Set([...inherited,...(changes[type]||[])]),name+' · '+definition[0]);
          groupKeys[type]=[...(changes[type]||[]),...changed(record,base?.groups?.[type])];
        }
        for(const [key,values] of Object.entries(surface.components||{})){
          let el;
          try{el=root.document.querySelector(key);}catch{continue;}
          const keys=new Set(inherited);
          for(const type of registry.describeElement(el,id).groups)for(const k of groupKeys[type])keys.add(k);
          add(values,keys,name+' · '+(el?describe(el):key));
        }
      }
      return {draft,hits};
    }
    function reviewOverrides() {
      const {draft,hits}=exceptions(), box=byId('dl-exceptions');
      box.replaceChildren();
      const heading=root.document.createElement('p');
      heading.textContent=hits.length ? hits.length+' excepciones conservadas. El resto hereda los cambios.' : 'No hay excepciones afectadas.';
      box.append(heading);
      const checked = new Set(hits);
      for (const hit of hits) {
        const line = root.document.createElement('label');
        const choice = root.document.createElement('input');
        choice.type = 'checkbox';
        choice.checked = true;
        choice.onchange = () => {
          if (choice.checked) checked.add(hit); else checked.delete(hit);
          confirm.disabled = !checked.size;
        };
        line.append(choice, ' ' + hit.location + ' · ' + optionLabel(hit.key));
        box.append(line);
      }
      if (!hits.length) return;
      const confirm=root.document.createElement('button');confirm.type='button';confirm.className='dl-tool-button';
      confirm.textContent='Unificar estas propiedades';
      confirm.onclick=()=>{
        if(JSON.stringify(Axx.prefs.get())!==JSON.stringify(draft)){reviewOverrides();return;}
        for (const hit of checked) delete hit.record[hit.key];
        Axx.prefs.batch(()=>{Axx.prefs.set('groups',draft.groups);Axx.prefs.set('surfaces',draft.surfaces);});
        redraw();reviewOverrides();
        status('Excepciones retiradas en el borrador. Puedes deshacer antes de aplicar.');
      };
      box.append(confirm);
    }
    function renderInspector() {
      if (!controls) return;
      controls.replaceChildren();
      gesture = null;
      syncHistory();
      const appearance = Axx.appearance?.get?.() || {};
      if (Axx.interfaceTheme?.accent) appearance.accent = Axx.interfaceTheme.accent;
      const prefs = Axx.prefs.get();
      const fontSelect = root.document.getElementById('axx-interface-font');
      const scaleSelect = root.document.getElementById('axx-interface-size');
      byId('dl-copy').hidden=scope!=='component' || !selected;
      byId('dl-paste').hidden=byId('dl-copy').hidden || !clipboard;
      if(scope==='group'){groupInspector();return;}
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
        if(modal.dataset.mode==='advanced'){
          makeSection('Acabado y escala');
          for(const [key,label,min,max,step,value] of [['iconScale','Escala de iconos',.7,1.6,.05,1],['iconWeight','Trazo',1,3,.1,1.75],
            ['spacing','Espaciado',.7,1.5,.05,1],['fontScale','Escala de interfaz',.85,1.4,.05,1],['shadow','Sombra',0,100,1,20]]){
            controls.append(makeRange(label,key,prefs.appearance[key]??value,min,max,step,'',v=>saveGlobal(key,v)));
          }
          controls.append(makeSelect('Barras de desplazamiento','scrollbar',prefs.appearance.scrollbar||'thin',
            [{value:'thin',label:'Finas'},{value:'auto',label:'Sistema'}],v=>saveGlobal('scrollbar',v)));
        }
      } else if (scope === 'surface') {
        if (!activeSurface) { controls.textContent = 'Selecciona una superficie de AXX.'; return; }
        makeSection(activeSurface.title);
        const values = readSurface();
        controls.append(
          makeSelect('Material', 'material', values.material || 'smoked-glass', materialOptions(), (v) => patchSurface({material:v})),
          makeColor('Acento local', 'accent', values.accent || appearance.accent || '#b0baf0', (v) => patchSurface({accent:v})),
          makeSelect('Tipografía', 'fontFamily', values.fontFamily || 'system', [{value:'system',label:'Sistema'},{value:'rounded',label:'Redondeada'},{value:'serif',label:'Clásica'}], (v) => patchSurface({fontFamily:v})),
          makeRange('Iluminación', 'light', values.light ?? prefs.appearance?.illumination ?? 48, 0, 100, 1, '%', (v) => patchSurface({light:v})),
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
        const computed = root.getComputedStyle(selected);
        const rgb = computed.color.match(/\d+/g);
        const effectiveColor = rgb?.length >= 3 ? '#' + rgb.slice(0, 3).map((n) => Number(n).toString(16).padStart(2, '0')).join('') : values.color;
        controls.append(
          makeSelect('Material', 'material', values.material || 'smoked-glass', materialOptions(), (v) => patchComponent({material:v})),
          makeSelect('Forma', 'shape', values.shape || 'squircle', shapeOptions(), (v) => patchComponent({shape:v}), !selected.matches('button,[role="button"]')),
          makeColor('Color de texto', 'color', effectiveColor || appearance.accent || '#b0baf0', (v) => patchComponent({color:v})),
          makeSelect('Tipografía', 'fontFamily', values.fontFamily || 'system', [{value:'system',label:'Sistema'},{value:'rounded',label:'Redondeada'},{value:'serif',label:'Clásica'}], (v) => patchComponent({fontFamily:v})),
          makeRange('Tamaño mínimo', 'size', values.size || 44, 44, 80, 1, ' px', (v) => patchComponent({size:v}), !selected.matches('button,[role="button"]')),
          makeRange('Radio', 'radius', values.radius ?? parseFloat(computed.borderTopLeftRadius), 4, 40, 1, ' px', (v) => patchComponent({radius:v})),
          makeRange('Tamaño de texto', 'fontSize', values.fontSize ?? parseFloat(computed.fontSize), 9, 28, 1, ' px', (v) => patchComponent({fontSize:v})),
          makeRange('Luz especular', 'light', values.light ?? 48, 0, 100, 1, '%', (v) => patchComponent({light:v})),
          makeRange('Desplazamiento X', 'offsetX', values.offsetX || 0, -40, 40, 1, ' px', (v) => patchComponent({offsetX:v})),
          makeRange('Desplazamiento Y', 'offsetY', values.offsetY || 0, -40, 40, 1, ' px', (v) => patchComponent({offsetY:v})),
          makeRange('Duración', 'motion', values.motion ?? 260, 0, 800, 10, ' ms', (v) => patchComponent({motion:v}))
        );
        const iconList = icons();
        if (selected.matches('button,[role="button"]') && selected.querySelector(':scope > svg') && iconList.length) {
          controls.append(makeSelect('Icono', 'iconId', values.iconId || '', [{value:'',label:'Icono original'}, ...iconList.map((v) => ({value:v,label:v}))], (v) => {
            if (v) patchComponent({iconId:v});
            else controls.querySelector('#dl-field-iconId')?.closest('.dl-control').querySelector('.dl-reset').click();
          }));
        }
      }
      markOverrides();
    }

    function markOverrides() {
      if (scope === 'global') return;
      const surface = Axx.prefs.get('surfaces.' + surfaceKey()) || {};
      const local = scope === 'component' ? surface.components?.[selectedSelector] || {} : surface;
      for (const input of controls.querySelectorAll('[data-setting]')) {
        const row = input.closest('.dl-control');
        if (input.disabled) {row.title='No compatible con esta selección';continue;}
        const key = input.dataset.setting;
        const own = scope === 'component'
          ? [...selection.keys()].some(id => Object.hasOwn(surface.components?.[id] || {}, key))
          : Object.hasOwn(local, key);
        let reset = row.querySelector('.dl-reset');
        if (!reset) {
          const title = row.querySelector('span');
          const id = 'dl-field-' + key;
          input.id = id;
          const titleLabel = root.document.createElement('label');
          titleLabel.htmlFor = id;
          titleLabel.textContent = title.textContent;
          title.replaceWith(titleLabel);
          reset = root.document.createElement('button');
          reset.className = 'dl-reset'; reset.type = 'button';
          reset.setAttribute('aria-label', 'Heredar ' + titleLabel.textContent.toLowerCase());
          reset.addEventListener('click', () => {
            const next = Axx.prefs.get('surfaces.' + surfaceKey());
            if (scope === 'component') {
              for (const id of selection.keys()) {
                const target = next.components?.[id];
                if (!target) continue;
                delete target[key];
                if (!Object.keys(target).length) delete next.components[id];
              }
            } else delete next[key];
            setPrefs('surfaces.' + surfaceKey(), next);
            redraw();
            byId(id)?.focus({ preventScroll: true });
          });
          row.insertBefore(reset, input);
        }
        const mixed=scope==='component' && selection.size>1 && new Set([...selection].map(([id,node])=>
          registry.resolveComponent(surfaceKey(),id,node)[key])).size>1;
        reset.textContent = mixed ? 'Mixto' : own ? 'Heredar' : 'Heredado';
        reset.disabled = !own;
      }
    }

    function renderRecipes() {
      disposeGallery?.();
      disposeGallery = Axx.liveUiBridge.mountRecipeGallery(byId('dl-recipe-list'), recipe=>{
        if (!Axx.liveUiBridge.applyRecipe(recipe.id)) return;
        redraw();
        status('Vista previa · ' + recipe.label);
      }, {compact:true});
    }

    function onPointerMove(event) {
      const element = event.target;
      if (panel.contains(element)) updateOutline(element);
      else if (outline.dataset.visible === 'true') updateOutline(selected);
    }
    function onPointerDown(event) {
      const element = event.target;
      if (!panel.contains(element)) return;
      const rect = element.getBoundingClientRect();
      if (element.scrollHeight > element.clientHeight && event.clientX >= rect.left + element.clientWidth) return;
      event.preventDefault(); event.stopImmediatePropagation();
      selectElement(element,event.shiftKey || event.ctrlKey);
    }
    function blockEdit(event) {
      if (panel.contains(event.target)) { event.preventDefault(); event.stopImmediatePropagation(); }
    }
    function onClick(event) { if (panel.contains(event.target)) { event.preventDefault(); event.stopImmediatePropagation(); } }
    function onKeyDown(event) {
      if (!panel.contains(event.target) || ['Tab','Escape'].includes(event.key)) return;
      event.preventDefault(); event.stopImmediatePropagation();
      if (['Enter',' ','Spacebar'].includes(event.key)) { event.preventDefault(); event.stopImmediatePropagation(); selectElement(event.target); }
    }

    function applySelectedMaterial() {
      if (!selected) return;
      rememberVisualTarget(selected);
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
      applyComponent(selected, componentValues);
    }

    function setScope(next) {
      scope = next;
      if(next!=='global') mode('advanced');
      modal.querySelectorAll('[data-scope]').forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.scope === scope)));
      byId('dl-selected-title').textContent = scope === 'global' ? 'AXX' : scope === 'surface' ? (activeSurface?.title || 'Superficie') : (selectedLabel || 'Elemento');
      byId('dl-selected-subtitle').textContent = scope === 'global' ? 'Preferencias visuales globales' : scope === 'surface' ? `Ajustes de ${activeSurface?.title || 'superficie'}` : (selected ? `${describeRole(selected)} · Elemento real de AXX` : 'Selecciona un elemento real');
      if(scope==='group'){
        byId('dl-selected-title').textContent='Familias';
        byId('dl-selected-subtitle').textContent='Elige una familia y dónde se aplicará.';
      }
      byId('dl-selected-subtitle').title = scope === 'component' ? (selectedSelector || '') : '';
      renderInspector();
    }

    function syncHistory() {
      byId('dl-dirty').textContent=Axx.prefs.transactionDirty?'Cambios pendientes':'Guardado';
      if(byId('dl-review').open)byId('dl-review').open=false;
      byId('dl-undo').disabled = compare || !Axx.prefs.canUndo;
      byId('dl-redo').disabled = compare || !Axx.prefs.canRedo;
    }

    function redraw() {
      disposeHandles();
      restoreVisualTargets();
      previewAppearance();
      applySurface();
      applySavedComponents();
      renderInspector();
      Axx.liveUiBridge?.syncRecipes?.();
    }

    function rollback() {
      if(scope==='group'){
        Axx.prefs.batch(()=>{for(const path of familyPaths())Axx.prefs.set(path,{});});
        redraw();return;
      }
      if (scope === 'global') {
        let first = true;
        for (const key of ['appearance', 'materials', 'motion', 'radial', 'icons']) {
          if (basePrefs[key] !== undefined) { setPrefs(key, basePrefs[key], first); first = false; }
        }
      } else if (activeSurface) {
        const path = 'surfaces.' + surfaceKey();
        const current = Axx.prefs.get(path) || {};
        if (scope === 'surface') {
          for (const key of ['material','accent','light','opacity','width','height','offsetX','offsetY','motion','radius','fontFamily']) delete current[key];
        } else if (current.components) {
          for (const id of selection.keys()) delete current.components[id];
        }
        setPrefs(path, current);
      }
      redraw();
      status('Selección restaurada. Pulsa Aplicar cambios para guardar.');
    }

    function applyChanges() {
      try {
        const committed = Axx.prefs.commitTransaction?.(transactionId);
        if (!committed) throw new Error('No se pudo confirmar la transacción de preferencias visuales.');
        Axx.appearance?.cancel?.();
        modal.dataset.axxRevision=String(Axx.prefs.revision);
        status('Cambios visuales guardados.');
        options.onClose?.({ applied: true });
        Axx.companion?.toast?.('Cambios aplicados a AXX');
        return true;
      } catch (error) {
        output.scrollIntoView({ block: 'nearest' });
        status(`No se pudieron aplicar los cambios: ${error.message}`);
        return false;
      }
    }

    function applyDefaultSurface() {
      const current = Axx.spacesStudio?.state.open ? 'spaces' : studios.find(studio => !studio.hidden && !studioView.hidden)?.id || Axx.companion.currentFeature;
      const candidates = safeSurfaces();
      const feature = candidates.find((item) => item.id === current) || candidates.find((item) => item.id === 'settings') || candidates[0];
      if (feature) selectSurface(feature);
      else { renderSurfaces(); if (empty) empty.hidden = false; }
    }

    function mode(value){
      modal.dataset.mode=value;
      byId('dl-mode').value=value;
    }
    function bind() {
      mode('simple');
      byId('dl-mode').onchange=e=>{mode(e.target.value);setScope('global');};
      byId('dl-review').ontoggle=e=>{if(e.target.open)reviewOverrides();};
      byId('dl-copy').onclick=()=>{
        const {material,shape,color,light,fontFamily,fontSize,radius,motion}=readComponent();
        clipboard=Object.fromEntries(Object.entries({material,shape,color,light,fontFamily,fontSize,radius,motion}).filter(([,v])=>v!=null));
        byId('dl-paste').hidden=false;
        status('Estilo copiado. Selecciona el destino.');
      };
      byId('dl-paste').onclick=()=>{if(clipboard&&selected){patchComponent(clipboard);renderInspector();}};
      byId('dl-reset-profile').onclick=()=>{
        Axx.prefs.batch(()=>{
          for(const key of ['appearance','materials','motion','groups'])Axx.prefs.set(key,Axx.prefs.DEFAULTS[key]);
          for(const id of Object.keys(Axx.prefs.get('surfaces')))if(id.startsWith('view-'))Axx.prefs.set('surfaces.'+id,{});
        });
        redraw();status('Solo se restableció el borrador visual. Puedes deshacer.');
      };

      modal.querySelectorAll('[data-scope]').forEach((button) => button.addEventListener('click', () => setScope(button.dataset.scope)));
      byId('dl-compare').addEventListener('click', (event) => {
        compare = !compare;
        modal.dataset.compare = compare ? 'before' : 'after';
        controls.inert = compare;
        for (const el of modal.querySelectorAll('.dl-recipe-section,.dl-library-section,#dl-rollback,#dl-apply,#dl-review,#dl-reset-profile,#dl-paste')) el.inert = compare;
        syncHistory();
        event.currentTarget.setAttribute('aria-pressed', String(compare));
        event.currentTarget.textContent = compare ? 'Volver al borrador' : 'Comparar';
        disposeHandles(); restoreVisualTargets();
        previewAppearance(compare ? basePrefs : Axx.prefs.get(), compare ? baseAppearance : (Axx.prefs.get('appearance') || {}));
        applySurface(); applySavedComponents();
        byId('dl-selection-hint').textContent = compare ? 'Comparación · valores guardados' : 'Vista real · acciones pausadas mientras editas';
      });
      for (const action of ['undo', 'redo', 'close']) {
        byId('dl-' + action).innerHTML = Axx.icons.renderSvg('axx:' + action, 18);
      }
      byId('dl-undo').addEventListener('click', () => { Axx.prefs.undo(); redraw(); status('Se deshizo el último cambio visual.'); });
      byId('dl-redo').addEventListener('click', () => { Axx.prefs.redo(); redraw(); status('Se rehizo el cambio visual.'); });
      byId('dl-filter').addEventListener('input', renderSurfaces);
      byId('dl-import').addEventListener('click', () => byId('dl-file').click());
      byId('dl-file').addEventListener('change', async (event) => {
        const file = event.target.files?.[0];
        event.target.value = '';
        if (!file) return;
        const request = ++importRequest;
        try {
          if (file.size > 65536) throw new Error('El archivo supera los 64 KB');
          const raw = await file.text();
          if (closed || compare || request !== importRequest) return;
          Axx.prefs.importConfig(raw);
          redraw();
          status('Preferencias en vista previa. Pulsa Aplicar cambios para guardarlas.');
        } catch (error) { status('Importación rechazada. ' + error.message); }
      });
      byId('dl-rollback').addEventListener('click', rollback);
      byId('dl-close').addEventListener('click', () => {
        if (!Axx.prefs.transactionDirty) { options.onClose?.(); return; }
        if (compare) byId('dl-compare').click();
        status('Hay cambios pendientes. Elige Aplicar cambios o Descartar.');
        output.scrollIntoView({ block: 'nearest' });
        byId('dl-apply').focus({ preventScroll: true });
      });
      byId('dl-cancel').addEventListener('click', () => options.onClose?.());
      byId('dl-apply').addEventListener('click', applyChanges);
      byId('dl-load-lucide').addEventListener('click', async () => {
        try { await Axx.icons.loadPack('lucide'); if (closed || compare) return; await Axx.icons.setPack('lucide', { persist: false }); if (closed) return; setPrefs('icons.pack', 'lucide'); renderInspector(); renderSurfaces(); status('Biblioteca local lista para aplicar.'); }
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
      for (const type of ['beforeinput','drop','paste','cut','submit','dblclick','contextmenu']) {
        panel.addEventListener(type, blockEdit, true);
      }
      root.document.addEventListener('pointermove', onPointerMove, true);
      root.document.addEventListener('pointerdown', onPointerDown, true);
      root.document.addEventListener('click', onClick, true);
      root.document.addEventListener('keydown', onKeyDown, true);
      root.addEventListener('resize', reposition);
      panel.addEventListener('scroll', reposition, true);
      if (panel) {
        panel.classList.add('dl-preview-inert');
        observer = new MutationObserver(() => { if (activeSurface) applySavedComponents(); });
        observer.observe(panel, { childList: true, subtree: true });
      }
    }

    function reposition() { updateOutline(selected); }

    function destroy() {
      closed = true;
      disposeGallery?.();
      if(repaint)cancelAnimationFrame(repaint);
      releasePen();
      releaseSpaces?.(); releaseSpaces = null;
      for (const studio of studios) {
        studio.node.hidden = studio.hidden;
        studioView.classList.toggle(studio.cls, studio.active);
      }
      for (const [key, [value, priority]] of panelLayout) {
        if (value) panel.style.setProperty(key, value, priority);
        else panel.style.removeProperty(key);
      }
      root.removeEventListener('resize', reposition);
      panel.removeEventListener('scroll', reposition, true);
      for (const type of ['beforeinput','drop','paste','cut','submit','dblclick','contextmenu']) {
        panel.removeEventListener(type, blockEdit, true);
      }
      root.document.removeEventListener('pointermove', onPointerMove, true);
      root.document.removeEventListener('pointerdown', onPointerDown, true);
      root.document.removeEventListener('click', onClick, true);
      root.document.removeEventListener('keydown', onKeyDown, true);
      observer?.disconnect();
      const pendingChanges = Boolean(Axx.prefs.hasTransaction);
      disposeHandles();
      if (pendingChanges) cancelEditing();
      else restoreVisualTargets();
      panel?.classList.remove('dl-preview-inert');
      outline.dataset.visible = 'false';
      Axx.designLabPreview = false;
      mounted = null;
      Axx.designLab = null;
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
