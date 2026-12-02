"""Bout en bout : VT ALTO avec une region de largeur 0 (non localisee). Le
qualificatif unlocalized_reference est-il porte par le MetricScore de CHACUNE des
metriques de structure (portee du 4e complement) ? et pas par les autres ?"""
import tempfile
from pathlib import Path
from cinoc.formats.alto import parse_alto
from cinoc.formats.alto.layout_map import alto_to_layout
from tests.adversarial.correspondance import _correspondance as C
VT = C.alto([("r1", (0, 0, 100, 50), "un deux"), ("r2", (0, 60, 100, 100), "trois")]).replace(
    b'HPOS="0" VPOS="60" WIDTH="100"', b'HPOS="0" VPOS="60" WIDTH="0"')
lay = alto_to_layout(parse_alto(VT))
brique = C.brique_layout("ce_seg", lambda _a: C.mise_en_page_json(lay), declare=False)
METS = ("region_cer", "region_detection", "region_ref_overlap", "region_merge_rate", "region_split_rate",
        "reading_order_tau", "reading_order_coverage", "line_identity_cer", "line_identity_coverage")
with tempfile.TemporaryDirectory() as d:
    c = C.monter(Path(d), verite=VT, pipeline_=C.chaine_independante(brique), briques=[brique], metriques=METS)
    for m in METS:
        s = c.score(m)
        print(f"{m:24s} appl={s.applicability:18s} value={s.value} qualifiers={s.qualifiers}")
