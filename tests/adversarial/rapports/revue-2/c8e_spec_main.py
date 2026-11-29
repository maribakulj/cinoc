"""Nouveau ? Une spec écrite à la main (YAML, pas une recette) : tesseract alto=true,
étape qui ne déclare que raw_text. Refus avant de payer (F8) ou échec après appel ?"""
import tempfile, yaml, subprocess, sys, os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
tmp = Path(tempfile.mkdtemp())
page = Image.new("L", (900, 200), 255); ImageDraw.Draw(page).text((30, 60), "Le Petit Journal", fill=0, font=ImageFont.load_default(size=44)); page.save(tmp / "p.png")
(tmp / "p.gt.txt").write_text("Le Petit Journal")
cfg = {"corpus": {"name": "c", "documents": [{"id": "p", "image_uri": "p.png", "ground_truths": [{"type": "raw_text", "uri": "p.gt.txt"}]}]},
       "pipelines": [{"name": "t", "initial_inputs": ["image"], "steps": [{"id": "ocr", "kind": "ocr", "adapter_name": "tesseract:fra", "input_types": ["image"], "output_types": ["raw_text"]}]}],
       "evaluation": {"views": [{"name": "v", "candidate_types": ["raw_text"], "metric_names": ["cer"]}]},
       "adapter_kwargs": {"tesseract:fra": {"label": "fra", "lang": "fra", "alto": True}}}
(tmp / "run.yaml").write_text(yaml.safe_dump(cfg))
for args in (["--check"], ["-o", str(tmp / "r.html")]):
    p = subprocess.run([sys.executable, "-c", "import sys; from cinoc.interfaces.cli import main; sys.exit(main())", "run", str(tmp / "run.yaml"), *args], capture_output=True, text=True, cwd=tmp)
    print(args[0], "rc", p.returncode, "|", (p.stdout + p.stderr).strip().splitlines()[-3:])
