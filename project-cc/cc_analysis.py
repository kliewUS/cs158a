import glob
import os
import re
import csv
import json

import numpy as np
import matplotlib.pyplot as plt

E1_DIR = 'e1'
BUFFER = '1'
DURATION = 60.0
TIMESTEP = 0.1
ERROR_BAR_EVERY = 2.0

E2_DIR = 'e2'
E2_BUFFERS = ['0.1', '1', '4']
BW = 50.0
RTT_MIN = 20.0
SKIP_S = 5.0

E3_DIR = 'e3'
E3_DELAYS = ['20', '40']   # snd1 one-way delays (ms) used in E3
E3_DELAY0 = 10.0           # snd0 one-way delay (ms)
INTERVAL_S = 0.5           # iperf3 reporting interval (-i 0.5)
JAIN_WINDOW = 10           # ten 0.5 s intervals = 5 s sliding window

E6_DIR = 'e6'
E6_DELAYS = ['5', '10', '40']  # one-way delays (ms) for both senders in E6

E4_DIR = 'e4'
E4_BUFFERS = ['0.1', '1', '4']

E5_DIR = 'e5'
E5_LOSSES = ['0.01', '0.1', '0.5', '1', '2']

timestep_regex = re.compile(r'^\d+\.\d+$')
cwnd_regex = re.compile(r'\bcwnd:(\d+)')
acked_regex = re.compile(r'\bbytes_acked:(\d+)')
rtt_regex = re.compile(r'\brtt:([\d.]+)/')
mss_regex = re.compile(r'\bmss:(\d+)')

"""
    Parse the sampler output file.
    Every sample contains a timestamp and ss output for the connections to rcv0.
    ss output contains cwnd: (packets) and rtt: (Smoothed RTT/variance in ms)
    BBR flows also show bbr:
    Currently only parses timestamp and cwnd for E1 
    as well as the iperf3's control connection to keep track of 
    the socket that has the largest bytes_acked.
"""
def parse_ss(path):
    times, cwnds = [], []
    # best = (bytes_acked, cwnd)
    ts, best = None, None
    
    with open(path) as file:
        for line in file:
            # If we parse a new timestamp, 
            # then append the current timestamp, the socket with the largest bytes_acked, and the cwnd window of said socket.
            if timestep_regex.match(line.strip()):
                if ts is not None and best is not None:
                    times.append(ts)
                    cwnds.append(best[1])

                ts, best = float(line), None

            elif 'cwnd:' in line:
                cwnd = int(cwnd_regex.search(line).group(1))
                match = acked_regex.search(line)
                
                if match:
                    acked = int(match.group(1))
                else:
                    acked = 0
                
                if best is None or acked > best[0]:
                    best = (acked, cwnd)

    # Append the final timestamp and cwnd to the times and cwnds lists.
    if ts is not None and best is not None:
        times.append(ts)
        cwnds.append(best[1])

    return np.array(times), np.array(cwnds, dtype=float)

"""
    Similar to parse_ss, but returns the RTT of the connection instead of cwnd.
"""
def parse_ss_rtt(path):
    times, rtts = [], []
    # best = (bytes_acked, cwnd)
    ts, best = None, None
    
    with open(path) as file:
        for line in file:
            # If we parse a new timestamp, 
            # then append the current timestamp, the socket with the largest bytes_acked, and the rtt of said socket.
            if timestep_regex.match(line.strip()):
                if ts is not None and best is not None:
                    times.append(ts)
                    rtts.append(best[1])

                ts, best = float(line), None

            elif 'cwnd:' in line and rtt_regex.search(line):
                rtt = float(rtt_regex.search(line).group(1))
                match = acked_regex.search(line)
                
                if match:
                    acked = int(match.group(1))
                else:
                    acked = 0
                
                if best is None or acked > best[0]:
                    best = (acked, rtt)

    # Append the final timestamp and rtt to the times and rtts lists.
    if ts is not None and best is not None:
        times.append(ts)
        rtts.append(best[1])

    return np.array(times), np.array(rtts, dtype=float)

