"""Download the bakery dataset."""

import hashlib
import ssl
import urllib.request
from pathlib import Path

import certifi

COMMIT = "fad8f7f319ad1afb96fe7962cd146cb423d178be"
URL = f"https://raw.githubusercontent.com/d3group/ddop/{COMMIT}/ddop/datasets/data/"
FILES = {
    "bakery_data.csv": "7561736117e885503cf285bcd0744e8814777a4ed03749f268862511ebb6a62b",
    "bakery_target.csv": "525f7b30912ce29eebb123c5708196514081640ffb496ab940c325bddced99ab",
}
DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def download(data_dir: Path = DATA_DIR) -> None:
    """Fetch the files from a fixed commit and check they are the ones we audited."""
    data_dir.mkdir(parents=True, exist_ok=True)
    context = ssl.create_default_context(cafile=certifi.where())
    for name, digest in FILES.items():
        path = data_dir / name
        if not path.exists():
            with urllib.request.urlopen(URL + name, context=context, timeout=60) as response:
                path.write_bytes(response.read())
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{path} is not the expected file, delete it and download again")
