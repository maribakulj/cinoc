"""Etiquette NER affichee : « stable d'un pipeline a l'autre pour toute categorie
presente dans la VT ». Les graphies de la VT sont accumulees par pipeline, sur les
seuls documents que ce pipeline a notes : un pipeline qui echoue sur d2 affiche une
autre etiquette pour la meme categorie de la VT."""
from cinoc.evaluation.ner import EntitiesCollector, Entity, EntitySet
d1 = EntitySet("Paris", (Entity("PER", 0, 5),))
d2 = EntitySet("Hugo Victor", (Entity("Per", 0, 4), Entity("Per", 5, 11)))
c = EntitiesCollector()
c.observe_reference(d1); c.observe_reference(d2)   # la VT du corpus, une fois
c.observe("A", d1, d1); c.observe("A", d2, d2)   # A note d1 et d2
c.observe("B", d1, d1)                            # B a echoue sur d2 (aucune observation)
a = c.build("v")
for row in a.payload.pipelines:
    print(row.pipeline, "etiquettes affichees :", [cat.label for cat in row.per_category])
