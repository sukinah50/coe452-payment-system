FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY ledger.py .

EXPOSE 5002

CMD ["python", "ledger.py"]