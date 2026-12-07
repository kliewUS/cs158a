# Local Instructions

## Environment Specs
- Kernel Version: 7.0.0-38-generic
- Virutal Machine: Multipass Ubuntu
- CPUS: 2 
- Memory: 4 GB
- Disk Space: 10 GB

## Inital Setup (If not done already. Otherwise, skip to the next main section.)
As Mininet runs only on Linux, you will need to install Multipass if you are running on macOS or Windows.
```
multipass launch --name cc --cpus 2 --memory 4G --disk 10G   # create the VM
multipass shell cc                                           # open a shell inside it
multipass transfer dumbbell.py cc:                           # copy a file from your machine into the VM
```

Then in the Ubuntu VM, install the tools and load up BBR:
```
sudo apt update
sudo apt install mininet openvswitch-switch iperf3 ethtool
sudo modprobe tcp_bbr                                # load the BBR kernel module (Reno and CUBIC are built in)
sysctl net.ipv4.tcp_available_congestion_control    # must list reno cubic bbr
```

# Important note for Apple Silicon Macs only
When a VM CPU goes idle, the macOS wakes it up late, so the netem's delay and the BBR pacing will fire late. Before running the experiments, open a second VM shell (`multipass shell cc`) and run the following command below:

```
for i in $(seq $(nproc)); do chrt -i 0 sh -c 'while :; do :; done' & done   # one busy loop per VM CPU
```
`chrt -i 0` will run the loops at the lowest scheduling priority, so only use CPU time that nothing else will want to use. To stop this command, run the following command:

```
pkill -f 'while :' 
```

# Experiments

Once you finish running the experiments, you can create the plots by running `python cc_analysis.py`. To regenerate only some experiments, name them, e.g. `python cc_analysis.py e3 e6`.

## E1 - Single Flow, cwnd(t)

### E1 Instructions
To run the E1 experiments, start the network with `sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1`. After the network starts, run the following commands at the `mininet>` prompt:
Example for Reno, trial 1:
```
mininet> snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > e1_b1_reno_t1_ss.txt &
mininet> snd0 iperf3 -c 10.0.0.101 -C reno -t 60 -i 0.5 -J --logfile e1_b1_reno_t1.json
```

Make sure to wait until the second line finishes and another 5 seconds for the samepler to exit before starting the next trial. Run through 5 trials for every algorithm, reporting every number as the mean +/- standard deviation over 5 trials.

### E1 Report

![E1_Plot](/project-cc/e1/e1_b1_cwnd_mean_std.png)

Based on the plot above, Reno shows an AIMD sawtooth pattern as expected. The cwnd peak reaches approximately 165 packets, dropping to about 87 packets when cwnd > BDP (83) + B (83) = 166, as expeced. The cwnd tends to stay near the BDP, meaning the link never goes idle and confirms the buffer sizing for a single Reno (B = BDP).

Cubic cwnd peak (W_max) is approximately 165 packets, similar to Reno, but drops to about 125 - 130 packets, which is slightly highly then 0.7 * W_max = 115 and the time period is K = cbrt((165 * 0.3 / 0.4)) = 4.98 seconds, matching relatively closely to the time it takes for the cubic cwnd to rise to W_max. The cubic plot clearly shows a cubic increase before leveling off upon approaching to W_max. 

For BBR, the cwnd tends to sit approximately 180 packets with the plot showing the expected ProbeBW gain cycling, along with the periodic ProbeRTT dip at approximately every 10 seconds. 

Overall, the line plots for the algorithms in a single flow shown match up with the expected shape of each algorithm.

## E2 - Vary B / BDP

### E2 Instructions
Similar to E1, To run the E2 experiments, start the network with `sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 0.1` and run through the E1's single flow trials for every algorithm. Repeat the same process with both `--buf 1` and `--buf 4`. 

### E2 Report
![E2_Plot](/project-cc/e2/e2_util_vs_queue_delay.png)

