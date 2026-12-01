"""CS3001 Assignment 2 - Go-Back-N and Selective Repeat over a simulated unreliable channel.

Discrete-event simulation; no reliable-transport library is used.
* Wire sequence numbers really wrap modulo 2^k; the receivers only see wire numbers.
* Every packet/ACK carries a 16-bit Internet-style checksum; corruption flips a bit and is
  caught by the checksum at the receiving side.
* Loss, corruption and delay are applied independently to data packets AND ACKs.
Slide terminology: base, nextseqnum, expectedseqnum, rcv_base, cumulative ACK.
"""
import argparse, heapq, random

def checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\0"
    s = 0
    for i in range(0, len(data), 2):
        s += (data[i] << 8) + data[i + 1]
        s = (s & 0xFFFF) + (s >> 16)          # end-around carry
    return (~s) & 0xFFFF

# 'uid' is simulation metadata (absolute packet number), NOT part of the wire header/checksum.
# It models the usual assumption that the network never delivers a packet older than one
# sequence-number cycle (maximum packet lifetime); see README, "Assumptions".

def make_data(seq, payload, uid):
    return {"type": "DATA", "seq": seq, "uid": uid, "payload": payload,
            "cksum": checksum(seq.to_bytes(2, "big") + payload)}

def make_ack(seq, uid):
    return {"type": "ACK", "seq": seq, "uid": uid, "payload": b"",
            "cksum": checksum(seq.to_bytes(2, "big"))}

def intact(p):
    return p["cksum"] == checksum(p["seq"].to_bytes(2, "big") + p["payload"])