"""
    Parses timestamp, RTT (ms), and MSS (bytes) from the socket with the largest bytes_acked.
"""
def parse_ss_rtt_mss(path):
    times, rtts = [], []
    ts, best = None, None
    mss = 1448

    with open(path) as file:
        for line in file:
            if timestep_regex.match(line.strip()):
                if ts is not None and best is not None:
                    times.append(ts)
                    rtts.append(best[1])
                ts, best = float(line), None

            elif 'cwnd:' in line and rtt_regex.search(line):
                rtt = float(rtt_regex.search(line).group(1))
                mss_match = mss_regex.search(line)
                if mss_match:
                    mss = int(mss_match.group(1))

                match = acked_regex.search(line)
                acked = int(match.group(1)) if match else 0

                if best is None or acked > best[0]:
                    best = (acked, rtt)

    if ts is not None and best is not None:
        times.append(ts)
        rtts.append(best[1])

    return np.array(times), np.array(rtts, dtype=float), mss

"""
    Steady-state throughput (Mbps) - Average of the per-interval throughput.
    We skip intervals that start before slow start and also return retransmissions.
"""
def parse_iperf(path):
    with open(path) as file:
        data = json.load(file)

    bps = []

    for interval in data['intervals']:
        if interval['sum']['start'] >= SKIP_S:
            bps.append(interval['sum']['bits_per_second'])

    return np.mean(bps) / 1e6, data['end']['sum_sent']['retransmits']

"""
    Clips the trials results, so that we only get the results from t = 0 to 60 seconds.
    Set any cwnd values outside of this interval to NaN.
"""
def resample(t, cwnd, grid):
    index = np.searchsorted(t, grid, side='right') - 1
    out = cwnd[np.clip(index, 0, None)]
    out[index < 0] = np.nan
    out[grid > t[-1]] = np.nan
    return out

"""
    Plots cwnd(t) single flow for each algorithm.
    Retrieves the _ss.txt files for every algorithm (Reno, Cubic, BBR).
    Parses the timestamp. and the cwnd from the socket with the largest bytes_acked and puts them into separate lists.
    Clips the trial results between 0 and 60 seconds.
    Computes the mean +/- std over five trials and plot it for each algorithm.
"""
def plot_e1():
    grid = np.arange(0.0, DURATION + 1e-9, TIMESTEP)
    step = int(round(ERROR_BAR_EVERY / TIMESTEP))
    algorithms = [('reno', 'Reno', 'tab:blue'),
                  ('cubic', 'Cubic', 'tab:orange'),
                  ('bbr', 'BBR', 'tab:green')
                  ]
    fig, ax = plt.subplots(figsize=(11, 5.5))
    for i, (algorithm, label, color) in enumerate(algorithms):
        files = sorted(glob.glob(os.path.join(E1_DIR, '**', f'e1_b{BUFFER}_{algorithm}_t*_ss.txt'), recursive=True))

        traces = []
        for path in files:
            time, cwnd = parse_ss(path)
            traces.append(resample(time - time[0], cwnd, grid))

        # Vertically stack all of the trial results row wise, so that we can compute the mean and std.
        traces = np.vstack(traces)

        # Compute the mean +/- std over five trials, ignoring NaNs.
        mean = np.nanmean(traces, axis=0)
        std = np.nanstd(traces, axis=0, ddof=1)

        ax.plot(grid, mean, color=color, lw=1.2, label=f'{label} (n={len(files)})')
        
        # Setup error-bars for every algorithm.
        sel = slice(i * step // 3, None, step)
        ax.errorbar(grid[sel], mean[sel], yerr=std[sel], fmt='o', ms=4, color=color, elinewidth=1.2, capsize=3)

    ax.set_xlabel('Time (s)')
    ax.set_ylabel('Cwnd (packets)')
    ax.set_title(f"Experiment 1: Single Flow cwnd(t), mean +/- std over 5 trials (buffer = 1)")
    ax.set_xlim(0, DURATION)
    ax.set_ylim(bottom=0)
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(E1_DIR, f'e1_b{BUFFER}_cwnd_mean_std.png'), dpi=150)
    plt.show()

