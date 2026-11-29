# CS3001 Assignment 2 - GBN vs SR reliable transfer

Files: `reliable_transfer.py` (simulator, GBN + SR), `run_experiments.py` (scenarios A/B/C -> `results.csv`, `gbn_vs_sr.png`), `sample_*.log` (example event logs).

Requirements: Python 3.9+ (standard library). matplotlib only for the graph.

**Seed:** last four digits of the roll number, 0961 (`--seed 961`). All shipped results/logs were generated with it.

## Sample commands
```bash
python reliable_transfer.py --protocol gbn --packets 200 --window 4 --bits 3 --loss 0.10 --seed 961 --quiet
python reliable_transfer.py --protocol sr  --packets 200 --window 4 --bits 3 --loss 0.05 --corruption 0.05 --delay 0.10 --seed 961 --logfile sr_mixed.log
python run_experiments.py --seed 961
```
## Parameters
`--protocol gbn|sr`, `--packets`, `--window N`, `--bits k` (seq numbers wrap mod 2^k), `--loss`, `--corruption`, `--delay` (probabilities 0-1, applied to data packets and ACKs), `--timeout` (s, default 1.0), `--seed`, `--quiet`, `--logfile`, `--unsafe` (allow SR N > 2^(k-1)), `--no-guard` (wire sequence numbers only; for the ambiguity demo).

## Assumptions
- R = 2 Mbps, L = 8000 bits (4 ms transmit time, packets serialised on the link), RTT = 0.5 s (0.25 s one way). ACK transmit time ignored.
- Delay event adds uniform 0.15-0.65 s extra. Corruption flips one bit and is caught by a 16-bit Internet checksum; corrupted packets/ACKs are discarded.
- Wire sequence numbers wrap mod 2^k. Packets also carry a simulation-only absolute number used as a *maximum packet lifetime guard* (stale copies older than one cycle are rejected). Without it (`--no-guard`) a 3-bit space is genuinely ambiguous under delay/reordering - this is the Task 5 point.
- Elapsed time = moment the sender receives the final ACK. Throughput = correctly delivered packets / elapsed. Transmitted = data sends incl. retransmissions (ACKs excluded).
- Seed is reset for every run.
