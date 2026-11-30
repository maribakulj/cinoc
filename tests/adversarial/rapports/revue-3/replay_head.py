"""Rejeu déterministe : SaknussemmCorrector(producer='rules') sur les reco.layout.json archivés.
usage: replay.py SRC ARCHIVE_ROOT MODE OUT.json [--mod-patch]
MODE: asis (entrée telle qu'archivée) | split (fan-out D-311 : une ligne par ligne de texte)
"""
import sys, json, glob, os, tempfile, collections
src, root, mode, out = sys.argv[1:5]
sys.path.insert(0, src)
from pathlib import Path
from cinoc.adapters.layout.saknussemm_correct import SaknussemmCorrector
from cinoc.domain.artifacts import Artifact, ArtifactType
from cinoc.domain.layout import CanonicalLayout
from cinoc.pipeline.types import RunContext
from cinoc.pipeline.run_control import RunControl

def resplit(reg):
    # le code PORTÉ de la tête : fanout._lignes_reconnues sur le texte de chaque ligne
    import tempfile as _t
    from cinoc.pipeline.fanout import _lignes_reconnues
    lines=[]
    for l in reg.lines:
        if '\n' in l.text or len([p for p in l.text.splitlines() if p.strip()]) != 1:
            f=_t.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='utf-8'); f.write(l.text); f.close()
            art=Artifact(id='x', document_id='d', type=ArtifactType.RAW_TEXT, uri=f.name)
            base=l.id.rsplit('.l',1)[0] if l.id and '.l' in l.id else l.id
            got=_lignes_reconnues({ArtifactType.RAW_TEXT: art}, reg.model_copy(update={'id': base}))
            lines += list(got)
        else: lines.append(l)
    return reg.model_copy(update={'lines':tuple(lines),'regions':tuple(resplit(r) for r in reg.regions)})

res=[]
tmp=tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(out)))
for d in sorted(glob.glob(root+'/*/')):
    f=d+'reco.layout.json'
    if not os.path.exists(f) or not os.path.exists(d+'correction.decisions.json'): continue
    idx=json.load(open(d+'index.json'))
    corr=[s for s in idx['steps'] if s['step']=='correction'][0]
    variant=next(iter(corr['artifacts'].values()))['id'].split(':')[2]
    docid=next(iter(idx['steps'][0]['artifacts'].values()))['document_id']
    raw=json.load(open(f))
    def strip(r):
        if 'regions' in r and r.get('confidence',0) is None: r.pop('confidence')
        for c in r.get('regions',()): strip(c)
    for p_ in raw['pages']:
        for r in p_['regions']: strip(r)
    layout=CanonicalLayout.model_validate(raw)
    if mode=='split':
        layout=layout.model_copy(update={'pages':tuple(p.model_copy(update={'regions':tuple(resplit(r) for r in p.regions)}) for p in layout.pages)})
    lp=os.path.join(tmp,os.path.basename(d.rstrip('/'))+'.json')
    open(lp,'w').write(layout.model_dump_json())
    art=Artifact(id=f'{docid}:x:layout',document_id=docid,type=ArtifactType.LAYOUT,uri=lp)
    ctx=RunContext(document_id=docid,code_version='x',pipeline_name='p',workspace_uri=tmp)
    m=SaknussemmCorrector(label=variant,producer='rules',**({'qe':'heuristic','qe_skip':0.5} if variant=='regles_qe' else {}))
    o=m.execute({ArtifactType.LAYOUT:art},{},ctx,RunControl())
    dec=json.load(open(o.artifacts[ArtifactType.DECISIONS].uri))
    for l in dec['lines']:
        l['_archive']=os.path.basename(d.rstrip('/'))[:8]; l['_variant']=variant
        res.append(l)
json.dump(res,open(out,'w'),ensure_ascii=False)
c=collections.Counter((l['status'],l['reason_code']) for l in res)
print(mode,'lignes',len(res),dict(c))
print({v:collections.Counter(l['status'] for l in res if l['_variant']==v) for v in set(l['_variant'] for l in res)})
print('lignes avec séparateur en entrée:',sum('\n' in l['source_text'] for l in res))
