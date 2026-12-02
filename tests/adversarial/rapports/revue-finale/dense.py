import time, random, sys
from cinoc.domain.layout import CanonicalLayout, LayoutPage, Region, Line, Geometry, BBox
from cinoc.evaluation.context import DocContext
from cinoc.evaluation.metrics.layout import region_detection
n = int(sys.argv[1]); rnd = random.Random(0)
def lay(seed):
    r = random.Random(seed)
    regs = tuple(Region(id=f"r{i}", geometry=Geometry(bbox=BBox(x=r.randint(0,3), y=r.randint(0,3), width=1000+r.randint(0,3), height=1000+r.randint(0,3))), lines=(Line(id=f"l{i}", text="abc"),)) for i in range(n))
    return CanonicalLayout(pages=(LayoutPage(width=2000, height=2000, regions=regs),))
ref, hyp = lay(1), lay(2)
t = time.perf_counter(); o = region_detection.fn(DocContext(document_id="d", reference=ref, hypothesis=hyp)); print(n, o.stat, round(time.perf_counter()-t, 2), "s")
