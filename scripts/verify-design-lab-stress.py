"""Bounded UI soak. Uses a disposable profile, no forced collection or native side effects."""
import argparse
import importlib.util
import json
from pathlib import Path
import statistics
import time

spec = importlib.util.spec_from_file_location("personalization", Path(__file__).with_name("verify-personalization.py"))
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


def exercise(page, port, duration, cycles):
    errors = renderer.load_renderer(page, port)
    cdp = page.context.new_cdp_session(page)
    cdp.send('Performance.enable')
    ev = page.evaluate
    page.set_default_timeout(15000)
    ev("Axx.companion.openFeature('settings')")
    page.wait_for_timeout(2000)
    ev("window.initialAvatar = Axx.app.renderer")
    records = []
    start = time.monotonic()
    out = renderer.OUT / 'stress.json'
    recipes = ev("Axx.liveUiBridge.getRecipes().map(r=>r.id)")

    def sample(step):
        js = {m['name']: m['value'] for m in cdp.send('Performance.getMetrics')['metrics']
              if m['name'] in ('JSHeapUsedSize','JSHeapTotalSize','Nodes','JSEventListeners','Documents','TaskDuration')}
        counts = ev("""()=>({connected:document.querySelectorAll('*').length, live:Axx.materials.stats().live,
        previews:document.querySelectorAll('#dl-preview-slot').length,graphics:Axx.graphics.getTelemetry(),
        avatar:Axx.app.renderer===initialAvatar,revision:Axx.prefs.revision})""")
        records.append(dict(step=step, seconds=round(time.monotonic()-start,2), **js, **counts))
        out.write_text(json.dumps(dict(samples=records,errors=errors,complete=False)),encoding='utf-8')
        assert not counts['previews'] and counts['avatar'] and not errors, (counts, errors[:4])
        print(step, records[-1]['seconds'], js['JSHeapUsedSize'], counts['connected'], counts['live'], flush=True)

    sample(0)
    for i in range(1, cycles+1):
        page.evaluate("id=>{if(!Axx.liveUiBridge.applyRecipe(id)) throw Error(id)}", recipes[(i-1)%len(recipes)])
        ev("Axx.companion.openFeature('personalize')")
        page.wait_for_selector('#view-personalize .p7-tabs')
        ev("Axx.companion.openFeature('settings')")
        ev("Axx.liveUiBridge.openDesignLab()")
        page.wait_for_selector('#dl-preview-slot #view-settings:not([hidden])')
        ev("""()=>{for (const s of ['group','surface','global']) document.querySelector('[data-scope='+s+']').click();
            document.querySelector('#dl-cancel').click()}""")
        page.wait_for_selector('#axx-design-lab-modal',state='detached')
        if i % 10 == 0:
            page.wait_for_timeout(2000)
            sample(i)
    while time.monotonic()-start < duration:
        page.wait_for_timeout(min(30000, max(1, (duration-(time.monotonic()-start))*1000)))
        sample('idle')
    page.wait_for_timeout(2000)
    sample('end')
    heap=[item['JSHeapUsedSize'] for item in records]
    report=dict(samples=records,errors=errors,complete=True,cycles=cycles,seconds=records[-1]['seconds'],
                median=statistics.median(heap),peak=max(heap),p95=statistics.quantiles(heap,n=20)[18])
    out.write_text(json.dumps(report,indent=2),encoding='utf-8')
    return {k:v for k,v in report.items() if k!='samples'}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--seconds',type=int,default=3600)
    parser.add_argument('--cycles',type=int,default=100)
    args=parser.parse_args()
    print(renderer.run_browser(lambda page,port:exercise(page,port,args.seconds,args.cycles)))
