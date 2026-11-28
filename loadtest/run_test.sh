#!/usr/bin/env bash
# Automated load test: resets the cluster, runs Locust headless, logs replicas and CPU,
# optionally injects a fault, checks the database, and appends one row to results/summary.csv
#
# Usage: ./loadtest/run_test.sh [users] [spawn_rate] [duration_s] [hpa|nohpa] [fault]
#   fault: none | gateway | ledger | db | dbdown
# Examples:
#   ./loadtest/run_test.sh 20 2 180 hpa
#   ./loadtest/run_test.sh 20 2 180 nohpa
#   ./loadtest/run_test.sh 5 2 120 hpa gateway     # delete a gateway pod mid-test
# Optional env vars: FAULT_AT (seconds into the run, default 60), DB_DOWN_FOR (default 30),
#                    SETTLE (seconds to let CPU settle before the run, default 30)

set -u

USERS=${1:-20}
RATE=${2:-2}
DURATION=${3:-180}
MODE=${4:-hpa}
FAULT=${5:-none}
FAULT_AT=${FAULT_AT:-60}
DB_DOWN_FOR=${DB_DOWN_FOR:-30}
SETTLE=${SETTLE:-30}

cd "$(dirname "$0")/.." || exit 1   # repo root

if ! command -v locust >/dev/null 2>&1; then
  # shellcheck disable=SC1090
  source ~/locust-venv/bin/activate 2>/dev/null
fi
command -v locust >/dev/null 2>&1 || { echo "locust not found (create/activate ~/locust-venv)"; exit 1; }

STAMP=$(date +%Y%m%d_%H%M%S)
OUT="results/${STAMP}_u${USERS}_r${RATE}_${MODE}_${FAULT}"
mkdir -p "$OUT"
HOST="http://$(minikube ip):30003"
LOGGER_PID=""
FAULT_PID=""
T0=$(date +%s)

log() { echo "[$(date +%T)] $*"; }

cleanup() { kill $LOGGER_PID $FAULT_PID 2>/dev/null; }
trap cleanup EXIT

# wait_ready <deployment> <count>: wait until exactly <count> pods are ready
wait_ready() {
  local d=$1 n=$2 i=0 ready total
  while [ $i -lt 90 ]; do
    ready=$(kubectl get deployment "$d" -o jsonpath='{.status.readyReplicas}' 2>/dev/null)
    total=$(kubectl get deployment "$d" -o jsonpath='{.status.replicas}' 2>/dev/null)
    if [ "${ready:-0}" = "$n" ] && [ "${total:-0}" = "$n" ]; then return 0; fi
    sleep 2; i=$((i+1))
  done
  return 1
}

# wait_recovery <deployment>: log how long until all pods are ready again after a fault
wait_recovery() {
  local d=$1 start r want seen_drop=0
  start=$(date +%s)
  while [ $(( $(date +%s) - start )) -lt 180 ]; do
    r=$(kubectl get deployment "$d" -o jsonpath='{.status.readyReplicas}' 2>/dev/null); r=${r:-0}
    want=$(kubectl get deployment "$d" -o jsonpath='{.spec.replicas}' 2>/dev/null); want=${want:-0}
    if [ "$r" -lt "$want" ]; then
      seen_drop=1
    elif [ "$seen_drop" = 1 ]; then
      echo "$(( $(date +%s) - T0 )),$d recovered after $(( $(date +%s) - start ))s" >> "$OUT/events.csv"
      return
    elif [ $(( $(date +%s) - start )) -gt 20 ]; then
      echo "$(( $(date +%s) - T0 )),$d no drop observed (recovery not measured)" >> "$OUT/events.csv"
      return
    fi
    sleep 1
  done
  echo "$(( $(date +%s) - T0 )),$d did not recover within 180s" >> "$OUT/events.csv"
}

reset_state() {
  log "Resetting to a clean start (1 replica each)..."
  kubectl delete hpa gateway --ignore-not-found >/dev/null
  for d in db fraud-checker ledger gateway; do
    kubectl scale deployment "$d" --replicas=1 >/dev/null
  done
  for d in db fraud-checker ledger gateway; do
    wait_ready "$d" 1 || { log "ERROR: $d is not ready"; exit 1; }
  done
  log "Letting CPU settle for ${SETTLE}s..."
  sleep "$SETTLE"
  # Apply the HPA only after the settle, so it never reads stale CPU metrics left over from the previous run
  if [ "$MODE" = "hpa" ]; then
    kubectl apply -f k8s/hpa.yaml >/dev/null
  fi
}

start_logger() {
  echo "elapsed_s,gateway_ready,gateway_desired,ledger_ready,fraud_ready,db_ready" > "$OUT/replicas.csv"
  (
    while true; do
      el=$(( $(date +%s) - T0 ))
      g_r=$(kubectl get deployment gateway -o jsonpath='{.status.readyReplicas}' 2>/dev/null)
      g_d=$(kubectl get deployment gateway -o jsonpath='{.spec.replicas}' 2>/dev/null)
      l_r=$(kubectl get deployment ledger -o jsonpath='{.status.readyReplicas}' 2>/dev/null)
      f_r=$(kubectl get deployment fraud-checker -o jsonpath='{.status.readyReplicas}' 2>/dev/null)
      d_r=$(kubectl get deployment db -o jsonpath='{.status.readyReplicas}' 2>/dev/null)
      echo "$el,${g_r:-0},${g_d:-0},${l_r:-0},${f_r:-0},${d_r:-0}" >> "$OUT/replicas.csv"
      { echo "--- t=${el}s"; kubectl top pods --no-headers 2>/dev/null; } >> "$OUT/pods_cpu.log"
      sleep 5
    done
  ) &
  LOGGER_PID=$!
}

