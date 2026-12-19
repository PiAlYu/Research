"""Рисунки обзора и повторной проверки perf из опубликованных таблиц."""
import csv
import gzip
from pathlib import Path
import statistics as st

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/published"
GRAPHS = ROOT / "graphs"
BLUE, ORANGE = "#2875a0", "#c77331"
MODES = ["plain", "stat", "record99", "record100", "record101"]
LABELS = {"plain": "Без perf", "stat": "perf stat", "record99": "record 99 Гц",
          "record100": "record 100 Гц", "record101": "record 101 Гц",
          "interval100": "stat 100 мс", "interval101": "stat 101 мс"}
COLORS = {"plain": "#333333", "stat": "#787d83", "record99": ORANGE,
          "record100": BLUE, "record101": "#38865d",
          "interval100": BLUE, "interval101": ORANGE}

with (DATA / "perf_checks/measurements.csv").open(encoding="utf-8") as file:
    CHECKS = list(csv.DictReader(file))


def values(compiler, n, kernel, mode):
    rows = [r for r in CHECKS if r["compiler"] == compiler and int(r["n"]) == n
            and r["kernel"] == kernel and r["mode"] == mode]
    return sorted(rows, key=lambda r: int(r["run"]))


def save(fig, path):
    target = GRAPHS / path
    target.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(target, dpi=160, bbox_inches="tight")
    plt.close(fig)


def scatter(ax, compiler, n, kernel, modes):
    for x, mode in enumerate(modes):
        speeds = [float(r["median_gbps"]) for r in values(compiler, n, kernel, mode)]
        ax.scatter(x + np.linspace(-.13, .13, len(speeds)), speeds,
                   s=36, color=COLORS[mode], zorder=3)
        ax.hlines(st.median(speeds), x - .23, x + .23, color="black", linewidth=2)
    ax.set_xticks(range(len(modes)), [LABELS[m] for m in modes], rotation=15, ha="right")
    ax.set_ylabel("Медианная скорость запуска, ГБ/с")
    ax.grid(axis="y", alpha=.2)


def main():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11,
                         "axes.spines.top": False, "axes.spines.right": False})
    profiles = [f"{n}cores_{n//2}p{n//2}" for n in range(2, 21, 2)]
    groups = {}
    with gzip.open(DATA / "measurements.csv.gz", "rt", encoding="utf-8") as file:
        for r in csv.DictReader(file):
            if (r["pass"] == "plain" and r["memory"] == "local" and r["kernel"] == "Scale"
                    and r["n"] == "67108864" and r["profile"] in profiles):
                groups.setdefault((r["compiler"], r["profile"]), []).append(float(r["median_gbps"]))
    fig, ax = plt.subplots(figsize=(11, 5), layout="constrained")
    for compiler, label, color in [("GCC_9.3.1", "GCC 9.3.1", BLUE),
                                    ("IBM_XL_C++", "xlc_r 13.1.6", ORANGE)]:
        arrays = [groups[compiler, p] for p in profiles]
        medians = [st.median(v) for v in arrays]
        ax.errorbar(range(2, 21, 2), medians,
            yerr=[[m-min(v) for m,v in zip(medians,arrays)],
                  [max(v)-m for m,v in zip(medians,arrays)]],
            fmt="o-", label=label, color=color, capsize=3)
    ax.set(xlabel="Физические ядра, поровну между сокетами", ylabel="ГБ/с",
           xticks=list(range(2, 21, 2)), ylim=(0, 170))
    ax.set_title("Scale · N = 67 108 864 · локальная память · три независимых запуска")
    ax.grid(alpha=.2)
    ax.legend()
    save(fig, "publication/scale_scaling.png")

    fig, axes = plt.subplots(2, 2, figsize=(14, 9), layout="constrained")
    for ax, compiler, n in [(axes[0,0], "gcc", 16384), (axes[0,1], "xl", 16384),
                             (axes[1,0], "gcc", 67108864), (axes[1,1], "xl", 67108864)]:
        scatter(ax, compiler, n, "Scale", MODES)
        ax.set_title(("GCC" if compiler == "gcc" else "xlc_r") + " · Scale · N = " + str(n))
    fig.suptitle("Проверка perf: шесть повторов · 20 физических ядер, 10+10 · локальная память")
    save(fig, "diagnostics/scale_modes_1625038.png")

    fig, axes = plt.subplots(1, 2, figsize=(14, 5), layout="constrained")
    for ax, kernel in zip(axes, ["Add", "Scale"]):
        scatter(ax, "xl", 67108864, kernel, ["plain", "stat", "interval100", "interval101"])
        ax.set_title("xlc_r · " + kernel + " · N = 67 108 864")
    fig.suptitle("Интервалы perf stat: 100 и 101 мс · шесть повторов · 20 ядер, 10+10")
    save(fig, "diagnostics/stat_intervals_1625038.png")

    fig, axes = plt.subplots(2, 1, figsize=(14, 8), layout="constrained")
    for ax, compiler, n in [(axes[0], "xl", 16384), (axes[1], "gcc", 67108864)]:
        for mode in MODES:
            rows = values(compiler, n, "Scale", mode)
            ax.scatter([int(r["order"]) for r in rows], [float(r["median_gbps"]) for r in rows],
                       color=COLORS[mode], label=LABELS[mode])
        ax.set(title=compiler + " · Scale · N = " + str(n),
               xlabel="Порядковый номер процесса в перемешанной серии", ylabel="ГБ/с")
        ax.legend(ncol=5, fontsize=9)
        ax.grid(alpha=.2)
    save(fig, "diagnostics/run_order_1625038.png")
    print("Publication and perf figures:", GRAPHS)


if __name__ == "__main__":
    main()
