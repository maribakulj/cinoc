"""O3 : « alignes ... par l'alignement canonique de M1 au niveau du mot (DP
lexicographique) ». canonical_equal suit le chemin RapidFuzz quand ses comptes sont
canoniques, la DP sinon : les deux chemins, de memes comptes, ne jugent pas les
memes jetons justes sur des mots repetes. Recherche d'ecarts."""
import itertools
from cinoc.evaluation._alignment import canonical_equal, _lexicographic_equal, matches_canonical
n = 0; ex = []
for lr in range(1, 5):
    for lh in range(1, 5):
        for ref in itertools.product("ab", repeat=lr):
            for hyp in itertools.product("ab", repeat=lh):
                a, b = canonical_equal(ref, hyp), _lexicographic_equal(ref, hyp)
                if a != b:
                    n += 1
                    if len(ex) < 4: ex.append((ref, hyp, sorted(a), sorted(b)))
print("ecarts chemin RapidFuzz / DP lexicographique :", n)
for e in ex: print("  ref", e[0], "hyp", e[1], "produit", e[2], "DP", e[3])
