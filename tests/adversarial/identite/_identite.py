"""Outillage de la tranche 3 (K4, identité calculée ; cache et archive séparés).

Un seul endroit où l'on renomme quand l'implémentation choisit un autre nom que
celui que le contrat laisse libre. Rien ici ne calcule ce que les tests vérifient :
une fonction qui rencontre une API absente lève ``ContratNonImplemente`` (une
``NotImplementedError``) qui nomme l'objet et le paragraphe de ``CONTRATS.md`` ;
le test est collecté, rouge, lisible.

**Ce que le contrat fixe** (§ 2.3) et que les tests lisent par son nom :

- ``StepDefinition`` / ``StepEnvironment`` (couche ``pipeline``) et les champs
  ``StepRecord.definition`` / ``StepRecord.environment`` ;
- ``ProtocolDefinition`` (couche ``evaluation``), ``ProtocolEnvironment``,
  ``CorpusIdentity``, ``ObservationId`` ;
- ``Archive`` (sac BagIt), ``BlobStore``, ``Cache``, ``read_verified`` (couche
  ``app``) ; ``GroundTruthRef.content_sha256``, ``DocumentRef.image_sha256``,
  ``RunManifest.corpus`` ;
- l'étiquette ``resolution_statique`` ; l'empreinte racine (sha256 du
  ``tagmanifest``) ; ``bagit``.

**Ce qu'il ne fixe pas**, centralisé ici (« forme attendue », renommable en un
seul endroit sans toucher aux attendus) : où chaque classe vit dans sa couche
(``localiser`` les trouve par leur définition, sans les importer) ; les verbes de
l'archive (``sceller``, ``ouvrir``) ; où le ``RunResult`` publie l'identité du
protocole, du corpus et de chaque observation (``publie``) ; les noms des
options de CLI.

**Oracles.** ``hashlib`` pour toute empreinte ; ``bagit`` pour l'intégrité d'un
sac ; ``os.stat`` pour les liens ; ``ast`` pour la fermeture des imports ; le
pilote (``_pilote.py``) compare à ce que **son** processus a réellement chargé,
lu dans ``sys.modules`` et ``/proc/self/maps``.
"""

from __future__ import annotations

import ast
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import textwrap
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import cinoc
from tests.adversarial._contrat import ContratNonImplemente
from tests.adversarial.etape._etape import (  # noqa: F401 - réexportés aux tests
    Brique,
    avec_run_id,
    echoue,
    enregistrements,
    etape,
    lancer,
    pipeline,
    registre,
    sha,
    texte,
)

RACINE_CINOC = Path(next(iter(cinoc.__path__))).resolve()
PILOTE = Path(__file__).with_name("_pilote.py")
MARQUE = "@@RESULTAT@@"


# --------------------------------------------------------------------------
# Trouver ce que le contrat nomme, sans l'importer
# --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _definitions() -> dict[str, list[str]]:
    """``{nom : [modules pointés]}`` des classes et fonctions de premier niveau
    de ``cinoc`` — lu à l'AST : trouver un nom n'importe rien."""
    trouvees: dict[str, list[str]] = {}
    for chemin in sorted(RACINE_CINOC.rglob("*.py")):
        arbre = ast.parse(chemin.read_text(encoding="utf-8"), filename=str(chemin))
        relatif = chemin.relative_to(RACINE_CINOC.parent).with_suffix("")
        module = ".".join(relatif.parts).removesuffix(".__init__")
        for noeud in arbre.body:
            if isinstance(noeud, (ast.ClassDef, ast.FunctionDef)):
                trouvees.setdefault(noeud.name, []).append(module)
    return trouvees


def localiser(nom: str) -> list[str]:
    """Les modules de ``cinoc`` qui **définissent** ``nom`` (classe ou fonction)."""
    return list(_definitions().get(nom, []))


def exiger(nom: str, couche: str | None, paragraphe: str) -> Any:
    """L'objet ``nom`` défini dans la couche ``couche`` de ``cinoc`` (ou, sans
    couche, n'importe où), ou ``ContratNonImplemente`` qui nomme le contrat."""
    modules = [
        m for m in localiser(nom) if couche is None or m.startswith(f"cinoc.{couche}")
    ]
    if not modules:
        ou = f"la couche `{couche}`" if couche else "cinoc"
        raise ContratNonImplemente(
            f"`{nom}` n'est défini nulle part dans {ou} (CONTRATS.md {paragraphe})"
        )
    return getattr(importlib.import_module(modules[0]), nom)