class Simulator:
    def __init__(self, protocol, packets, window, bits, loss=0.0, corruption=0.0,
                 delay=0.0, timeout=1.0, seed=0, rtt=0.5, rate_bps=2_000_000,
                 packet_bits=8000, unsafe=False, guard=True, verbose=True):
        if protocol not in ("gbn", "sr"):
            raise ValueError("protocol must be gbn or sr")
        self.M = 2 ** bits
        if protocol == "gbn" and window > self.M - 1:
            raise ValueError(f"GBN window must be <= 2^k - 1 = {self.M-1}")
        if protocol == "sr" and window > self.M // 2 and not unsafe:
            raise ValueError(f"SR window must be <= 2^(k-1) = {self.M//2} (use --unsafe to demo the ambiguity)")
        for n, p in (("loss", loss), ("corruption", corruption), ("delay", delay)):
            if not 0 <= p <= 1:
                raise ValueError(f"{n} must be in [0,1]")
        self.proto, self.total, self.N, self.bits = protocol, packets, window, bits
        self.loss, self.corr, self.delay_p = loss, corruption, delay
        self.timeout, self.prop = timeout, rtt / 2
        self.tx_time = packet_bits / rate_bps            # L/R = 4 ms
        self.rng = random.Random(seed)
        self.guard = guard
        self.verbose = verbose
        self.data = [f"CASUALTY-LIST-{i:05d}".encode() for i in range(packets)]
        self.events, self.cnt, self.now, self.link_free = [], 0, 0.0, 0.0
        # sender (absolute counters; wire seq = n mod 2^k)
        self.base, self.nextseqnum, self.acked, self.tgen = 0, 0, set(), 0
        # receiver (wire numbers only)
        self.expectedseqnum, self.rcv_base, self.rbuf, self.delivered = 0, 0, {}, []
        # statistics
        self.tx = self.retx = self.acks_sent = self.n_loss = self.n_corrupt = self.n_delay = 0
        self.lines = []

    def log(self, msg):
        line = f"[{self.now:8.3f}s] {msg}"
        self.lines.append(line)
        if self.verbose:
            print(line)

    def push(self, t, kind, **d):
        self.cnt += 1
        heapq.heappush(self.events, (t, self.cnt, kind, d))

    def channel(self, pkt, depart):
        tag = f"{pkt['type']} {pkt['seq']}"
        if self.rng.random() < self.loss:
            self.n_loss += 1
            self.log(f"CHANNEL LOSS: {tag}")
            return
        if self.rng.random() < self.corr:
            self.n_corrupt += 1
            pkt = dict(pkt)
            if pkt["type"] == "DATA":
                b = bytearray(pkt["payload"]); b[self.rng.randrange(len(b))] ^= 1 << self.rng.randrange(8)
                pkt["payload"] = bytes(b)
            else:
                pkt["seq"] ^= 1 << self.rng.randrange(self.bits)
            self.log(f"CHANNEL CORRUPTION: {tag} (bit flipped in transit)")
        extra = 0.0
        if self.rng.random() < self.delay_p:
            extra = self.rng.uniform(0.15, 0.65)
            self.n_delay += 1
            self.log(f"CHANNEL DELAY: {tag} +{extra:.3f}s")
        self.push(depart + self.prop + extra, pkt["type"], pkt=pkt)

    def abs_of(self, p):
        """Map an ACK to the outstanding absolute packet number (or None if stale)."""
        if self.guard:
            n = p["uid"]
            ok = self.base <= n < self.nextseqnum and n % self.M == p["seq"]
            return n if ok else None
        for n in range(self.base, self.nextseqnum):     # wire-only matching (ambiguous!)
            if n % self.M == p["seq"]:
                return n
        return None

    def send_data(self, n, retrans=False):
        self.tx += 1
        if retrans:
            self.retx += 1
        self.log(f"{'RETRANSMIT' if retrans else 'SEND'} pkt {n} (seq={n % self.M})")
        start = max(self.now, self.link_free)             # serialise on the 2 Mbps link
        self.link_free = start + self.tx_time
        self.channel(make_data(n % self.M, self.data[n], n), self.link_free)

    def send_ack(self, wire, uid):
        self.acks_sent += 1
        self.log(f"SEND ACK {wire}")
        self.channel(make_ack(wire, uid), self.now)

    def deliver(self, payload):
        self.delivered.append(payload)
        self.log(f"DELIVER to application: msg #{len(self.delivered)-1}")

    # ---- main loop
    def run(self):
        self.log(f"START {self.proto.upper()} packets={self.total} N={self.N} k={self.bits} "
                 f"loss={self.loss} corr={self.corr} delay={self.delay_p} timeout={self.timeout}")
        self.fill()
        steps = 0
        while self.events and self.base < self.total:
            steps += 1
            if steps > 200_000:
                raise RuntimeError("event limit exceeded (loss too high?)")
            self.now, _, kind, d = heapq.heappop(self.events)
            if kind == "DATA":
                self.gbn_rx(d["pkt"]) if self.proto == "gbn" else self.sr_rx(d["pkt"])
            elif kind == "ACK":
                self.gbn_ack(d["pkt"]) if self.proto == "gbn" else self.sr_ack(d["pkt"])
            elif kind == "GBN_TIMEOUT" and d["gen"] == self.tgen:
                self.gbn_timeout()
            elif kind == "SR_TIMEOUT":
                self.sr_timeout(d["n"])
        ok = sum(1 for i, p in enumerate(self.delivered) if i < self.total and p == self.data[i])
        self.log(f"COMPLETE delivered_correct={ok}/{self.total} tx={self.tx} retx={self.retx} elapsed={self.now:.3f}s")
        return {"protocol": self.proto.upper(), "packets": self.total, "window": self.N,
                "transmitted": self.tx, "retransmissions": self.retx, "delivered": ok,
                "elapsed_s": round(self.now, 3), "throughput_pps": round(ok / self.now, 3),
                "lost": self.n_loss, "corrupted": self.n_corrupt, "delayed": self.n_delay,
                "acks_sent": self.acks_sent}

    def fill(self):
        while self.nextseqnum < self.total and self.nextseqnum < self.base + self.N:
            n = self.nextseqnum
            if self.proto == "gbn" and self.base == self.nextseqnum:
                self.gbn_start_timer()                    # timer belongs to oldest unACKed
            self.send_data(n)
            if self.proto == "sr":
                self.push(self.now + self.timeout, "SR_TIMEOUT", n=n)   # one timer per packet
            self.nextseqnum += 1
        self.log(f"sender window=[{self.base}..{min(self.total-1, self.base+self.N-1)}] "
                 f"base={self.base} nextseqnum={self.nextseqnum}")


    def gbn_start_timer(self):
        self.tgen += 1
        self.push(self.now + self.timeout, "GBN_TIMEOUT", gen=self.tgen)

    def gbn_rx(self, p):
        if not intact(p):
            self.log(f"RECEIVER: pkt (seq={p['seq']}) FAILED checksum; discarded")
            return
        if p["seq"] == self.expectedseqnum and (not self.guard or p["uid"] == len(self.delivered)):
            self.log(f"RECEIVER: pkt {p['seq']} in order (expectedseqnum={self.expectedseqnum})")
            self.deliver(p["payload"])
            self.send_ack(p["seq"], p["uid"])
            self.expectedseqnum = (self.expectedseqnum + 1) % self.M
        else:
            self.log(f"RECEIVER: pkt {p['seq']} OUT OF ORDER (expectedseqnum={self.expectedseqnum}); DISCARD")
            if self.delivered:
                self.send_ack((self.expectedseqnum - 1) % self.M, len(self.delivered) - 1)   # repeat cumulative ACK

    def gbn_ack(self, p):
        if not intact(p):
            self.log(f"SENDER: ACK (seq={p['seq']}) FAILED checksum; ignored")
            return
        n = self.abs_of(p)
        if n is None:
            self.log(f"SENDER: duplicate/stale cumulative ACK {p['seq']}; ignored")
            return
        self.log(f"SENDER: cumulative ACK {p['seq']} acknowledges packets {self.base}..{n}")
        self.base = n + 1
        if self.base == self.nextseqnum:
            self.tgen += 1                                 # stop timer
        else:
            self.gbn_start_timer()
        self.fill()

    def gbn_timeout(self):
        self.log(f"TIMEOUT: oldest unACKed pkt {self.base}; Go-Back-N resends {self.base}..{self.nextseqnum-1}")
        self.gbn_start_timer()
        for n in range(self.base, self.nextseqnum):
            self.send_data(n, retrans=True)


    def sr_rx(self, p):
        if not intact(p):
            self.log(f"RECEIVER: pkt (seq={p['seq']}) FAILED checksum; discarded")
            return
        s, M, N = p["seq"], self.M, self.N
        off = (s - self.rcv_base) % M
        zone = "in" if off < N else ("old" if off >= M - N else "out")
        if self.guard:                                  # reject packets older than one cycle
            u, rb = p["uid"], len(self.delivered)
            zone = "in" if (rb <= u < rb + N) else ("old" if u < rb else "out")
        if zone == "in":
            kind = "in order" if off == 0 else "out of order -> BUFFER"
            if s in self.rbuf:
                kind = "duplicate (already buffered)"
            else:
                self.rbuf[s] = p["payload"]
            self.log(f"RECEIVER: pkt {s} inside window [rcv_base={self.rcv_base}..+{N-1}] {kind}; individual ACK {s}")
            self.send_ack(s, p["uid"])
            while self.rcv_base in self.rbuf:
                self.deliver(self.rbuf.pop(self.rcv_base))
                self.rcv_base = (self.rcv_base + 1) % M
            self.log(f"RECEIVER: rcv_base={self.rcv_base}")
        elif zone == "old":
            self.log(f"RECEIVER: pkt {s} is from the previous window (already delivered); re-ACK")
            self.send_ack(s, p["uid"])
        else:
            self.log(f"RECEIVER: pkt {s} outside receive window; ignored")

    def sr_ack(self, p):
        if not intact(p):
            self.log(f"SENDER: ACK (seq={p['seq']}) FAILED checksum; ignored")
            return
        n = self.abs_of(p)
        if n is None or n in self.acked:
            self.log(f"SENDER: duplicate/stale ACK {p['seq']}; ignored")
            return
        self.acked.add(n)
        self.log(f"SENDER: individual ACK {p['seq']} -> pkt {n} marked acknowledged")
        while self.base in self.acked:
            self.acked.discard(self.base)
            self.base += 1
        self.fill()

    def sr_timeout(self, n):
        if n < self.base or n in self.acked:
            return                                         # ACK arrived; timer is void
        self.log(f"TIMEOUT: pkt {n}; Selective Repeat resends ONLY pkt {n}")
        self.send_data(n, retrans=True)
        self.push(self.now + self.timeout, "SR_TIMEOUT", n=n)

