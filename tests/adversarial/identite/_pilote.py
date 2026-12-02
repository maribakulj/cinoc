"""Pilote d'un run **dans un processus neuf** (tranche 3, identité et archive).

Lancé par ``_identite.Pilote`` : ``python -P _pilote.py <configuration.json>``.
Il fait ce qu'un utilisateur ferait — ``cinoc.app.run`` sur un cache — et rend,
sur la dernière ligne de sa sortie, un JSON : les records relus du disque, les
lignes d'exécution, le ``RunResult`` entier, et les **oracles indépendants**
(empreintes des fichiers chargés, des bibliothèques mappées) calculés avec
``hashlib`` et ``/proc/self/maps``, jamais avec du code de Cinoc.

Un processus par scénario est la seule façon d'observer ce que le contrat dit de
l'histoire d'un processus : les modules qu'il a chargés, le chemin sur lequel il
résout un nom, ses variables d'environnement.
"""

from __future__ import annotations

import importlib
import json
import os
import sys
import traceback
import unicodedata
from pathlib import Path

MARQUE = "@@RESULTAT@@"


def main() -> None:
    config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    for chemin in reversed(config.get("chemins", [])):
        sys.path.insert(0, chemin)
    if config.get("unidata"):
        unicodedata.unidata_version = config["unidata"]  # type: ignore[misc]
    for module in config.get("precharge", []):
        importlib.import_module(module)

    from cinoc.app import run
    from cinoc.app.modules.registry import ModuleRegistry, register_default_modules
    from cinoc.app.resume import ResumeStore  # forme actuelle du cache (renommable ici)
    from cinoc.domain.artifacts import ArtifactType
    from cinoc.domain.corpus import CorpusSpec
    from cinoc.domain.documents import DocumentRef, GroundTruthRef
    from cinoc.domain.errors import CinocError
    from cinoc.domain.evaluation import EvaluationSpec, EvaluationView
    from cinoc.domain.pipeline import PipelineSpec, PipelineStep
    from cinoc.domain.run_spec import RunSpec

    registre = ModuleRegistry()
    register_default_modules(registre)
    for brique in config.get("briques", []):

        def construire(kwargs, brique=brique):  # type: ignore[no-untyped-def]
            fabrique = importlib.import_module(brique["module"]).build
            return fabrique({**brique.get("kwargs", {}), **dict(kwargs)})

        registre.register_builder(brique["nom"], construire)

    documents = tuple(
        DocumentRef(
            id=d["id"],
            image_uri=d["image"],
            ground_truths=(
                GroundTruthRef(type=ArtifactType.RAW_TEXT, uri=d["verite"]),
            ),
        )
        for d in config["documents"]
    )
    etapes = tuple(
        PipelineStep(
            id=e["id"],
            kind=e.get("kind", "ocr"),
            adapter_name=e["adapter"],
            params=e.get("params", {}),
            input_types=tuple(ArtifactType(t) for t in e.get("entrees", ["image"])),
            output_types=tuple(ArtifactType(t) for t in e.get("sorties", ["raw_text"])),
            inputs_from={
                ArtifactType(t): s for t, s in e.get("inputs_from", {}).items()
            },
        )
        for e in config["etapes"]
    )
    vue = config.get("vue", {})
    vues = (
        EvaluationView(
            name="texte",
            candidate_types=frozenset(
                ArtifactType(t) for t in vue.get("candidats", ["raw_text"])
            ),
            metric_names=tuple(vue.get("metriques", ["cer"])),
            **({"normalization_profile": vue["profil"]} if "profil" in vue else {}),
        ),
    )
    spec = RunSpec(
        run_id=config.get("run_id", "pilote"),
        corpus=CorpusSpec(name="ce", documents=documents),
        pipelines=(
            PipelineSpec(
                name=config.get("pipeline", "p"),
                initial_inputs=(ArtifactType.IMAGE,),
                steps=etapes,
            ),
        ),
        evaluation=EvaluationSpec(views=vues),
        adapter_kwargs=config.get("adapter_kwargs", {}),
    )
    cache = Path(config["cache"])
    sortie: dict[str, object] = {"pid": os.getpid()}
    try:
        resultat = run(
            spec,
            registry=registre,
            code_version=config.get("code_version", "ce"),
            max_workers=1,
            resume_store=ResumeStore(cache),
            mode=config.get("mode", "fresh"),
            repetition_id=config.get("repetition_id", 0),
        )
        sortie["resultat"] = json.loads(resultat.model_dump_json())
    except CinocError as exc:
        sortie["erreur"] = {"type": type(exc).__name__, "message": str(exc)}
    except Exception:  # noqa: BLE001 - le pilote rapporte, il ne juge pas
        sortie["plantage"] = traceback.format_exc()
    sortie["records"] = _records(cache)
    sortie["modules_apres"] = sorted(sys.modules)
    print(MARQUE + json.dumps(sortie))


def _records(cache: Path) -> list[dict[str, object]]:
    trouves: list[dict[str, object]] = []
    for chemin in sorted(cache.rglob("*.json")):
        try:
            contenu = json.loads(chemin.read_bytes())
        except (OSError, ValueError):
            continue
        if (
            isinstance(contenu, dict)
            and "step_id" in contenu
            and "lookup_key" in contenu
        ):
            reference = contenu.get("environment")
            if isinstance(reference, dict) and set(reference) == {"sha256"}:
                blob = cache / "environments" / f"{reference['sha256']}.json"
                contenu = {**contenu, "environment": json.loads(blob.read_bytes())}
            trouves.append({"fichier": str(chemin.relative_to(cache)), **contenu})
    return trouves


if __name__ == "__main__":
    main()
