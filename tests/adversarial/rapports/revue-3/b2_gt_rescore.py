"""rescore d'un cache : VT déclarée (content_sha256) puis fichier VT modifié."""
import json, tempfile
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne, lancer, SORTIES_1, SORTIES_2, Brique
from tests.adversarial.etape._etape import par_document
base = Path(tempfile.mkdtemp(prefix="b2-"))
camp = monter_campagne(base / "c")
declared = camp.resultat.manifest.corpus  # empreintes lues
docs = []
for d in camp.spec.corpus.documents:
    pub = declared.doc_by_id(d.id)
    docs.append(d.model_copy(update={"image_sha256": pub.image_sha256, "ground_truths": tuple(t.model_copy(update={"content_sha256": pub.gt_for(t.type).content_sha256}) for t in d.ground_truths)}))
spec = camp.spec.model_copy(update={"corpus": camp.spec.corpus.model_copy(update={"documents": tuple(docs)})})
gt = Path(spec.corpus.documents[0].ground_truths[0].uri); gt.write_text("abcdefghiX")  # VT de d1 = sortie de p1
briques = [Brique("ce_moteur_1", par_document(SORTIES_1)), Brique("ce_moteur_2", par_document(SORTIES_2))]
for mode in ("rescore", "resume", "fresh"):
    try:
        r = lancer(spec, briques, cache=camp.cache if mode != "fresh" else base / f"c-{mode}", mode=mode)
        d = json.loads(r.model_dump_json())
        x = next(x for x in d["documents"] if x["document_id"] == "d1" and x["pipeline"] == "p1")["scores"][0]
        o = next(x for x in json.loads(camp.resultat.model_dump_json())["documents"] if x["document_id"] == "d1" and x["pipeline"] == "p1")["scores"][0]
        print(mode, "cer", o["value"], "->", x["value"], "| observation_id identique:", x["observation_id"] == o["observation_id"], "| GT sha publiée = déclarée:", r.manifest.corpus.doc_by_id("d1").gt_for(spec.corpus.documents[0].ground_truths[0].type).content_sha256 == docs[0].ground_truths[0].content_sha256)
    except Exception as e:
        print(mode, "refusé:", type(e).__name__, str(e)[:160])
