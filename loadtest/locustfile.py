import random
import uuid
from locust import HttpUser, task, between


class PaymentUser(HttpUser):
    wait_time = between(0.2, 0.6)

    @task
    def pay(self):
        self.client.post("/payments", json={
            "transaction_id": "T" + uuid.uuid4().hex[:8],   # unique, fits the 9-char limit
            "customer_id": "C" + str(random.randint(1, 9999)),
            "amount": random.choice([50, 100, 250, 7000]),  # some get flagged
            "currency": "SAR",
        })
