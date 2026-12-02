"""tau depend des identifiants de l'hypothese (renommage, pas permutation) quand deux
regions d'hypothese non ordonnees partagent (y0, x0) : la linearisation N7 les range
par id. Contrat : N7 « (y0, x0), puis id » -- ecart a preciser avec M8 « quels que
soient les ids »."""
from cinoc.domain.layout import LayoutPage, CanonicalLayout
from tests.adversarial.correspondance._correspondance import region, observer
ref = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(
    region("a", (0, 0, 10, 10), "A"), region("b", (0, 0, 20, 10), "B")), reading_order=("a", "b")),))
for ida, idb in (("x", "y"), ("y", "x")):
    hyp = CanonicalLayout(pages=(LayoutPage(width=100, height=100, regions=(
        region(ida, (0, 0, 10, 10), "A"), region(idb, (0, 0, 20, 10), "B")), reading_order=()),))
    o = observer("reading_order_tau", ref, hyp)
    print(f"ids hyp (A={ida}, B={idb}) : tau {o.stat.count}/{o.stat.total}")
