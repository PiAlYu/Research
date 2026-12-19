"""Проверка целостности опубликованных данных, без запуска бенчмарка."""
import csv
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/published"


def main():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    for name, expected in manifest["artifacts"].items():
        actual = hashlib.sha256((DATA / name).read_bytes()).hexdigest()
        if actual != expected:
            raise SystemExit("SHA256 mismatch: " + name)
    for name, info in manifest["files"].items():
        with gzip.open(DATA / name, "rt", encoding="utf-8", newline="") as file:
            count = sum(1 for _ in csv.DictReader(file))
        if count != info["rows"]:
            raise SystemExit("Row count mismatch: " + name)
        print(name, count, "rows: OK")
    print("Artifacts:", len(manifest["artifacts"]), "checksums: OK")


if __name__ == "__main__":
    main()
