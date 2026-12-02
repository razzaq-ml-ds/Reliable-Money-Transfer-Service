# Reliable Money Transfer Service

A small wallet-to-wallet transfer API (FastAPI + PostgreSQL) 

* Each transfer is one database transaction (debit + credit together or not at all).
* An `Idempotency-Key` header makes retries safe (no double payment).
* Wallet rows are locked in a fixed order, so overlapping transfers stay correct and never deadlock.
* `GET /health` is used for monitoring.

## Run locally
1. Create a PostgreSQL database called `transferdb`.
2. put your password in `.env` like this DATABASE_URL=postgresql://postgres:YOURPASSWORD@localhost:5432/transferdb
3. `pip install -r requirements-dev.txt`
4. `uvicorn app.main:app --reload`
5. Open http://localhost:8000/docs

## Check correctness under load
`python scripts/concurrency_check.py`

(Docker, AWS deployment, SLA/TTR measurements are added in later commits.)