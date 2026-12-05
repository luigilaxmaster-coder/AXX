"""Bounded source package for model planning. URLs are citations, never fetched.

Provided facts are evidence claims, not an automatic identity/dimension certificate.
No file paths, credentials, executable instructions or downloaded meshes are loaded.
"""
from __future__ import annotations
import hashlib
import json
from urllib.parse import urlsplit
from backend.presentation_plan import PlanError, _closed, _text


def validate_reference_package(raw):
    _closed(raw, ('sources', 'facts', 'uncertainties'), name='reference_package')
    sources, facts, doubts = raw['sources'], raw['facts'], raw['uncertainties']
    if not isinstance(sources,list) or len(sources)>12 or not isinstance(facts,list) or len(facts)>48 or not isinstance(doubts,list) or len(doubts)>24:
        raise PlanError('Paquete de referencia excede fuentes/hechos/incertidumbres.')
    clean, ids = {'sources': [], 'facts': [], 'uncertainties': []}, set()
    for s in sources:
        _closed(s, ('id','title','kind','license'), ('url',), name='reference source')
        sid=_text(s['id'],'source.id',80)
        if sid in ids or s['kind'] not in ('manufacturer','drawing','datasheet','user_image','user_spec'):
            raise PlanError('Fuente duplicada o de tipo desconocido.')
        ids.add(sid)
        row={k:_text(s[k],'source.'+k,240 if k in ('title','license') else 80) for k in ('id','title','kind','license')}
        if s.get('url'):
            url=_text(s['url'],'source.url',2000);parts=urlsplit(url)
            if parts.scheme!='https' or not parts.hostname or parts.username or parts.password or parts.fragment:
                raise PlanError('La referencia web requiere HTTPS sin credenciales ni fragmento.')
            row['url']=url
        clean['sources'].append(row)
    for f in facts:
        _closed(f, ('text','source_id','basis'), name='reference fact')
        if f['source_id'] not in ids or f['basis'] not in ('observed','documented','inferred','assumed'):
            raise PlanError('Hecho sin fuente o fundamento válido.')
        clean['facts'].append({'text':_text(f['text'],'fact.text',700),'source_id':f['source_id'],'basis':f['basis']})
    clean['uncertainties']=[_text(d,'uncertainty',400) for d in doubts]
    if len(json.dumps(clean,ensure_ascii=False))>16000:
        raise PlanError('Paquete de referencia superior a 16 kB.')
    return clean


def reference_hash(package):
    return hashlib.sha256(json.dumps(package,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