"""
    For every buffer and algorithm, we compute each trial the following:
    Throughput x, utilization U = x / C, mean and peak queueing delay (rtt - RTT_min), and retransmissions.
    All numbers reported are mean +/- std over 5 trials and are written to a CSV.
    Also, plots two graphs: Utilization over mean queueing delay and Peak queueing delay over buffer size against the 
    prediction B / C = buf * RTT_min.
"""
def plot_e2():
    algorithms = [('reno', 'Reno', 'tab:blue'),
                  ('cubic', 'Cubic', 'tab:orange'),
                  ('bbr', 'BBR', 'tab:green')
                  ]
    rows = []

    for buffer in E2_BUFFERS:
        for algorithm, label, _ in algorithms:
            files = sorted(glob.glob(os.path.join(E2_DIR, '**', f'e2_b{buffer}_{algorithm}_t*.json'), recursive=True))

            trials = []
            for json_path in files:
                ss_path = json_path.replace('.json', '_ss.txt')
                x, retx = parse_iperf(json_path)

                # Holds only samples after slow start, measured from the first sample of the single-flow
                time, rtt = parse_ss_rtt(ss_path)
                rtt = rtt[(time - time[0]) >= SKIP_S]
                queue_delay = rtt - RTT_MIN
                
                trials.append([x, x / BW, queue_delay.mean(), queue_delay.max(), retx])

            # print(f'Trial mean: {trials}')

            trials = np.array(trials, dtype=float)
            mean = trials.mean(axis=0)
            std = trials.std(axis=0, ddof=1)

            # Append trial results to list.
            rows.append({
                "buf": buffer, "algorithm": label, 'n': len(trials),
                'x_mbps': mean[0], 'x_std': std[0],
                'U': mean[1], 'U_std': std[1],
                'queue_delay_mean_ms': mean[2], 'queue_delay_mean_std': std[2],
                'queue_delay_peak_ms': mean[3], 'queue_delay_peak_std': std[3],
                'queue_pred_ms': float(buffer) * RTT_MIN,
                'retransmissions': mean[4], 'retransmissions_std': std[4],
            })

    # Writes summary table to CSV.
    with open(os.path.join(E2_DIR, 'e2_summary.csv'), 'w', newline='') as file:
        wr = csv.DictWriter(file, fieldnames=rows[0].keys())
        wr.writeheader()
        wr.writerows(rows)

    
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.5))
    markers = {'0.1': 'o', '1': 's', '4': '^'}
    buffers = np.array([float(b) for b in E2_BUFFERS])

    for algorithm, label, color in algorithms:
        algorithm_rows = [r for r in rows if r['algorithm'] == label]

        # Utilization over mean queueing delay to find the trade-off between the two variables.
        for r in algorithm_rows:
            ax1.errorbar(r['queue_delay_mean_ms'], r['U'], xerr=r['queue_delay_mean_std'], yerr=r['U_std'], 
                            fmt=markers[r['buf']], color=color, ms=8, capsize=3)
        ax1.plot([r['queue_delay_mean_ms'] for r in algorithm_rows], [r['U'] for r in algorithm_rows], 
                    color=color, lw=1, alpha=0.5, label=label)

        # Peak queueing delay over buffer size
        ax2.errorbar(buffers, [r['queue_delay_peak_ms'] for r in algorithm_rows], yerr=[r['queue_delay_peak_std'] for r in algorithm_rows],
                        fmt='o-', color=color, capsize=3, label=f'{label} peak')

    ax1.set_xlabel('Mean queueing delay = rtt - RTT_min (ms)')
    ax1.set_ylabel('Link utilization = U = x / C')
    ax1.set_title('Utilization over queueing delay')
    ax1.grid(alpha=0.3)

    handles, _ = ax1.get_legend_handles_labels()
    handles += [plt.Line2D([], [], color='gray', marker=m, ls='', ms=8, label=f'buffer = {b}') for b, m in markers.items()]
    ax1.legend(handles=handles, loc='lower right')

    grid = np.logspace(np.log10(buffers.min()), np.log10(buffers.max()), 50)
    ax2.plot(grid, grid * RTT_MIN, 'k--', lw=1, label='Predicted Peak (B/C)')
    ax2.set_xscale('log')
    ax2.set_yscale('log')
    ax2.set_xticks(buffers)
    ax2.set_xticklabels(E2_BUFFERS)
    ax2.set_xlabel('Buffer size B = buf x BDP')
    ax2.set_ylabel('Peak queueing delay (ms)')
    ax2.set_title('Peak queueing delay over buffer size')
    ax2.grid(alpha=0.3)
    ax2.legend()

    fig.suptitle(f'Experiment 2: vary B / BDP, mean +/- std over 5 trials (C = {BW:.0f} Mbps, RTT_min = {RTT_MIN:.0f} ms)')
    fig.tight_layout()
    fig.savefig(os.path.join(E2_DIR, 'e2_util_vs_queue_delay.png'), dpi=150)
    plt.show()

