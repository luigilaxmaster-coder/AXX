"""Bind rendered defects to model-authored subsystems and protect other parts."""
from __future__ import annotations
import copy
import re
from backend.presentation_plan import PlanError, apply_patch


def repair_groups(plan, reviews, maximum=3):
    objects=plan['scene']['objects'];groups={};owners={}
    for o in objects:
        key=o.get('group') or (o.get('assembly_path') or [o['id']])[0]
        owners[o['id']]=key
        groups.setdefault(key, {'name':key,'ids':[],'defects':[],'priority':0})['ids'].append(o['id'])
    for review in reviews.values():
        for kind, weight in (('critical',3),('findings',1)):
            for defect in review.get(kind, []):
                keys={owners[oid] for oid in re.findall(r'\bo[0-9]{1,3}\b',defect) if oid in owners}
                for key in keys:
                    groups[key]['priority']+=weight
                    if defect not in groups[key]['defects']: groups[key]['defects'].append(defect)
        for d in review.get('defects', []):
            if not isinstance(d, dict) or d.get('status') in ('verified', 'wont_fix'):
                continue
            oid = d.get('object_id')
            if oid in owners:
                key = owners[oid]
                weight = {'critical': 3, 'major': 2, 'minor': 1}.get(d.get('severity'), 1)
                groups[key]['priority'] += weight
                summary = f"{d.get('defect_id','D')}:{oid}: {d.get('observed_evidence','')} -> {d.get('proposed_repair','')}"
                if summary not in groups[key]['defects']:
                    groups[key]['defects'].append(summary)
    return sorted((g for g in groups.values() if g['priority']), key=lambda g:(-g['priority'],g['name']))[:maximum]


def scoped_patch(plan, patch, group):
    """A component repair cannot replace a scene or silently edit another group."""
    owned=set(group['ids']);old_ids={o['id'] for o in plan['scene']['objects']}
    raw=copy.deepcopy(patch)
    if not isinstance(raw,dict) or not isinstance(raw.get('ops'),list):
        raise PlanError('Reparación localizada requiere patch con ops.')
    for op in raw['ops']:
        kind=op.get('op') if isinstance(op,dict) else None
        if kind in ('object.update','object.remove','mesh.orient'):
            if op.get('object_id') not in owned: raise PlanError('La reparación intenta cambiar otro subsistema: '+str(op.get('object_id'))+'. IDs permitidos: '+', '.join(sorted(owned))+'.')
            if 'group' in op and op['group'] != group['name']: raise PlanError('La reparación debe conservar el subsistema de la pieza.')
        elif kind=='object.add':
            obj=op.get('object',{})
            if not isinstance(obj.get('id'),str) or obj.get('id') in old_ids or len(owned)>=len(group['ids'])+8:
                raise PlanError('Alta de pieza duplicada o demasiadas piezas adicionales.')
            obj['group']=group['name'];owned.add(obj.get('id'));old_ids.add(obj.get('id'))
        elif kind=='assembly.transform':
            if not isinstance(op.get('object_ids'),list) or not set(op['object_ids'])<=owned:
                raise PlanError('Transformación fuera del subsistema autorizado. IDs permitidos: '+', '.join(sorted(owned))+'.')
        elif kind=='scene.update':
            if set(op)-{'op','constraints','connections'}: raise PlanError('Reparación localizada no puede cambiar estilo o perfil global.')
            for field in ('constraints','connections'):
                if field not in op: continue
                if not isinstance(op[field],list) or any(c.get('object_id') not in owned for c in op[field]):
                    raise PlanError('Unión/conexión fuera del subsistema autorizado.')
                op[field]=[copy.deepcopy(c) for c in plan['scene'].get(field,[]) if c['object_id'] not in owned]+op[field]
        elif kind=='step.update':
            pass
        else:
            raise PlanError('Operación fuera de la reparación localizada.')
    return apply_patch(plan,raw)
