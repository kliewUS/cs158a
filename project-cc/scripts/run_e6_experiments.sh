#!/bin/bash

# E6 (our own experiment): does CUBIC stay friendly to Reno as the BDP grows?
#   snd0 runs CUBIC, snd1 runs Reno, equal access delays, buf = 1 x BDP.
#   We sweep the one way delay d to grow the BDP:
#     d = 5ms  yields RTT 10 ms, BDP about 42 pkts
#     d = 10ms yields RTT 20 ms, BDP about 83 pkts
#     d = 40ms yields RTT 80 ms, BDP about 333 pkts



wait_for_trials() {
    for _ in $(seq 1 90); do
        if [ -s "$1" ] && [ -s "$2" ] && ! pgrep -f "iperf3 -c" > /dev/null; then
            return
        fi
        sleep 1
    done
    echo "WARNING: $1 / $2 timed out" >&2
}

if [ $# -gt 0 ]; then DELAYS=("$@"); else DELAYS=("5" "10" "40"); fi
TRIALS=5

for D in "${DELAYS[@]}"; do
    OUT_DIR="e6/d${D}"
    mkdir -p "$OUT_DIR"

    sudo mn -c
    sudo pkill iperf3

    {
        for T in $(seq 1 $TRIALS); do
            BASE="${OUT_DIR}/e6_d${D}_cubic_reno_t${T}"
            sudo rm -f "${BASE}"_snd*

            echo "snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > \"${BASE}_snd0_ss.txt\" &"
            sleep 0.5
            echo "snd1 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.102:5201; sleep 0.01; done' > \"${BASE}_snd1_ss.txt\" &"
            sleep 0.5
            echo "snd1 iperf3 -c 10.0.0.102 -C reno -t 60 -i 0.5 -J --logfile \"${BASE}_snd1.json\" &"
            sleep 0.2
            echo "snd0 iperf3 -c 10.0.0.101 -C cubic -t 60 -i 0.5 -J --logfile \"${BASE}_snd0.json\""
            wait_for_trials "${BASE}_snd0.json" "${BASE}_snd1.json"
            sleep 10
        done
        echo "exit"
    } | sudo python3 dumbbell.py --bw 50 --delay "${D}ms" --buf 1
    sleep 2
done

echo "E6 complete!"

