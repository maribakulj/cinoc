"""Attaques d'archive : chaque catégorie de fichier, ajouts, liens, fetch, re-scellement."""
import hashlib, json, os, shutil, stat, sys, tempfile, socket
from pathlib import Path
import bagit
from tests.adversarial.identite._identite import monter_campagne
from cinoc.app.archive import Archive
from cinoc.app.archive_check import ArchiveError
from cinoc.domain.errors import CinocError

base = Path(tempfile.mkdtemp(prefix="a1-"))
camp = monter_campagne(base / "c")
dest = base / "archive"
arch = Archive.seal(cache=camp.cache, spec=camp.spec, result=camp.resultat, destination=dest)
root = arch.root_fingerprint
print("root", root, "anchor file:", (base / "archive.anchor").read_text().strip() == root)
files = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
print("files:", files)
# determinism: seal twice
dest2 = base / "archive2"
a2 = Archive.seal(cache=camp.cache, spec=camp.spec, result=camp.resultat, destination=dest2)
print("deterministic root:", a2.root_fingerprint == root)

def attempt(label, mutate, anchor=None, allow_links=False):
    work = base / ("w-" + label.replace(" ", "_").replace("/", "_"))
    shutil.copytree(dest, work, symlinks=True)
    mutate(work)
    try:
        Archive.open(work, anchor=anchor, allow_links=allow_links)
        verdict = "ACCEPTÉE"
    except CinocError as e:
        verdict = f"refusée ({type(e).__name__}: {str(e)[:90]})"
    except Exception as e:  # noqa
        verdict = f"EXCEPTION NON TYPÉE {type(e).__name__}: {str(e)[:120]}"
    print(f"{label:55s} -> {verdict}")

def flip(rel):
    def m(w):
        p = w / rel
        b = bytearray(p.read_bytes()); b[len(b)//2] ^= 1; p.write_bytes(bytes(b))
    return m

for rel in files:
    attempt("octet altéré " + rel, flip(rel))
attempt("fichier ajouté racine", lambda w: (w / "notes.txt").write_text("x"))
attempt("fichier caché ajouté racine", lambda w: (w / ".hidden").write_text("x"))
attempt("fichier ajouté data/", lambda w: (w / "data" / "extra.json").write_text("{}"))
attempt("fichier caché ajouté data/", lambda w: (w / "data" / ".extra").write_text("{}"))
attempt("fichier caché ajouté data/objects", lambda w: (w / "data" / "objects" / ".x").write_text("{}"))
attempt("dossier vide ajouté data/", lambda w: (w / "data" / "vide").mkdir())
attempt("dossier vide ajouté racine", lambda w: (w / "vide").mkdir())
attempt("manifest-md5 ajouté racine", lambda w: (w / "manifest-md5.txt").write_text(""))
def sym(w):
    obj = next((w / "data" / "objects").iterdir())
    tgt = base / "outside.bin"; shutil.copy(obj, tgt); obj.unlink(); obj.symlink_to(tgt)
attempt("objet remplacé par lien symbolique (même octets)", sym)
attempt("lien symbolique ajouté racine", lambda w: (w / "lnk").symlink_to("/etc/hostname"))
def hard(w):
    obj = next((w / "data" / "objects").iterdir()); os.link(obj, base / f"hl-{w.name}")
attempt("lien dur externe sur un objet", hard)
attempt("lien dur externe sur un objet (allow_links)", hard, allow_links=True)
attempt("fetch.txt", lambda w: (w / "fetch.txt").write_text("http://x 1 data/y\n"))
attempt("fetch.txt vide", lambda w: (w / "fetch.txt").write_text(""))
def fetch_dir(w):
    (w / "fetch.txt").mkdir()
attempt("fetch.txt dossier", fetch_dir)

def reseal(w):
    p = w / "data" / "run_result.json"
    d = json.loads(p.read_text()); d["manifest"]["run_id"] = "forge"; p.write_text(json.dumps(d, sort_keys=True, ensure_ascii=False))
    b = bagit.Bag(str(w)); b.save(manifests=True)
attempt("re-scellement cohérent (run_id forgé) sans ancre", reseal)
attempt("re-scellement cohérent avec ancre", reseal, anchor=root)
def reseal_obj(w):
    obj = next((w / "data" / "objects").glob("*.txt"), None) or next((w / "data" / "objects").iterdir())
    obj.write_bytes(obj.read_bytes() + b"Z")
    bagit.Bag(str(w)).save(manifests=True)
attempt("re-scellement objet altéré sans ancre", reseal_obj)
attempt("re-scellement objet altéré avec ancre", reseal_obj, anchor=root)
attempt("ancre fausse", lambda w: None, anchor="0" * 64)
attempt("ancre majuscule (même valeur)", lambda w: None, anchor=root.upper())
attempt("ancre avec espace final", lambda w: None, anchor=root + "\n")

# 0444 : altération par root malgré le mode
w = base / "w-0444"; shutil.copytree(dest, w)
for p in w.rglob("*"):
    if p.is_file(): p.chmod(0o444)
obj = next((w / "data" / "objects").iterdir()); st = obj.stat()
obj.chmod(0o644); flip_b = bytearray(obj.read_bytes()); flip_b[0] ^= 1; obj.write_bytes(bytes(flip_b)); obj.chmod(0o444)
os.utime(obj, ns=(st.st_atime_ns, st.st_mtime_ns))
try:
    Archive.open(w); print("0444 + utime restauré -> ACCEPTÉE")
except CinocError as e: print("0444 + utime restauré -> refusée", type(e).__name__)

# écriture dans l'archive : mtime et octets avant/après ouverture + rescore + reproduce
def snap(d):
    return {p.relative_to(d).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()) for p in d.rglob("*") if p.is_file()}
before = snap(dest)
a = Archive.open(dest, anchor=root)
print("verdict", a.verdict)
r = a.rescore(); rp = a.reproduce()
print("snapshot identique après open/rescore/reproduce:", snap(dest) == before)
# TOCTOU: alter after open, before rescore
w = base / "w-toctou"; shutil.copytree(dest, w)
a = Archive.open(w, anchor=root)
flip(next(p.relative_to(w).as_posix() for p in (w/"data"/"objects").iterdir()))(w)
try:
    a.rescore(); print("altération après open, avant rescore -> ACCEPTÉE")
except CinocError as e:
    print("altération après open, avant rescore -> refusée", type(e).__name__)
