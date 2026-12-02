"""region_cer et reading_order_tau dependent de l'ordre de declaration des regions
(critere 4 departage par indice quand deux boites d'un meme cote sont identiques
et que leurs textes different). Contrat : § 2.4 a « Aucun identifiant n'intervient
a l'etape 2 » ; M8 « invariant par permutation »."""
import itertools, sys
from tests.adversarial.correspondance._correspondance import une_page, observer

REF = [("r1", (0,1,10,11), "a"), ("r2", (0,0,11,10), "a"), ("r3", (0,0,10,11), None),
       ("r4", (0,0,10,10), None), ("r5", (0,0,10,11), None)]
HYP = [("h1", (0,0,10,10), "a"), ("h2", (0,1,10,11), None), ("h3", (0,1,10,11), "ab"),
       ("h4", (0,0,10,10), "ab")]
vals = {}
for pr in itertools.permutations(range(len(REF))):
    ref = une_page([REF[k] for k in pr])
    for ph in itertools.permutations(range(len(HYP))):
        hyp = une_page([HYP[k] for k in ph])
        o = observer("region_cer", ref, hyp)
        vals.setdefault((o.stat.errors, o.stat.reference_length), (pr, ph))
print("valeurs distinctes de region_cer (errors, ref_len) selon l'ordre de declaration :")
for k, v in sorted(vals.items()):
    print(" ", k, "ex. ordre refs", v[0], "hyps", v[1])
