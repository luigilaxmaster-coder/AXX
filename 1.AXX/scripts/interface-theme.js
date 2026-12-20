/* Shared surface skin. Geometry, renderer materials and tool state stay with Axx. */
(function(Axx){
 'use strict';if(!Axx?.isNative()||Axx.interfaceTheme)return;
 const key='axx.interface.theme',valid=new Set(['light','dark']);
 let current='dark';try{const saved=localStorage.getItem(key);if(valid.has(saved))current=saved;}catch{}
 const prefsKey='axx.interface.customization',hex=/^#[0-9a-f]{6}$/i;
 const fonts={system:'"Segoe UI Variable", "Segoe UI", sans-serif',rounded:'"Trebuchet MS", "Segoe UI", sans-serif',serif:'Georgia, serif'};
 const PALETTES=Object.freeze([
  // VERTEX default: neutral Obsidian surfaces with AXX's original accent. Saved palettes are untouched.
  {id:'obsidian',label:'Obsidian',light:{background:'#f3f4f6',text:'#17191d',icons:'#4f5f9b'},dark:{background:'#191b1f',text:'#f3f4f6',icons:'#b0baf0'}},
  {id:'indigo',label:'Índigo',light:{background:'#f2f3f9',text:'#242638',icons:'#4f5f9b'},dark:{background:'#21232e',text:'#eff0f8',icons:'#b0baf0'}},
  {id:'blue',label:'Azul',light:{background:'#eff4f8',text:'#202b34',icons:'#3c6d96'},dark:{background:'#1e2831',text:'#edf3f7',icons:'#a7c8e2'}},
  {id:'sage',label:'Salvia',light:{background:'#f4f6f1',text:'#202722',icons:'#496f55'},dark:{background:'#1d2421',text:'#edf1ee',icons:'#a6c9b1'}},
  {id:'ocean',label:'Océano',light:{background:'#eef4f6',text:'#1d2c32',icons:'#30677d'},dark:{background:'#19262b',text:'#e9f1f3',icons:'#8cc3d0'}},
  {id:'lavender',label:'Lavanda',light:{background:'#f5f1f8',text:'#302637',icons:'#79508b'},dark:{background:'#29232e',text:'#f2edf6',icons:'#d0aee0'}},
  {id:'plum',label:'Ciruela',light:{background:'#f5f0f6',text:'#302735',icons:'#75527d'},dark:{background:'#28212d',text:'#f0eaf2',icons:'#c5a0cf'}},
  {id:'rose',label:'Rosa',light:{background:'#faf0f3',text:'#34262c',icons:'#984664'},dark:{background:'#2b2127',text:'#f4edf0',icons:'#da9bb5'}},
  {id:'coral',label:'Coral',light:{background:'#fbf1ee',text:'#342622',icons:'#a34a3d'},dark:{background:'#2b211f',text:'#f5eeeb',icons:'#e2a394'}},
  {id:'amber',label:'Ámbar',light:{background:'#f7f3e7',text:'#302b1f',icons:'#87631f'},dark:{background:'#29261d',text:'#f1eddf',icons:'#d5bb78'}},
  {id:'sand',label:'Arena',light:{background:'#f6f1e7',text:'#30291f',icons:'#88603a'},dark:{background:'#29231d',text:'#f1eadf',icons:'#d4b27d'}},
  {id:'graphite',label:'Grafito',light:{background:'#f1f2f4',text:'#272b33',icons:'#586477'},dark:{background:'#22252b',text:'#eff1f4',icons:'#b7c3d3'}},
 ]);
 let preferences={};try{const saved=JSON.parse(localStorage.getItem(prefsKey)||'{}');if(saved&&typeof saved==='object'&&!Array.isArray(saved))preferences=saved;}catch{}
 const rgb=c=>[1,3,5].map(i=>parseInt(c.slice(i,i+2),16));
 const mix=(a,b,t)=>'#'+rgb(a).map((v,i)=>Math.round(v*(1-t)+rgb(b)[i]*t).toString(16).padStart(2,'0')).join('');
 const luminance=c=>rgb(c).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4}).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
 const bounded=(key,fallback,min,max)=>Number.isFinite(preferences[key])?Math.max(min,Math.min(max,preferences[key])):fallback;
 let materialRefreshQueued=false,previewAccent=null,previewThemeSnapshot=null,previewColors=null;
 function paletteFor(id,theme){
  const recipe=Axx.liveUiBridge?.getRecipe?.(id);
  if(recipe && recipe.theme===theme && recipe.id===recipe.palette)
   return {[theme]:{text:recipe.ink,background:recipe.background,icons:recipe.accent}};
  return PALETTES.find(p=>p.id===id);
 }
 function colorsFor(theme){
  if(!valid.has(theme))return {};
  const saved=preferences[theme]||{};
  return Object.fromEntries(Object.entries(PALETTES[0][theme]).map(([k,v])=>[k,hex.test(saved[k])?saved[k]:v]));
 }
 function previewPalette(id,theme) {
  const palette=paletteFor(id,theme);
  previewColors=palette && valid.has(theme) ? {theme,colors:palette[theme]} : null;
  customize();
 }
 function commitPalette(id,theme) {
  const palette=paletteFor(id,theme);
  if(!palette || !valid.has(theme))return;
  preferences[theme]={...preferences[theme],...palette[theme]};
  savePreferences();
  refreshMaterials();
 }
 function refreshMaterials(){if(materialRefreshQueued)return;materialRefreshQueued=true;const enqueue=window.requestAnimationFrame?window.requestAnimationFrame.bind(window):(fn)=>window.setTimeout(fn,0);enqueue(()=>{materialRefreshQueued=false;const manager=Axx.materials;if(manager)manager.setLevel(manager.globalLevel);});}
 function customize(){
  const dark=current==='dark',p=previewColors?.theme===current?previewColors.colors:preferences[current]||{},defaults=dark?PALETTES[0].dark:PALETTES[0].light;
  const colors=Object.fromEntries(Object.entries(defaults).map(([k,v])=>[k,hex.test(p[k])?p[k]:v]));
  const body=document.body.style,accent=hex.test(previewAccent)?previewAccent:colors.icons,root=document.documentElement.style;
  for(const token of ['surface','surface-subtle','surface-raised','field','line','ink','secondary','quiet','accent','accent-fill','accent-soft','button','button-hover','danger','warning','success','shadow','scheme'])body.removeProperty('--'+token);
  for(const [k,v] of Object.entries({surface:colors.background,'surface-subtle':dark?mix(colors.background,colors.text,.035):mix(colors.background,'#ffffff',.8),'surface-raised':mix(colors.background,colors.text,.065),field:dark?mix(colors.background,colors.text,.025):mix(colors.background,'#ffffff',.85),line:colors.text+(dark?'20':'18'),ink:colors.text,secondary:mix(colors.text,colors.background,.2),quiet:mix(colors.text,colors.background,.25),'accent-soft':mix(colors.background,accent,.12),button:mix(colors.background,colors.text,dark?.1:.04),'button-hover':mix(colors.background,colors.text,dark?.16:.08),danger:dark?'#efb4ab':'#a5443e',warning:dark?'#e1c784':'#805d18',success:dark?'#9fc7ad':'#376b49',shadow:dark?'0 20px 48px #00000050':'0 18px 46px #20254118',scheme:dark?'dark':'light'}))body.setProperty('--'+k,v);
  let fillMix=dark?.5:.12,fill=mix(accent,dark?colors.background:colors.text,fillMix);
  while((1.05/(luminance(fill)+.05))<4.5&&fillMix<.92){fillMix=Math.min(.92,fillMix+.04);fill=mix(accent,dark?colors.background:colors.text,fillMix);}
  body.setProperty('--accent-fill',fill);root.setProperty('--accent',accent);
  root.setProperty('--interface-font',fonts[preferences.font]||fonts.system);root.setProperty('--interface-scale',preferences.size==='large'?'1.15':'1');
  root.setProperty('--widget-opacity',bounded('opacity',96,40,100)+'%');
  for(const [id,k,fallback,min,max] of [['axx-widget-opacity','opacity',96,40,100],['axx-widget-size','widgetSize',100,75,125],['axx-widget-motion','motion',520,200,800]]){const input=document.getElementById(id);if(input){input.value=bounded(k,fallback,min,max);document.getElementById(id+'-value').textContent=input.value+(k==='motion'?' ms':'%');}}
  for(const k of Object.keys(colors)){const input=document.getElementById('axx-color-'+k);if(input)input.value=colors[k];}
  const font=document.getElementById('axx-interface-font'),size=document.getElementById('axx-interface-size');if(font)font.value=fonts[preferences.font]?preferences.font:'system';if(size)size.value=preferences.size==='large'?'large':'normal';
  const a=luminance(colors.background),b=luminance(colors.text),contrast=(Math.max(a,b)+.05)/(Math.min(a,b)+.05),notice=document.getElementById('axx-theme-contrast');
  const iconLuminance=luminance(colors.icons),iconContrast=(Math.max(a,iconLuminance)+.05)/(Math.min(a,iconLuminance)+.05);
  const activePreset=PALETTES.find(p=>['background','text','icons'].every(k=>colors[k].toLowerCase()===p[current][k].toLowerCase()));
  document.querySelectorAll('.axx-color-presets [data-preset]').forEach(b=>{const preset=PALETTES.find(p=>p.id===b.dataset.preset);if(preset){b.style.setProperty('--palette-bg',preset[current].background);b.style.setProperty('--palette-text',preset[current].text);b.style.setProperty('--palette-accent',preset[current].icons);}b.setAttribute('aria-pressed',String(b.dataset.preset===activePreset?.id));});
  if(notice)notice.textContent=contrast<4.5?'Contraste bajo ('+contrast.toFixed(1)+':1). Cambia el color de texto o fondo para leer mejor.':iconContrast<3?'Los iconos tienen poco contraste ('+iconContrast.toFixed(1)+':1). Elige un color más visible sobre este fondo.':'Paleta guardada para el tema '+(dark?'oscuro':'claro')+'. El acento de los botones conserva texto legible.';
  Axx.liveUiBridge?.syncRecipes?.();
  Axx.resident?.schedule();
 }
 function hydrate(appearance){
  const a=appearance, theme=valid.has(a.theme)?a.theme:current;
  const palette=paletteFor(a.palette,theme);
  if(a.colors)for(const mode of valid)if(a.colors[mode])preferences[mode]={...a.colors[mode]};
  if(palette)preferences[theme]={...preferences[theme],...palette[theme]};
  if((a.explicitAccent===theme || palette) && hex.test(a.accent))preferences[theme]={...preferences[theme],icons:a.accent};
  if(fonts[a.fontFamily])preferences.font=a.fontFamily;
  if(a.textScale)preferences.size=a.textScale;
  if(Number.isFinite(a.opacity))preferences.opacity=a.opacity;
  previewColors=null;previewAccent=null;previewThemeSnapshot=null;
  apply(theme,{persist:false});
  // Compatibility mirrors only. The versioned revision wins at startup.
  try{localStorage.setItem(key,theme);localStorage.setItem(prefsKey,JSON.stringify(preferences));}catch{}
 }
 function publish(){
  const prefs=Axx.prefs;
  if(!prefs||prefs.hasTransaction)return;
  const a=prefs.get('appearance');
  const colors={};
  for(const mode of valid)colors[mode]={...(preferences[mode]||PALETTES[0][mode])};
  const next={...a,theme:current,colors,fontFamily:preferences.font||'system',
   textScale:preferences.size||'normal',opacity:bounded('opacity',96,40,100),
   accent:colors[current].icons||PALETTES[0][current].icons,explicitAccent:current};
  if (next.textScale !== (a.textScale || 'normal')) next.fontScale = next.textScale === 'large' ? 1.15 : 1;
  if(a.theme!==current || a.palette==='custom' || dirtyPalette)next.palette='custom';
  dirtyPalette=false;
  try{prefs.set('appearance',next);}catch{hydrate(a);Axx.companion?.toast?.('No se pudo guardar la apariencia.');}
 }
 let dirtyPalette=false;
 function clearPaletteSelection(){
  dirtyPalette=true;
 }
 function savePreferences(sync=true){if(sync)publish();try{localStorage.setItem(prefsKey,JSON.stringify(preferences));}catch{}customize();}
 function apply(theme,options={}){if(!valid.has(theme))return;current=theme;document.body.dataset.uiTheme=theme;
  customize();
  refreshMaterials();
  if(options.persist!==false){try{localStorage.setItem(key,theme);}catch{}if(Axx.prefs&&Axx.prefs.get('appearance.theme')!==theme)publish();}
  document.querySelectorAll('[data-axx-theme]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.axxTheme===theme)));
  document.querySelectorAll('.axx-theme-toggle').forEach(b=>{b.setAttribute('aria-label',theme==='light'?'Activar modo oscuro':'Activar modo claro');b.title=b.getAttribute('aria-label');b.setAttribute('aria-pressed',String(theme==='dark'));});
 }
 function previewAppearance(theme,accent){if(!previewThemeSnapshot)previewThemeSnapshot={theme:current};if(valid.has(theme))apply(theme,{persist:false});previewAccent=hex.test(accent||'')?accent:null;customize();}
 function cancelAppearancePreview(){if(!previewThemeSnapshot)return;const theme=previewThemeSnapshot.theme;previewColors=null;previewAccent=null;previewThemeSnapshot=null;apply(theme,{persist:false});}
 function commitAppearance(theme,accent){
  if(previewColors?.theme===theme)preferences[theme]={...preferences[theme],...previewColors.colors};
  const saveColors=Boolean(previewColors);
  previewColors=null;
  if(valid.has(theme))apply(theme,{persist:false});if(hex.test(accent||'')){preferences[current]={...(preferences[current]||{}),icons:accent};}previewAccent=null;previewThemeSnapshot=null;if(saveColors||hex.test(accent||''))savePreferences(false);else customize();}
 const icon='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" stroke="none"/></svg>';
 function toggle(){const b=document.createElement('button');b.type='button';b.className='axx-theme-toggle';b.innerHTML=icon;b.onclick=()=>apply(current==='light'?'dark':'light');return b;}
 const chat=document.querySelector('.chat20-head-actions');chat?.prepend(toggle());
 const head=document.querySelector('#panel .flow-detail-nav>div');if(head){const b=toggle();b.classList.add('axx-theme-global');head.prepend(b);}
 const card=document.createElement('section');card.id='axx-interface-theme';card.className='setup-card';card.innerHTML='<div class="axx-theme-copy"><strong>Apariencia de la interfaz</strong><p>Elige cómo se ven las ventanas y herramientas.</p></div><div class="axx-theme-choices" role="group" aria-label="Tema de la interfaz"><button type="button" data-axx-theme="light"><span class="axx-theme-sample light" aria-hidden="true"></span>Claro</button><button type="button" data-axx-theme="dark"><span class="axx-theme-sample dark" aria-hidden="true"></span>Oscuro</button></div>';
 card.querySelectorAll('button').forEach(b=>b.onclick=()=>apply(b.dataset.axxTheme));document.getElementById('view-settings')?.prepend(card);
 const editor=document.createElement('div');editor.className='axx-theme-editor';editor.innerHTML='<label>Fondo<input id="axx-color-background" type="color"></label><label>Texto<input id="axx-color-text" type="color"></label><label>Color de iconos y acentos<input id="axx-color-icons" type="color"></label><label>Tipografía<select id="axx-interface-font"><option value="system">Sistema</option><option value="rounded">Redondeada</option><option value="serif">Clásica</option></select></label><label>Tamaño<select id="axx-interface-size"><option value="normal">Normal</option><option value="large">Amplio</option></select></label><span class="axx-palette-label">Elige una paleta completa o cambia cada color de este tema.</span><div class="axx-color-presets" role="group" aria-label="Paletas de color para tema claro y oscuro"></div><button id="axx-theme-reset" type="button">Restablecer este tema</button><p id="axx-theme-contrast" role="status" aria-live="polite"></p>';card.append(editor);
 const widgets=document.createElement('fieldset');widgets.className='axx-widget-editor';widgets.innerHTML='<legend>Widgets y acciones rápidas</legend><p>Comparten los colores y la tipografía de esta interfaz.</p><label>Opacidad <output id="axx-widget-opacity-value"></output><input id="axx-widget-opacity" type="range" min="40" max="100" step="1"></label><label>Tamaño de respuesta <output id="axx-widget-size-value"></output><input id="axx-widget-size" type="range" min="75" max="125" step="5"></label><label>Duración de transición <output id="axx-widget-motion-value"></output><input id="axx-widget-motion" type="range" min="200" max="800" step="20"></label><button id="axx-widgets-reset" type="button">Restablecer widgets</button>';editor.append(widgets);
 for(const [id,k] of [['axx-widget-opacity','opacity'],['axx-widget-size','widgetSize'],['axx-widget-motion','motion']])document.getElementById(id).oninput=e=>{preferences[k]=Number(e.target.value);savePreferences();};
 document.getElementById('axx-widgets-reset').onclick=()=>{for(const k of ['opacity','widgetSize','motion'])delete preferences[k];savePreferences();};
 for(const k of ['background','text','icons'])document.getElementById('axx-color-'+k).oninput=e=>{clearPaletteSelection();preferences[current]={...preferences[current],[k]:e.target.value};savePreferences();refreshMaterials();};
 for(const [id,k] of [['axx-interface-font','font'],['axx-interface-size','size']])document.getElementById(id).onchange=e=>{preferences[k]=e.target.value;savePreferences();};
 for(const palette of PALETTES){const b=document.createElement('button');b.type='button';b.className='axx-palette-preset';b.dataset.preset=palette.id;b.setAttribute('aria-label','Usar paleta '+palette.label+' en temas claro y oscuro');b.title=palette.label;b.innerHTML='<span class="axx-palette-swatch" aria-hidden="true"><i></i><i></i><i></i></span><span class="axx-palette-name"></span>';b.querySelector('.axx-palette-name').textContent=palette.label;b.style.setProperty('--palette-bg',palette.light.background);b.style.setProperty('--palette-text',palette.light.text);b.style.setProperty('--palette-accent',palette.light.icons);b.onclick=()=>{clearPaletteSelection();preferences.light={...(preferences.light||{}),...palette.light};preferences.dark={...(preferences.dark||{}),...palette.dark};savePreferences();refreshMaterials();};editor.querySelector('.axx-color-presets').append(b);}
 document.getElementById('axx-theme-reset').onclick=()=>{clearPaletteSelection();delete preferences[current];delete preferences.font;delete preferences.size;savePreferences();};
 window.addEventListener('storage',e=>{if(e.key===key&&!Axx.prefs?.revision&&valid.has(e.newValue))apply(e.newValue,{persist:false});});
 Axx.interfaceTheme={colorsFor,fontFor:id=>Object.hasOwn(fonts,id)?fonts[id]:null,hydrate,apply,previewPalette,commitPalette,presets:PALETTES,previewAppearance,cancelAppearancePreview,commitAppearance,get value(){return current;},get accent(){return previewAccent||preferences[current]?.icons||PALETTES[0][current].icons;},get widgetScale(){return bounded('widgetSize',100,75,125)/100;},get motionDuration(){return bounded('motion',520,200,800);}};apply(current,{persist:false});
 const help=document.querySelector('#view-help .help-copy');if(help){for(const p of help.children)if(p.textContent.startsWith('Datos:'))p.innerHTML='<strong>Datos:</strong> los chats, borradores y contexto de grupo se guardan localmente hasta 90 días. Las notas y demás herramientas conservan su almacenamiento habitual. Exporta las conversaciones que quieras guardar fuera de Axx.';}
})(window.Axx);
