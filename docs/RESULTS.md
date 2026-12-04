# Results

All numbers below were measured in this project. Test date: 3 to 4 December 2026.

## 1. Load test (`scripts/load_test.py`, 20 concurrent users, about 30 s, random wallet-to-wallet transfers)
| Metric | AWS EC2 (Sydney) | Laptop (Docker Desktop) |
|---|---|---|
| Total requests | 1,272 | 5,034 |
| Successful (HTTP 201) | 1,272 | 5,034 |
| Failed (5xx or network) | 0 | 0 |
| Throughput | 41.4 requests/s | 167.2 requests/s |
| Latency average | 453.2 ms | 114.1 ms |
| Latency P95 | 594.1 ms | 180.1 ms |
| Latency P99 | 864.0 ms | 224.7 ms |
| Latency maximum | 1,811 ms | 315.1 ms |
| Availability during the test | 100% | 100% |

How to read this:
* The AWS test client was a laptop in India and the server was in Sydney, so every request includes the internet round trip. That is why AWS latency is higher than the local test.
* The server is a `t3.micro` (2 vCPU, 1 GiB) running both the API and PostgreSQL.
* The tests are 30 seconds long. They show behaviour under load, not availability over a month.

## 2. Failure and recovery on AWS (`scripts/measure_ttr.py`, run on the EC2 server)
| | Test 1: manual recovery | Test 2: automatic recovery |
|---|---|---|
| Failure | `docker kill transfer-api` | `POST /chaos/crash` (app exits) |
| Detection delay | 0.2 s | 0.3 s |
| Diagnosis | 0.1 s | 0.0 s |
| Recovery | 0.3 s (`docker start`) | 0.0 s (Docker restart policy) |
| Verification (health + real transfer) | 2.1 s | 1.3 s |
| **TTR (from detection to verified)** | **2.5 s** | **1.3 s** |
| Total from failure to verified | 2.7 s | 1.6 s |
| Outage duration | 2.4 s | 1.3 s |
| Target | 10 minutes | 10 minutes |

Note: the script also prints `availability_during_test_percent` (10% and 25%). That is only the share of health checks that passed during the few seconds of the experiment, so it is not the SLA availability. SLA availability is judged from the load test and from the monthly budget below.

## 3. SLA check
| Target | Observed | Result |
|---|---|---|
| Availability 99.5% per month (about 216 minutes of downtime allowed) | 100% during the load test; one crash costs about 1 to 3 s | Met in the tests |
| P95 latency under 2,000 ms | 594.1 ms on AWS | Met |
| RTO 10 minutes | 2.5 s manual, 1.3 s automatic | Met |
| TTR 10 minutes | 2.5 s manual, 1.3 s automatic | Met |
| RPO | Committed transfers survive container restarts (Docker volume). There are no backups, so losing the server is not covered. | Partly met |

## 4. Correctness
* 10 automated tests pass (`python -m pytest -v`), including 20 simultaneous transfers of 10 from a wallet holding 100: exactly 10 succeed and the balances end at 0 and 100.
* `scripts/concurrency_check.py` checks 50 simultaneous transfers, 30 identical retries (money moves once) and 40 opposite-direction transfers (no deadlock).

## 5. Evidence
Screenshots are in `docs/screenshots/`: instance settings (01 to 05), AWS recovery tests (06, 07), CloudWatch logs (08), Docker Desktop (09) and the manual API test (10).
The original JSON files of the AWS recovery tests are on the server in `results/` (`ttr_20261204_052603.json` and `ttr_20261204_052751.json`).

## 6. Limitations
One server, no failover; PostgreSQL runs in a container on the same server (no RDS, no backups); HTTP only; no authentication; no CloudWatch alarms; short tests.
