"""Package the notebook's reusable source without data, credentials, or models."""
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
destination = root / "artifacts" / "deliverywatch-colab-source.zip"
destination.parent.mkdir(exist_ok=True)
try:
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    if subprocess.check_output(["git", "diff", "HEAD", "--name-only"], cwd=root, text=True).strip():
        revision += "-dirty"
except (OSError, subprocess.CalledProcessError):
    revision = "working-tree"

modules = ["__init__.py", "features.py", "evaluation.py", "training.py", "artifacts.py", "evidence.py"]
with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
    for name in ["requirements-ml.txt", "requirements-evidence.txt", "splits/olist.json",
                 *(f"deliverywatch/{module}" for module in modules)]:
        archive.write(root / name, name)
    archive.writestr("SOURCE_REVISION", revision + "\n")
print(destination)
