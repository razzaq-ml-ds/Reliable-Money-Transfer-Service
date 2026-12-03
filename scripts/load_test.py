"""Load test: measures latency, throughput and availability. Fills slide 'Performance & SLA Testing'.

Example:  python scripts/load_test.py --url http://localhost:8000 --users 20 --duration 30
"""
import argparse
import json
import os
import random
import statistics
import threading
import time
import uuid
from datetime import datetime

import httpx

SLA_P95_MS = 2000  # our SLA: 95% of requests under 2 seconds


def percentile(sorted_values, p):
    if not sorted_values:
        return 0.0
    index = min(len(sorted_values) - 1, int(round(p / 100 * len(sorted_values) + 0.5)) - 1)
    return sorted_values[max(index, 0)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--users", type=int, default=20, help="concurrent users")
    ap.add_argument("--duration", type=int, default=30, help="seconds")
    ap.add_argument("--wallets", type=int, default=20)
    args = ap.parse_args()

    # Setup: create wallets with plenty of money so transfers don't run out.
    setup = httpx.Client(base_url=args.url, timeout=30)
    wallets = [
        setup.post("/wallets", json={"owner_name": f"load-{i}", "initial_balance": "1000000"})
        .json()["wallet_id"]
        for i in range(args.wallets)
    ]
    print(f"Created {len(wallets)} wallets. Running {args.users} users for {args.duration}s ...")

    latencies_ms, statuses, lock = [], [], threading.Lock()
    stop_at = time.time() + args.duration

    def user():
        client = httpx.Client(base_url=args.url, timeout=10)
        while time.time() < stop_at:
            a, b = random.sample(wallets, 2)
            start = time.perf_counter()
            try:
                r = client.post(
                    "/transfers",
                    json={"from_wallet_id": a, "to_wallet_id": b, "amount": "1"},
                    headers={"Idempotency-Key": str(uuid.uuid4())},
                )
                status = r.status_code
            except httpx.HTTPError:
                status = 0  # network error / timeout
            ms = (time.perf_counter() - start) * 1000
            with lock:
                latencies_ms.append(ms)
                statuses.append(status)

    started = time.time()
    threads = [threading.Thread(target=user) for _ in range(args.users)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    elapsed = time.time() - started

    total = len(statuses)
    ok = sum(1 for s in statuses if s == 201)
    failed = sum(1 for s in statuses if s == 0 or s >= 500)
    lat = sorted(latencies_ms)
    result = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "url": args.url,
        "concurrent_users": args.users,
        "duration_s": round(elapsed, 1),
        "total_requests": total,
        "successful_requests": ok,
        "failed_requests_5xx_or_network": failed,
        "throughput_req_per_s": round(total / elapsed, 1),
        "latency_avg_ms": round(statistics.mean(lat), 1),
        "latency_p95_ms": round(percentile(lat, 95), 1),
        "latency_p99_ms": round(percentile(lat, 99), 1),
        "latency_max_ms": round(lat[-1], 1),
        "availability_percent": round(100 * (total - failed) / total, 3),
    }
    result["sla_response_time_met"] = result["latency_p95_ms"] < SLA_P95_MS

    print("\n=========== LOAD TEST RESULT ===========")
    for k, v in result.items():
        print(f"{k:34s} {v}")
    os.makedirs("results", exist_ok=True)
    path = f"results/load_test_{datetime.now():%Y%m%d_%H%M%S}.json"
    with open(path, "w") as f:
        json.dump(result, f, indent=2)
    print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()
