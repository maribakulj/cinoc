"""Un corpus **déjà rangé** dans un dossier local, lu en place (couche 6).

Le cas le plus courant d'un banc de recherche : des images et leurs vérités
terrain posées côte à côte sur son disque. ``cinoc corpus import`` acquiert un
corpus d'une source (IIIF, Gallica, eScriptorium, HF, ZIP) et le **copie** dans
un dossier neuf ; il n'avait rien pour un dossier qui est déjà le corpus, et
l'utilisateur écrivait son YAML à la main (vécu : 850 lignes d'une campagne, sur
un partage réseau, qu'aucune copie n'aurait dû dupliquer).

:func:`corpus_from_folder` lit le dossier **sans rien y écrire ni copier** :

- une image par radical (:func:`images_by_stem`, l'ordre de ``IMAGE_SUFFIXES``) ;
- sa vérité terrain par la règle du dépôt ZIP et de ``cinoc correct``
  (``truths_beside``) : ``<rad>.gt.txt`` puis ``<rad>.txt``, et la mise en page
  ``<rad>.gt.xml``. Un ALTO ``<rad>.xml`` n'est **pas** une vérité (c'est le plus
  souvent la sortie d'un OCR) ; le ZIP en tire un texte en écrivant un
  ``<rad>.gt.txt`` dérivé, ce qu'une lecture en place s'interdit ;
- une image sans vérité reste un document (le run tourne, sans note) et est
  **nommée** dans le résultat, pour qu'un oubli ne passe pas pour un choix ;
- un CSV facultatif (:func:`read_document_metadata`) donne la **grappe** de chaque
  document (colonne ``cluster``, ou ``ark`` comme pour ``cinoc corpus qc``) et
  ses autres métadonnées (``stratum`` : la strate). Sans grappe, chaque document
  est la sienne : des lignes découpées d'une même page sont alors traitées comme
  indépendantes, et les intervalles sont trop étroits.

Les deux aides sont partagées avec ``qc_corpus`` : une règle, écrite une fois.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from cinoc.app.corpus_upload import GT_SOURCE_KEY, truths_beside
from cinoc.domain.corpus import CorpusSpec
from cinoc.domain.documents import DocumentRef
from cinoc.domain.errors import CinocError
from cinoc.formats.images import IMAGE_SUFFIXES

#: Colonnes du CSV qui donnent la grappe d'un document, dans l'ordre lu.
CLUSTER_COLUMNS = ("cluster", "ark")


class CorpusFolderError(CinocError):
    """Dossier inutilisable en l'état : absent, sans image, métadonnées incohérentes."""


@dataclass(frozen=True)
class FolderCorpus:
    """Le corpus lu, et les documents qui n'ont aucune vérité terrain."""

    corpus: CorpusSpec
    without_truth: tuple[str, ...]


def images_by_stem(files: dict[str, Path]) -> dict[str, Path]:
    """Une image par radical, dans l'ordre de préférence de ``IMAGE_SUFFIXES``."""
    images: dict[str, Path] = {}
    for suffix in IMAGE_SUFFIXES:
        for path in sorted(files.values()):
            if path.suffix.lower() == suffix:
                images.setdefault(path.stem, path)
    return images


def read_document_metadata(
    path: Path, stems: set[str], *, error: type[CinocError] = CorpusFolderError
) -> dict[str, dict[str, str]]:
    """Le CSV de métadonnées, par document ; incohérent ⇒ ``error``.

    Colonne ``document`` obligatoire, une ligne par document au plus, chaque
    document présent dans le dossier. Les autres colonnes sont rendues telles
    quelles (sans espaces de bord) : à l'appelant d'en tirer la grappe.
    """
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None or "document" not in reader.fieldnames:
                raise error(f"{path} : colonne « document » manquante.")
            rows: dict[str, dict[str, str]] = {}
            for row in reader:
                document = (row.pop("document") or "").strip()
                if document in rows:
                    raise error(f"{path} : document « {document} » en double.")
                rows[document] = {
                    k.strip(): (v or "").strip() for k, v in row.items() if k
                }
    except OSError as exc:
        raise error(f"métadonnées illisibles : {path} ({exc}).") from exc
    if unknown := sorted(set(rows) - stems):
        raise error(
            f"{path} : documents sans image dans le dossier : {', '.join(unknown[:5])}"
            + (" …" if len(unknown) > 5 else "")
        )
    return rows


def corpus_from_folder(
    directory: str | Path,
    *,
    name: str | None = None,
    metadata: str | Path | None = None,
) -> FolderCorpus:
    """Le corpus du dossier ``directory``, lu en place (voir le module)."""
    folder = Path(directory)
    if not folder.is_dir():
        raise CorpusFolderError(f"dossier introuvable : {folder}")
    files = {p.name: p.resolve() for p in folder.iterdir() if p.is_file()}
    images = images_by_stem(files)
    if not images:
        raise CorpusFolderError(
            f"aucune image dans {folder} (extensions : {', '.join(IMAGE_SUFFIXES)})."
        )
    rows = (
        read_document_metadata(Path(metadata), set(images))
        if metadata is not None
        else {}
    )
    documents: list[DocumentRef] = []
    without_truth: list[str] = []
    for stem in sorted(images):
        truths, source = truths_beside(stem, files)
        if not truths:
            without_truth.append(stem)
        row = dict(rows.get(stem, {}))
        cluster = next((v for c in CLUSTER_COLUMNS if (v := row.pop(c, ""))), None)
        meta = {k: v for k, v in row.items() if v}
        if source:
            meta[GT_SOURCE_KEY] = source
        documents.append(
            DocumentRef(
                id=stem,
                image_uri=str(images[stem]),
                ground_truths=truths,
                cluster=cluster,
                metadata=meta,
            )
        )
    return FolderCorpus(
        CorpusSpec(name=name or folder.name, documents=tuple(documents)),
        tuple(without_truth),
    )


def corpus_yaml_path(directory: str | Path, output: str | Path | None) -> Path:
    """Où écrire le YAML du dossier : ``<dossier>/corpus.yaml`` par défaut.

    Un YAML se relit **confiné à son dossier** (``validated_path``) : posé hors
    du dossier du corpus et de ses parents, il porterait des chemins qu'aucun
    run ne relirait. Refusé ici, avant d'écrire, plutôt qu'au run.
    """
    folder = Path(directory).resolve()
    cible = Path(output) if output is not None else folder / "corpus.yaml"
    if not folder.is_relative_to(cible.parent.resolve()):
        raise CorpusFolderError(
            f"{cible} : le YAML d'un corpus lu en place va dans son dossier ou un "
            f"dossier parent ({folder}) — ailleurs, ses chemins sortiraient de la "
            "zone qu'un run relit."
        )
    return cible


__all__ = [
    "CLUSTER_COLUMNS",
    "CorpusFolderError",
    "FolderCorpus",
    "corpus_from_folder",
    "corpus_yaml_path",
    "images_by_stem",
    "read_document_metadata",
]
