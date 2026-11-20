import csv
import datetime
import io
import os
from pathlib import Path
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parent
JOB = os.environ.get("LSB_JOBID", datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
OUT = ROOT / "data" / "perf_experiments" / ("run_" + JOB)
PROGRAMS = [
    ("gcc", ROOT / "data/campaigns/run_1618407/compilation/stream"),
    ("xl", ROOT / "data/campaigns/run_1618415/compilation/stream"),
]
CPUS = list(range(0, 80, 8)) + list(range(80, 160, 8))
SIZES = [16384, 67108864]
MODES = ["plain", "stat", "interval100", "interval101"]
FREQUENCIES = [99, 100, 101]
RUNS = 3
EVENTS = "task-clock,cycles,instructions,branches,branch-misses,context-switches,cpu-migrations,page-faults"
FIELDS = ["compiler", "mode", "run", "wall_seconds", "kernel", "n", "threads",
          "bytes_per_element", "repeats", "samples", "processed_gb",
          "measurement_seconds", "median_seconds", "best_seconds",
          "median_gbps", "best_gbps"]


def measure(compiler, program, size, mode, run):
    repeats = max(1, 800000000 // (24 * size))
    prefix = OUT / "{}_n{}_{}_r{}".format(compiler, size, mode, run)
    command = ["numactl", "--localalloc", str(program), str(size),
               str(len(CPUS)), "7", str(repeats), ",".join(map(str, CPUS))]
    if mode.startswith("record"):
        command = ["perf", "record", "-F", mode.replace("record", ""),
                   "-e", "cycles:u", "-o", str(prefix) + ".data", "--"] + command
    elif mode != "plain":
        options = ["-I", mode.replace("interval", "")] if mode.startswith("interval") else []
        command = ["perf", "stat", "-x", ";", "-o", str(prefix) + ".perf.csv",
                   "-e", EVENTS] + options + ["--"] + command

    print("{}, N={}, {}, повтор={}".format(compiler, size, mode, run), flush=True)
    start = time.perf_counter()
    with open(str(prefix) + ".stderr.log", "w") as err:
        output = subprocess.check_output(command, cwd=str(ROOT), stderr=err,
            universal_newlines=True, env=dict(os.environ, LC_ALL="C"))
    seconds = time.perf_counter() - start
    with open(str(prefix) + ".csv", "w", encoding="utf-8") as file:
        file.write(output)
    rows = list(csv.DictReader(io.StringIO(output)))
    for row in rows:
        row.update(compiler=compiler, mode=mode, run=run,
                   wall_seconds="{:.6f}".format(seconds))
    return rows


def run_tests():
    OUT.mkdir(parents=True)
    with (OUT / "perf_version.log").open("w") as file:
        subprocess.check_call(["perf", "--version"], stdout=file, stderr=subprocess.STDOUT)
    programs = []
    for compiler, source in PROGRAMS:
        program = OUT / (compiler + ".stream")
        shutil.copy2(str(source), str(program))
        shutil.copy2(str(source.parent / "version.log"), str(OUT / (compiler + ".version.log")))
        programs.append((compiler, program))

    profiles = []
    with (OUT / "measurements.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, FIELDS, extrasaction="ignore")
        writer.writeheader()
        for compiler, program in programs:
            for size in SIZES:
                for run in range(1, RUNS + 1):
                    for mode in MODES:
                        writer.writerows(measure(compiler, program, size, mode, run))
                        file.flush()

        # Сэмплирование отдельно, после всех опытов с perf stat.
        for compiler, program in programs:
            for size in SIZES:
                for frequency in FREQUENCIES:
                    mode = "record" + str(frequency)
                    writer.writerows(measure(compiler, program, size, mode, 1))
                    file.flush()
                    profiles.append(OUT / "{}_n{}_{}_r1.data".format(compiler, size, mode))

    for profile in profiles:
        for tool, suffix in [("report", ".report.log"), ("annotate", ".asm.log")]:
            with open(str(profile) + suffix, "w", encoding="utf-8") as file:
                subprocess.check_call(["perf", tool, "--stdio", "-i", str(profile)],
                    stdout=file, stderr=subprocess.STDOUT, env=dict(os.environ, LC_ALL="C"))
    print("Результаты:", OUT, flush=True)


if __name__ == "__main__":
    run_tests()