def exige_attr(objet: object, attribut: str, paragraphe: str) -> Any:
    if not hasattr(objet, attribut):
        raise ContratNonImplemente(
            f"{type(objet).__name__}.{attribut} absent (CONTRATS.md {paragraphe})"
        )
    return getattr(objet, attribut)


# --------------------------------------------------------------------------
# JSON : feuilles, canonique, recherche
# --------------------------------------------------------------------------


def canon(valeur: object) -> str:
    """Forme canonique d'une valeur JSON ou d'un modèle (comparaison seulement)."""
    if hasattr(valeur, "model_dump"):
        valeur = valeur.model_dump(mode="json")
    return json.dumps(valeur, sort_keys=True, ensure_ascii=False)


def feuilles(valeur: object) -> Iterator[str]:
    """Toutes les chaînes du JSON, **clés comprises** : l'implémentation range
    ses empreintes en valeurs ou en clés, le test ne doit pas en décider."""
    if isinstance(valeur, str):
        yield valeur
    elif isinstance(valeur, Mapping):
        for cle, sous in valeur.items():
            yield str(cle)
            yield from feuilles(sous)
    elif isinstance(valeur, (list, tuple)):
        for sous in valeur:
            yield from feuilles(sous)


def contient_empreinte(valeur: object, empreinte: str) -> bool:
    """``empreinte`` figure dans ``valeur`` : telle quelle, ou dans une chaîne
    qui la contient (``sha256:<hex>``)."""
    return any(empreinte in chaine for chaine in feuilles(valeur))