| Buffer Size | Algorithm | Throughput (Mbps) | Link Utilization | Mean Queue Delay (ms) | Peak Queue Delay (ms) | Predicted Peak (ms) |
|-------------|-----------|-------------------|------------------|-----------------------|-----------------------|---------------------|
| 0.1         | Reno      | 37.6 +/- 0.4      | 0.751 +/- 0.0    | 0.5 +/- 0.0           | 4.7 +/- 5.2           | 2                   |
| 0.1         | Cubic     | 42.4 +/- 0.2      | 0.847 +/- 0.0    | 0.5 +/- 0.0           | 2.4 +/- 0.0           | 2                   |
| 0.1         | BBR       | 46.5 +/- 0.1      | 0.929 +/- 0.0    | 0.7 +/- 0.0           | 2.8 +/- 1.0           | 2                   |
| 1           | Reno      | 47.8 +/- 0.1      | 0.955 +/- 0.0    | 11.0 +/- 0.0          | 21.0 +/- 0.6          | 20                  |
| 1           | Cubic     | 47.8 +/- 0.0      | 0.956 +/- 0.0    | 15.5 +/- 0.1          | 20.7 +/- 0.0          | 20                  |
| 1           | BBR       | 46.9 +/- 0.1      | 0.938 +/- 0.0    | 3.7 +/- 0.1           | 10.3 +/- 2.9          | 20                  |
| 4           | Reno      | 47.7 +/- 0.0      | 0.955 +/- 0.0    | 58.1 +/- 0.0          | 81.4 +/- 0.3          | 80                  |
| 4           | Cubic     | 47.8 +/- 0.0      | 0.957 +/- 0.0    | 66.1 +/- 0.0          | 81.3 +/- 0.1          | 80                  |
| 4           | BBR       | 46.9 +/- 0.1      | 0.937 +/- 0.0    | 3.8 +/- 0.1           | 9.0 +/- 0.5           | 80                  |

**Note: Reno at buf = 0.1 has high standard deviation, likely caused by a timer jitter in one of the trials. The other trials were close to predicted peak of 2 ms.** 

Reno and Cubic's peak queuing delay matches the predicted B/C within about 1 ms at buf = 1 and buf = 4. As seen in the above right graph, both Reno and Cubic lines follow along the predicted line. Reno and Cubic's mean delays are lower than the peak due to the queue draining partly after every loss and refill with the sawtooth. Hence, why the predicted B/C is the peak, not an average. Cubic's mean delay is higher than Reno at buf = 1 and buf = 4, while about the same at buf = 0.1. This is because Cubic drops off to 0.7 * W_max rather than half of W_max in Reno as well as growing the queue much slower near W_max. Hence, the Cubic queue stays more filled on average than Reno.

While the mean queueing delay significantly increases as the buffer size increases, BBR's mean queueing delays remain unaffected. As BBR sets its sending rate by the bottleneck bandwidth times the minimum round-trip time, it never needs to fill the buffer. Hence, why BBR keeps the queue near-empty.

At buf = 0.1, link utilization drops to 0.751 for Reno and 0.847 for Cubic. The buffer is unable to take in the cwnd reduction. As a result, after a packet loss, the cwnd drops below BDP and the link partly idles as expected. Cubic loses less utilization than Reno because Cubic's multiplicative decrease is smaller than Reno. At buf = 1 and buf = 4, both Reno and Cubic have approximately about the same link utilization rate. As buffer size increases, loss-based algorithms trade utilization for delay, while BBR holds high utilization and low delay for every buffer size.

Overall, the experimental results aligns with the expected results. Loss-based algorithms fill the buffer, meaning the peak queueing delay is B/C. Smaller buffers gets lower mean queueing delay, but at the cost of link utilization, while larger buffers gets high link utilization, but at the price of higher mean queueing delays. BBR on the other hand, avoids the trade-off, maintaining high utilization and low queueing delay, regardless of the buffer size.

## E3 - Two Flows, Same Algorithm, Different RTTs

