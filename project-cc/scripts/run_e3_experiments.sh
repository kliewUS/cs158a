#!/bin/bash


# E3: two flows using the SAME algorithm with DIFFERENT RTTs.
#   snd0 -> rcv0 : one-way delay 10ms        (RTT_min = 20 ms)
#   snd1 -> rcv1 : one-way delay <delay1>ms  (RTT_min = 2 * delay1)
# Bottleneck: 50 Mbps, buf = 1 x BDP (83 pkts, sized from snd0's RTT).



# Wait until both iperf3 JSON logs exist and no iperf3 client is still running.
wait_for_trials() {
    for _ in $(seq 1 90); do
        if [ -s "$1" ] && [ -s "$2" ] && ! pgrep -f "iperf3 -c" > /dev/null; then
            return
        fi
        sleep 1
    done
    echo "WARNING: $1 / $2 timed out" >&2
}

if [ $# -gt 0 ]; then DELAYS=("$@"); else DELAYS=("20" "40"); fi
ALGOS=("reno" "cubic")
TRIALS=5

for D1 in "${DELAYS[@]}"; do
    OUT_DIR="e3/d${D1}"
    mkdir -p "$OUT_DIR"

    sudo mn -c
    sudo pkill iperf3

    {
        for ALGO in "${ALGOS[@]}"; do
            for T in $(seq 1 $TRIALS); do
                BASE="${OUT_DIR}/e3_d${D1}_${ALGO}_t${T}"
                sudo rm -f "${BASE}"_snd*  

                # Samplers first (one per sender) so slow start is captured.
                echo "snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > \"${BASE}_snd0_ss.txt\" &"
                sleep 0.5
                echo "snd1 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.102:5201; sleep 0.01; done' > \"${BASE}_snd1_ss.txt\" &"
                sleep 0.5
                # Both flows start together: snd1 in the background, snd0 in the foreground.
                echo "snd1 iperf3 -c 10.0.0.102 -C ${ALGO} -t 60 -i 0.5 -J --logfile \"${BASE}_snd1.json\" &"
                sleep 0.2
                echo "snd0 iperf3 -c 10.0.0.101 -C ${ALGO} -t 60 -i 0.5 -J --logfile \"${BASE}_snd0.json\""
                wait_for_trials "${BASE}_snd0.json" "${BASE}_snd1.json"
                sleep 10  # let samplers exit and the queue drain
            done
        done
        echo "exit"
    } | sudo python3 dumbbell.py --bw 50 --delay 10ms --delay1 "${D1}ms" --buf 1
    sleep 2
done

echo "E3 complete!"
