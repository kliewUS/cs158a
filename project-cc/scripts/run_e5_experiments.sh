#!/bin/bash

wait_for_trial() {
    for _ in $(seq 1 90); do
        if [ -s "$1" ] && ! pgrep -f "iperf3 -c" > /dev/null; then
            return
        fi
        sleep 1
    done
    echo "WARNING: $1 timed out" >&2
}

LOSSES=("0.01" "0.1" "0.5" "1" "2")
ALGOS=("reno" "cubic" "bbr")
TRIALS=5

for LOSS in "${LOSSES[@]}"; do
    sudo mn -c
    sudo pkill iperf3

    {
        for ALGO in "${ALGOS[@]}"; do
            OUT_DIR="e5/loss_${LOSS}/${ALGO}"
            mkdir -p "$OUT_DIR"

            for T in $(seq 1 $TRIALS); do
                SS_FILE="${OUT_DIR}/e5_l${LOSS}_${ALGO}_t${T}_ss.txt"
                JSON_FILE="${OUT_DIR}/e5_l${LOSS}_${ALGO}_t${T}.json"
                sudo rm -f "$SS_FILE" "$JSON_FILE"

                echo "snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > \"${SS_FILE}\" &"
                sleep 1
                echo "snd0 iperf3 -c 10.0.0.101 -C ${ALGO} -t 60 -i 0.5 -J --logfile \"${JSON_FILE}\""
                wait_for_trial "$JSON_FILE"
                sleep 10
            done
        done
        echo "exit"
    } | sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1 --loss "${LOSS}"
    sleep 2
done

echo "E5 complete!"