def sha_fichier(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


# --------------------------------------------------------------------------
# Un paquet de brique tierce, sur disque
# --------------------------------------------------------------------------

_BRIQUE = '''\
from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from cinoc.adapters.extension import (
    Artifact,
    ArtifactType,
    StepOutput,
    compute_content_hash,
    workspace_artifact_path,
)
{imports_pkg}

def charges() -> dict[str, str]:
    """Empreintes (chemin -> sha256) des modules hors stdlib chargés (oracle)."""
    trouves: dict[str, str] = {{}}
    for nom, module in list(sys.modules.items()):
        fichier = getattr(module, "__file__", None)
        if (
            not fichier
            or nom == "__main__"
            or nom.split(".")[0] in sys.stdlib_module_names
        ):
            continue
        chemin = Path(fichier)
        if chemin.is_file():
            trouves[str(chemin)] = hashlib.sha256(chemin.read_bytes()).hexdigest()
    return trouves


def mappees() -> dict[str, str]:
    """Empreintes (chemin -> sha256) des bibliothèques mappées (Linux)."""
    cartes = Path("/proc/self/maps")
    if not cartes.is_file():
        return {{}}
    trouvees: dict[str, str] = {{}}
    for ligne in cartes.read_text(encoding="utf-8").splitlines():
        morceaux = ligne.split(None, 5)
        if len(morceaux) < 6:
            continue
        chemin = Path(morceaux[5].removesuffix(" (deleted)"))
        if re.search(r"\\.so(\\.|$)", chemin.name) and chemin.is_file():
            trouvees[str(chemin)] = hashlib.sha256(chemin.read_bytes()).hexdigest()
    return trouvees


class Brique:
    """Brique tierce : écrit un texte constant ; son comportement (modules
    importés, binaires lancés) vient de ``CE_COMPORTEMENT``, jamais de ses
    réglages — pour que changer ce qu'elle fait ne change pas sa définition
    déclarée."""

    version = "1.0"

    def __init__(self, kwargs: dict[str, object]) -> None:
        self.name = str(kwargs.get("nom", "ce_tierce"))
        self.version = str(kwargs.get("version", "1.0"))
        self._entree = ArtifactType(str(kwargs.get("entree", "image")))
        self._sortie = ArtifactType(str(kwargs.get("sortie", "raw_text")))
        self._texte = str(kwargs.get("texte", "texte"))

    @property
    def input_types(self) -> frozenset[ArtifactType]:
        return frozenset({{self._entree}})

    @property
    def output_types(self) -> frozenset[ArtifactType]:
        return frozenset({{self._sortie}})

    def system_binaries(self) -> dict[str, str]:
        declares: dict[str, str] = {{}}
        for exe in json.loads(os.environ.get("CE_BINAIRES", "[]")):
            fait = subprocess.run([exe, "--version"], capture_output=True, text=True)
            lignes = (fait.stdout or fait.stderr).strip().splitlines()
            declares[exe] = lignes[0] if lignes else "inconnue"
        return declares

    def execute(self, inputs, params, context, control):  # noqa: ANN001, ANN201
        control.raise_if_cancelled()
        comportement = json.loads(os.environ.get("CE_COMPORTEMENT", "{{}}"))
        propre = comportement.get(self.name, {{}})
        for nom in propre.get("importer", []):
            importlib.import_module(nom)
        for exe in propre.get("lancer", []):
            subprocess.run([exe, "--version"], capture_output=True, check=False)
{corps_paresseux}
        chemin = workspace_artifact_path(
            context.workspace_uri, context.document_id, self.name, "txt"
        )
        octets = self._texte.encode("utf-8")
        chemin.write_bytes(octets)
        journal = os.environ.get("CE_JOURNAL")
        if journal:
            with open(journal, "a", encoding="utf-8") as fichier:
                fichier.write(
                    json.dumps(
                        {{
                            "brique": self.name,
                            "document": context.document_id,
                            "charges": charges(),
                            "mappees": mappees(),
                        }}
                    )
                    + "\\n"
                )
        return StepOutput(
            artifacts={{
                self._sortie: Artifact(
                    id=f"{{context.document_id}}:{{self.name}}",
                    document_id=context.document_id,
                    type=self._sortie,
                    uri=str(chemin),
                    content_hash=compute_content_hash(octets),
                )
            }}
        )


def build(kwargs):  # noqa: ANN001, ANN201
    return Brique(dict(kwargs))
'''

_PARESSEUX = """\
        if propre.get("paresseux"):
            import ce_pkg.paresseux  # noqa: F401
"""


def ecrire_paquet(racine: Path, nom: str = "ce_pkg", *, valeur: str = "v1") -> Path:
    """Le paquet tiers ``ce_pkg`` sous ``racine`` : la brique, ``aide`` (import
    direct), ``profond`` (transitif), ``paresseux`` (importé **dans** une
    fonction), ``sous.x`` (sous-paquet) — plus ``ce_autre``, qu'aucun fichier
    n'importe. Rend ``racine`` (à mettre sur ``sys.path``)."""
    assert nom == "ce_pkg"
    paquet = racine / nom
    (paquet / "sous").mkdir(parents=True)
    (paquet / "__init__.py").write_text(
        "from ce_pkg.brique import build  # noqa: F401\n", encoding="utf-8"
    )
    (paquet / "brique.py").write_text(
        _BRIQUE.format(
            imports_pkg="from ce_pkg import aide  # noqa: F401\n",
            corps_paresseux=_PARESSEUX,
        ),
        encoding="utf-8",
    )
    (paquet / "aide.py").write_text(
        "import yaml  # noqa: F401  (distribution tierce : PyYAML)\n"
        "from ce_pkg import profond\nfrom ce_pkg.sous import x\n"
        "VALEUR = profond.VALEUR + x.X\n",
        encoding="utf-8",
    )
    (paquet / "profond.py").write_text(f'VALEUR = "{valeur}"\n', encoding="utf-8")
    (paquet / "paresseux.py").write_text("Y = 1\n", encoding="utf-8")
    (paquet / "sous" / "__init__.py").write_text("", encoding="utf-8")
    (paquet / "sous" / "x.py").write_text('X = "x1"\n', encoding="utf-8")
    autre = racine / "ce_autre"
    autre.mkdir()
    (autre / "__init__.py").write_text("", encoding="utf-8")
    (autre / "z.py").write_text("Z = 1\n", encoding="utf-8")
    return racine


def ecrire_paquet_chemin(racine: Path) -> Path:
    """``ce_chemin`` : un paquet qui **modifie son ``__path__``** à l'exécution et
    charge sa brique depuis le dossier qu'il a ajouté — la résolution statique
    ne peut pas la voir."""
    paquet = racine / "ce_chemin"
    paquet.mkdir(parents=True)
    (paquet / "__init__.py").write_text(
        "import os\n"
        "__path__.append(os.path.join(os.path.dirname(os.path.dirname(__file__)),"
        ' "ce_chemin_ext"))\n'
        "from ce_chemin.brique import build  # noqa: E402, F401\n",
        encoding="utf-8",
    )
    ext = racine / "ce_chemin_ext"
    ext.mkdir()
    (ext / "brique.py").write_text(
        _BRIQUE.format(imports_pkg="", corps_paresseux=""), encoding="utf-8"
    )
    return racine


def ecrire_module_partage(racine: Path, valeur: str = "v1") -> Path:
    """``ce_commun.py`` : un module qu'une brique charge **dynamiquement**
    (``importlib.import_module``) — hors de toute fermeture statique."""
    (racine / "ce_commun.py").write_text(f'VALEUR = "{valeur}"\n', encoding="utf-8")
    return racine / "ce_commun.py"


def ecrire_paquet_dormant(racine: Path, marqueur: Path) -> Path:
    """``ce_dormant`` : un paquet dont l'``__init__`` laisse une trace à chaque
    exécution — pour prouver qu'une résolution par nom ne l'exécute pas."""
    paquet = racine / "ce_dormant"
    paquet.mkdir(parents=True)
    (paquet / "__init__.py").write_text(
        f"open({str(marqueur)!r}, 'a').write('init\\n')\n", encoding="utf-8"
    )
    (paquet / "sub.py").write_text("S = 1\n", encoding="utf-8")
    return racine


def modifier(chemin: Path, ajout: str = "# modifié\n") -> None:
    """Un changement d'octets qui ne change rien au comportement : un commentaire."""
    chemin.write_text(chemin.read_text(encoding="utf-8") + ajout, encoding="utf-8")


# --------------------------------------------------------------------------
# Binaires factices
# --------------------------------------------------------------------------


def faux_binaire(dossier: Path, nom: str, version: str) -> Path:
    """Un exécutable (script ``sh``) dont ``--version`` dit ``<nom> <version>``."""
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / nom
    chemin.write_text(
        f'#!/bin/sh\nif [ "$1" = "--version" ]; then echo "{nom} {version}"; fi\n',
        encoding="utf-8",
    )
    chemin.chmod(0o755)
    return chemin


def faux_binaire_elf(dossier: Path, nom: str = "ce_elf") -> tuple[Path, Path]:
    """Un exécutable natif lié à **sa** bibliothèque ``libce.so`` (même dossier,
    ``RPATH=$ORIGIN``) : ``(exécutable, bibliothèque)``. Le compilateur C du
    système ; sans lui le test échoue en le disant."""
    compilateur = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if compilateur is None:
        raise AssertionError(
            "aucun compilateur C (cc, gcc, clang) : le binaire "
            "lié à une bibliothèque propre ne peut pas être construit"
        )
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "lib.c").write_text(
        'const char *ce_version(void){return "1.0";}\n', encoding="utf-8"
    )
    (dossier / "main.c").write_text(
        "#include <stdio.h>\nconst char *ce_version(void);\n"
        f'int main(int c,char**v){{printf("{nom} %s\\n",ce_version());return 0;}}\n',
        encoding="utf-8",
    )
    bibliotheque = dossier / "libce.so"
    executable = dossier / nom
    subprocess.run(
        [
            compilateur,
            "-shared",
            "-fPIC",
            str(dossier / "lib.c"),
            "-o",
            str(bibliotheque),
        ],
        check=True,
    )
    subprocess.run(
        [
            compilateur,
            str(dossier / "main.c"),
            "-o",
            str(executable),
            f"-L{dossier}",
            "-lce",
            "-Wl,-rpath,$ORIGIN",
        ],
        check=True,
    )
    return executable, bibliotheque


