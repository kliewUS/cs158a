#!/bin/bash

wait_for_trials() {
    for _ in $(seq 1 90); do
        if [ -s "$1" ] && [ -s "$2" ] && ! pgrep -f "iperf3 -c" > /dev/null; then
            return
        fi
        sleep 1
    done
    echo "WARNING: $1 / $2 timed out" >&2
}

BUFFERS=("0.1" "1" "4")
TRIALS=5

for BUF in "${BUFFERS[@]}"; do
    OUT_DIR="e4/buf_${BUF}"
    mkdir -p "$OUT_DIR"

    sudo mn -c
    sudo pkill iperf3

    {
        for T in $(seq 1 $TRIALS); do
            SS0="${OUT_DIR}/e4_b${BUF}_bbr_cubic_t${T}_snd0_ss.txt"
            SS1="${OUT_DIR}/e4_b${BUF}_bbr_cubic_t${T}_snd1_ss.txt"
            JSON0="${OUT_DIR}/e4_b${BUF}_bbr_cubic_t${T}_snd0.json"
            JSON1="${OUT_DIR}/e4_b${BUF}_bbr_cubic_t${T}_snd1.json"
            sudo rm -f "$SS0" "$SS1" "$JSON0" "$JSON1"

            echo "snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > \"${SS0}\" &"
            sleep 0.5
            echo "snd1 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.102:5201; sleep 0.01; done' > \"${SS1}\" &"
            sleep 0.5
            echo "snd1 iperf3 -c 10.0.0.102 -C cubic -t 60 -i 0.5 -J --logfile \"${JSON1}\" &"
            sleep 0.2
            echo "snd0 iperf3 -c 10.0.0.101 -C bbr -t 60 -i 0.5 -J --logfile \"${JSON0}\""
            wait_for_trials "$JSON0" "$JSON1"
            sleep 10
        done
        echo "exit"
    } | sudo python3 dumbbell.py --bw 50 --delay 10ms --buf "${BUF}"
    sleep 2
done

echo "E4 complete!"
