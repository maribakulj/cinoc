"""Intégration · ``archive rescore --spec`` (§ 5, 02/12).

« La spec ne remplace que les vues ; si elle déclare une VT absente de l'archive
(type ou document), la réévaluation est **refusée** avec ce motif, jamais notée
``no_ground_truth`` en silence ; les références de VT publiées sont les références
déclarées (comme les images, ``59fad32``), jamais ``sha256:…``. »
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cinoc.domain.documents import DocumentRef, GroundTruthRef
from cinoc.domain.errors import CinocError
from cinoc.evaluation.result import RunResult
from tests.adversarial.applicabilite_echecs._kit import T
from tests.app.test_archive_image_ref import _sealed

pytestmark = pytest.mark.tranche("integration")


def _references(resultat: RunResult) -> dict[str, list[tuple[str, str]]]:
    """``{document : [(type, référence de VT publiée)]}`` du manifeste."""
    return {
        d.id: [(g.type.value, g.uri) for g in d.ground_truths]
        for d in resultat.manifest.corpus.documents  # type: ignore[union-attr]
    }


def test_archive__les_references_de_verite_terrain_publiees_sont_les_declarees(
    tmp_path: Path,
) -> None:
    """Le run publie, dans son manifeste, la référence **déclarée** de chaque vérité
    terrain (``p1.gt.txt``). Une réévaluation depuis l'archive publie la même — et
    jamais l'empreinte ``sha256:…`` du blob du sac (aujourd'hui : ``sha256:…``)."""
    _, resultat, archive = _sealed(tmp_path)
    reevalue = archive.rescore()
    assert _references(reevalue) == _references(resultat)
    assert not any(
        uri.startswith("sha256:")
        for refs in _references(reevalue).values()
        for _, uri in refs
    )


def test_archive__rescore_avec_une_spec_qui_declare_un_type_de_verite_absent(
    tmp_path: Path,
) -> None:
    """La spec de réévaluation déclare une vérité terrain **de mise en page** pour p1,
    que l'archive (texte seul) n'a pas : la réévaluation est refusée, et le motif
    nomme le type et le document — elle ne note pas ``no_ground_truth`` en
    silence."""
    spec, _, archive = _sealed(tmp_path)
    layout = tmp_path / "p1.gt.layout.json"
    layout.write_text("{}", encoding="utf-8")
    documents = tuple(
        d.model_copy(
            update={
                "ground_truths": (
                    *d.ground_truths,
                    GroundTruthRef(type=T.LAYOUT, uri=str(layout)),
                )
            }
        )
        if d.id == "p1"
        else d
        for d in spec.corpus.documents
    )
    nouvelle = spec.model_copy(
        update={"corpus": spec.corpus.model_copy(update={"documents": documents})}
    )
    with pytest.raises(CinocError, match=r"(?is)(?=.*p1)(?=.*layout)"):
        archive.rescore(spec=nouvelle)


def test_archive__rescore_avec_une_spec_qui_declare_un_document_absent(
    tmp_path: Path,
) -> None:
    """La spec déclare un document (``p3``) que l'archive n'a pas : refus, le motif
    nomme le document (la spec ne remplace que les vues)."""
    spec, _, archive = _sealed(tmp_path)
    image = tmp_path / "p3.png"
    image.write_bytes(b"\x89PNG p3")
    gt = tmp_path / "p3.gt.txt"
    gt.write_text("le texte", encoding="utf-8")
    p3 = DocumentRef(
        id="p3",
        image_uri=str(image),
        ground_truths=(GroundTruthRef(type=T.RAW_TEXT, uri=str(gt)),),
    )
    nouvelle = spec.model_copy(
        update={
            "corpus": spec.corpus.model_copy(
                update={"documents": (*spec.corpus.documents, p3)}
            )
        }
    )
    with pytest.raises(CinocError, match="p3"):
        archive.rescore(spec=nouvelle)


def test_archive__rescore_avec_une_spec_qui_ne_remplace_que_les_vues_temoin(
    tmp_path: Path,
) -> None:
    """Témoin (vert avant et après) : une spec dont le corpus est celui de l'archive
    est acceptée ; la réévaluation note les mêmes documents."""
    spec, resultat, archive = _sealed(tmp_path)
    reevalue = archive.rescore(spec=spec)
    assert sorted({d.document_id for d in reevalue.documents}) == sorted(
        {d.document_id for d in resultat.documents}
    )


def test_archive__rescore_spec_dont_les_verites_terrain_sont_absentes_du_disque(
    tmp_path: Path,
) -> None:
    """Passe de clôture (§ 5) : ``archive rescore --spec`` ne lit que les **vues** de la
    spec. Les vérités terrain qu'elle déclare, par type et par document, sont
    comparées à celles de l'archive ; elles n'ont pas à exister sur disque (c'est
    l'archive qui les porte). Ici, la spec pointe des fichiers absents : la
    réévaluation réussit et note les mêmes documents."""
    spec, resultat, archive = _sealed(tmp_path)
    documents = tuple(
        d.model_copy(
            update={
                "ground_truths": tuple(
                    g.model_copy(update={"uri": str(tmp_path / "absent" / "x.gt.txt")})
                    for g in d.ground_truths
                )
            }
        )
        for d in spec.corpus.documents
    )
    nouvelle = spec.model_copy(
        update={"corpus": spec.corpus.model_copy(update={"documents": documents})}
    )
    reevalue = archive.rescore(spec=nouvelle)
    assert sorted({d.document_id for d in reevalue.documents}) == sorted(
        {d.document_id for d in resultat.documents}
    )


def test_archive__la_cli_rescore_spec_n_exige_pas_les_verites_terrain_sur_disque(
    tmp_path: Path,
) -> None:
    """Même règle par la CLI : ``cinoc archive rescore --spec spec.yaml`` charge la spec
    pour ses **vues** ; ses vérités terrain, absentes du disque, ne la font pas refuser
    au chargement (aujourd'hui : « vérité terrain du document … introuvable »)."""
    import io
    from contextlib import redirect_stderr, redirect_stdout

    import yaml

    from cinoc.interfaces.cli import main

    spec, _, archive = _sealed(tmp_path)
    donnees = spec.model_dump(mode="json")
    for document in donnees["corpus"]["documents"]:
        document["image_uri"] = f"absent/{document['id']}.png"
        for verite in document["ground_truths"]:
            verite["uri"] = f"absent/{document['id']}.gt.txt"
    fichier = tmp_path / "spec_vues.yaml"
    fichier.write_text(yaml.safe_dump(donnees), encoding="utf-8")
    sortie = tmp_path / "reevalue.json"
    erreur = io.StringIO()
    with redirect_stdout(io.StringIO()), redirect_stderr(erreur):
        code = main(
            [
                "archive",
                "rescore",
                str(archive.path),
                "--spec",
                str(fichier),
                "-o",
                str(sortie),
            ]
        )
    assert code == 0, erreur.getvalue()
    assert sortie.is_file()
