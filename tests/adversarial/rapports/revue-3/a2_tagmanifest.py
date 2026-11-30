import shutil, sys, tempfile, subprocess
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne
from cinoc.app.archive import Archive
base = Path(tempfile.mkdtemp(prefix="a2-"))
camp = monter_campagne(base / "c")
dest = base / "archive"
Archive.seal(cache=camp.cache, spec=camp.spec, result=camp.resultat, destination=dest)
t = dest / "tagmanifest-sha256.txt"
print(repr(t.read_text()))
b = bytearray(t.read_bytes()); i = len(b)//2; print("flipped", chr(b[i]), "->", chr(b[i]^1)); b[i] ^= 1; t.write_bytes(bytes(b))
print(repr(t.read_text()))
for args in (["verify", str(dest)],):
    p = subprocess.run([sys.executable, "-m", "cinoc.interfaces.cli", "archive", *args], capture_output=True, text=True)
    print("rc", p.returncode); print(p.stdout[-300:]); print(p.stderr[-600:])