"""
    Experiment 4: BBR (snd0) vs CUBIC (snd1) across buffer sizes (0.1, 1, 4 x BDP).
    Computes steady-state throughput, throughput share x_i / (x_0 + x_1), and Jain's fairness index
    as mean +/- std over 5 trials, saves e4_summary.csv, and plots shares and Jain's index.
"""
def plot_e4():
    rows = []

    for buffer in E4_BUFFERS:
        snd0_files = sorted(glob.glob(os.path.join(E4_DIR, '**', f'e4_b{buffer}_bbr_cubic_t*_snd0.json'), recursive=True))

        trials = []
        for snd0_path in snd0_files:
            snd1_path = snd0_path.replace('_snd0.json', '_snd1.json')
            x_bbr, retx_bbr = parse_iperf(snd0_path)
            x_cubic, retx_cubic = parse_iperf(snd1_path)

            total = x_bbr + x_cubic
            share_bbr = x_bbr / total
            share_cubic = x_cubic / total
            jain = (total ** 2) / (2.0 * (x_bbr ** 2 + x_cubic ** 2))

            trials.append([x_bbr, x_cubic, share_bbr, share_cubic, jain, retx_bbr, retx_cubic])

        trials = np.array(trials, dtype=float)
        mean = trials.mean(axis=0)
        std = trials.std(axis=0, ddof=1)

        rows.append({
            'buf': buffer, 'n': len(trials),
            'bbr_mbps': mean[0], 'bbr_std': std[0],
            'cubic_mbps': mean[1], 'cubic_std': std[1],
            'bbr_share': mean[2], 'bbr_share_std': std[2],
            'cubic_share': mean[3], 'cubic_share_std': std[3],
            'jain_index': mean[4], 'jain_std': std[4],
            'bbr_retx': mean[5], 'cubic_retx': mean[6],
        })

    with open(os.path.join(E4_DIR, 'e4_summary.csv'), 'w', newline='') as file:
        wr = csv.DictWriter(file, fieldnames=rows[0].keys())
        wr.writeheader()
        wr.writerows(rows)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.5))
    x_pos = np.arange(len(E4_BUFFERS))
    width = 0.35

    bbr_shares = [r['bbr_share'] for r in rows]
    bbr_share_errs = [r['bbr_share_std'] for r in rows]
    cubic_shares = [r['cubic_share'] for r in rows]
    cubic_share_errs = [r['cubic_share_std'] for r in rows]

    ax1.bar(x_pos - width / 2, bbr_shares, width, yerr=bbr_share_errs,
            color='tab:green', capsize=4, label='BBR (snd0)')
    ax1.bar(x_pos + width / 2, cubic_shares, width, yerr=cubic_share_errs,
            color='tab:orange', capsize=4, label='CUBIC (snd1)')
    ax1.axhline(0.5, color='k', ls='--', lw=1, label='Equal share (0.5)')
    ax1.set_xticks(x_pos)
    ax1.set_xticklabels([f'{b} x BDP' for b in E4_BUFFERS])
    ax1.set_ylim(0, 1.08)
    ax1.set_xlabel('Bottleneck Buffer Size B')
    ax1.set_ylabel('Throughput Share x_i / (x_0 + x_1)')
    ax1.set_title('Throughput Share: BBR vs. CUBIC')
    ax1.grid(axis='y', alpha=0.3)
    ax1.legend()

    jains = [r['jain_index'] for r in rows]
    jain_errs = [r['jain_std'] for r in rows]

    ax2.errorbar(x_pos, jains, yerr=jain_errs, fmt='o-', color='tab:purple',
                 ms=8, lw=1.5, capsize=4, label="Jain's Fairness Index")
    ax2.axhline(1.0, color='k', ls='--', lw=1, label='Ideal fairness (J = 1.0)')
    ax2.set_xticks(x_pos)
    ax2.set_xticklabels([f'{b} x BDP' for b in E4_BUFFERS])
    ax2.set_ylim(0.45, 1.05)
    ax2.set_xlabel('Bottleneck Buffer Size B')
    ax2.set_ylabel("Jain's Fairness Index J")
    ax2.set_title("Fairness Across Buffer Sizes")
    ax2.grid(alpha=0.3)
    ax2.legend(loc='lower right')

    fig.suptitle(f'Experiment 4: BBR vs. CUBIC, mean +/- std over 5 trials (C = {BW:.0f} Mbps, RTT_min = {RTT_MIN:.0f} ms)')
    fig.tight_layout()
    fig.savefig(os.path.join(E4_DIR, 'e4_bbr_vs_cubic.png'), dpi=150)
    plt.show()


