/* AXX Live UI Bridge — Mounts the 3-Pane Design Lab Master, Quick Recipe Studio,
 * 8-Way Resize Handles, Window Controls, and Live Optical Materiality directly inside AXX.
 */
(function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  if (Axx.liveUiBridge) return;

  // This is an immutable catalog, not another store. Only applyRecipe changes
  // preferences. Keep the twelve original IDs resolvable for imported profiles.
  const FAMILIES = Object.freeze({
    luxury: 'Fancy & Luxury', industrial: 'Futuristic & Industrial',
    expressive: 'Material Expressive', minimal: 'Minimal & Professional'
  });
  const VERSION = 1;
  const FALLBACK = Object.freeze({ surface: 'matte', button: 'solid', motion: 'reduced', iconPack: 'axx' });

  // The groups describe the values in their canonical units. Surface and
  // action finish are independent. Cost describes aesthetics, never a policy.
  function style(family, id, label, finish,
    [theme, background, ink, accent],
    [surface, button, opacity, shadow, illumination, cost],
    [shape, radius, density, spacing],
    [fontFamily, fontScale, iconPack, iconScale, iconWeight, motion]) {
    const scrollbar = density === 'spacious' ? 'auto' : 'thin';
    return Object.freeze({
      schemaVersion: VERSION, family: FAMILIES[family], familyId: family, id, label, finish,
      description: finish + (theme === 'dark' ? ' · Oscuro' : ' · Claro'),
      theme, palette: id, background, ink, accent,
      surface, button, opacity, shadow, illumination, shape, radius, density, spacing,
      fontFamily, fontScale, iconPack, iconScale, iconWeight, motion, scrollbar,
      cost, fallback: FALLBACK, thumbnail: 'assets/presets/v' + VERSION + '/' + id + '.webp'
    });
  }

  const RECIPES = Object.freeze([
    style('luxury', 'obsidian-signature', 'Obsidian Signature', 'Cromo ahumado',
      ['dark','#15161b','#f4f3f8','#c6c9ee'], ['obsidian','optical-glass',96,68,56,'optical'],
      ['squircle','lg','comfortable',1], ['system',1.02,'lucide',1,1.6,'spring']),
    style('luxury', 'aurora-glass', 'Aurora Glass', 'Cristal polar',
      ['dark','#102733','#e9fbff','#8adcf1'], ['optical-glass','crystal',84,48,78,'optical'],
      ['capsule','xl','spacious',1.09], ['rounded',1.04,'axx',1.08,1.75,'gentle']),
    style('luxury', 'royal-amethyst', 'Royal Amethyst', 'Seda violeta',
      ['dark','#2a1b36','#f8eeff','#dbb4fc'], ['smoked-glass','frosted',94,62,59,'glass'],
      ['organic','xl','comfortable',1.08], ['serif',1.06,'lucide',1.03,1.7,'gentle']),
    style('luxury', 'champagne-atelier', 'Champagne Atelier', 'Bronce satinado',
      ['light','#f7ecda','#38291a','#85521e'], ['frosted','metallic',97,27,72,'glass'],
      ['squircle','md','spacious',1.14], ['serif',1.08,'axx',1,1.5,'spring']),
    style('luxury', 'emerald-noir', 'Emerald Noir', 'Esmeralda mineral',
      ['dark','#10241f','#f0fff9','#81d9b1'], ['obsidian','crystal',98,60,49,'optical'],
      ['hexagon','md','comfortable',1.04], ['system',1.01,'lucide',1.05,1.8,'snappy']),
    style('luxury', 'titanium-pearl', 'Titanium Pearl', 'Titanio nacarado',
      ['light','#f3f4f7','#252633','#515972'], ['crystal','titanium',93,24,83,'optical'],
      ['circle','lg','comfortable',1.06], ['system',1.03,'lucide',1.12,1.5,'gentle']),

    style('industrial', 'omox-racing', 'OMOX Racing', 'Grafito y lima',
      ['dark','#1c1e1c','#f2f4e9','#d2f353'], ['matte','titanium',100,24,34,'tonal'],
      ['hexagon','xs','compact',.88], ['rounded',1.01,'axx',1.08,2.55,'snappy']),
    style('industrial', 'carbon-circuit', 'Carbon Circuit', 'Acero cepillado',
      ['dark','#1c2229','#eef5fc','#9cbcd6'], ['metallic','outline',100,18,26,'tonal'],
      ['squircle','sm','compact',.84], ['system',.96,'lucide',.94,1.6,'snappy']),
    style('industrial', 'cobalt-aerospace', 'Cobalt Aerospace', 'Azul cobalto',
      ['dark','#11274c','#eef5ff','#8dc1ff'], ['titanium','solid',98,40,44,'tonal'],
      ['circle','md','compact',.96], ['system',1,'lucide',1.06,2.1,'spring']),
    style('industrial', 'crimson-reactor', 'Crimson Reactor', 'Rubí profundo',
      ['dark','#21191c','#fff2f3','#ff899e'], ['obsidian','metallic',100,58,35,'tonal'],
      ['hexagon','sm','comfortable',.97], ['rounded',1.05,'axx',1.11,2.4,'snappy']),
    style('industrial', 'solar-forge', 'Solar Forge', 'Ámbar fundido',
      ['dark','#2c2119','#fff4e5','#ffb660'], ['metallic','titanium',100,33,58,'tonal'],
      ['squircle','xs','comfortable',1.01], ['system',1.04,'axx',1.05,2.2,'spring']),
    style('industrial', 'ghost-interface', 'Ghost Interface', 'Vidrio de humo',
      ['dark','#262a33','#f1f3f8','#b9c9de'], ['smoked-glass','outline',86,16,20,'glass'],
      ['capsule','md','compact',.91], ['system',.99,'lucide',.96,1.45,'gentle']),

    style('expressive', 'lavender-flow', 'Lavender Flow', 'Lavanda suave',
      ['light','#f3ecff','#322541','#6945a8'], ['frosted','solid',97,29,60,'glass'],
      ['organic','xl','spacious',1.1], ['rounded',1.08,'axx',1.13,2,'spring']),
    style('expressive', 'matcha-studio', 'Matcha Studio', 'Té y arcilla',
      ['light','#edf3df','#243222','#476328'], ['matte','frosted',99,13,35,'glass'],
      ['organic','lg','comfortable',1.08], ['serif',1.06,'lucide',1.12,1.9,'gentle']),
    style('expressive', 'peach-sorbet', 'Peach Sorbet', 'Melocotón claro',
      ['light','#fff0e6','#432721','#a63d2e'], ['solid','solid',100,27,47,'tonal'],
      ['capsule','xl','spacious',1.15], ['rounded',1.09,'lucide',1.1,2.2,'spring']),
    style('expressive', 'blue-horizon', 'Blue Horizon', 'Azul de cielo',
      ['light','#e6f0ff','#132e52','#1a569c'], ['frosted','optical-glass',92,36,75,'optical'],
      ['circle','xl','spacious',1.12], ['system',1.08,'axx',1.16,1.8,'gentle']),
    style('expressive', 'retro-pop', 'Retro Pop', 'Cereza y crema',
      ['light','#fff1c7','#311e4e','#b02055'], ['solid','outline',100,48,17,'flat'],
      ['hexagon','lg','comfortable',1.05], ['rounded',1.1,'axx',1.18,2.65,'snappy']),
    style('expressive', 'arctic-bloom', 'Arctic Bloom', 'Porcelana fría',
      ['light','#ebf7f8','#1f3542','#226272'], ['crystal','frosted',91,19,80,'optical'],
      ['organic','md','spacious',1.13], ['system',1.04,'lucide',1.08,1.7,'gentle']),

    style('minimal', 'pure-mono', 'Pure Mono', 'Blanco y negro',
      ['light','#ffffff','#161616','#191919'], ['solid','outline',100,0,0,'flat'],
      ['squircle','xs','comfortable',1], ['system',1,'lucide',1,1.8,'snappy']),
    style('minimal', 'studio-paper', 'Studio Paper', 'Papel editorial',
      ['light','#faf6ec','#2d2923','#765330'], ['matte','outline',100,9,12,'flat'],
      ['squircle','sm','spacious',1.16], ['serif',1.1,'lucide',.99,1.45,'gentle']),
    style('minimal', 'graphite-pro', 'Graphite Pro', 'Grafito mate',
      ['dark','#202124','#f0f0f4','#c2c6d2'], ['matte','solid',100,12,14,'flat'],
      ['squircle','sm','compact',.87], ['system',.98,'axx',.96,1.85,'snappy']),
    style('minimal', 'nordic-quiet', 'Nordic Quiet', 'Bruma del norte',
      ['light','#f0f3f1','#223137','#3b5e70'], ['matte','solid',100,15,22,'flat'],
      ['capsule','lg','comfortable',1.09], ['rounded',1.04,'lucide',1.02,1.55,'gentle']),
    style('minimal', 'nothing-matrix', 'Nothing Matrix', 'Negro y rojo',
      ['dark','#101010','#fcfcfc','#ff7771'], ['solid','outline',100,0,0,'flat'],
      ['circle','xs','compact',.9], ['system',1.02,'axx',1.1,2.3,'snappy']),
    style('minimal', 'zero-essential', 'Zero Essential', 'Sin animación',
      ['light','#f7f8fa','#17212a','#294668'], ['solid','solid',100,0,0,'flat'],
      ['squircle','md','comfortable',1.02], ['system',1.06,'axx',1.04,2,'reduced'])
  ]);
  function recipe(id, label, finish, theme, palette, surface, button, shape, fontFamily, radius, density, illumination, motion) {
    return {id, label, finish, theme, palette, surface, button, shape, fontFamily, radius, density, illumination, motion};
  }
  const LEGACY_RECIPES = [
    recipe('obsidian-liquid','Grafito','Vidrio humo','dark','indigo','smoked-glass','optical-glass','squircle','system','lg','comfortable',62,'spring'),
    recipe('apple-minimal','Cerámica','Blanco satén','light','graphite','frosted','frosted','capsule','system','xl','comfortable',72,'spring'),
    recipe('visionos-crystal','Mineral','Cristal azul','dark','blue','crystal','crystal','circle','rounded','lg','spacious',84,'gentle'),
    recipe('linen','Lino','Papel cálido','light','sand','matte','outline','squircle','serif','sm','spacious',18,'gentle'),
    recipe('omox-industrial','Taller','Titanio y oro','dark','amber','obsidian','titanium','hexagon','system','xs','compact',48,'snappy'),
    recipe('camellia','Camelia','Porcelana rosa','light','rose','frosted','solid','organic','rounded','xl','spacious',58,'spring'),
    recipe('amethyst-prism','Ciruela','Vidrio violeta','dark','plum','smoked-glass','optical-glass','organic','serif','xl','comfortable',66,'gentle'),
    recipe('glacier','Glaciar','Hielo óptico','light','blue','crystal','optical-glass','circle','system','md','compact',88,'snappy'),
    recipe('abyss','Abisal','Tinta marina','dark','ocean','optical-glass','crystal','capsule','system','md','comfortable',50,'gentle'),
    recipe('clay','Arcilla','Terracota mate','light','coral','matte','solid','hexagon','serif','sm','comfortable',28,'snappy'),
    recipe('performance-focus','Enfoque','Sin animación','dark','graphite','matte','outline','squircle','system','sm','compact',12,'reduced'),
    recipe('lilac','Nube','Lavanda suave','light','lavender','frosted','crystal','capsule','rounded','lg','spacious',74,'gentle'),
  ];

  let labOverlay = null;
  let labPromise = null;
  let labPanelState = null;
  let activeVisualView = '';
  const activeVisualTargets = new Map();

  let paintedRevision = -1;
  const optics = new Map();
  function paintTokens(source) {
    const root = document.documentElement, a = source.appearance || {};
    const material = source.materials || {};
    const number = (value,min,max) => Math.min(max,Math.max(min,Number(value)));
    const token = (name,v) => v == null ? root.style.removeProperty(name) : root.style.setProperty(name,String(v));
    const radii = { xs: 8, sm: 12, md: 16, lg: 24, xl: 32, pill: 40 };
    const styled = a.manual || a.presetId || a.radius !== 'md';
    token('--axx-panel-radius', styled && radii[a.radius] ? radii[a.radius] + 'px' : null);
    const font = Axx.interfaceTheme?.fontFor?.(a.fontFamily);
    if (font) token('--interface-font', font);
    const enabled = a.shapeEdited || a.presetId || material.buttonShape !== 'squircle';
    if (enabled) root.dataset.axxButtonShape = material.buttonShape;
    else delete root.dataset.axxButtonShape;
    if (a.presetId || a.manual) root.dataset.axxFinish = material.buttonMaterial;
    else delete root.dataset.axxFinish;
    // data-axx-scroll identifies scroll containers and reserves a gutter.
    // The document only supplies a preference to the actual scroll areas.
    root.dataset.axxScrollWidth = a.scrollbar || 'thin';
    for (const [key,name,min,max] of [['iconScale','--axx-icon-scale',.7,1.6],['iconWeight','--axx-icon-weight',1,3],
      ['spacing','--axx-spacing',.7,1.5],['shadow','--axx-shadow-percent',0,100]]) {
      token(name,Number.isFinite(a[key]) ? number(a[key],min,max) : null);
    }
    if (Number.isFinite(a.fontScale)) token('--interface-scale',number(a.fontScale,.85,1.4));
    token('--axx-light-intensity',Number.isFinite(a.illumination)?number(a.illumination,0,100)/100:null);
    token('--axx-glass-blur',Number.isFinite(a.illumination)?(10+number(a.illumination,0,100)*.12)+'px':null);
  }

  function refreshAppearance(force = false) {
    if (!Axx.prefs || Axx.prefs.hasTransaction || Axx.designLabPreview) return;
    const revision=Axx.prefs.revision;
    if (!force && paintedRevision === revision) return;
    const source=Axx.prefs.get(), a=source.appearance;
    if (revision || a.presetId) {
      Axx.interfaceTheme?.hydrate?.(a);
      Axx.appearance?.hydrate?.({...a,accent:Axx.interfaceTheme?.accent||a.accent});
    }
    paintTokens(source);
    if (Axx.icons?.getPack?.() !== source.icons.pack)
      void Axx.icons?.setPack?.(source.icons.pack,{persist:false}).catch?.(()=>{});
    Axx.motionStudio?.applyPreset?.(source.motion.preset,{persist:false});
    applyLiveSurfaceMaterial(source.materials.surfaceMaterial,source.materials.buttonShape,Axx.interfaceTheme?.accent);
    applySavedSurfaceStyles(true);
    syncRecipes();
    paintedRevision=revision;
    document.documentElement.dataset.axxRevision=String(revision);
    for (const node of document.querySelectorAll('#view-personalize,#view-settings,#axx-design-lab-modal'))
      node.dataset.axxRevision=String(revision);
  }

  function applyLiveSurfaceMaterial(surfaceMat, buttonShape, accent) {
    const mat = surfaceMat || Axx.prefs?.get?.('materials.surfaceMaterial') || 'smoked-glass';
    const shape = buttonShape || Axx.prefs?.get?.('materials.buttonShape') || 'squircle';
    if (accent && /^#[0-9a-f]{6}$/i.test(accent)) {
      document.documentElement.style.setProperty('--axx-accent', accent);
      document.documentElement.style.setProperty('--accent', accent);
    }
    const light = Number(Axx.prefs?.get?.('appearance.illumination'));
    if (Number.isFinite(light)) document.documentElement.style.setProperty('--axx-light-intensity', String(Math.max(0, Math.min(100, light)) / 100));

    // Apply smoked/optical materiality visually to live AXX panels, dock, notch & cards
    const panels = document.querySelectorAll('#panel, .dock-shell, .reach-tray, #mp-toolbar, #mp-widget, .context-menu');
    panels.forEach((el) => {
      if (el.id === 'panel' && el.querySelector('.axx-code-studio:not([hidden])')) return;
      el.dataset.material = mat;
    });

    // Apply shape to dock / radial icon buttons
    document.querySelectorAll('.dock button, .orbit-tool, .axx-icon-button').forEach((btn) => {
      btn.dataset.shape = shape;
    });

    // Mount real QuickLiquid optics safely on non-scrollable floating pills
    const pills = document.querySelectorAll('.dock-shell, #axx-notch-root .notch-island, #mp-toolbar');
    pills.forEach((pill) => {
      if (pill.hidden || !pill.getClientRects().length) return;
      const old=optics.get(pill);
      if (old) {
        if (old.material!==mat) {
          Axx.materials?.update?.(old.handle,{material:mat});
          old.material=mat;
        }
        return;
      }
      const r = pill.getBoundingClientRect();
      if (r.width >= 32 && r.height >= 24 && Axx.materials?.create) {
        const ownerId='live-'+(pill.id || pill.className.split(' ')[0]);
        const handle=Axx.materials.create({ element:pill, ownerId, material:mat, level:'glass', radius:22 });
        if (handle) optics.set(pill,{handle,material:mat});
      }
    });
  }

  function restoreStoredTarget(element, state) {
      if (state.kind === 'button') Axx.buttonStudio?.disposeButton?.(element);
      else if (state.handle) Axx.materials?.destroy?.(state.handle);
      Axx.graphics?.clearVisualStyle?.(element);
      for (const [name, value] of state.attrs) {
        if (value === null) element.removeAttribute(name);
        else element.setAttribute(name, value);
      }
      if (state.icon) {
        const current = element.querySelector(':scope > svg');
        if (current) current.replaceWith(state.icon);
      }
  }

  function clearStoredSurfaceStyles() {
    for (const [element, state] of activeVisualTargets) {
      restoreStoredTarget(element, state);
    }
    activeVisualTargets.clear();
    activeVisualView = '';
  }

  function applySavedSurfaceStyles(force = false) {
    if (Axx.designLabPreview) return false;
    const companion = Axx.companion;
    const pen = document.getElementById('mp-desktop');
    const current = pen && !pen.hidden ? 'magicpen' : companion?.currentFeature;
    const feature = (Axx.FEATURES || []).find((item) => item.id === current);
    const view = feature?.view ? document.getElementById(`view-${feature.view}`) : null;
    const panel = document.getElementById('panel');
    const hasPanel = Boolean(feature && view && panel);
    const surfaceId = !hasPanel ? '' : 'view-' + (view.querySelector(':scope > .axx-acts-studio:not([hidden])') ? 'acts'
      : view.querySelector(':scope > .axx-code-studio:not([hidden])') ? 'codestudio' : feature.view);
    if (force || surfaceId !== activeVisualView) clearStoredSurfaceStyles();
    activeVisualView = surfaceId;
    for (const [element, state] of activeVisualTargets) {
      if (!element.isConnected) {
        restoreStoredTarget(element, state);
        activeVisualTargets.delete(element);
      }
    }
    const surface = hasPanel ? Axx.prefs?.get?.('surfaces.'+surfaceId) || {} : {};
    const groups = Axx.prefs?.get?.('groups') || {};

    const applyOne = (element, values, ownerId) => {
      if (!element || !values || !Object.keys(values).length) return;
      let state = activeVisualTargets.get(element);
      const signature = JSON.stringify(values);
      if (state?.signature === signature) return;
      if (state) {
        restoreStoredTarget(element, { ...state, icon: state.icon?.cloneNode(true) || null });
      }
      const attrs = new Map(['data-shape', 'data-material', 'data-material-level', 'data-optics', 'data-axx-customized', 'data-axx-personal-material'].map((name) => [name, element.hasAttribute(name) ? element.getAttribute(name) : null]));
      let handle = null, kind = 'material';
      if (element.matches('button,[role="button"]') && (values.shape || values.material)) {
        kind = 'button';
        try { handle = Axx.buttonStudio?.applyButton?.(element, { ownerId, shape: values.shape, material: values.material, level: 'glass' }); } catch (_) {}
      } else if (values.material && Axx.materials?.create) {
        try { handle = Axx.materials.create({ element, ownerId, material: values.material, level: 'glass', radius: Number(values.radius) || 20 }); } catch (_) {}
      }
      Axx.graphics?.applyVisualStyle?.(element, values);
      let icon = null;
      if (values.iconId && element.matches('button,[role="button"]')) {
        const old = element.querySelector(':scope > svg');
        if (old && old.dataset.axxIconId !== values.iconId) {
          icon = old.cloneNode(true);
          const holder = document.createElement('span'); holder.innerHTML = Axx.icons?.renderSvg?.(values.iconId, 20) || '';
          if (holder.firstElementChild) { holder.firstElementChild.dataset.axxIconId = values.iconId; old.replaceWith(holder.firstElementChild); }
        }
      }
      activeVisualTargets.set(element, { attrs, handle, kind, icon, signature });
    };

    const targets=new Map();
    const plan=(element,values)=>targets.set(element,{...targets.get(element),...values});
    const registry=Axx.contextualProfiles;
    if (hasPanel && (Object.keys(groups).length || surface.groups)) {
      const source={groups,surfaces:{[surfaceId]:surface}};
      registry?.visitGroups?.(view,surfaceId,source,plan);
    }
    for (const [id,selector] of [['view-notch','#axx-notch-root'],['view-radial','.dock-shell,.reach-tray'],['view-widgets','#mp-widget,.axx-widget'],['view-spaces','#axx-spaces-studio:not([hidden])']]) {
      const extra=Axx.prefs?.get?.('surfaces.'+id);
      if(!extra && !Object.keys(groups).length)continue;
      for(const host of document.querySelectorAll(selector)) {
        if(extra)plan(host,extra);
        registry?.visitGroups?.(host,id,{groups,surfaces:{[id]:extra}},plan);
        for (const [selector,values] of Object.entries(extra?.components || {})) {
          const element = registry?.componentTarget?.(host,selector);
          if (element) plan(element,values);
        }
      }
    }
    if (hasPanel) {
      const host = feature.id === 'magicpen' ? view.querySelector('#mp-toolbar') : panel;
      const values = registry?.windowStyle?.({ groups, surfaces: { [surfaceId]: surface } }, surfaceId);
      if (host && values && Object.keys(values).length) plan(host, values);
    }
    for (const [selector, values] of Object.entries(surface.components || {})) {
      const element = registry?.componentTarget?.(view, selector);
      if (element) plan(element,values);
    }
    for (const [element,state] of activeVisualTargets) if (!targets.has(element)) {
      restoreStoredTarget(element,state);
      activeVisualTargets.delete(element);
    }
    for(const [el,values] of targets) applyOne(el,values,'axx-component-'+surfaceId+'-'+(el?.id||'custom'));
    return true;
  }

  function getRecipe(id) {
    const current = RECIPES.find(r => r.id === id);
    if (current) return current;
    const legacy = LEGACY_RECIPES.find(r => r.id === id);
    if (!legacy) return null;
    const colors = Axx.interfaceTheme?.presets?.find(p => p.id === legacy.palette)?.[legacy.theme];
    return { ...legacy, legacy: true, accent: colors?.icons, background: colors?.background, ink: colors?.text };
  }

  function appearanceOf(r) {
    const values = { presetId: r.id, palette: r.palette, theme: r.theme, accent: r.accent,
      density: r.density, radius: r.radius, fontFamily: r.fontFamily, illumination: r.illumination };
    if (!r.legacy) {
      for (const key of ['fontScale','shadow','spacing','opacity','iconScale','iconWeight','scrollbar']) values[key] = r[key];
      values.textScale = r.fontScale >= 1.1 ? 'large' : 'normal';  // the selector tells the size the style brings
      values.shapeEdited = true;
    }
    return values;
  }

  function syncRecipes() {
    const prefs = Axx.prefs;
    if (!prefs) return;
    const appearance = prefs.get('appearance');
    const recipe = getRecipe(appearance.presetId);
    const material = prefs.get('materials');
    const matches = recipe && Object.entries(appearanceOf(recipe)).every(([k,v]) => appearance[k] === v) &&
      material.surfaceMaterial === recipe.surface && material.buttonMaterial === recipe.button &&
      material.buttonShape === recipe.shape && prefs.get('motion.preset') === recipe.motion &&
      (recipe.legacy || prefs.get('icons.pack') === recipe.iconPack);
    const current = !recipe ? 'Personalizado' : recipe.label + (matches ? '' : ' · Editado');
    for (const host of document.querySelectorAll('[data-recipe-gallery]')) {
      const filter = host.querySelector('[data-recipe-family]');
      // A saved change in another window must reveal its selected recipe. A
      // manual filter stays put as long as the underlying selection is stable.
      if (filter && host.dataset.recipeGallery !== (recipe?.id || '')) {
        host.dataset.recipeGallery = recipe?.id || '';
        if (recipe?.familyId && filter.value !== 'all' && filter.value !== recipe.familyId) {
          filter.value = recipe.familyId;
          filter.dispatchEvent(new Event('change'));
        }
      }
      const label = host.querySelector('[data-recipe-current]');
      if (label && label.textContent !== current) label.textContent = current;
      for (const b of host.querySelectorAll('[data-live-recipe]')) {
        const pressed = String(b.dataset.liveRecipe === recipe?.id);
        if (b.getAttribute('aria-pressed') !== pressed) b.setAttribute('aria-pressed', pressed);
      }
    }
  }

  function recipeButton(r, compact = false) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = compact ? 'dl-recipe-item' : 'axx-chip';
    b.dataset.liveRecipe = r.id;
    b.dataset.sampleShape = r.shape;
    b.setAttribute('aria-pressed', 'false');
    b.title = r.label + ' · ' + (r.description || r.finish);
    b.setAttribute('aria-label', b.title);
    for (const key of ['accent','background','ink']) b.style.setProperty('--recipe-' + key, r[key]);
    const tile = document.createElement('i');
    tile.className = 'axx-recipe-sample';
    tile.setAttribute('aria-hidden', 'true');
    const name = document.createElement('span');
    name.textContent = r.label;
    b.append(tile, name);
    if (!compact) {
      const finish = document.createElement('small');
      finish.textContent = r.finish;
      b.append(finish);
    }
    return b;
  }

  function mountRecipeGallery(container, onSelect, { compact = false } = {}) {
    const family = document.createElement('select');
    family.dataset.recipeFamily = '';
    family.setAttribute('aria-label', 'Familia de estilos');
    for (const [id, name] of Object.entries(FAMILIES)) family.add(new Option(name, id));
    family.add(new Option('Todos los estilos', 'all'));
    const selected = getRecipe(Axx.prefs?.get('appearance.presetId'));
    if (selected?.familyId) family.value = selected.familyId;
    container.dataset.recipeGallery = selected?.id || '';
    const header = document.createElement('div');
    header.className = 'axx-recipe-filter';
    const current = document.createElement('span');
    current.dataset.recipeCurrent = '';
    current.setAttribute('role','status');
    header.append(family, current);
    const list = document.createElement('div');
    list.className = 'axx-recipe-grid';
    list.setAttribute('role', 'group');
    list.setAttribute('aria-label', 'Estilos de AXX');
    container.replaceChildren(header, list);

    // No decoded assets in hidden views. Each observed tile loads once and
    // keeps its tonal swatch if the versioned WebP is missing.
    function loadThumbnail(tile) {
      const recipe = getRecipe(tile.parentElement?.dataset.liveRecipe);
      if (!recipe?.thumbnail || tile.firstChild) return;
      const img = document.createElement('img');
      img.alt = '';
      img.decoding = 'async';
      img.loading = 'lazy';
      img.onload = () => tile.classList.add('is-loaded');
      img.onerror = () => img.remove();
      img.src = recipe.thumbnail;
      tile.append(img);
    }
    const observer = root.IntersectionObserver && new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting || !list.contains(entry.target)) continue;
        observer.unobserve(entry.target);
        loadThumbnail(entry.target);
      }
    });
    function render() {
      observer?.disconnect();
      const items = RECIPES.filter(r => family.value === 'all' || r.familyId === family.value);
      list.replaceChildren(...items.map(r => {
        const b = recipeButton(r, compact);
        b.setAttribute('aria-pressed', String(container.dataset.recipeGallery === r.id));
        return b;
      }));
      for (const tile of list.querySelectorAll('.axx-recipe-sample')) {
        if (observer) observer.observe(tile);
        else loadThumbnail(tile);
      }
    }
    family.onchange = render;
    list.onclick = event => {
      const button = event.target.closest('[data-live-recipe]');
      if (!button || !list.contains(button)) return;
      const r = getRecipe(button.dataset.liveRecipe);
      if (r) onSelect(r);
    };
    render();
    syncRecipes();
    return () => { observer?.disconnect(); family.onchange = list.onclick = null; };
  }

  function applyRecipe(recipeId) {
    const r = getRecipe(recipeId);
    const prefs = Axx.prefs;
    if (!r?.accent || !prefs || (prefs.hasTransaction && !Axx.designLabPreview)) return false;
    if (Axx.designLabPreview && !prefs.hasTransaction) return false;
    try {
      prefs.batch(() => {
        prefs.set('materials', { ...prefs.get('materials'), surfaceMaterial: r.surface, buttonMaterial: r.button, buttonShape: r.shape });
        const previous = prefs.get('appearance');
        const colors = { ...previous.colors, [r.theme]: { background: r.background, text: r.ink, icons: r.accent } };
        prefs.set('appearance', { ...previous, ...appearanceOf(r), colors, explicitAccent: r.theme });
        prefs.set('motion.preset', r.motion);
        if (r.iconPack) prefs.set('icons.pack', r.iconPack);
      });
    } catch (error) {
      Axx.companion?.toast?.('No se pudo guardar el estilo.');
      return false;
    }
    if (!Axx.designLabPreview) Axx.liveUiBridge.refreshAppearance();
    syncRecipes();
    return true;
  }

  function capturePanelState(panel) {
    const c = Axx.companion;
    return {
      panel,
      focus: document.activeElement,
      parent: panel.parentNode,
      next: panel.nextSibling,
      hidden: panel.hidden,
      className: panel.className,
      dataView: panel.getAttribute('data-view'),
      views: Array.from(panel.querySelectorAll('.panel-view')).map((node) => [node, node.hidden]),
      title: document.getElementById('panel-title')?.textContent,
      kicker: document.getElementById('panel-kicker')?.textContent,
      currentFeature: c?.currentFeature,
      panelName: c?.panelName,
      dock: c?.dock ? { family: c.dock.family, level: c.dock.level, selected: c.dock.selected, category: c.dock.category } : null,
    };
  }

  function restorePanelState() {
    const state = labPanelState;
    if (!state) return;
    const { panel, parent, next } = state;
    Axx.designLab?.destroy?.();
    if (parent?.isConnected) parent.insertBefore(panel, next?.parentNode === parent ? next : null);
    panel.className = state.className;
    panel.hidden = state.hidden;
    if (state.dataView === null) panel.removeAttribute('data-view'); else panel.setAttribute('data-view', state.dataView);
    for (const [view, hidden] of state.views) if (view.isConnected) view.hidden = hidden;
    const title = document.getElementById('panel-title'), kicker = document.getElementById('panel-kicker');
    if (title && state.title !== undefined) title.textContent = state.title;
    if (kicker && state.kicker !== undefined) kicker.textContent = state.kicker;
    const c = Axx.companion;
    if (c) {
      c.currentFeature = state.currentFeature;
      c.panelName = state.panelName;
      if (state.dock && c.dock) Object.assign(c.dock, state.dock);
    }
    panel.classList.remove('dl-preview-inert');
    labPanelState = null;
    document.removeEventListener('keydown', onLabKeyDown, true);
    if (labOverlay?.isConnected) labOverlay.remove();
    labOverlay = null;
    labPromise = null;
    refreshAppearance(true);
    Axx.resident?.schedule?.();
    state.focus?.focus?.({ preventScroll: true });
  }

  async function loadDesignLab() {
    if (labOverlay?.isConnected) { labOverlay.hidden = false; return; }
    const response = await fetch(new URL('design-lab.html', root.location.href));
    if (!response.ok) throw new Error(`No se pudo cargar el Design Lab (${response.status})`);
    const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
    const style = parsed.getElementById('axx-design-lab-styles');
    if (style && !document.getElementById('axx-design-lab-styles')) document.head.append(document.importNode(style, true));
    const template = parsed.querySelector('[data-axx-design-lab-template]');
    if (!template) throw new Error('Plantilla visual de AXX incompleta');
    labOverlay = document.createElement('div');
    labOverlay.id = 'axx-design-lab-modal';
    labOverlay.className = 'axx-lab-overlay';
    labOverlay.setAttribute('role', 'dialog');
    labOverlay.setAttribute('aria-modal', 'true');
    labOverlay.setAttribute('aria-label', 'AXX Design Lab');
    labOverlay.append(document.importNode(template, true));
    document.body.append(labOverlay);
    if (!Axx.designLabModule?.mount) {
      if (!document.querySelector('script[data-axx-design-lab-module]')) {
        const script = document.createElement('script');
        script.src = new URL('scripts/design-lab.js', root.location.href).href;
        script.dataset.axxDesignLabModule = 'true';
        const ready = new Promise((resolve, reject) => { script.onload = resolve; script.onerror = () => reject(new Error('No se pudo cargar el módulo del Design Lab')); });
        document.head.append(script);
        await ready;
      }
    }
    const panel = document.getElementById('panel');
    if (!panel) throw new Error('No existe el panel AXX para previsualizar');
    labPanelState = capturePanelState(panel);
    clearStoredSurfaceStyles();
    Axx.designLabModule.mount(labOverlay, { panel, onClose: restorePanelState });
    document.addEventListener('keydown', onLabKeyDown, true);
    const rail = labOverlay.querySelector('.dl-rail');
    if (rail) rail.scrollTop = rail.scrollLeft = 0;
    labOverlay.querySelector('#dl-mode')?.focus({ preventScroll: true });
    Axx.resident?.schedule?.();
  }

  function onLabKeyDown(event) {
    if (event.key === 'Tab' && labOverlay?.isConnected) {
      const items = Array.from(labOverlay.querySelectorAll('button,input,textarea,select,a[href],[tabindex]'))
        .filter(el => el.tabIndex >= 0 && !el.disabled && !el.closest('[inert]') && el.getClientRects().length);
      if (items.length && (event.shiftKey ? items[0] : items.at(-1)) === document.activeElement) {
        event.preventDefault();
        (event.shiftKey ? items.at(-1) : items[0]).focus();
      }
    }
    if (labOverlay?.isConnected && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
      event.preventDefault(); event.stopImmediatePropagation();
      const apply = labOverlay.querySelector('#dl-apply');
      if (apply && !apply.inert) { document.activeElement?.blur?.(); apply.click(); }
      return;
    }
    if (event.key === 'Escape' && labOverlay?.isConnected) {
      event.preventDefault(); event.stopImmediatePropagation();
      labOverlay.querySelector('#dl-close').click();
    }
  }

  function openDesignLab() {
    if (labPromise) return labPromise;
    if (Axx.spacesStudio?.state.open && Axx.spacesStudio.state.busy) {
      Axx.app?.toast?.('Espera a que termine la operación de Spaces antes de personalizarlo.');
      return Promise.resolve(false);
    }
    labPromise = loadDesignLab().catch((error) => {
      if (labPanelState) restorePanelState();
      else { labOverlay?.remove(); labOverlay = null; }
      labPromise = null;
      console.error('[AXX Design Lab]', error);
      Axx.app?.toast?.(`No se pudo abrir Design Lab: ${error.message}`);
    });
    return labPromise;
  }

  function injectInlineStudioCard() {
    const hosts = [document.getElementById('view-personalize'), document.getElementById('view-settings')].filter(Boolean);
    for (const host of hosts) {
      if (host.querySelector('.axx-live-studio-card')) continue;
      const card = document.createElement('section');
      card.className = 'axx-live-studio-card';
      card.setAttribute('aria-label', 'Personalización visual');
      card.innerHTML =
        '<div class="axx-live-studio-head">' +
          '<div>' +
            '<h3>Estilos de AXX</h3>' +
            '<p>Elige un estilo o pruébalo en Design Lab.</p>' +
          '</div>' +
          '<button type="button" class="axx-chip axx-live-lab-cta">Abrir Design Lab</button>' +
        '</div>' +
        '<div class="axx-live-recipe-row"></div>';

      const section = host.querySelector('[data-p7-section="interface"]');
      (section || host).prepend(card);
      card.querySelector('.axx-live-lab-cta')?.addEventListener('click', openDesignLab);
      const row = card.querySelector('.axx-live-recipe-row');
      mountRecipeGallery(row, recipe => applyRecipe(recipe.id));
    }
  }

  function injectPanelHeaderControls() {
    const head = document.querySelector('#panel .panel-head');
    if (!head || head.querySelector('.axx-panel-lab-btn')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'axx-chip axx-panel-lab-btn';
    btn.title = 'Abrir AXX Design Lab (Ctrl+Alt+D)';
    btn.setAttribute('aria-label', 'Abrir AXX Design Lab');
    btn.textContent = '✦ Design Lab';
    btn.addEventListener('click', (e) => { e.stopPropagation(); openDesignLab(); });

    const maxBtn = document.createElement('button');
    maxBtn.type = 'button';
    maxBtn.className = 'axx-chip axx-panel-max-btn';
    maxBtn.title = 'Maximizar o restaurar panel';
    maxBtn.setAttribute('aria-label', 'Maximizar o restaurar panel');
    maxBtn.textContent = '▢';
    let maximized = false;
    maxBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const panel = document.getElementById('panel');
      if (!panel) return;
      maximized = !maximized;
      panel.classList.toggle('axx-panel-maximized', maximized);
      maxBtn.setAttribute('aria-pressed', String(maximized));
    });

    head.append(btn, maxBtn);
  }

  function injectEightWayResize() {
    const panel = document.getElementById('panel');
    if (!panel || panel.dataset.axxEightWayWired) return;
    panel.dataset.axxEightWayWired = 'true';
    for (const edge of ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw']) {
      const h = document.createElement('div');
      h.className = 'axx-resize-grip';
      h.dataset.edge = edge;
      // Resident Windows owns capture, bounds and the existing per-view layout.
      h.dataset.resizeHandle = edge;
      h.setAttribute('aria-hidden', 'true');
      h.addEventListener('pointerdown', (ev) => {
        if (Axx.resident || Axx.designLabPreview || panel.dataset.windowLocked === 'true') return;
        ev.preventDefault();
        ev.stopPropagation();
        const pid = ev.pointerId;
        const r = panel.getBoundingClientRect();
        const sx = ev.clientX, sy = ev.clientY;
        try { h.setPointerCapture(pid); } catch (_) {}
        const onMove = (m) => {
          if (m.pointerId !== pid) return;
          const dx = m.clientX - sx, dy = m.clientY - sy;
          let left = r.left, top = r.top, w = r.width, ht = r.height;
          if (edge.includes('e')) w = Math.max(300, Math.min(root.innerWidth - 20, r.width + dx));
          if (edge.includes('s')) ht = Math.max(240, Math.min(root.innerHeight - 20, r.height + dy));
          if (edge.includes('w')) { w = Math.max(300, r.width - dx); left = r.right - w; }
          if (edge.includes('n')) { ht = Math.max(240, r.height - dy); top = r.bottom - ht; }
          panel.style.left = Math.round(Math.max(8, left)) + 'px';
          panel.style.top = Math.round(Math.max(8, top)) + 'px';
          panel.style.width = Math.round(w) + 'px';
          panel.style.height = Math.round(ht) + 'px';
          panel.style.maxWidth = 'none';
          panel.style.maxHeight = 'none';
        };
        const onEnd = () => {
          h.removeEventListener('pointermove', onMove);
          h.removeEventListener('pointerup', onEnd);
          h.removeEventListener('pointercancel', onEnd);
          try { h.releasePointerCapture(pid); } catch (_) {}
        };
        h.addEventListener('pointermove', onMove);
        h.addEventListener('pointerup', onEnd);
        h.addEventListener('pointercancel', onEnd);
      });
      panel.appendChild(h);
    }
  }

  function init() {
    if (typeof document === 'undefined') return;
    injectInlineStudioCard();
    injectPanelHeaderControls();
    injectEightWayResize();
    refreshAppearance(true);
    let queued=false;
    Axx.prefs?.subscribe?.((path)=>{
      if (Axx.prefs.hasTransaction || queued || path.startsWith('profiles.')) return;
      queued=true;
      queueMicrotask(()=>{queued=false;refreshAppearance();});
    });
    const companion = Axx.companion;
    if (companion && typeof companion.openFeature === 'function' && !companion.__axxVisualOpenHook) {
      const openFeature = companion.openFeature.bind(companion);
      companion.openFeature = function (...args) {
        const result = openFeature(...args);
        queueMicrotask(() => applySavedSurfaceStyles());
        return result;
      };
      companion.__axxVisualOpenHook = true;
    }
    const panel = document.getElementById('panel');
    if (panel && typeof MutationObserver !== 'undefined') {
      const visualObserver = new MutationObserver(() => applySavedSurfaceStyles());
      visualObserver.observe(panel, { childList: true, subtree: true });
      const pen = document.getElementById('mp-desktop');
      if (pen) visualObserver.observe(pen, { attributes: true, attributeFilter: ['hidden'] });
      for (const studio of panel.querySelectorAll('.axx-code-studio,.axx-acts-studio')) {
        visualObserver.observe(studio, { attributes: true, attributeFilter: ['hidden'], childList: true, subtree: true });
      }
    }
    applySavedSurfaceStyles(true);

    // Axx.prefs owns storage event ordering and readback.

    // Global shortcut Ctrl+Alt+D opens AXX Design Lab anywhere
    document.addEventListener('keydown', (ev) => {
      if (ev.ctrlKey && ev.altKey && ev.key.toLowerCase() === 'd') {
        ev.preventDefault();
        openDesignLab();
      }
    });

    if (typeof MutationObserver !== 'undefined' && document.body) {
      const mo = new MutationObserver((records) => {
        for(const [el,state] of optics) if(!el.isConnected) {
          Axx.materials?.destroy?.(state.handle);optics.delete(el);
        }
        if (!records.some(r=>r.addedNodes.length && r.target.nodeType===1 &&
           (r.target.matches('#panel,#view-settings,#view-personalize,body') || r.target.closest('.panel-header'))))return;
        injectInlineStudioCard();
        injectPanelHeaderControls();
      });
      mo.observe(document.body, { childList: true, subtree: true });
    }
  }

  Axx.liveUiBridge = { refreshAppearance, paintTokens, openDesignLab, applyRecipe, applyLiveSurfaceMaterial, applySavedSurfaceStyles, recipeButton, syncRecipes, mountRecipeGallery, getRecipe, getRecipes: () => RECIPES.slice() };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
  }
})(typeof globalThis !== 'undefined' ? globalThis : window);
