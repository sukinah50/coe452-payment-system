#!/usr/bin/env bash
# Race test: send the SAME transaction ID many times at once and check that only ONE row is saved.
# Usage: ./loadtest/race_test.sh [parallel_requests]
set -u

N=${1:-30}
TARGET=${TARGET:-http://$(minikube ip):30003}
ID="R$(printf '%08x' $(( RANDOM * 32768 + RANDOM )))"   # 9 characters, fits the database limit
BODY="{\"transaction_id\":\"$ID\",\"customer_id\":\"C1\",\"amount\":100,\"currency\":\"SAR\"}"

echo "Sending $N parallel requests with the same ID: $ID"
echo "Gateway answers (count of each status):"
seq "$N" | xargs -P "$N" -I{} curl -s -X POST "$TARGET/payments" \
    -H "Content-Type: application/json" -d "$BODY" -w '\n' \
  | grep -o '"status":"[A-Z]*"' | sort | uniq -c

ROWS=$(kubectl exec deploy/db -- psql -U ledger_admin -d payment_db -t -A \
  -c "SELECT count(*) FROM transactions WHERE transaction_id='$ID';" | tr -d '[:space:]')
echo "Rows saved for $ID: $ROWS (expected exactly 1)"
if [ "$ROWS" = "1" ]; then echo "PASS: no duplicate record"; else echo "FAIL: expected exactly 1 row"; fi