"""
    Experiment 5: Random (non-congestion) packet loss across Reno, CUBIC, and BBR.
    Compares measured throughput against the capped Mathis model on log-log axes.
"""
def plot_e5():
    algorithms = [('reno', 'Reno', 'tab:blue'),
                  ('cubic', 'Cubic', 'tab:orange'),
                  ('bbr', 'BBR', 'tab:green')]
    rows = []

    for loss in E5_LOSSES:
        p = float(loss) / 100.0
        for algorithm, label, _ in algorithms:
            files = sorted(glob.glob(os.path.join(E5_DIR, '**', f'e5_l{loss}_{algorithm}_t*.json'), recursive=True))

            trials = []
            for json_path in files:
                ss_path = json_path.replace('.json', '_ss.txt')
                x, retx = parse_iperf(json_path)

                time, rtt, mss = parse_ss_rtt_mss(ss_path)
                rtt_steady = rtt[(time - time[0]) >= SKIP_S]
                rtt_mean = rtt_steady.mean() if len(rtt_steady) > 0 else RTT_MIN

                # Mathis model: x = (MSS / RTT) * sqrt(3 / (2p)), capped at bottleneck C
                mathis_mbps = min(BW, ((mss * 8.0) / (rtt_mean * 1000.0)) * np.sqrt(3.0 / (2.0 * p)))
                trials.append([x, rtt_mean, mss, mathis_mbps, retx])

            trials = np.array(trials, dtype=float)
            mean = trials.mean(axis=0)
            std = trials.std(axis=0, ddof=1)

            rows.append({
                'loss_pct': loss, 'p': p, 'algorithm': label, 'n': len(trials),
                'x_mbps': mean[0], 'x_std': std[0],
                'rtt_mean_ms': mean[1], 'rtt_std': std[1],
                'mss_bytes': mean[2],
                'mathis_mbps': mean[3], 'mathis_std': std[3],
                'retransmissions': mean[4], 'retransmissions_std': std[4],
            })

    with open(os.path.join(E5_DIR, 'e5_summary.csv'), 'w', newline='') as file:
        wr = csv.DictWriter(file, fieldnames=rows[0].keys())
        wr.writeheader()
        wr.writerows(rows)

    fig, ax = plt.subplots(figsize=(9.5, 5.5))
    p_vals = np.array([float(l) / 100.0 for l in E5_LOSSES])

    for algorithm, label, color in algorithms:
        algo_rows = [r for r in rows if r['algorithm'] == label]
        ax.errorbar(
            p_vals,
            [r['x_mbps'] for r in algo_rows],
            yerr=[r['x_std'] for r in algo_rows],
            fmt='o-', color=color, ms=7, lw=1.5, capsize=3, label=label
        )

    # Smooth Mathis curve using Reno's measured MSS and RTT, capped at C
    reno_rows = [r for r in rows if r['algorithm'] == 'Reno']
    p_grid = np.logspace(np.log10(p_vals.min()), np.log10(p_vals.max()), 100)
    reno_rtt_interp = np.interp(p_grid, p_vals, [r['rtt_mean_ms'] for r in reno_rows])
    reno_mss = np.mean([r['mss_bytes'] for r in reno_rows])
    mathis_curve = np.minimum(BW, ((reno_mss * 8.0) / (reno_rtt_interp * 1000.0)) * np.sqrt(3.0 / (2.0 * p_grid)))

    ax.plot(p_grid, mathis_curve, 'k--', lw=1.5, label=f'Mathis model (capped at {BW:.0f} Mbps)')

    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xticks(p_vals)
    ax.set_xticklabels([f'{p:g}\n({l}%)' for p, l in zip(p_vals, E5_LOSSES)])
    ax.set_xlabel('Packet loss probability p (loss %)')
    ax.set_ylabel('Steady-state throughput (Mbps)')
    ax.set_title(f'Experiment 5: Throughput vs. Random Loss, mean +/- std over 5 trials (C = {BW:.0f} Mbps, buf = 1)')
    ax.grid(True, which='both', alpha=0.3)
    ax.legend()

    fig.tight_layout()
    fig.savefig(os.path.join(E5_DIR, 'e5_throughput_vs_loss.png'), dpi=150)
    plt.show()

