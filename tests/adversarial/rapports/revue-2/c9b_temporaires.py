"""D9 : temporaires morts retirés à l'ouverture, vivants gardés ; un dossier qui ne
contient que des temporaires s'ouvre neuf ; un fichier étranger nommé comme un
temporaire ?"""
import os, subprocess, sys, tempfile, time
from pathlib import Path
from cinoc.app.resume import ResumeStore, _HOST, CacheFormatError
base = Path(tempfile.mkdtemp()) / "c"; ResumeStore(base)
dead_pid = subprocess.Popen(["true"]); dead_pid.wait()
files = {
 "mort_meme_hote": base / "records" / f".x.json.{_HOST}.{dead_pid.pid}.ab12.tmp",
 "vivant_meme_hote": base / "records" / f".x.json.{_HOST}.{os.getpid()}.ab12.tmp",
 "autre_hote_jeune": base / "blobs" / f".y.txt.autrehote.123.ab12.tmp",
 "autre_hote_vieux": base / "blobs" / f".z.txt.autrehote.123.ab12.tmp",
 "pid1_init": base / "records" / f".w.json.{_HOST}.1.ab12.tmp",
}
for f in files.values(): f.write_bytes(b"x")
old = time.time() - 25 * 3600; os.utime(files["autre_hote_vieux"], (old, old))
ResumeStore(base)
print({k: v.exists() for k, v in files.items()})
# dossier ne contenant qu'un temporaire mort
d2 = Path(tempfile.mkdtemp()) / "neuf"; d2.mkdir(); (d2 / f".cache.json.{_HOST}.{dead_pid.pid}.ab.tmp").write_bytes(b"{")
ResumeStore(d2); print("dossier à temporaire seul : ouvert, marqueur =", (d2 / "cache.json").read_text(), "; temporaire restant :", [p.name for p in d2.glob('.*.tmp')])
# fichier utilisateur dont le nom ressemble à un temporaire, dans un dossier non vide
d3 = Path(tempfile.mkdtemp()) / "u"; d3.mkdir(); (d3 / ".notes.txt.monposte.42.v1.tmp").write_text("mes notes")
try:
    ResumeStore(d3); print("dossier utilisateur à faux temporaire seul : OUVERT (marqueur écrit) ->", sorted(p.name for p in d3.iterdir()))
except CacheFormatError as e: print("refusé", e)
