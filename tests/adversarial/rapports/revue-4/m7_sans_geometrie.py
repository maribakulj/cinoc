"""§ 2.4 d (3e complement) : aucune region de VT geolocalisable -> metriques de
structure not_applicable. M7 : un layout identique donne un CER nul sous toute vue.
Le produit note region_cer (et les relations) sur une hypothese identique a la VT."""
from tests.adversarial.correspondance._correspondance import une_page, observer
vt = une_page([("r1", None, "abc"), ("r2", None, "de")])
for nom in ("region_cer", "region_detection", "region_ref_overlap", "region_merge_rate", "reading_order_tau", "reading_order_coverage"):
    o = observer(nom, vt, vt)
    print(f"{nom:24s}", None if o is None else o.stat)
