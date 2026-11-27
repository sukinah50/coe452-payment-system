
## 1. Setup the Flask 

from flask import Flask, request, jsonify 

# Flask: create the ledger web service, 
# Request: recives data from the client and returns the ledger data
# Jsonify: send response to the client in JSON format

app = Flask(__name__) # initialize the Flask application


## 2. Connect Flask with SQL database
import psycopg2  # communicate with PostgreSQL database
import os       

# Get database connection details
DATABASE_URL = os.environ.get("DATABASE_URL") #the database address , username, password, and database name are stored in the DATABASE_URL environment variable

if not DATABASE_URL:
    raise SystemExit("DATABASE_URL is not set")

# Function to connect to PostgreSQL
def get_db_connection():
    return psycopg2.connect(DATABASE_URL)


##3. create GET API endpoints for check Transaction ID
# Check if a transaction already exists
@app.route('/transactions/<transaction_id>', methods=['GET']) # create abd call GET
def get_transaction(transaction_id):   # recives the transaction ID as a parameter from the URL and
                             # returns the status of the transaction if it exists in the database
    conn = None
    try:
        conn = get_db_connection()    # open connection
        cur = conn.cursor()           # create cursor to execute SQL queries/commands


        # Search for the transaction ID
        cur.execute(
            "SELECT status FROM transactions WHERE transaction_id = %s",
            (transaction_id,)
        )

        result = cur.fetchone()

        #close the cursor and connection to the database to free up resources
        cur.close()    
        #conn.close()

        if result:
            return jsonify({
                "result": "FOUND",
                "status": result[0]
            }), 200

        return jsonify({"result": "NOT_FOUND"}), 404

    #This part catches database errors
    except psycopg2.Error:
        return jsonify({"result": "ERROR"}), 503
        
    finally:
        if conn:
            conn.close()
## 4. create POST API endpoints for save Transaction ID
"""
1- receive transaction data from the gateway in JSON format
2- chech if the transaction ID already exists in the database to prevent duplicates
3-  Save the transaction data in the database if the transaction ID is new
4- return a response to the gateway indicating whether the transaction was saved, found, or if there was an error
"""


# Save a new transaction
@app.route('/transactions', methods=['POST'])
def save_transaction():
    data = request.get_json(silent=True) 

    # Check required information
    if not isinstance(data, dict) or not all(
        field in data for field in
        ['transaction_id', 'customer_id', 'amount', 'currency', 'status']
    ):
        return jsonify({"result": "INVALID"}), 400

    conn = None

    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # Save only if the transaction ID is new
        # in PostgreSQL
        # %s Placeholders for transaction values
        # ON CONFLICT DO NOTHING pervent duplicate transaction IDs from being saved
        #
        cur.execute("""
            INSERT INTO transactions   
            (transaction_id, customer_id, amount, currency, status)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (transaction_id) DO NOTHING
            RETURNING transaction_id
        """, (
            data['transaction_id'],
            data['customer_id'],
            data['amount'],
            data['currency'],
            data['status']
        ))

        result = cur.fetchone()
        conn.commit()  # commit the transaction to save changes to the database

        cur.close()

        if result:
            return jsonify({"result": "SAVED"}), 201

        return jsonify({"result": "FOUND"}), 200

    except (psycopg2.Error, ValueError, TypeError):
        if conn:
            conn.rollback()  # Cancels uncommitted changes if an error occurs
        return jsonify({"result": "ERROR"}), 503

    finally:
        if conn:
            conn.close()

# 5. Start the Ledger Flask server
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002)
