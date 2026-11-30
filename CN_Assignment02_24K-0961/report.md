# CS3001 Assignment 2 - Reliable Transfer for a Disaster-Response Network
- Name: M.Mahad Khan
- Section: BCS-5C
- Roll No: 24K-0961  
- Seed: 0961 (= 961)


## 1. Approach and implementation
A self-written discrete-event simulator (priority queue of arrival/timeout events) connects a sender and receiver through an unreliable channel. Each data packet and ACK is independently lost, corrupted (a bit flip caught by a 16-bit Internet checksum) or delayed (+0.15-0.65 s). 
#### Link: R = 2 Mbps, L = 8000 bits (4 ms), RTT = 0.5 s.
#### **GBN:** `base`, `nextseqnum`, one timer for the oldest unACKed packet, cumulative ACKs; receiver keeps `expectedseqnum`, discards out-of-order packets and repeats the last cumulative ACK; timeout resends every outstanding packet.
#### **SR:** sender `base`/`nextseqnum` with a timer per packet and individual ACKs; receiver `rcv_base` window buffers out-of-order packets, ACKs each one, delivers in order; timeout resends only that packet. Sequence numbers wrap mod 2^k; a max-packet-lifetime guard (see README) removes stale copies. Every run verifies the delivered data against the original.

## 2. Task 1 - Scenario and protocol decision
1. **Why reliability matters.** Casualty lists, supply requests and rescue assignments drive life-or-death decisions. A lost, corrupted or reordered packet could send a team to the wrong place, so every packet must arrive intact and in order.
2. **Stop-and-Wait.** Transmitting one 8000-bit packet takes L/R = 4 ms but the ACK needs a 500 ms RTT, so the sender idles ~99% of the time and the expensive satellite link is almost empty.
3. **Pipelining.** The sender can keep several packets in flight while earlier ACKs are still travelling, using the long propagation delay for useful transmission and raising utilisation roughly N-fold.
4. **GBN or SR: SR.** (i) Bandwidth is limited and the link loses/corrupts packets: GBN resends the whole outstanding window after one loss, wasting scarce capacity, SR resends only the missing packet. (ii) With a large bandwidth-delay product the window is large, so a GBN loss is costly and its receiver discards good packets that SR would buffer. The price is receiver buffering and per-packet timers, acceptable at the EOC.

## 3. Task 2 - Trace (N = 4, packets 0-9, packet 2 lost)
Assumption: ACK 1 returns long before pkt 2's timer expires (RTT 0.5 s vs timeout 1 s), so pkt 5 is sent before the timeout; all packets other than the first copy of pkt 2 arrive.

### (a) Go-Back-N
| # | Sender | Packet | Receiver | ACK | Sender window |
|---|---|---|---|---|---|
|1|Send 0|0|...|...|[0-3]|
|2|Send 1|1|...|...|[0-3]|
|3|Send 2|2|**LOST**|...|[0-3]|
|4|Send 3|3|...|...|[0-3]|
|5| |0|expected 0: in order, deliver|ACK 0|[0-3]|
|6| |1|in order, deliver|ACK 1|[0-3]|
|7| |3|expected 2: out of order, **discard**|ACK 1 (repeat)|[0-3]|
|8|ACK 0 rcvd; send 4|4|...|...|[1-4]|
|9|ACK 1 rcvd; send 5|5|...|...|[2-5]|
|10|dup ACK 1 ignored|...|...|...|[2-5]|
|11| |4|out of order, discard|ACK 1|[2-5]|
|12| |5|out of order, discard|ACK 1|[2-5]|
|13|dup ACKs 1 ignored|...|...|...|[2-5]|
|14|**TIMEOUT pkt 2**: resend 2,3,4,5|2,3,4,5|...|...|[2-5]|
|15| |2|in order, deliver|ACK 2|[2-5]|
|16| |3, 4, 5|each in order, deliver|ACK 3, 4, 5|[2-5]|
|17|ACK 2 rcvd; send 6|6|...|...|[3-6]|
|18|ACK 3 rcvd; send 7|7|...|...|[4-7]|
|19|ACK 4 rcvd; send 8|8|...|...|[5-8]|
|20|ACK 5 rcvd; send 9|9|...|...|[6-9]|
|21| |6, 7, 8, 9|each in order, deliver|ACK 6, 7, 8, 9|[6-9]|
|22|ACK 6 rcvd|...|...|...|[7-9]|
|23|ACK 7 rcvd|...|...|...|[8-9]|
|24|ACK 8 rcvd|...|...|...|[9]|
|25|ACK 9 rcvd - all 10 delivered|...|...|...|empty|

