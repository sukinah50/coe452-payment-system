from flask import Flask, request, jsonify

app = Flask(__name__)

@app.route("/check", methods=["POST"])
def check_fraud():
    data = request.get_json()

    if not data:
        return jsonify({
            "status": "ERROR",
            "message": "Request body is missing"
        }), 400

    required_fields = ["transaction_id", "customer_id", "amount"]

    for field in required_fields:
        if field not in data:
            return jsonify({
                "status": "INVALID",
                "message": f"Missing field: {field}"
            }), 400

    try:
        amount = float(data["amount"])
    except (ValueError, TypeError):
        return jsonify({
            "status": "INVALID",
            "message": "Amount must be a number"
        }), 400

    if amount > 5000:
        status = "FLAGGED"
        reason = "Transaction amount exceeds 5000 SAR"
    else:
        status = "PASS"
        reason = "Transaction passed the fraud rules"

    return jsonify({
        "transaction_id": data["transaction_id"],
        "status": status,
        "reason": reason
    }), 200


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "Fraud Checker is running"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001)