def faux_tesseract(dossier: Path, tessdata: Path, journal: Path | None = None) -> Path:
    """Un ``tesseract`` de script : ``--version``, ``--list-langs`` (qui dit où
    sont les données de langue) et un OCR qui écrit ``page.txt`` et ``page.tsv``.
    Le moteur réel, lui, n'est pas requis ; l'adaptateur du socle est le vrai."""
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / "tesseract"
    chemin.write_text(
        textwrap.dedent(
            f"""\
            #!/bin/sh
            case "$1" in
              --version) echo "tesseract 9.9.9"; exit 0;;
              --list-langs)
                echo 'List of available languages in "{tessdata}/" (1):'
                echo fra
                exit 0;;
            esac
            {f"echo ocr >> '{journal}'" if journal else ":"}
            printf 'texte' > "$2.txt"
            printf 'level\\tpage_num\\tblock_num\\tpar_num\\t' > "$2.tsv"
            printf 'line_num\\tword_num\\t' >> "$2.tsv"
            printf 'left\\ttop\\twidth\\theight\\tconf\\ttext\\n' >> "$2.tsv"
            """
        ),
        encoding="utf-8",
    )
    chemin.chmod(0o755)
    return chemin


# --------------------------------------------------------------------------
# Un processus neuf par scénario
# --------------------------------------------------------------------------