### (b) Selective Repeat (sender window / receiver window `rcv_base`)
| # | Sender | Packet | Receiver | ACK | Sender win | Receiver win |
|---|---|---|---|---|---|---|
|1|Send 0|0|...|...|[0-3]|[0-3]|
|2|Send 1|1|...|...|[0-3]|[0-3]|
|3|Send 2|2|**LOST**|...|[0-3]|[0-3]|
|4|Send 3|3|...|...|[0-3]|[0-3]|
|5| |0|accept, deliver|ACK 0|[0-3]|[1-4]|
|6| |1|accept, deliver|ACK 1|[0-3]|[2-5]|
|7| |3|in window, **buffer**|ACK 3|[0-3]|[2-5]|
|8|ACK 0 rcvd; send 4|4|...|...|[1-4]|[2-5]|
|9|ACK 1 rcvd; send 5|5|...|...|[2-5]|[2-5]|
|10|ACK 3 rcvd: mark 3|...|...|...|[2-5]|[2-5]|
|11| |4|buffer|ACK 4|[2-5]|[2-5]|
|12| |5|buffer|ACK 5|[2-5]|[2-5]|
|13|ACK 4, 5 rcvd: mark (base stays 2)|...|...|...|[2-5]|[2-5]|
|14|**TIMEOUT pkt 2**: resend only 2|2|...|...|[2-5]|[2-5]|
|15| |2|accept; deliver 2,3,4,5 in order|ACK 2|[2-5]|[6-9]|
|16|ACK 2 rcvd: 2-5 all acked, base -> 6; send 6,7,8,9|6,7,8,9|...|...|[6-9]|[6-9]|
|17| |6, 7, 8, 9|each in order, deliver|ACK 6, 7, 8, 9|[6-9]|done|
|18|ACKs 6-9 rcvd: all delivered|...|...|...|empty|done|

**Retransmissions:** GBN retransmits **4** packets (2, 3, 4, 5); SR retransmits **1** (pkt 2). GBN's receiver discarded the good packets 3, 4, 5 as out of order and has only a cumulative ACK, so the sender cannot know they arrived and must resend the whole outstanding window. SR buffered 3, 4, 5 and ACKed them individually, so only the lost packet is resent. *(If your instructor's key assumes pkt 5 was not yet sent when the timer fired, the counts are 3 vs 1 - state your assumption.)*

## 4. Results (Task 4) - 200 packets, N = 4, k = 3, seed = 0961
| Scenario | Protocol | Transmitted | Retrans. | Delivered | Elapsed (s) | Throughput (pkt/s) |
|---|---|---|---|---|---|---|
| A Reliable | GBN | 200 | 0 | 200 | 25.212 | 7.933 |
| A Reliable | SR | 200 | 0 | 200 | 25.212 | 7.933 |
| B Loss 0.10 | GBN | 288 | 88 | 200 | 53.884 | 3.712 |
| B Loss 0.10 | SR | 246 | 46 | 200 | 52.74 | 3.792 |
| C Mixed | GBN | 347 | 147 | 200 | 78.213 | 2.557 |
| C Mixed | SR | 251 | 51 | 200 | 51.602 | 3.876 |

![GBN vs SR](gbn_vs_sr.png)

**Comparison.** On the reliable channel both protocols behave identically: no retransmissions and the same completion time. Under 10% loss GBN retransmits 88 packets against 46 for SR (about 1.9x), because each loss makes the receiver discard good out-of-order packets and the sender resend the whole outstanding window, while SR resends only packets whose individual ACKs are missing; throughput is similar here (3.71 vs 3.79 pkt/s) because with N = 4 the window is small and timeouts dominate the time. With mixed errors the gap widens (147 vs 51 retransmissions, about 2.9x): delayed packets and ACKs cause extra GBN timeouts that each resend the full window, so SR finishes much sooner (3.88 vs 2.56 pkt/s). Both protocols deliver all 200 packets correctly and in order; GBN is simpler, whereas SR is more bandwidth-efficient at the cost of receiver buffering and per-packet timers, which suits a bandwidth-limited satellite link.

## 5. Task 5 - Transport-layer analysis
**1. Pipelining.** Stop-and-Wait sends one packet per RTT; pipelining lets N packets be in flight per RTT. L/R = 8000 / 2x10^6 = 0.004 s.
- Stop-and-Wait: U = 0.004 / (0.5 + 0.004) = 0.004/0.504 = **0.00794 (0.79%)**.
- N = 4: U = 4 x 0.004 / 0.504 = 0.016/0.504 = **0.03175 (3.17%)**, i.e. 4x better. (Bandwidth-delay product = 2 Mbps x 0.5 s = 10^6 bits = 125 packets, so N ~ 126 would be needed to fill the pipe.)

**2. Sequence numbers (k = 3).** (a) 2^3 = **8** numbers (0-7). (b) Max safe SR window = 2^(k-1) = **4**. (c) If N were larger than 4, sender and receiver windows overlap in the wrapped number space, so an old retransmission can look like new data. Example with N = 5:
```
Sender window sends 0 1 2 3 4        Receiver accepts all, delivers, window -> [5 6 7 0 1]
All ACKs (0-4) are LOST
Sender times out, retransmits OLD pkt 0
Receiver: seq 0 is inside its new window [5 6 7 0 1] -> accepts it as NEW packet 0   (WRONG: duplicate delivered as new data)
```
With N = 4 the receiver's new window is [4 5 6 7], which does not contain 0, so the old copy is recognised as a duplicate and just re-ACKed.
