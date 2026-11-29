"""Point 3 : partage d'un record entre deux pipelines (même étape, même document,
mêmes entrées). Contre-exemples :
 (a) moteur non déterministe partagé : en `fresh` (mode des jobs web), le second
     pipeline écrase le record du premier ; l'archive ne contient plus ce que le
     premier a noté -> `rescore` le note sur la lecture du second (écart muet),
     ou échoue « archive incomplète » quand l'aval diffère ;
 (b) même chose en `resume` à cache vide ;
 (c) une brique tierce dont la sortie dépend de RunContext.pipeline_name.
"""
from __future__ import annotations
import itertools, sys, tempfile
from pathlib import Path
from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view, per_document
from tests.adversarial.etape._etape import Brique, etape, pipeline, lancer, T

def cas(mode1: str, label: str):
    tmp = Path(tempfile.mkdtemp())
    cnt = itertools.count()
    vlm = Brique("ce_vlm", lambda a: ["le chat", "le chien"][next(cnt) % 2])   # non déterministe
    corr = Brique("ce_corr", lambda a: a.entree(T.RAW_TEXT).decode().upper(), in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
    c = corpus(tmp, {"d1": "le chat"})
    p_a = pipeline("A_vlm_seul", etape("lire", vlm))
    p_b = pipeline("B_vlm_corr", etape("lire", vlm), etape("corr", corr))
    s = spec(c, [p_a, p_b], [text_view("v", target_step="lire")])
    cache = tmp / "cache"
    r1 = lancer(s, [vlm, corr], cache=cache, mode=mode1)
    a1 = per_document(r1, "A_vlm_seul", "d1", view="v").value
    b1 = per_document(r1, "B_vlm_corr", "d1", view="v").value
    r2 = lancer(s, [Brique("ce_vlm", lambda a: 1/0), Brique("ce_corr", lambda a: 1/0, in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)], cache=cache, mode="rescore")
    a2 = per_document(r2, "A_vlm_seul", "d1", view="v").value
    b2 = per_document(r2, "B_vlm_corr", "d1", view="v").value
    print(f"[{label}] run {mode1}: CER A={a1} B={b1} ; rescore : A={a2} B={b2} ; records={len(list((cache/'records').glob('*.json')))}")
    print("   ÉCART MUET" if (a1, b1) != (a2, b2) else "   identique")

cas("fresh", "a")
cas("resume", "b")

# (a') aval différent : rescore échoue
tmp = Path(tempfile.mkdtemp()); cnt = itertools.count()
vlm = Brique("ce_vlm", lambda a: ["le chat", "le chien"][next(cnt) % 2])
corr = Brique("ce_corr", lambda a: a.entree(T.RAW_TEXT).decode().upper(), in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
corr2 = Brique("ce_corr2", lambda a: a.entree(T.RAW_TEXT).decode()[::-1], in_type=T.RAW_TEXT, out_type=T.CORRECTED_TEXT)
c = corpus(tmp, {"d1": "le chat"})
s = spec(c, [pipeline("A", etape("lire", vlm), etape("corr", corr)), pipeline("B", etape("lire", vlm), etape("corr2", corr2))], [text_view("v", candidates=(T.CORRECTED_TEXT,))])
lancer(s, [vlm, corr, corr2], cache=tmp / "cache", mode="fresh")
try:
    lancer(s, [vlm, corr, corr2], cache=tmp / "cache", mode="rescore"); print("[a'] rescore OK")
except Exception as e:
    print("[a'] rescore de l'archive d'un run fresh complet :", type(e).__name__, str(e)[:160])

# (c) brique tierce qui lit RunContext.pipeline_name (champ public de l'API de module)
tmp = Path(tempfile.mkdtemp())
nommeur = Brique("ce_nom", lambda a: f"lu par {a.pipeline}")
c = corpus(tmp, {"d1": "x"})
s = spec(c, [pipeline("P1", etape("lire", nommeur)), pipeline("P2", etape("lire", nommeur))], [text_view("v")])
lancer(s, [nommeur], cache=tmp / "cache", mode="resume")
print("[c] appels du module (pipeline vu) :", [a.pipeline for a in nommeur.appels])
r = lancer(s, [Brique("ce_nom", lambda a: 1/0)], cache=tmp / "cache", mode="rescore")
import json
for rec in (tmp/"cache"/"records").glob("*.json"):
    pass
print("[c] records :", len(list((tmp/"cache"/"records").glob("*.json"))))
