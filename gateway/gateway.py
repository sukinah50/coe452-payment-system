import os
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

LEDGER_URL = os.environ.get("LEDGER_URL", "http://127.0.0.1:5002")
FRAUD_URL = os.environ.get("FRAUD_URL", "http://127.0.0.1:5001")
TIMEOUT = 3  # seconds

REQUIRED_FIELDS = ["transaction_id", "customer_id", "amount", "currency"]


def error(message, code=502):
    return jsonify({"status": "ERROR", "message": message}), code


@app.route("/payments", methods=["POST"])
def payments():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"status": "INVALID", "message": "Body must be JSON"}), 400

    missing = [f for f in REQUIRED_FIELDS if data.get(f) in (None, "")]
    if missing:
        return jsonify({"status": "INVALID", "message": f"Missing fields: {missing}"}), 400

    amount = data["amount"]
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
        return jsonify({"status": "INVALID", "message": "Amount must be a positive number"}), 400

    txn_id = data["transaction_id"]

    try:
        # 1. Duplicate check: if the ID exists, return the previous result
        r = requests.get(f"{LEDGER_URL}/transactions/{txn_id}", timeout=TIMEOUT)
        if r.status_code == 200:
            return jsonify({"status": r.json().get("status"), "transaction_id": txn_id}), 200
        if r.status_code != 404:
            return error("Ledger lookup failed")

        # 2. Fraud check
        f = requests.post(
            f"{FRAUD_URL}/check",
            json={"transaction_id": txn_id,
                  "customer_id": data["customer_id"],
                  "amount": amount},
            timeout=TIMEOUT,
        )
        if f.status_code != 200:
            return error("Fraud checker failed")
        fraud_result = f.json().get("status")
        if fraud_result not in ("PASS", "FLAGGED"):
            return error("Unexpected fraud checker response")

        # 3. Save to the ledger
        status = "SUCCESS" if fraud_result == "PASS" else "FLAGGED"
        s = requests.post(
            f"{LEDGER_URL}/transactions",
            json={**data, "status": status},
            timeout=TIMEOUT,
        )
        if s.status_code not in (200, 201):
            return error("Ledger could not save the transaction")

    except requests.exceptions.Timeout:
        return error("A service timed out", 504)
    except requests.exceptions.RequestException:
        return error("A service is unreachable", 502)

    # 4. Final answer (only reached if the ledger confirmed the save)
    return jsonify({"status": status, "transaction_id": txn_id}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5003)
