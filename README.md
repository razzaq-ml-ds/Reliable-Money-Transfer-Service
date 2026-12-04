# Reliable Money Transfer Service

A small wallet-to-wallet transfer API (FastAPI + PostgreSQL), packaged with Docker and deployed on AWS EC2.
Built for the Cloud Computing mini project (industry use case: banking / FinTech) by
**Nooruddin Samroot (24A12RES416)** and **Abdul Razzaq (24A12RES14)**.

This is a student demonstration project. It is not connected to banks and does not handle real money.

## The problem it solves
* Users retry a payment when their phone hangs, and a naive system pays twice.
* Two payments can reach the same wallet at the same moment, and a naive system reads the same balance twice.
* A crash in the middle of a transfer can take money from one wallet and never deliver it to the other.

## How it solves it
* **One database transaction per transfer:** the debit and the credit happen together or not at all.
* **Idempotency key:** the `Idempotency-Key` header identifies a request. Repeating the same request returns the original result and moves no money (`idempotent_replay: true`). Reusing a key with different details returns 409.
* **Row locking:** both wallets are locked (`SELECT ... FOR UPDATE`) in a fixed id order, so overlapping transfers stay correct and never deadlock.

## API
| Method and path | What it does |
|---|---|
| `GET /health` | Runs a real database query. 200 when healthy, 503 when the database is unreachable. Used by Docker and by the TTR script. |
| `POST /wallets` | Create a wallet: `{"owner_name": "Alice", "initial_balance": "1000"}` |
| `GET /wallets/{id}` | Read a wallet and its balance |
| `POST /transfers` | Move money. Needs the `Idempotency-Key` header. Body: `{"from_wallet_id": 1, "to_wallet_id": 2, "amount": "300"}`. Errors: 400 insufficient balance / missing key, 404 unknown wallet, 409 key reused with different details |
| `POST /chaos/crash` | Failure injection for the TTR experiment. Exists only when `ENABLE_CHAOS=true`. Keep it off in production. |

Interactive documentation: `http://localhost:8000/docs`

## Run with Docker (recommended)
```
docker compose up --build
```
Open http://localhost:8000/docs. Stop with Ctrl+C and remove with `docker compose down`.

## Run without Docker
1. Create a PostgreSQL database called `transferdb`.
2. Copy `.env.example` to `.env` and put your password in it.
3. `pip install -r requirements-dev.txt`
4. `uvicorn app.main:app --reload`

## Tests and measurements
| What | Command |
|---|---|
| 10 automated tests | `python -m pytest -v` |
| Concurrency and idempotency proof | `python scripts/concurrency_check.py` |
| Latency, throughput, availability | `python scripts/load_test.py --url http://localhost:8000 --users 20 --duration 30` |
| TTR, manual recovery | `python scripts/measure_ttr.py` |
| TTR, automatic recovery | `python scripts/measure_ttr.py --auto` |

Each script saves a JSON file in `results/`.

## AWS deployment
The app runs on one EC2 server (t3.micro, Ubuntu 24.04, region ap-southeast-2) as two Docker containers, with the API logs sent to CloudWatch.
Full steps: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Results (summary)
| | AWS EC2 | Laptop (Docker Desktop) |
|---|---|---|
| Requests (20 users, 30 s) | 1,272 | 5,034 |
| Throughput | 41.4 requests/s | 167.2 requests/s |
| Latency average / P95 / P99 | 453.2 / 594.1 / 864.0 ms | 114.1 / 180.1 / 224.7 ms |
| Failed requests | 0 | 0 |

TTR on AWS: **2.5 s** after detection with manual recovery, **1.3 s** with automatic recovery (target: 10 minutes).
Details and how to read the numbers: [docs/RESULTS.md](docs/RESULTS.md).

## Project structure
```
app/            FastAPI application (main.py), database pool (db.py), tables (schema.sql)
tests/          automated tests
scripts/        concurrency check, load test, TTR measurement
docs/           deployment guide, results, screenshots, final presentation
results/        JSON output of the measurement scripts
Dockerfile, docker-compose.yml, docker-compose.aws.yml
```

## Limitations and future work
One server with no failover; PostgreSQL runs as a container on the same server (no RDS, no automated backups); HTTP only;
no user login; no CloudWatch alarms yet. Next steps: RDS, load balancer with HTTPS, ECR and CI/CD, alarms with email alerts, Auto Scaling, Terraform.
