"""Critere 4 departage par l'indice : region_cer change quand on echange deux
regions d'hypothese de boite identique (textes '' et 'b'), alors que l'optimum
lexicographique (criteres 1-4 sur la geometrie) est unique."""
from tests.adversarial.correspondance._correspondance import une_page, observer
ref = une_page([("r0", (0, 0, 10, 11), "b"), ("r1", (0, 0, 10, 10), "a"), ("r2", (0, 0, 11, 10), "")])
for hyps in ([("h0", (0, 0, 10, 10), ""), ("h1", (0, 0, 10, 10), "b")],
             [("h1", (0, 0, 10, 10), "b"), ("h0", (0, 0, 10, 10), "")]):
    o = observer("region_cer", ref, une_page(hyps))
    print([h[0] for h in hyps], "region_cer =", o.stat.errors, "/", o.stat.reference_length)
