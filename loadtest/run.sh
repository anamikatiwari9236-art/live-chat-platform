#!/bin/sh
# Usage (inside the loadtest container): ./run.sh <name> [duration]
# Settings come from the environment, see locustfile.py.
set -e
name=${1:-run}; duration=${2:-90s}
mkdir -p out results
rm -f out/*
python -c "import setup_data; setup_data.admin_session()"  # stop here if the sign-in does not work
users=$(( ${VISITORS:-1000} + ${AGENTS:-50} + ${NEW_CHATS_PER_SECOND:-20} ))
locust -f locustfile.py --headless --processes 4 -u "$users" -r "${SPAWN_RATE:-20}" -t "$duration" \
  --stop-timeout 5 --only-summary --csv "results/$name" --html "results/$name.html" --exit-code-on-error 0 \
  2>&1 | tee "results/$name.log"
python verify.py | tee "results/$name-verify.txt"
