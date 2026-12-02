"""Un id cite deux fois dans le reading_order de la VT (PAGE mal forme, ou un
membre d'un groupe repete) : la VT ordonne (a,b) ET (b,a) ; une hypothese
identique n'a pas un tau nul."""
from cinoc.domain.layout import LayoutPage, CanonicalLayout, OrderGroup
from tests.adversarial.correspondance._correspondance import region, observer
a, b = region("a", (0, 0, 100, 10), "A"), region("b", (0, 20, 100, 30), "B")
for ro in (("a", "b", "a"), ("a", OrderGroup(ordered=True, members=("b", "a")))):
    vt = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(a, b), reading_order=ro),))
    o = observer("reading_order_tau", vt, vt)
    print(ro, "tau VT contre elle-meme :", o.stat.count, "/", o.stat.total)