### E3 Instructions
E3 runs two flows with the same algorithm over the shared bottleneck. snd0 always has a 10 ms one-way delay, and snd1 has a longer one-way delay `d1` set by `--delay1`. We test d1 = 20 ms and d1 = 40 ms (RTT_min = 40 / 80 ms, configured RTT ratios 2 and 4) for Reno and CUBIC, 5 trials each.



Validation (`sudo python3 dumbbell.py --bw 50 --delay 10ms --delay1 40ms --buf 1`): `tc qdisc show dev s1-eth1` shows `netem limit 83`; `snd0 ping` gives 20.1 ms and `snd1 ping` gives 80.1 ms (ignoring the first reply, which includes ARP), an empty-queue RTT ratio of 3.99.

To run all E3 trials from the `project-cc` directory:
```
./scripts/run_e3_experiments.sh          # d1 = 20 and 40 ms
./scripts/run_e3_experiments.sh 40       # only one d1 value
```
For each trial the script starts an `ss` sampler on each sender, then starts both flows together,  example :
```
mininet> snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > e3_d40_reno_t1_snd0_ss.txt &
mininet> snd1 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.102:5201; sleep 0.01; done' > e3_d40_reno_t1_snd1_ss.txt &
mininet> snd1 iperf3 -c 10.0.0.102 -C reno -t 60 -i 0.5 -J --logfile e3_d40_reno_t1_snd1.json &
mininet> snd0 iperf3 -c 10.0.0.101 -C reno -t 60 -i 0.5 -J --logfile e3_d40_reno_t1_snd0.json
```
Data is saved in `e3/`. To regenerate the table (`e3/e3_summary.csv`) and plots, run `python3 cc_analysis.py e3`.

### E3 Report

![E3_Ratio](/project-cc/e3/e3_throughput_ratio.png)

![E3_Jain](/project-cc/e3/e3_jain_vs_time.png)

Steady-state values (intervals starting at t >= 5 s), mean +/- std over 5 trials. RTT0 and RTT1 are the average smoothed `rtt` from each sender's `ss` samples.

| d1 | Algorithm | x0 (Mbps) | x1 (Mbps) | RTT0 (ms) | RTT1 (ms) | x0 / x1 | RTT1 / RTT0 | (RTT1 / RTT0)^2 | Jain's J |
|----|-----------|-----------|-----------|-----------|-----------|---------|-------------|-----------------|----------|
| 20 ms | Reno  | 26.3 +/- 1.0 | 21.1 +/- 1.0 | 31.4 +/- 0.1 | 51.4 +/- 0.1 | 1.25 +/- 0.11 | 1.64 | 2.68 | 0.987 +/- 0.009 |
| 20 ms | Cubic | 23.5 +/- 2.5 | 24.4 +/- 2.5 | 34.7 +/- 0.2 | 54.6 +/- 0.1 | 0.98 +/- 0.21 | 1.58 | 2.48 | 0.991 +/- 0.012 |
| 40 ms | Reno  | 37.0 +/- 1.7 | 10.7 +/- 1.8 | 30.5 +/- 0.2 | 90.6 +/- 0.1 | 3.56 +/- 0.85 | 2.97 | 8.84 | 0.767 +/- 0.047 |
| 40 ms | Cubic | 30.4 +/- 3.6 | 17.6 +/- 3.6 | 34.0 +/- 0.1 | 94.0 +/- 0.2 | 1.81 +/- 0.51 | 2.77 | 7.66 | 0.920 +/- 0.054 |

Per-flow loss rate : Reno d20 0.096% (snd0) vs 0.102% (snd1); Reno d40 0.126% vs 0.055%; Cubic d40 0.041% vs 0.025%.

**1. Measured vs. configured RTT ratio.** The configured ratios are 2 and 4, but the measured ratios are only 1.6 and 3.0. Both flows share the same bottleneck queue, which adds about 10-14 ms to both RTTs. Adding the same delay to both RTTs pulls their ratio towards 1, as predicated by e3 instructions. With `buf = 1` set, the queue can add at most `RTT_min = 20 ms;` the average is lower because the loss-based sawtooth drains the queue after every loss (as in E2).