inject_fault() {
  sleep "$FAULT_AT"
  local el pod
  el=$(( $(date +%s) - T0 ))
  case "$FAULT" in
    gateway|ledger|db)
      pod=$(kubectl get pods -l app="$FAULT" -o name | head -1)
      echo "$el,deleted $pod" >> "$OUT/events.csv"
      kubectl delete "$pod" --wait=false >/dev/null
      wait_recovery "$FAULT"
      ;;
    dbdown)
      echo "$el,db scaled to 0" >> "$OUT/events.csv"
      kubectl scale deployment db --replicas=0 >/dev/null
      sleep "$DB_DOWN_FOR"
      echo "$(( $(date +%s) - T0 )),db scaled to 1" >> "$OUT/events.csv"
      kubectl scale deployment db --replicas=1 >/dev/null
      wait_recovery db
      ;;
  esac
}

count_rows() {
  kubectl exec deploy/db -- psql -U ledger_admin -d payment_db -t -A \
    -c "SELECT count(*) FROM transactions;" 2>/dev/null | tr -d '[:space:]'
}

# ---------------------------------------------------------------- run
reset_state
ROWS_BEFORE=$(count_rows)
echo "elapsed_s,event" > "$OUT/events.csv"

log "Running: users=$USERS rate=$RATE duration=${DURATION}s mode=$MODE fault=$FAULT"
T0=$(date +%s)
start_logger
if [ "$FAULT" != "none" ]; then
  inject_fault &
  FAULT_PID=$!
fi

locust -f loadtest/locustfile.py --headless -u "$USERS" -r "$RATE" -t "${DURATION}s" \
  --host "$HOST" --csv "$OUT/locust" --html "$OUT/report.html" > "$OUT/locust_console.log" 2>&1

[ -n "$FAULT_PID" ] && wait "$FAULT_PID" 2>/dev/null
wait_ready db 1 || log "WARNING: db did not come back"
sleep 5
kill $LOGGER_PID 2>/dev/null
ROWS_AFTER=$(count_rows)

# ---------------------------------------------------------------- summarize
read -r REQS FAILS RPS AVG MED P95 < <(awk -F, '
  NR==1 { for (i=1;i<=NF;i++) h[$i]=i }
  $2=="Aggregated" { print $h["Request Count"], $h["Failure Count"], $h["Requests/s"], $h["Average Response Time"], $h["Median Response Time"], $h["95%"] }
' "$OUT/locust_stats.csv")
REQS=${REQS:-0}; FAILS=${FAILS:-0}; RPS=${RPS:-0}; AVG=${AVG:-0}; MED=${MED:-0}; P95=${P95:-0}

FAIL_PCT=$(awk -v r="$REQS" -v f="$FAILS" 'BEGIN{ if (r>0) printf "%.1f", 100*f/r; else print "0.0" }')
MAXREP=$(awk -F, 'NR>1 { if ($2>m) m=$2; if ($3>m) m=$3 } END { print m+0 }' "$OUT/replicas.csv")

if [[ "$ROWS_BEFORE" =~ ^[0-9]+$ && "$ROWS_AFTER" =~ ^[0-9]+$ ]]; then
  ROWS_ADDED=$(( ROWS_AFTER - ROWS_BEFORE ))
else
  ROWS_ADDED="NA"
fi
OK=$(( REQS - FAILS ))

{
  echo "Test: users=$USERS rate=$RATE duration=${DURATION}s mode=$MODE fault=$FAULT"
  echo "Requests: $REQS   Failures: $FAILS ($FAIL_PCT%)   RPS: $RPS"
  echo "Response time (ms): avg=$AVG  median=$MED  p95=$P95"
  echo "Max gateway replicas: $MAXREP"
  echo "Successful requests (HTTP 200): $OK   Rows added to DB: $ROWS_ADDED"
  if [ "$ROWS_ADDED" != "NA" ] && [ "$ROWS_ADDED" -lt "$OK" ]; then
    echo "WARNING: fewer rows saved than successful requests, so payments may have been LOST"
  else
    echo "Data check OK: no confirmed payment is missing from the database"
  fi
  echo "Events:"; cat "$OUT/events.csv"
} | tee "$OUT/summary.txt"

SUMMARY=results/summary.csv
[ -f "$SUMMARY" ] || echo "timestamp,users,spawn_rate,duration_s,mode,fault,requests,failures,failure_pct,rps,avg_ms,median_ms,p95_ms,max_gateway_replicas,rows_added" > "$SUMMARY"
echo "$STAMP,$USERS,$RATE,$DURATION,$MODE,$FAULT,$REQS,$FAILS,$FAIL_PCT,$RPS,$AVG,$MED,$P95,$MAXREP,$ROWS_ADDED" >> "$SUMMARY"
log "Saved to $OUT (and appended to $SUMMARY)"