import csv
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from profiles import PROFILES

JOB = os.environ.get("LSB_JOBID", datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
OUT = ROOT / "data/perf_experiments" / ("run_" + JOB)
PROGRAMS = [
    ("gcc", ROOT / "data/published/compilation/gcc/stream"),
    ("xl", ROOT / "data/published/compilation/xl/stream"),
]
CHECK_PROFILES = ["4cores_2p2", "4cores_1p3", "4cores_3p1",
                  "10cores_5p5", "10cores_1p9", "10cores_9p1",
                  "20cores_10p10", "20threads_0p20_smt2", "20threads_20p0_smt2"]
CPUS = list(range(0, 80, 8)) + list(range(80, 160, 8))
RUNS = 6
EVENTS = "task-clock,cycles,instructions,branches,branch-misses,context-switches,cpu-migrations,page-faults"
FIELDS = ["compiler", "mode", "run", "order", "wall_seconds", "kernel", "n",
          "threads", "bytes_per_element", "repeats", "samples", "processed_gb",
          "measurement_seconds", "median_seconds", "best_seconds", "median_gbps", "best_gbps"]


def command_output(command, output):
    with output.open("w", encoding="utf-8") as file:
        subprocess.check_call(list(map(str, command)), cwd=str(ROOT), stdout=file,
                              stderr=subprocess.STDOUT)


def prepare():
    OUT.mkdir(parents=True)
    command_output(["lscpu", "-p=CPU,CORE,SOCKET,NODE"], OUT / "topology.csv")
    command_output(["uname", "-a"], OUT / "system.log")
    command_output(["perf", "--version"], OUT / "perf_version.log")
    command_output(["strace", "-V"], OUT / "strace_version.log")
    shutil.copy2(str(ROOT / "stream.cpp"), str(OUT / "stream.cpp"))
    shutil.copy2(str(ROOT / "diagnostics/check_affinity.cpp"), str(OUT / "check_affinity.cpp"))
    shutil.copy2(str(Path(__file__)), str(OUT / "run_checks.py"))
    shutil.copy2(str(ROOT / "lsf/check_runtime.lsf"), str(OUT / "check_runtime.lsf"))
    metadata = dict(job_id=JOB, seed=20261122, runs=RUNS,
                    started_utc=datetime.datetime.utcnow().isoformat(),
                    environment={k: v for k, v in os.environ.items()
                                 if k.startswith(("OMP_", "GOMP_", "XLSMP"))},
                    programs={})
    programs = []
    for compiler, source in PROGRAMS:
        target = OUT / (compiler + ".stream")
        shutil.copy2(str(source), str(target))
        shutil.copy2(str(source.parent / "version.log"), str(OUT / (compiler + ".version.log")))
        command_output(["ldd", target], OUT / (compiler + ".libraries.log"))
        metadata["programs"][compiler] = dict(source=str(source),
            sha256=hashlib.sha256(source.open("rb").read()).hexdigest())
        programs.append((compiler, target))
    with (OUT / "metadata.json").open("w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=2)
    return programs


def check_affinity(programs):
    for compiler, program in programs:
        if compiler == "gcc":
            flags = ["g++", "-O3", "-fopenmp", "-std=c++11", "-mcpu=power8",
                     "-mtune=power8", "-mcmodel=medium"]
        else:
            flags = ["xlC_r", "-O4", "-q64", "-qarch=pwr8", "-qtune=pwr8",
                     "-qsmp=omp", "-qlanglvl=extended0x", "-qmaxmem=-1"]
        probe = OUT / (compiler + ".affinity")
        command_output(flags + [ROOT / "diagnostics/check_affinity.cpp", "-o", probe],
                       OUT / (compiler + ".probe_build.log"))
        for profile, cpus in PROFILES:
            if profile not in CHECK_PROFILES:
                continue
            print("AFFINITY", compiler, profile, flush=True)
            command_output(["numactl", "--localalloc", probe, "4194304",
                            ",".join(map(str, cpus))],
                           OUT / (compiler + "_" + profile + ".affinity.csv"))


def measure(program, compiler, size, mode, run, order):
    repeats = max(1, 800000000 // (24 * size))
    prefix = OUT / "{}_n{}_{}_r{}".format(compiler, size, mode, run)
    command = ["numactl", "--localalloc", str(program), str(size), "20", "7",
               str(repeats), ",".join(map(str, CPUS))]
    if mode.startswith("record"):
        command = ["perf", "record", "--sample-cpu", "-F", mode[6:],
                   "-e", "cycles:u", "-o", str(prefix) + ".data", "--"] + command
    elif mode != "plain":
        options = ["-I", mode[8:]] if mode.startswith("interval") else []
        command = ["perf", "stat", "-x", ";", "-o", str(prefix) + ".perf.csv",
                   "-e", EVENTS] + options + ["--"] + command
    print("TIMING", order, compiler, size, mode, run, flush=True)
    with (OUT / "commands.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(dict(order=order, command=command)) + "\n")
    start = time.perf_counter()
    with open(str(prefix) + ".stderr.log", "w") as err:
        output = subprocess.check_output(command, cwd=str(ROOT), stderr=err,
            universal_newlines=True, env=dict(os.environ, LC_ALL="C"), timeout=120)
    seconds = time.perf_counter() - start
    with open(str(prefix) + ".csv", "w", encoding="utf-8") as file:
        file.write(output)
    rows = list(csv.DictReader(io.StringIO(output)))
    for row in rows:
        row.update(compiler=compiler, mode=mode, run=run, order=order,
                   wall_seconds="{:.6f}".format(seconds))
    return rows


def run_timings(programs):
    randomizer = random.Random(20261122)
    order = 0
    with (OUT / "measurements.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, FIELDS, extrasaction="ignore")
        writer.writeheader()
        for run in range(1, RUNS + 1):
            cases = [(c, p, n) for c, p in programs for n in [16384, 67108864]]
            randomizer.shuffle(cases)
            for compiler, program, size in cases:
                modes = ["plain", "stat", "record99", "record100", "record101"]
                if compiler == "xl" and size == 67108864:
                    modes += ["interval100", "interval101"]
                randomizer.shuffle(modes)
                for mode in modes:
                    order += 1
                    writer.writerows(measure(program, compiler, size, mode, run, order))
                    file.flush()


def trace_original(programs):
    traces = OUT / "traces"
    traces.mkdir()
    for compiler, program in programs:
        for profile, cpus in PROFILES:
            if profile not in CHECK_PROFILES:
                continue
            prefix = traces / (compiler + "_" + profile)
            print("TRACE", compiler, profile, flush=True)
            command = ["strace", "-ff", "-tt", "-e",
                       "trace=sched_setaffinity,sched_getaffinity", "-o", prefix,
                       "numactl", "--localalloc", program, "16384", str(len(cpus)),
                       "7", "2034", ",".join(map(str, cpus))]
            command_output(command, traces / (compiler + "_" + profile + ".output.log"))


def profiles():
    for profile in sorted(OUT.glob("*.data")):
        print("PROFILE", profile.name, flush=True)
        command_output(["perf", "report", "--stdio", "-i", profile],
                       Path(str(profile) + ".report.log"))
        with open(str(profile) + ".samples.log", "w") as output, \
             open(str(profile) + ".samples.stderr.log", "w") as errors:
            subprocess.check_call(["perf", "script", "-i", str(profile),
                                   "-F", "tid,cpu,time,ip,sym"],
                                  stdout=output, stderr=errors)


if __name__ == "__main__":
    programs = prepare()
    check_affinity(programs)
    run_timings(programs)
    trace_original(programs)
    profiles()
    with (OUT / "complete.json").open("w") as file:
        json.dump(dict(job_id=JOB, status="complete",
                       finished_utc=datetime.datetime.utcnow().isoformat()), file)
    print("RESULTS", OUT, flush=True)
