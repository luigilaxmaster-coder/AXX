"""Installed-renderer surface audit for AXX 0.36.0 (isolated WebView2 over CDP).

Captures real installed screenshots for every visible feature in dark/light,
measures WCAG text contrast over solid backgrounds, detects horizontal overflow
and interactive elements without accessible names. Restores the original view.
"""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('build/presence-0.36.0-surfaces')
OUT.mkdir(parents=True, exist_ok=True)

JS_AUDIT = r"""
({feature, theme}) => {
  const root = document.querySelector('#view-' + feature.view);
  if (!root) return {missing: true};
  const rgb = s => { const a=(s.match(/[\d.]+/g)||[]).map(Number); return a.length>=3?[...a.slice(0,3).map(v=>s.startsWith('color(srgb')?v*255:v),a[3]??1]:[0,0,0,0]; };
  const blend = (a,b) => a.slice(0,3).map((x,i)=>x*a[3]+b[i]*(1-a[3]));
  const lum = c => c.slice(0,3).map(x=>{x/=255;return x<=.04045?x/12.92:((x+.055)/1.055)**2.4}).reduce((s,x,i)=>s+x*[.2126,.7152,.0722][i],0);
  const failures=[], gradients=[]; let checked=0;
  const walk=document.createTreeWalker(root,NodeFilter.SHOW_TEXT); let n;
  while(n=walk.nextNode()){
    const e=n.parentElement, s=getComputedStyle(e);
    if(!n.textContent.trim()||!e.getClientRects().length||e.closest('[hidden],button:disabled,input:disabled,option,svg,style,script')||parseFloat(s.fontSize)<8||s.visibility!=='visible') continue;
    const chain=[]; for(let a=e;a;a=a.parentElement) chain.unshift(a);
    let bg=(theme==='dark'?[8,11,17]:[255,255,255]), opacity=1, gradient=false;
    for(const a of chain){const st=getComputedStyle(a); bg=blend(rgb(st.backgroundColor),bg); opacity*=Number(st.opacity); if(st.backgroundImage!=='none') gradient=true;}
    if(opacity===0) continue;
    if(gradient){ gradients.push((e.className||e.id||e.tagName).toString().slice(0,60)); continue; }
    const fg=blend(rgb(s.color),bg);
    const r=rgb(s.color), alpha=r[3]===undefined?1:r[3];
    const l1=lum(fg), l2=lum(bg); const ratio=(Math.max(l1,l2)+.05)/(Math.min(l1,l2)+.05);
    const need=(parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.66&&parseInt(s.fontWeight)>=700))?3:4.5;
    checked++;
    if(ratio<need) failures.push({text:n.textContent.trim().slice(0,42), selector:(e.id?'#'+e.id:'')+'.'+(e.className||e.tagName).toString().replace(/\s+/g,'.').slice(0,50), ratio:Math.round(ratio*100)/100, need});
  }
  const missingNames=[]; const interactive=root.querySelectorAll('button,a,[role="button"],input,select,textarea,[tabindex]');
  for(const el of interactive){
    if(!el.getClientRects().length||el.closest('[hidden]')) continue;
    const cs=getComputedStyle(el); if(cs.visibility==='hidden'||cs.display==='none'||Number(cs.opacity)===0) continue;
    if(el.type==='hidden') continue;
    const labels=el.labels?[...el.labels].map(l=>(l.innerText||l.textContent||'').trim()).filter(Boolean):[];
    const name=(el.getAttribute('aria-label')||el.getAttribute('aria-labelledby')||el.getAttribute('title')||el.getAttribute('placeholder')||(labels.length?labels.join(' '):'')||el.innerText||el.textContent||'').trim();
    if(!name) missingNames.push((el.id?'#'+el.id:el.tagName.toLowerCase())+'.'+(el.className||'').toString().slice(0,40));
  }
  const images=[...root.querySelectorAll('img')].map(i=>({src:(i.getAttribute('src')||'').slice(0,80),alt:i.getAttribute('alt')||''}));
  return {theme, id:feature.id, view:feature.view, title:feature.title,
    visible:!root.hidden && root.getClientRects().length>0,
    panelVisible: !document.getElementById('panel')?.hidden,
    overflow: Math.max(0, root.scrollWidth - root.clientWidth),
    checked_text_nodes: checked, contrast_failures: failures.slice(0,12),
    contrast_failure_count: failures.length, gradient_text_nodes: gradients.length,
    interactive_count: interactive.length, missing_accessible_names: [...new Set(missingNames)].slice(0,15),
    unlabeled_images: images.filter(i=>!i.alt).length};
}
"""

