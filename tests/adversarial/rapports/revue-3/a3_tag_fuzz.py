import shutil, tempfile, collections
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne
from cinoc.app.archive import Archive
from cinoc.domain.errors import CinocError
base = Path(tempfile.mkdtemp(prefix="a3-"))
camp = monter_campagne(base / "c")
dest = base / "archive"
Archive.seal(cache=camp.cache, spec=camp.spec, result=camp.resultat, destination=dest)
out = collections.Counter(); examples = {}
for name in ("tagmanifest-sha256.txt", "manifest-sha256.txt", "bagit.txt", "bag-info.txt"):
    orig = (dest / name).read_bytes()
    for i in range(len(orig)):
        for mask in (1, 0x20):
            b = bytearray(orig); b[i] ^= mask
            (dest / name).write_bytes(bytes(b))
            try:
                Archive.open(dest); k = "ACCEPTED"
            except CinocError: k = "CinocError"
            except Exception as e: k = type(e).__name__ + ": " + str(e)[:80]
            out[(name, k)] += 1
            examples.setdefault((name, k), (i, mask, bytes(b[max(0,i-10):i+10])))
    (dest / name).write_bytes(orig)
for k, v in sorted(out.items()): print(v, k, examples[k])
