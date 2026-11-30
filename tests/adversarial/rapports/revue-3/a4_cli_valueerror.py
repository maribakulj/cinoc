import sys, tempfile, subprocess
from pathlib import Path
from tests.adversarial.identite._identite import monter_campagne
from cinoc.app.archive import Archive
base = Path(tempfile.mkdtemp(prefix="a4-"))
camp = monter_campagne(base / "c")
dest = base / "archive"
Archive.seal(cache=camp.cache, spec=camp.spec, result=camp.resultat, destination=dest)
bi = dest / "bag-info.txt"
txt = bi.read_text(); print(txt)
bi.write_text(txt.replace("Payload-Oxum: ", "Payload-Oxum: X").replace(".", "/", 0))
import re
bi.write_text(re.sub(r"Payload-Oxum: (\d+)\.(\d+)", r"Payload-Oxum: \1/\2", txt))
p = subprocess.run([sys.executable, "-c", "from cinoc.interfaces.cli import main; import sys; sys.exit(main())", "archive", "verify", str(dest)], capture_output=True, text=True)
print("rc", p.returncode); print(p.stdout[-300:]); print(p.stderr[-900:])