@dataclass
class Execution:
    """Ce qu'un run, dans son processus, a rendu — et ce que ce processus a vu."""

    brut: dict[str, Any]
    journal: list[dict[str, Any]] = field(default_factory=list)
    marqueur: list[str] = field(default_factory=list)
    stderr: str = ""

    @property
    def resultat(self) -> dict[str, Any]:
        assert "resultat" in self.brut, (
            f"le run n'a pas rendu de résultat : {self.brut.get('erreur')} "
            f"{self.brut.get('plantage', '')} {self.stderr[-800:]}"
        )
        return self.brut["resultat"]  # type: ignore[no-any-return]

    @property
    def erreur(self) -> dict[str, str] | None:
        return self.brut.get("erreur")

    @property
    def records(self) -> list[dict[str, Any]]:
        return self.brut["records"]  # type: ignore[no-any-return]

    def records_de(
        self, step_id: str, document: str | None = None
    ) -> list[dict[str, Any]]:
        """Les records d'une étape (et d'un document) relus du cache."""
        trouves = []
        for record in self.records:
            if record["step_id"] != step_id:
                continue
            documents = {
                a.get("document_id") for a in record.get("artifacts", {}).values()
            }
            if document is None or document in documents:
                trouves.append(record)
        return trouves

    def definition(self, step_id: str, document: str = "d1") -> Any:
        (record,) = self.records_de(step_id, document)
        return exige_attr_json(
            record, "definition", "§ 2.2/2.3 c : StepRecord.definition"
        )

    def environnement(self, step_id: str, document: str = "d1") -> Any:
        (record,) = self.records_de(step_id, document)
        return exige_attr_json(
            record, "environment", "§ 2.3 c : StepRecord.environment"
        )

    def appels(self, brique: str | None = None) -> int:
        return sum(1 for ligne in self.journal if brique in (None, ligne["brique"]))

    @property
    def lignes(self) -> list[dict[str, Any]]:
        return self.resultat["usage"]  # type: ignore[no-any-return]

    def relues(self) -> set[tuple[str, str]]:
        """``{(document, étape)}`` relues de l'archive plutôt qu'exécutées."""
        return {
            (ligne["document_id"], etape_["step_id"])
            for ligne in self.lignes
            for etape_ in ligne["steps"]
            if etape_["reread"]
        }


def exige_attr_json(record: Mapping[str, Any], champ: str, paragraphe: str) -> Any:
    if champ not in record:
        raise ContratNonImplemente(
            f"le record d'étape sur disque ne porte pas `{champ}` "
            f"(CONTRATS.md {paragraphe}) ; champs présents : {sorted(record)}"
        )
    return record[champ]