"""
    Per-interval throughput from an iperf3 JSON log.
    Returns (interval start times in s, throughput in Mbps) for every interval.
"""
def parse_iperf_intervals(path):
    with open(path) as file:
        data = json.load(file)

    starts = np.array([iv['sum']['start'] for iv in data['intervals']], dtype=float)
    mbps = np.array([iv['sum']['bits_per_second'] for iv in data['intervals']], dtype=float) / 1e6
    return starts, mbps

"""
    Jain's fairness index J = (sum x_i)^2 / (n * sum x_i^2).
    Works on a single list of throughputs or column-wise on a 2-D array (one row per flow).
"""
def jain_index(xs):
    xs = np.asarray(xs, dtype=float)
    return xs.sum(axis=0) ** 2 / (xs.shape[0] * (xs ** 2).sum(axis=0))

"""
    Sliding-window Jain's index for two flows.
    Each window covers JAIN_WINDOW consecutive 0.5 s iperf3 intervals (5 s total).
    Returns (window end times in s, J per window).
"""
def sliding_jain(path0, path1):
    _, x0 = parse_iperf_intervals(path0)
    starts, x1 = parse_iperf_intervals(path1)
    n = min(len(x0), len(x1))
    x0, x1, starts = x0[:n], x1[:n], starts[:n]

    times, js = [], []
    for i in range(JAIN_WINDOW, n + 1):
        window = np.array([x0[i - JAIN_WINDOW:i].mean(), x1[i - JAIN_WINDOW:i].mean()])
        times.append(starts[i - 1] + INTERVAL_S)
        js.append(jain_index(window))
    return np.array(times), np.array(js)

"""
    Mean smoothed RTT (ms) of the data socket after the slow-start skip.
"""
def mean_rtt(ss_path):
    time, rtt = parse_ss_rtt(ss_path)
    return rtt[(time - time[0]) >= SKIP_S].mean()