with sync_playwright() as pw:
    browser = pw.chromium.connect_over_cdp('http://127.0.0.1:9224')
    page = next(p for ctx in browser.contexts for p in ctx.pages if 'Axx.html' in p.url)
    page.set_default_timeout(12000)
    page.wait_for_function('() => !!window.Axx?.chatWorkspace?.ready', timeout=90000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    original = page.evaluate("() => ({theme: Axx.interfaceTheme?.value || document.body.dataset.uiTheme || 'dark', view: Axx.companion?.dock?.selected || '', chat: Axx.chatWorkspace?.active?.id || ''})")
    features = page.evaluate("""() => {
      const seen = new Set();
      return Axx.FEATURES.filter(f => f?.id && f.view && !['focusNow','tour','reach'].includes(f.id) && !seen.has(f.view) && seen.add(f.view))
        .map(({id, view, title}) => ({id, view, title}));
    }""")
    rows = []
    try:
        for theme in ('dark', 'light'):
            page.evaluate("t => Axx.interfaceTheme.apply(t)", theme)
            page.wait_for_timeout(250)
            for feature in features:
                try:
                    page.evaluate("id => Axx.companion.openFeature(id)", feature['id'])
                    try:
                        page.wait_for_function("v => { const e=document.getElementById('view-'+v); return !!e && !e.hidden && e.getClientRects().length>0; }", arg=feature['view'], timeout=4000)
                    except Exception:
                        page.evaluate("v => { const p=document.getElementById('panel'); if(p) p.hidden=false; Axx.app?.openPanel?.(v); }", feature['view'])
                        page.wait_for_timeout(500)
                    page.wait_for_timeout(450)
                    row = page.evaluate(JS_AUDIT, {'feature': feature, 'theme': theme})
                    row['error'] = None
                    shot = OUT / f'{theme}-{feature["id"]}.png'
                    try:
                        page.screenshot(path=str(shot), animations='disabled')
                        row['screenshot'] = str(shot).replace('\\', '/')
                    except Exception as exc:
                        row['screenshot'] = None
                        row['screenshot_error'] = str(exc)[:160]
                    rows.append(row)
                except Exception as exc:
                    rows.append({**feature, 'theme': theme, 'error': str(exc)[:200], 'visible': False})
        # Design Lab surface (if bridge available)
        design = {'opened': False}
        try:
            opened = page.evaluate("() => { try { Axx.liveUiBridge.openDesignLab(); return true; } catch(e) { return String(e); } }")
            page.wait_for_timeout(900)
            design = page.evaluate("""() => ({labVisible: !!document.querySelector('#dl-controls'), preview: !!document.querySelector('#dl-preview-slot'), bodyClass: document.body.className.slice(0,120), settings: document.querySelectorAll('#dl-controls [data-setting]').length})""")
            design['opened'] = bool(design.get('labVisible'))
            try:
                page.screenshot(path=str(OUT / 'dark-design-lab.png'), animations='disabled')
                design['screenshot'] = str(OUT / 'dark-design-lab.png').replace('\\', '/')
            except Exception as exc:
                design['screenshot_error'] = str(exc)[:160]
        except Exception as exc:
            design['error'] = str(exc)[:200]
    finally:
        try:
            page.evaluate("o => { Axx.interfaceTheme.apply(o.theme); if(o.view) Axx.companion.openFeature(o.view); }", original)
        except Exception:
            pass
    browser.close()

summary = {
    'kind': 'INSTALLED_SURFACE_AUDIT_036',
    'version': '0.36.0',
    'generated_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    'viewport': {'width': 1536, 'height': 816, 'dpr': 1.25},
    'features_unique_views': len(features),
    'captures': len([r for r in rows if r.get('screenshot')]),
    'visible_rows': len([r for r in rows if r.get('visible')]),
    'contrast_failure_rows': len([r for r in rows if r.get('contrast_failure_count')]),
    'contrast_failure_total': sum(r.get('contrast_failure_count') or 0 for r in rows),
    'overflow_rows': [r['id'] + ':' + r['theme'] + ':' + str(r.get('overflow')) for r in rows if (r.get('overflow') or 0) > 2],
    'missing_name_rows': len([r for r in rows if r.get('missing_accessible_names')]),
    'errors': errors,
    'design_lab': design,
    'rows': rows,
}
(OUT / 'SURFACE_AUDIT.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: summary[k] for k in ('captures', 'visible_rows', 'contrast_failure_rows', 'contrast_failure_total', 'overflow_rows', 'missing_name_rows', 'errors')}, ensure_ascii=False)[:1200])
print('design_lab', json.dumps(design, ensure_ascii=False)[:300])
