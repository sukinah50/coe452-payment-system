-- Create the transactions table
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id VARCHAR(9) PRIMARY KEY,
    customer_id VARCHAR(6),
    amount DECIMAL(10,2),
    currency VARCHAR(3),
    status VARCHAR(20),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
