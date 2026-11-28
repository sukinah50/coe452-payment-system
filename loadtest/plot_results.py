#!/usr/bin/env python3
"""Plot one or more test runs.

Usage:
  python3 loadtest/plot_results.py                 # every run in results/
  python3 loadtest/plot_results.py results/<run>   # specific run(s)

Writes plot.png inside each run folder.
Panels: requests/s + gateway replicas / failures/s + users / p95 response time.
Dashed vertical lines mark fault events from events.csv.
"""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def plot_run(run):
    hist_path = run / "locust_stats_history.csv"
    if not hist_path.exists():
        print(f"skip {run.name}: no locust_stats_history.csv")
        return
    hist = [r for r in read_csv(hist_path) if r.get("Name") == "Aggregated"]
    if not hist:
        print(f"skip {run.name}: history has no Aggregated rows")
        return
    t0 = num(hist[0]["Timestamp"])
    t = [num(r["Timestamp"]) - t0 for r in hist]
    users = [num(r["User Count"]) for r in hist]
    rps = [num(r["Requests/s"]) for r in hist]
    fps = [num(r["Failures/s"]) for r in hist]
    p95 = [num(r["95%"]) for r in hist]

    reps = read_csv(run / "replicas.csv") if (run / "replicas.csv").exists() else []
    events = read_csv(run / "events.csv") if (run / "events.csv").exists() else []

    fig, ax = plt.subplots(3, 1, figsize=(10, 9), sharex=True)

    ax[0].plot(t, rps, color="tab:green", label="Requests/s")
    ax[0].set_ylabel("Requests per second")
    ax[0].set_ylim(bottom=0)
    ax2 = ax[0].twinx()
    if reps:
        et = [num(r["elapsed_s"]) for r in reps]
        ax2.step(et, [num(r["gateway_ready"]) for r in reps], where="post",
                 color="tab:blue", label="Gateway ready replicas")
        ax2.step(et, [num(r["gateway_desired"]) for r in reps], where="post",
                 color="tab:orange", linestyle="--", label="Gateway desired replicas")
    ax2.set_ylabel("Gateway replicas")
    ax2.set_ylim(0, max([num(r["gateway_desired"]) for r in reps] + [num(r["gateway_ready"]) for r in reps] + [1]) + 1)
    ax2.yaxis.get_major_locator().set_params(integer=True)
    h1, l1 = ax[0].get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax[0].legend(h1 + h2, l1 + l2, loc="lower right")
    ax[0].set_title(run.name)

    ax[1].plot(t, fps, color="tab:red", label="Failures/s")
    ax[1].set_ylabel("Failures per second")
    ax[1].set_ylim(bottom=0)
    ax1b = ax[1].twinx()
    ax1b.plot(t, users, color="tab:gray", label="Locust users")
    ax1b.set_ylabel("Users")
    ax1b.set_ylim(bottom=0)
    h1, l1 = ax[1].get_legend_handles_labels()
    h2, l2 = ax1b.get_legend_handles_labels()
    ax[1].legend(h1 + h2, l1 + l2, loc="upper left")

    ax[2].plot(t, p95, color="tab:purple", label="p95 response time")
    ax[2].set_ylabel("ms")
    ax[2].set_xlabel("Seconds since test start")
    ax[2].legend(loc="upper left")

    for e in events:
        x = num(e.get("elapsed_s"), None)
        if x is None:
            continue
        for a in ax:
            a.axvline(x, color="black", linestyle=":", alpha=0.6)
        ax[0].annotate(e.get("event", ""), (x, ax[0].get_ylim()[1]), rotation=90,
                       va="top", ha="right", fontsize=7)

    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()
    out = run / "plot.png"
    fig.savefig(out, dpi=130)
    plt.close(fig)
    print(f"wrote {out}")


def main():
    if len(sys.argv) > 1:
        runs = [Path(a) for a in sys.argv[1:]]
    else:
        runs = sorted(p for p in Path("results").iterdir() if p.is_dir())
    for r in runs:
        plot_run(r)


if __name__ == "__main__":
    main()