**2. Reno is RTT-unfair, and more so as the RTT gap grows.** At d40 the 20 ms flow gets 3.56x the throughput of the 80 ms flow (J = 0.77), versus 1.25x at d20 (J = 0.99). Additionally, Reno's additive increase is one packet per RTT, so the short-RTT flow grows its window 3x faster in wall-clock time and recovers from each loss much sooner, while each flow's throughput is cwnd / RTT. At d40, the measured ratio (3.56) is higher than the prediction x0 / x1 = RTT1 / RTT0 = 2.97, but far below the drop tail prediction (RTT1 / RTT0)^2 = 8.84. The squared model assumes fully synchronized losses. The loss rates show the losses were not synchronized since the short-RTT flow, which sends more packets and in larger bursts, saw 2.3x the loss rate of the long-RTT flow (0.126% vs 0.055%). Meaning that those extra losses on snd0 could be holding the ratio below the squared prediction, so the result could lie between the two models. At d20 the measured ratio (1.25 +/- 0.11) is clearly below even the simple model (1.64), even though both flows saw nearly the same loss rate (0.096% vs 0.102%). The simple model treats each flow as an idealized AIMD sawtooth with periodic losses, but Linux Reno recovers with SACK and Proportional Rate Reduction and does not cut the window in a single step. So the per-RTT growth advantage of the short flow matters less when the RTTs differ by only 1.6x. Lastly, at d40 where the RTT gap is larger, the RTT effect dominates and the model holds better.

**3. CUBIC is much less RTT-dependent.** First, it is critical to establish that CUBIC's window is a function of the time since the last loss, `W(t) = C_c (t - K)^3 + W_max`, not of the number of RTTs. So this means that a long-RTT flow regrows its window about as fast in wall-clock time as a short-RTT flow. As a result, CUBIC splits the link almost evenly at d20 (0.98) and only 1.81 : 1 at d40 (J = 0.92), compared with Reno's 3.56 : 1. However, CUBIC is not perfectly RTT-independent since throughput is still cwnd / RTT. Additinoally, at this BDP CUBIC operates partly in its TCP-friendly (Reno-emulating) region so some RTT bias remains. CUBIC also has larger error bars (std 0.21-0.51) because its slower, flatter approach to `W_max` makes the outcome of each trial depend more on which flow lost packets first.

**4. Convergence (Jain over time).** At d20 both algorithms are close to fair (J around 0.95-0.99) from the first window. At d40, CUBIC starts unfair (J around 0.63 during slow start) but converges to J around 0.95-0.98 after about 35-40 s. Reno at d40 rises to only about 0.8 by 20 s and then stays between 0.73 and 0.81 for the rest of the run. It never converges to a fair share since the RTT unfairness is a steady state property of AIMD.

**5. Note Measurement Artifact.** It is important to note that a few of our snd1's 0.5 s iperf3 intervals read 0 Mbps mid-run. We at first theorized that these were stalls but we eventually found out that they weren’t since the ss samples show cwnd stayed at 29 packets or above around each one. A timeout would reset it to 1. Additionally, iperf3 measures throughput at the sender so a full send buffer may make an interval read zero while TCP is transmitting. Averages were not affected and the sum x0 + x1 was 47-48 Mbps in every trial.

## E6 - Our Own Experiment: Does CUBIC Stay Fair to Reno as the BDP Grows?

### Hypothesis
In small bandwidth delay products, CUBIC runs in "TCP-friendly" region. In this region it emulates the growth window of Reno. Meaning that, a CUBIC flow and a Reno flow sharing a bottleneck should split it nearly equally. Additionally, as RTT grows it causes CUBIC's cubic growth to outpaces Reno's one-packet-per-RTT increase and CUBIC should keep more of its window after each loss. It is important to also note that CUBIC's growth depends on wall-clock time, while Reno adds one packet per RTT. Combining all of this information, **we expect CUBIC's throughput share to be about 0.5 at small BDP and to increase as BDP grows.**