"""
    Experiment 3: two flows of the same algorithm with different RTTs.
    snd0 has RTT_min = 20 ms, snd1 has RTT_min = 2 * delay1.
    For every (delay1, algorithm) computes, as mean +/- std over 5 trials:
      throughputs x0, x1, measured mean RTTs, the ratio x0/x1,
      the simple-model prediction RTT1/RTT0 and the drop-tail prediction (RTT1/RTT0)^2,
      and Jain's index over the whole steady state.
    Writes e3_summary.csv and two plots:
      e3_throughput_ratio.png - measured x0/x1 against both model predictions
      e3_jain_vs_time.png     - 5 s sliding-window Jain's index over time
"""
def plot_e3():
    algorithms = [('reno', 'Reno', 'tab:blue'),
                  ('cubic', 'Cubic', 'tab:orange'),
                  ('bbr', 'BBR', 'tab:green')]
    rows = []
    jain_traces = {}  # (delay1, label) -> (times, mean J, std J)

    for delay1 in E3_DELAYS:
        for algorithm, label, _ in algorithms:
            snd0_files = sorted(glob.glob(os.path.join(E3_DIR, '**', f'e3_d{delay1}_{algorithm}_t*_snd0.json'), recursive=True))
            if not snd0_files:
                continue

            trials, js_all = [], []
            for snd0_path in snd0_files:
                snd1_path = snd0_path.replace('_snd0.json', '_snd1.json')
                x0, retx0 = parse_iperf(snd0_path)
                x1, retx1 = parse_iperf(snd1_path)
                rtt0 = mean_rtt(snd0_path.replace('.json', '_ss.txt'))
                rtt1 = mean_rtt(snd1_path.replace('.json', '_ss.txt'))

                rtt_ratio = rtt1 / rtt0
                trials.append([x0, x1, rtt0, rtt1, x0 / x1, rtt_ratio, rtt_ratio ** 2,
                               jain_index([x0, x1]), retx0, retx1])

                times, js = sliding_jain(snd0_path, snd1_path)
                js_all.append(js)

            # Average J(t) across trials (trim to the shortest trace).
            n = min(len(j) for j in js_all)
            js_all = np.vstack([j[:n] for j in js_all])
            jain_traces[(delay1, label)] = (times[:n], js_all.mean(axis=0), js_all.std(axis=0, ddof=1))

            trials = np.array(trials, dtype=float)
            mean = trials.mean(axis=0)
            std = trials.std(axis=0, ddof=1)
            rows.append({
                'delay1_ms': delay1, 'algorithm': label, 'n': len(trials),
                'x0_mbps': mean[0], 'x0_std': std[0],
                'x1_mbps': mean[1], 'x1_std': std[1],
                'rtt0_ms': mean[2], 'rtt0_std': std[2],
                'rtt1_ms': mean[3], 'rtt1_std': std[3],
                'x_ratio': mean[4], 'x_ratio_std': std[4],
                'rtt_ratio': mean[5], 'rtt_ratio_std': std[5],
                'rtt_ratio_sq': mean[6], 'rtt_ratio_sq_std': std[6],
                'config_rtt_ratio': float(delay1) / E3_DELAY0,
                'jain': mean[7], 'jain_std': std[7],
                'retx0': mean[8], 'retx1': mean[9],
            })

    with open(os.path.join(E3_DIR, 'e3_summary.csv'), 'w', newline='') as file:
        wr = csv.DictWriter(file, fieldnames=rows[0].keys())
        wr.writeheader()
        wr.writerows(rows)

    # Plot 1: measured throughput ratio vs. the two model predictions.
    labels = [f"{r['algorithm']}\nd1={r['delay1_ms']} ms" for r in rows]
    pos = np.arange(len(rows))
    width = 0.27
    fig, ax = plt.subplots(figsize=(max(8, 2.2 * len(rows)), 5.5))
    ax.bar(pos - width, [r['x_ratio'] for r in rows], width, yerr=[r['x_ratio_std'] for r in rows],
           capsize=4, color='tab:red', label='Measured x0 / x1')
    ax.bar(pos, [r['rtt_ratio'] for r in rows], width, yerr=[r['rtt_ratio_std'] for r in rows],
           capsize=4, color='tab:gray', label='Simple model: RTT1 / RTT0 (measured RTTs)')
    ax.bar(pos + width, [r['rtt_ratio_sq'] for r in rows], width, yerr=[r['rtt_ratio_sq_std'] for r in rows],
           capsize=4, color='black', alpha=0.6, label='Drop-tail model: (RTT1 / RTT0)^2')
    ax.axhline(1.0, color='k', ls='--', lw=1, label='Equal share (ratio = 1)')
    ax.set_xticks(pos)
    ax.set_xticklabels(labels)
    ax.set_xlabel('Algorithm and snd1 one-way delay (snd0 delay = 10 ms)')
    ax.set_ylabel('Throughput ratio x0 / x1 (unitless)')
    ax.set_title('Experiment 3: RTT unfairness, mean +/- std over 5 trials (C = 50 Mbps, buf = 1)')
    ax.grid(axis='y', alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(E3_DIR, 'e3_throughput_ratio.png'), dpi=150)
    plt.show()

    # Plot 2: sliding-window Jain's index over time.
    colors = {label: color for _, label, color in algorithms}
    styles = ['-', '--', ':', '-.']
    fig, ax = plt.subplots(figsize=(11, 5.5))
    for (delay1, label), (times, mean, std) in jain_traces.items():
        ls = styles[E3_DELAYS.index(delay1) % len(styles)]
        ax.plot(times, mean, color=colors[label], ls=ls, lw=1.3, label=f'{label}, d1 = {delay1} ms')
        ax.fill_between(times, mean - std, mean + std, color=colors[label], alpha=0.15)
    ax.axhline(1.0, color='k', ls='--', lw=1)
    ax.set_xlabel('Time (s), end of 5 s window')
    ax.set_ylabel("Jain's fairness index J (unitless)")
    ax.set_title("Experiment 3: Jain's index over a 5 s sliding window, mean +/- std (shaded) over 5 trials")
    ax.set_ylim(0.45, 1.02)
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(E3_DIR, 'e3_jain_vs_time.png'), dpi=150)
    plt.show()