def main():
    a = argparse.ArgumentParser(description="GBN / SR over a simulated unreliable channel")
    a.add_argument("--protocol", choices=["gbn", "sr"], required=True)
    a.add_argument("--packets", type=int, default=200)
    a.add_argument("--window", type=int, default=4)
    a.add_argument("--bits", type=int, default=3)
    a.add_argument("--loss", type=float, default=0.0)
    a.add_argument("--corruption", type=float, default=0.0)
    a.add_argument("--delay", type=float, default=0.0)
    a.add_argument("--timeout", type=float, default=1.0)
    a.add_argument("--seed", type=int, required=True, help="last four digits of YOUR roll number")
    a.add_argument("--unsafe", action="store_true", help="allow SR window > 2^(k-1) (ambiguity demo)")
    a.add_argument("--no-guard", action="store_true", help="disable max-packet-lifetime guard (wire numbers only)")
    a.add_argument("--quiet", action="store_true")
    a.add_argument("--logfile", default="")
    x = a.parse_args()
    sim = Simulator(x.protocol, x.packets, x.window, x.bits, x.loss, x.corruption, x.delay,
                    x.timeout, x.seed, unsafe=x.unsafe, guard=not x.no_guard, verbose=not x.quiet)
    r = sim.run()
    print("\nSUMMARY")
    for k in ("protocol", "packets", "window", "transmitted", "retransmissions", "delivered",
              "elapsed_s", "throughput_pps", "lost", "corrupted", "delayed"):
        print(f"{k}: {r[k]}")
    if x.logfile:
        open(x.logfile, "w").write("\n".join(sim.lines) + "\n")

if __name__ == "__main__":
    main()
