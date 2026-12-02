"""Contre-exemple minimal : region_cer depend de l'ordre de declaration des
regions d'hypothese (M8 « invariant par permutation », § 2.4 a « aucun identifiant
n'intervient a l'etape 2 »). Deux regions d'hypothese de meme boite, textes 'b' et
'ab', toutes deux a distance 1 de 'a' : criteres 1-4 a egalite."""
from tests.adversarial.correspondance._correspondance import une_page, observer
ref = une_page([("r", (0, 0, 10, 10), "a")])
for hyps in ([("h1", (0, 0, 10, 10), "b"), ("h2", (0, 0, 10, 10), "ab")],
             [("h2", (0, 0, 10, 10), "ab"), ("h1", (0, 0, 10, 10), "b")]):
    o = observer("region_cer", ref, une_page(hyps))
    print([h[0] for h in hyps], "region_cer errors/len =", o.stat.errors, "/", o.stat.reference_length)
# variante None : une region sans ligne prise pour « distance 0 » (critere 3)
for hyps in ([("h0", (0, 0, 10, 10), None), ("h1", (0, 0, 10, 10), "abd")],):
    ref2 = une_page([("r", (0, 0, 10, 10), "abc")])
    o = observer("region_cer", ref2, une_page(hyps))
    print("None:", [h[0] for h in hyps], "region_cer =", o.stat.errors, "/", o.stat.reference_length,
          "| avec la seule h1 :", observer("region_cer", ref2, une_page(hyps[1:])).stat.errors)