"""
    Experiment 6 (our own): CUBIC (snd0) vs Reno (snd1) as the BDP grows.
    For each one-way delay d (RTT_min = 2d) computes throughput, share x_i / (x0 + x1),
    Jain's index and retransmissions as mean +/- std over 5 trials.
    Writes e6_summary.csv and e6_cubic_vs_reno.png.
"""
def plot_e6():
    rows = []
    for delay in E6_DELAYS:
        snd0_files = sorted(glob.glob(os.path.join(E6_DIR, '**', f'e6_d{delay}_cubic_reno_t*_snd0.json'), recursive=True))
        if not snd0_files:
            continue

        trials = []
        for snd0_path in snd0_files:
            snd1_path = snd0_path.replace('_snd0.json', '_snd1.json')
            x_cubic, retx_cubic = parse_iperf(snd0_path)
            x_reno, retx_reno = parse_iperf(snd1_path)
            total = x_cubic + x_reno
            trials.append([x_cubic, x_reno, x_cubic / total, x_reno / total,
                           jain_index([x_cubic, x_reno]), retx_cubic, retx_reno])

        trials = np.array(trials, dtype=float)
        mean = trials.mean(axis=0)
        std = trials.std(axis=0, ddof=1)
        rtt_min = 2 * float(delay)
        rows.append({
            'delay_ms': delay, 'rtt_min_ms': rtt_min,
            'bdp_pkts': BW * 1e6 * rtt_min / 1000 / 8 / 1500, 'n': len(trials),
            'cubic_mbps': mean[0], 'cubic_std': std[0],
            'reno_mbps': mean[1], 'reno_std': std[1],
            'cubic_share': mean[2], 'cubic_share_std': std[2],
            'reno_share': mean[3], 'reno_share_std': std[3],
            'jain': mean[4], 'jain_std': std[4],
            'cubic_retx': mean[5], 'reno_retx': mean[6],
        })

    with open(os.path.join(E6_DIR, 'e6_summary.csv'), 'w', newline='') as file:
        wr = csv.DictWriter(file, fieldnames=rows[0].keys())
        wr.writeheader()
        wr.writerows(rows)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.5))
    pos = np.arange(len(rows))
    width = 0.35
    ticks = [f"RTT {r['rtt_min_ms']:.0f} ms\nBDP {r['bdp_pkts']:.0f} pkts" for r in rows]

    ax1.bar(pos - width / 2, [r['cubic_share'] for r in rows], width, yerr=[r['cubic_share_std'] for r in rows],
            color='tab:orange', capsize=4, label='CUBIC (snd0)')
    ax1.bar(pos + width / 2, [r['reno_share'] for r in rows], width, yerr=[r['reno_share_std'] for r in rows],
            color='tab:blue', capsize=4, label='Reno (snd1)')
    ax1.axhline(0.5, color='k', ls='--', lw=1, label='Equal share (0.5)')
    ax1.set_xticks(pos)
    ax1.set_xticklabels(ticks)
    ax1.set_ylim(0, 1.08)
    ax1.set_xlabel('Path RTT_min and BDP (buf = 1 x BDP)')
    ax1.set_ylabel('Throughput share x_i / (x0 + x1) (unitless)')
    ax1.set_title('Throughput share: CUBIC vs Reno')
    ax1.grid(axis='y', alpha=0.3)
    ax1.legend()

    ax2.errorbar(pos, [r['jain'] for r in rows], yerr=[r['jain_std'] for r in rows],
                 fmt='o-', color='tab:purple', ms=8, capsize=4, label="Jain's index")
    ax2.axhline(1.0, color='k', ls='--', lw=1, label='Ideal fairness (J = 1)')
    ax2.set_xticks(pos)
    ax2.set_xticklabels(ticks)
    ax2.set_ylim(0.45, 1.05)
    ax2.set_xlabel('Path RTT_min and BDP (buf = 1 x BDP)')
    ax2.set_ylabel("Jain's fairness index J (unitless)")
    ax2.set_title('Fairness vs BDP')
    ax2.grid(alpha=0.3)
    ax2.legend(loc='lower right')

    fig.suptitle(f'Experiment 6: CUBIC vs Reno as BDP grows, mean +/- std over 5 trials (C = {BW:.0f} Mbps)')
    fig.tight_layout()
    fig.savefig(os.path.join(E6_DIR, 'e6_cubic_vs_reno.png'), dpi=150)
    plt.show()


if __name__ == '__main__':
    # Run every experiment by default, or only the ones named:
    #   python cc_analysis.py          -> all
    #   python cc_analysis.py e3 e6    -> just E3 and E6
    import sys
    experiments = {'e1': plot_e1, 'e2': plot_e2, 'e3': plot_e3,
                   'e4': plot_e4, 'e5': plot_e5, 'e6': plot_e6}
    for name in sys.argv[1:] or experiments:
        experiments[name]()