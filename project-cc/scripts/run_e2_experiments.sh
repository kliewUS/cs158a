#!/bin/bash

if [ -z "$1" ]; then
    echo "Usage: ./run_e2_experiments.sh <buf_size>"
    exit 1
fi

# Wait until iperf3 writes to the JSON and the client exited.
wait_for_trial() {
    for _ in $(seq 1 90); do
        if [ -s "$1" ] && ! pgrep -f "iperf3 -c" > /dev/null; then
            return
        fi
        sleep 1
    done
    echo "WARNING: $1 timed out" >&2
}

BUF="$1"
ALGOS=("reno" "cubic" "bbr")
TRIALS=5

sudo mn -c
sudo pkill iperf3

{
    for ALGO in "${ALGOS[@]}"; do
        for T in $(seq 1 $TRIALS); do
            SS_FILE="e2_b${BUF}_${ALGO}_t${T}_ss.txt"
            JSON_FILE="e2_b${BUF}_${ALGO}_t${T}.json"
            sudo rm -f "$SS_FILE" "$JSON_FILE" # Cleans up leftover result files

            echo "snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > \"${SS_FILE}\" &"
            sleep 1 # Allows CLI to handle the above line before sending the second line.
            echo "snd0 iperf3 -c 10.0.0.101 -C ${ALGO} -t 60 -i 0.5 -J --logfile \"${JSON_FILE}\""
            wait_for_trial "$JSON_FILE" # Waits for the trial to finish.
            sleep 15
        done
    done
    echo "exit"
} | sudo python3 dumbbell.py --bw 50 --delay 10ms --buf "${BUF}"