### Setup
One CUBIC flow (snd0 -> rcv0) and one Reno flow (snd1 -> rcv1) share a 50 Mbps bottleneck with buf = 1 x BDP. Both senders have the same one-way delay d, which we sweep to change the BDP:

| d | RTT_min | BDP = B |
|---|---------|---------|
| 5 ms  | 10 ms | 42 pkts |
| 10 ms | 20 ms | 83 pkts |
| 40 ms | 80 ms | 333 pkts |

5 trials per setting, 60 s flows started together, steady state = intervals starting at t >= 5 s. 
```
./scripts/run_e6_experiments.sh          # d = 5, 10, 40 ms
./scripts/run_e6_experiments.sh 40       # only one delay
```
Each trial uses the same two-flow commands as E3/E4 with `-C cubic` on snd0 and `-C reno` on snd1, and the network is started with `sudo python3 dumbbell.py --bw 50 --delay <d>ms --buf 1`.  To regenerate the table  and plot, run `python3 cc_analysis.py e6`.

### Result

![E6_Plot](/project-cc/e6/e6_cubic_vs_reno.png)

| RTT_min | BDP | CUBIC x (Mbps) | Reno x (Mbps) | CUBIC share | Jain's J | Retransmits CUBIC / Reno |
|---------|-----|----------------|---------------|-------------|----------|--------------------------|
| 10 ms | 42 pkts  | 25.4 +/- 0.5 | 22.5 +/- 0.5 | 0.530 +/- 0.011 | 0.996 +/- 0.002 | 178 / 302 |
| 20 ms | 83 pkts  | 26.7 +/- 2.3 | 21.2 +/- 2.4 | 0.557 +/- 0.049 | 0.980 +/- 0.026 | 50 / 233 |
| 80 ms | 333 pkts | 28.3 +/- 0.9 | 19.9 +/- 1.0 | 0.587 +/- 0.020 | 0.970 +/- 0.013 | 49 / 599 |

**Results : ** Taking a look at the results, we see that the hypothesis is supported but the overall effect is modest. Specifically, CUBIC's share increases with BDP, from 0.53 at 42 packets to 0.56 at 83 and 0.59 at 333 packets, so a larger BDP gives CUBIC more of the link. However, two parts of the hypothesis were not exactly right:

1. **CUBIC is already slightly ahead at the smallest BDP (0.53, not 0.50).** The TCP-friendly region makes CUBIC grow *at least* as fast as an estimated Reno flow, but CUBIC still backs off to 0.7 x W_max after a loss instead of 0.5 x. 
2. **The unfairness grows  slowly.** Even at BDP = 333 packets, Jain's index is 0.97 (the two flows still share the link fairly). At 50 Mbps with RTT 80 ms the window is still only a few hundred packets, and the time between losses is short. CUBIC's growth only clearly beats Reno's when the time between losses is long and the windows are large.

**Retransmissions.** It is important to note that Reno retransmits a lot more than CUBIC, and the gap increases with BDP: 302 vs 178 at 42 packets, but 599 vs 49 at 333 packets. Reno fills the buffer to overflow more often, and with a larger BDP each Reno overflow loses a larger burst of packets. CUBIC spends most of its time on the flat plateau near W_max. Even though Reno takes more of the losses, CUBIC's larger post loss window still gives it the bigger share.

**The 20 ms setting is the noisiest**. With a medium-sized buffer, small differences in when each flow first loses packets after slow start persist for the whole 60 s run.

**Measurement note :** At RTT 80 ms, the Reno flow's 0.5 s iperf3 intervals alternate between 0 and about 54.5 Mbps, which is above the 50 Mbps capacity. This is the same note described in E3 (bytes written to the socket in bursts), not real stalls. We can see that this is the case since the `ss` samples show Reno's cwnd never dropped below 111 packets, and averaged over the run the sender (23.2 Mbps) and receiver (21.9 Mbps) totals agree within about 6%. The sum of the two flows was 47.8-48.6 Mbps in every trial.
