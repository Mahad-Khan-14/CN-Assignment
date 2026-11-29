
"""Runs scenarios A, B, C for GBN and SR; writes results.csv and gbn_vs_sr.png."""
import argparse, csv
from reliable_transfer import Simulator

ap = argparse.ArgumentParser()
ap.add_argument("--seed", type=int, required=True, help="last four digits of your roll number")
seed = ap.parse_args().seed
scen = [("A Reliable", 0, 0, 0), ("B Loss 0.10", .10, 0, 0), ("C Mixed", .05, .05, .10)]
rows = []
for name, l, c, d in scen:
    for proto in ("gbn", "sr"):                      # seed is reset for every run
        r = Simulator(proto, 200, 4, 3, l, c, d, 1.0, seed, verbose=False).run()
        rows.append({"scenario": name, **{k: r[k] for k in ("protocol", "transmitted", "retransmissions", "delivered", "elapsed_s", "throughput_pps")}})
with open("results.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
for r in rows: print(r)

import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
names = [s[0] for s in scen]
for a, key, title, yl in ((ax[0], "retransmissions", "Retransmissions", "Data-packet retransmissions"),
                          (ax[1], "throughput_pps", "Throughput", "Delivered packets / second")):
    for i, proto in enumerate(("GBN", "SR")):
        vals = [r[key] for r in rows if r["protocol"] == proto]
        xs = [j + (i - .5) * .38 for j in range(3)]
        bars = a.bar(xs, vals, .38, label="Go-Back-N" if proto == "GBN" else "Selective Repeat")
        a.bar_label(bars, fontsize=8)
    a.set_xticks(range(3)); a.set_xticklabels(names); a.set_ylabel(yl); a.set_title(f"{title} (200 pkts, N=4, k=3, seed={seed})", fontsize=10); a.legend()
plt.tight_layout(); plt.savefig("gbn_vs_sr.png", dpi=150)
