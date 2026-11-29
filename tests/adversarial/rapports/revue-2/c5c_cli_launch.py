"""Lance `cinoc run` (CLI réelle, son gestionnaire SIGINT) avec des modules
journalisés : BEGIN/END horodatés dans LOG."""
import os, sys, time
from pathlib import Path
log = Path(os.environ["LOG"])
def note(line):
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    os.write(fd, f"{line} {time.time():.3f}\n".encode()); os.fsync(fd); os.close(fd)
from cinoc.adapters.ocr.tesseract import TesseractAdapter
from cinoc.adapters.preprocess.image_prep import ImagePreprocessor
for cls in (TesseractAdapter, ImagePreprocessor):
    orig = cls.execute
    def execute(self, inputs, params, context, control, orig=orig):
        step = Path(context.workspace_uri).name
        note(f"BEGIN {step} {context.document_id}")
        out = orig(self, inputs, params, context, control)
        time.sleep(0.3)
        note(f"END {step} {context.document_id}")
        return out
    cls.execute = execute
from cinoc.interfaces.cli import main
sys.exit(main(sys.argv[1:]))
