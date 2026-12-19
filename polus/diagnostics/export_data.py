"""Сохраняет завершённую серию и контрольные опыты для публикации."""
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/published"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def combine(manifests, name):
    fields = ["job_id"]
    sources = []
    for manifest in manifests:
        path = manifest.parent / name
        with path.open(encoding="utf-8", newline="") as file:
            for field in next(csv.reader(file)):
                if field not in fields:
                    fields.append(field)
        sources.append({"path": str(path.relative_to(ROOT)).replace("\\", "/"),
                        "sha256": sha256(path)})
    count = 0
    target = OUT / (name + ".gz")
    with target.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as packed:
            with io.TextIOWrapper(packed, encoding="utf-8", newline="") as output:
                writer = csv.DictWriter(output, fields)
                writer.writeheader()
                for manifest in manifests:
                    info = json.loads(manifest.read_text(encoding="utf-8"))
                    with (manifest.parent / name).open(encoding="utf-8", newline="") as file:
                        for row in csv.DictReader(file):
                            row["job_id"] = str(info["job_id"])
                            writer.writerow(row)
                            count += 1
    return {"rows": count, "sha256": sha256(target), "sources": sources}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifests = sorted((ROOT / "data/campaigns").glob("*/manifest.json"),
                       key=lambda p: int(p.parent.name.split("_")[-1]))
    manifests = [p for p in manifests
                 if json.loads(p.read_text(encoding="utf-8"))["status"] == "complete"]
    if not manifests:
        raise SystemExit("Сначала нужны завершённые каталоги data/campaigns/run_*/.")
    metadata = {"version": "2026.12", "campaigns": len(manifests),
                "selection": "All completed campaigns, all recorded values; no outlier filtering.",
                "files": {}, "jobs": []}
    for name in ["measurements.csv", "counters.csv"]:
        metadata["files"][name + ".gz"] = combine(manifests, name)
    for manifest in manifests:
        metadata["jobs"].append(json.loads(manifest.read_text(encoding="utf-8")))

    # Именно эти две сборки использовались в опыте проверки привязки и perf.
    for compiler, job in [("gcc", "1618407"), ("xl", "1618415")]:
        source = ROOT / ("data/campaigns/run_" + job) / "compilation"
        target = OUT / "compilation" / compiler
        target.mkdir(parents=True, exist_ok=True)
        for name in ["stream", "version.log", "disassembly.log"]:
            shutil.copy2(source / name, target / name)
    source = ROOT / "data/perf_experiments/run_1625038"
    target = OUT / "perf_checks"
    target.mkdir(exist_ok=True)
    names = ["measurements.csv", "timing_summary.csv", "normalized_counters.csv",
             "affinity_summary.csv", "trace_summary.json", "sample_cpu_summary.csv",
             "metadata.json", "complete.json", "decode.json"]
    for name in names:
        shutil.copy2(source / name, target / name)
    for path in source.glob("*.perf.csv"):
        (target / "raw_stat").mkdir(exist_ok=True)
        shutil.copy2(path, target / "raw_stat" / path.name)
    for path in source.glob("*.affinity.csv"):
        (target / "affinity").mkdir(exist_ok=True)
        shutil.copy2(path, target / "affinity" / path.name)
    metadata["artifacts"] = {}
    for path in sorted(OUT.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            metadata["artifacts"][path.relative_to(OUT).as_posix()] = sha256(path)
    (OUT / "manifest.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
                                        encoding="utf-8")
    print("Published campaigns:", len(manifests))
    for name, info in metadata["files"].items():
        print(name, info["rows"], "rows,", (OUT / name).stat().st_size, "bytes")


if __name__ == "__main__":
    main()
