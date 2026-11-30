import re, tempfile, inspect
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne
from cinoc.app.archive import Archive
from cinoc.reports.renderer import default_report_renderer
base = Path(tempfile.mkdtemp(prefix="q1-"))
c = monter_campagne(base / "c")
a = Archive.seal(cache=c.cache, spec=c.spec, result=c.resultat, destination=base / "arch")
r = default_report_renderer()
print([m for m in dir(r) if not m.startswith("_")])
for anchor in (None, a.root_fingerprint):
    res = Archive.open(base / "arch", anchor=anchor).rescore()
    print("archive_verdict:", res.manifest.archive_verdict, "derived:", res.manifest.derived_from[:12])
    for lang in ("fr", "en"):
        html = r.render(res, lang=lang) if "lang" in inspect.signature(r.render).parameters else r.render(res)
        for k in ("Dérivé de l’archive", "Derived from archive", "intégrité seulement", "integrity only", "authenticité confirmée", "authenticity confirmed", "Protocole (empreinte)", "Protocol (fingerprint)", "Corpus (identit"):
            if k in html: print("  ", lang, "contient:", k)
