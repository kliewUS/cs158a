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

Once you finish running the experiments, you can create the plots by running `python cc_analysis.py`.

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
