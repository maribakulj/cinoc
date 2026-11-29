"""B2 — reprise **réelle** d'une archive partiellement rejouée.
Run 1 (ResumeStore) : 4 documents, l'étape déclare ses issues de lignes et un sidecar
à classes. On édite l'archive : d1 perd ``line_outcomes`` dans son index.json (entrée
de format 3 écrite avant le champ, comme S30) ; d2 est supprimée (ré-exécutée) ; d3 :
l'étape échoue au run 2 (unité en échec, retentée et échouée). Run 2 relit l'archive.
Attendu (§ 2.1 f, (b) + réponses 29/11) : pipeline ``not_declared`` partout (aucun
compte ni dans PipelineResult.line_outcomes ni dans decisions ni dans le rapport) ;
unités déclarées gardent leurs comptes par unité ; l'unité en échec ne rend rien
non déclaré à elle seule (contrôle : même run sans l'édition de d1)."""
import dataclasses, json, re, shutil, tempfile
from pathlib import Path
from cinoc.adapters.extension import AdapterStepError
from cinoc.domain.pipeline import PipelineStep
from tests.adversarial.applicabilite_echecs._kit import T, corpus, execute, pipeline, registry_with, spec, text_view
from tests.adversarial.applicabilite_echecs._kit_revue import (BriqueArchiveMixte, LIGNES_DECLAREES, ISSUES_DECLAREES, texte_visible)
from cinoc.reports.renderer import default_report_renderer

@dataclasses.dataclass
class Brique(BriqueArchiveMixte):
    echoue: frozenset = frozenset()
    calls: list = dataclasses.field(default_factory=list)
    def execute(self, inputs, params, context, control):
        self.calls.append(context.document_id)
        if context.document_id in self.echoue:
            raise AdapterStepError("panne")
        return super().execute(inputs, params, context, control)

DOCS = ["d0", "d1", "d2", "d3"]
def brique(echoue=frozenset()):
    return Brique("ce_rep", "le soleil luit", (), par_document={d: LIGNES_DECLAREES for d in DOCS},
                  declare={d: ISSUES_DECLAREES for d in DOCS}, echoue=echoue)
def lancer(tmp, cache, b, analyses):
    ch = pipeline("rep", PipelineStep(id="corr", kind="correction", adapter_name="ce_rep", input_types=(T.IMAGE,), output_types=(T.CORRECTED_TEXT, T.DECISIONS)))
    c = corpus(tmp, {d: "le soleil luit" for d in DOCS})
    return execute(spec(c, [ch], [text_view(candidates=(T.CORRECTED_TEXT,))], analyses=analyses), registry_with(b), resume_dir=cache)
def montre(tag, r):
    d = json.loads(r.model_dump_json())
    dec = [(p["status"], p["n_lines"], p["corrected"]) for a in d["analyses"] if a["payload"]["kind"] == "decisions" for p in a["payload"]["pipelines"]]
    print(f"== {tag}\n  decisions: {dec}\n  PipelineResult.line_outcomes: {[p['line_outcomes'] for p in d['pipelines']]}")
    print(f"  usage: {[(u['document_id'], u['outcome'], (u.get('line_outcomes') or {}).get('corrected')) for u in d['usage']]}")
    t = texte_visible(default_report_renderer().render(r, lang="fr"))
    m = re.search(r"Pipeline Lignes Corrigées.{0,120}", t)
    print("  rapport:", m.group(0) if m else "(pas de section décisions)")

for analyses in (["decisions"], None):
    for editer_d1 in (True, False):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); cache = t / "cache"; (t / "c1").mkdir(); (t / "c2").mkdir()
            lancer(t / "c1", cache, brique(), analyses)
            idx = {}
            for p in cache.rglob("index.json"):
                data = json.loads(p.read_text())
                doc = next(a["document_id"] for s in data["steps"] for a in s["artifacts"].values())
                idx[doc] = p
            if editer_d1:
                data = json.loads(idx["d1"].read_text()); del data["line_outcomes"]; idx["d1"].write_text(json.dumps(data))
            shutil.rmtree(idx["d2"].parent); shutil.rmtree(idx["d3"].parent)
            b2 = brique(echoue=frozenset({"d3"}))
            r = lancer(t / "c2", cache, b2, analyses)
            # même corpus relancé ailleurs : les clés d'unité doivent coïncider ; on vérifie les appels
            print(f"   appels run 2 : {sorted(set(getattr(b2, 'calls', [])) ) if hasattr(b2,'calls') else 'n/a'}")
            montre(f"analyses={analyses} d1 sans line_outcomes={editer_d1} (d2 rejouée, d3 en échec)", r)