class Scenario:
    """Un dossier de travail : corpus, cache, journal, paquets — et des runs
    successifs dans des processus distincts, comme le seraient deux sessions."""

    def __init__(self, racine: Path, documents: Sequence[str] = ("d1", "d2")) -> None:
        self.racine = racine
        self.cache = racine / "cache"
        self.journal = racine / "journal.jsonl"
        self.marqueur = racine / "marqueur.txt"
        self.paquets = racine / "paquets"
        self.paquets.mkdir(parents=True, exist_ok=True)
        self.documents = list(documents)
        corpus = racine / "corpus"
        corpus.mkdir(exist_ok=True)
        self._corpus: list[dict[str, str]] = []
        for document in documents:
            image = corpus / f"{document}.png"
            verite = corpus / f"{document}.gt.txt"
            image.write_bytes(b"\x89PNG stub " + document.encode())
            verite.write_text("texte", encoding="utf-8")
            self._corpus.append(
                {"id": document, "image": str(image), "verite": str(verite)}
            )

    def lancer(
        self,
        *,
        briques: Sequence[Mapping[str, object]] | None = None,
        etapes: Sequence[Mapping[str, object]] | None = None,
        mode: str = "fresh",
        chemins: Sequence[Path] = (),
        precharge: Sequence[str] = (),
        comportement: Mapping[str, object] | None = None,
        binaires: Sequence[str] = (),
        path_dirs: Sequence[Path] = (),
        env: Mapping[str, str] | None = None,
        pythonpath: Path | None = None,
        cache: Path | None = None,
        repetition_id: int = 0,
        vue: Mapping[str, object] | None = None,
        adapter_kwargs: Mapping[str, object] | None = None,
        run_id: str = "pilote",
        code_version: str = "ce",
        unidata: str | None = None,
        documents: Sequence[str] | None = None,
    ) -> Execution:
        briques = (
            briques
            if briques is not None
            else [
                {"nom": "ce_tierce", "module": "ce_pkg", "kwargs": {"nom": "ce_tierce"}}
            ]
        )
        etapes = etapes if etapes is not None else [{"id": "a", "adapter": "ce_tierce"}]
        ordre = list(documents) if documents is not None else self.documents
        config: dict[str, Any] = {
            "chemins": [str(p) for p in (chemins or [self.paquets])],
            "precharge": list(precharge),
            "briques": [dict(b) for b in briques],
            "etapes": [dict(e) for e in etapes],
            "documents": [d for o in ordre for d in self._corpus if d["id"] == o],
            "cache": str(cache or self.cache),
            "mode": mode,
            "repetition_id": repetition_id,
            "run_id": run_id,
            "code_version": code_version,
            "vue": dict(vue or {}),
            "adapter_kwargs": dict(adapter_kwargs or {}),
        }
        if unidata is not None:
            config["unidata"] = unidata
        fichier = self.racine / f"config-{len(list(self.racine.glob('config-*')))}.json"
        fichier.write_text(json.dumps(config), encoding="utf-8")
        environnement = {
            cle: valeur
            for cle, valeur in os.environ.items()
            if "proxy" not in cle.lower() and not cle.startswith("PYTEST")
        }
        environnement.update(
            {
                "CE_JOURNAL": str(self.journal),
                "CE_COMPORTEMENT": json.dumps(comportement or {}),
                "CE_BINAIRES": json.dumps(list(binaires)),
                "CE_MARQUEUR": str(self.marqueur),
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )
        if path_dirs:
            environnement["PATH"] = os.pathsep.join(
                [*map(str, path_dirs), environnement.get("PATH", "")]
            )
        if pythonpath is not None:
            environnement["PYTHONPATH"] = str(pythonpath)
        environnement.update(env or {})
        avant = self._lignes_du_journal()
        fait = subprocess.run(
            [sys.executable, "-P", str(PILOTE), str(fichier)],
            capture_output=True,
            text=True,
            env=environnement,
            timeout=600,
            check=False,
        )
        lignes = [x for x in fait.stdout.splitlines() if x.startswith(MARQUE)]
        assert lignes, (
            f"le pilote n'a rien rendu (code {fait.returncode}) :\n"
            f"{fait.stdout[-1500:]}\n{fait.stderr[-1500:]}"
        )
        brut = json.loads(lignes[-1][len(MARQUE) :])
        return Execution(
            brut=brut,
            journal=self._lignes_du_journal()[len(avant) :],
            marqueur=(
                self.marqueur.read_text(encoding="utf-8").splitlines()
                if self.marqueur.is_file()
                else []
            ),
            stderr=fait.stderr,
        )

    def _lignes_du_journal(self) -> list[dict[str, Any]]:
        if not self.journal.is_file():
            return []
        return [
            json.loads(x)
            for x in self.journal.read_text(encoding="utf-8").splitlines()
            if x
        ]


def copie_de_cinoc(destination: Path) -> Path:
    """Une copie des sources de ``cinoc`` sous ``destination`` (``PYTHONPATH``
    la place avant l'installation) : de quoi **modifier un ``.py`` de Cinoc**
    sans toucher au dépôt. Rend ``destination``."""
    shutil.copytree(
        RACINE_CINOC,
        destination / "cinoc",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return destination


def oracle_non_stdlib(
    execution: Execution, brique: str = "ce_tierce"
) -> dict[str, str]:
    """``{chemin : sha256}`` des fichiers de modules hors stdlib que la brique a
    vus chargés à la fin de son ``execute`` (le dernier appel)."""
    lignes = [ligne for ligne in execution.journal if ligne["brique"] == brique]
    assert lignes, f"la brique {brique!r} ne s'est pas exécutée : rien à comparer"
    return lignes[-1]["charges"]  # type: ignore[no-any-return]


# --------------------------------------------------------------------------
# Où le RunResult publie l'identité (forme attendue, non fixée par le contrat)
# --------------------------------------------------------------------------


def publie(resultat: Mapping[str, Any], champ: str, paragraphe: str) -> Any:
    """``resultat["manifest"][champ]`` : où le ``RunResult`` publie l'identité du
    protocole (``protocol``), de son environnement (``protocol_environment``) et du
    corpus (``corpus_identity``). Forme attendue ; le nom est renommable ici."""
    manifeste = resultat["manifest"]
    if champ not in manifeste:
        raise ContratNonImplemente(
            f"RunManifest.{champ} absent (CONTRATS.md {paragraphe}) ; champs : "
            f"{sorted(manifeste)}"
        )
    return manifeste[champ]


def identifiants_d_observation(
    resultat: Mapping[str, Any],
) -> dict[tuple[str, str, str], Any]:
    """``{(document, vue, métrique) : ObservationId}`` — le champ ``observation_id``
    de chaque ``MetricScore`` par document (forme attendue)."""
    trouves: dict[tuple[str, str, str], Any] = {}
    for entree in resultat["documents"]:
        for score in entree["scores"]:
            if "observation_id" not in score:
                raise ContratNonImplemente(
                    "MetricScore.observation_id absent (CONTRATS.md § 2.3 d : "
                    "ObservationId) ; champs : " + str(sorted(score))
                )
            trouves[(entree["document_id"], entree["view"], score["metric"])] = score[
                "observation_id"
            ]
    return trouves


# --------------------------------------------------------------------------
# L'archive (forme attendue : le contrat nomme `Archive`, pas ses verbes)
# --------------------------------------------------------------------------


def classe_archive() -> Any:
    return exiger("Archive", "app", "§ 2.3 e : Archive")


def sceller(
    *,
    cache: Path,
    spec: Any,
    resultat: Any,
    destination: Path,
    mutualisation: str = "auto",
) -> Any:
    """``Archive.seal(cache=, spec=, result=, destination=, sharing=)`` → ``Archive``
    scellée (sac BagIt sous ``destination``). ``mutualisation`` : ``"auto"`` (reflink,
    sinon copie : le défaut du contrat) ou ``"lien_dur"`` (l'option, § 2.3 b).
    Forme attendue."""
    archive = classe_archive()
    if not hasattr(archive, "seal"):
        raise ContratNonImplemente("Archive.seal absent (CONTRATS.md § 2.3 e)")
    return archive.seal(
        cache=cache,
        spec=spec,
        result=resultat,
        destination=destination,
        sharing=mutualisation,
    )


def ouvrir(chemin: Path, **options: Any) -> Any:
    """``Archive.open(chemin, anchor=None, allow_links=False)`` → ``Archive``
    **relue** : ``bagit.Bag.validate()``, refus de tout fichier hors des
    manifestes, des liens, de ``fetch.txt``, d'une empreinte racine différente
    de l'ancre ; lève une ``CinocError`` sinon. Forme attendue."""
    archive = classe_archive()
    if not hasattr(archive, "open"):
        raise ContratNonImplemente("Archive.open absent (CONTRATS.md § 2.3 e)")
    return archive.open(chemin, **options)


def empreinte_racine(chemin: Path) -> str:
    """L'empreinte racine d'un sac : sha256 de son ``tagmanifest`` (oracle
    ``hashlib`` ; § 2.3 a, e)."""
    (tagmanifest,) = sorted(chemin.glob("tagmanifest-sha256.txt"))
    return hashlib.sha256(tagmanifest.read_bytes()).hexdigest()


def fichiers_du_sac(chemin: Path) -> list[Path]:
    """Tous les fichiers réguliers d'un sac, liens non suivis."""
    return sorted(p for p in chemin.rglob("*") if p.is_file() or p.is_symlink())


def octets_de(chemin: Path) -> dict[str, bytes]:
    """``{chemin relatif : octets}`` de tout ce qu'un dossier contient."""
    return {
        str(p.relative_to(chemin)): p.read_bytes()
        for p in sorted(chemin.rglob("*"))
        if p.is_file()
    }


# --------------------------------------------------------------------------
# Archive : verbes attendus (forme attendue, non fixée par le contrat)
# --------------------------------------------------------------------------


def bagit_oracle() -> Any:
    """``bagit`` comme **oracle d'intégrité** : décidé (§ 2.3 e) mais pas encore une
    dépendance de Cinoc. Absent, le test échoue en le disant."""
    try:
        import bagit
    except ImportError as exc:  # pragma: no cover - dépend de l'environnement
        raise AssertionError(
            "`bagit` n'est pas installé : il est décidé (CONTRATS.md § 2.3 e) et sert "
            "d'oracle à ces tests ; `pip install bagit`"
        ) from exc
    return bagit


def relire(archive: Any) -> dict[str, Any]:
    """``archive.run_result`` : le ``RunResult`` **relu** de l'archive (JSON)."""
    resultat = exige_attr(archive, "run_result", "§ 2.3 d : relecture des observations")
    if hasattr(resultat, "model_dump_json"):
        return json.loads(resultat.model_dump_json())  # type: ignore[no-any-return]
    return resultat  # type: ignore[no-any-return]


def reevaluer(archive: Any, *, registre: Any = None, spec: Any = None) -> Any:
    """``archive.rescore(spec=None)`` : re-note **depuis l'archive seule**
    (sa spec, ses blobs, ses vérités terrain) ; ``spec`` remplace l'évaluation pour
    une réévaluation sous une autre définition. Forme attendue. ``registre`` n'est
    plus transmis (ni la relecture ni la reproduction ne construisent de module ;
    révision du contrat « Signatures ») : il ne sert qu'aux appelants qui le donnent."""
    methode = exige_attr(archive, "rescore", "§ 2.3 d : relecture/réévaluation")
    return methode(spec=spec)


def reproduire(archive: Any, *, registre: Any = None) -> Any:
    """``archive.reproduce()`` : relance les moteurs (en rejeu) sur les
    entrées de l'archive, sous la **même** définition. Forme attendue."""
    methode = exige_attr(archive, "reproduce", "§ 2.3 d : reproduction")
    return methode()


def resceller_comme_un_attaquant(chemin: Path) -> str:
    """Régénère les manifestes **et** le ``tagmanifest`` d'un sac altéré, avec
    ``bagit`` lui-même : le sac redevient valide pour tout lecteur de BagIt. Rend
    la nouvelle empreinte racine. C'est l'attaque que l'ancre seule déjoue."""
    bagit = bagit_oracle()
    bagit.Bag(str(chemin)).save(manifests=True)
    return empreinte_racine(chemin)


def json_sans_horodatage(valeur: Mapping[str, Any]) -> str:
    """Le JSON d'un ``RunResult`` sans ses horodatages ni le dossier de cache (qui
    dépendent de la machine) : ce que « octets identiques hors horodatages » compare."""
    copie = json.loads(json.dumps(valeur))
    manifeste = copie.get("manifest", {})
    for cle in ("started_at", "completed_at", "artifacts_dir"):
        manifeste.pop(cle, None)
    for ligne in copie.get("usage", []):
        for etape_ in ligne.get("steps", []):
            etape_.pop("timestamp", None)
    return json.dumps(copie, sort_keys=True, ensure_ascii=False)


# --------------------------------------------------------------------------
# Une campagne synthétique déterministe, en mémoire (moteurs factices)
# --------------------------------------------------------------------------


@dataclass
class Campagne:
    """Deux moteurs factices sur deux documents, un run ``fresh`` dans un cache.
    Déterministe : mêmes sorties, mêmes chiffres, à chaque exécution."""

    dossier: Path
    spec: Any
    briques: list[Brique]
    cache: Path
    resultat: Any

    @property
    def donnees(self) -> dict[str, Any]:
        return json.loads(self.resultat.model_dump_json())  # type: ignore[no-any-return]


#: Vérités terrain et sorties des deux moteurs (écarts connus : un caractère).
VERITES = {"d1": "abcdefghij", "d2": "klmnopqrst"}
SORTIES_1 = {"d1": "abcdefghiX", "d2": "klmnopqrst"}
SORTIES_2 = {"d1": "abcdefghij", "d2": "klmnopqrsX"}


def monter_campagne(
    dossier: Path, *, run_id: str = "campagne-1", usage: Any = None
) -> Campagne:
    from tests.adversarial.applicabilite_echecs._kit import corpus, spec, text_view
    from tests.adversarial.etape._etape import par_document

    dossier.mkdir(parents=True, exist_ok=True)
    briques = [
        Brique("ce_moteur_1", par_document(SORTIES_1), usage=usage),
        Brique("ce_moteur_2", par_document(SORTIES_2), usage=usage),
    ]
    (dossier / "corpus").mkdir(exist_ok=True)
    corpus_spec = corpus(dossier / "corpus", VERITES)
    run_spec = spec(
        corpus_spec,
        [
            pipeline("p1", etape("a", briques[0])),
            pipeline("p2", etape("a", briques[1])),
        ],
        [text_view("texte", ("cer",))],
    )
    run_spec = avec_run_id(run_spec, run_id)
    cache = dossier / "cache"
    resultat = lancer(run_spec, briques, cache=cache)
    return Campagne(dossier, run_spec, briques, cache, resultat)


def registre_qui_ne_doit_rien_executer() -> Any:
    """Un registre dont chaque brique **échoue si elle s'exécute** : ce qu'une
    relecture ou une réévaluation n'a pas le droit de faire."""

    def explose(_appel: Any) -> str:
        raise AssertionError("un moteur a été exécuté pendant une relecture")

    return registre(
        Brique("ce_moteur_1", explose),  # type: ignore[arg-type]
        Brique("ce_moteur_2", explose),  # type: ignore[arg-type]
    )
