"""Failure-injection experiment: measures Time To Recovery (TTR).

Phases (same as the TTR formula in the project report):
  1. INJECT       break the service on purpose (default: kill the API container)
  2. DETECTION    the health check /health starts failing
  3. DIAGNOSIS    collect container status and logs (what an operator would look at)
  4. RECOVERY     run the recovery command (default: start the container again)
  5. VERIFICATION /health returns 200 AND a real test transfer succeeds

  TTR = detection_to_restored = (diagnosis + recovery + verification), measured from the moment
  the failure was detected until service was confirmed working.

Examples
  python scripts/measure_ttr.py                      (local docker compose)
  python scripts/measure_ttr.py --url http://localhost:8000 --target-minutes 10
  python scripts/measure_ttr.py --auto               (crash the app via /chaos/crash and do NOT run
                                                      recovery; wait for Docker's restart policy)
"""
import argparse
import json
import os
import subprocess
import time
import uuid
from datetime import datetime

import httpx

FAIL_CMD_DEFAULT = "docker kill transfer-api"
DIAG_CMD_DEFAULT = "docker ps -a --filter name=transfer-api && docker logs --tail 5 transfer-api"
RECOVER_CMD_DEFAULT = "docker start transfer-api"


def healthy(client):
    try:
        return client.get("/health").status_code == 200
    except httpx.HTTPError:
        return False


def run(cmd):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return (p.stdout + p.stderr).strip()


def test_transfer(client):
    """A real business operation, to prove the service works and not only the health endpoint."""
    a = client.post("/wallets", json={"owner_name": "ttr-a", "initial_balance": "100"}).json()["wallet_id"]
    b = client.post("/wallets", json={"owner_name": "ttr-b"}).json()["wallet_id"]
    r = client.post("/transfers", json={"from_wallet_id": a, "to_wallet_id": b, "amount": "10"},
                    headers={"Idempotency-Key": str(uuid.uuid4())})
    bal_a = float(client.get(f"/wallets/{a}").json()["balance"])
    bal_b = float(client.get(f"/wallets/{b}").json()["balance"])
    return r.status_code == 201 and bal_a == 90 and bal_b == 10


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--fail-cmd", default=None, help="default: docker kill (manual) / API crash (--auto)")
    ap.add_argument("--diag-cmd", default=DIAG_CMD_DEFAULT)
    ap.add_argument("--recover-cmd", default=RECOVER_CMD_DEFAULT)
    ap.add_argument("--auto", action="store_true", help="skip manual recovery; wait for auto-recovery")
    ap.add_argument("--target-minutes", type=float, default=10)
    ap.add_argument("--timeout", type=int, default=300, help="give up after this many seconds")
    args = ap.parse_args()

    client = httpx.Client(base_url=args.url, timeout=1.5)
    if not healthy(client):
        raise SystemExit("Service is not healthy before the test. Start it first.")

    # Background-free monitoring: we poll /health in this same loop and log every state.
    polls = []  # (timestamp, is_healthy)

    def poll():
        ok = healthy(client)
        polls.append((time.time(), ok))
        return ok

    print("Service healthy. Injecting failure ...")
    t_fail = time.time()
    if args.fail_cmd is None and args.auto:
        # A real crash (process exits). Needs ENABLE_CHAOS=true on the server.
        print("  > POST /chaos/crash (simulated application crash)")
        try:
            client.post("/chaos/crash")
        except httpx.HTTPError:
            pass
    else:
        fail_cmd = args.fail_cmd or FAIL_CMD_DEFAULT
        print("  >", fail_cmd, "->", run(fail_cmd) or "(done)")

    # --- Detection: first failed health check ---
    while poll():
        time.sleep(0.25)
        if time.time() - t_fail > args.timeout:
            raise SystemExit("Failure was never detected; the fail command may not have worked.")
    t_detect = time.time()
    print(f"DETECTED   after {t_detect - t_fail:.1f}s (health check failed)")

    # --- Diagnosis ---
    diag = ""
    if not args.auto:
        diag = run(args.diag_cmd)
        print("DIAGNOSIS output:\n" + "\n".join("    " + l for l in diag.splitlines()))
    t_diag = time.time()

    # --- Recovery ---
    if args.auto:
        print("AUTO mode: waiting for automatic recovery (restart policy / alarm) ...")
    else:
        print("  >", args.recover_cmd, "->", run(args.recover_cmd) or "(done)")
    t_recover_cmd = time.time()

    # --- Verification: health must be OK and a real transfer must work ---
    verified = False
    while time.time() - t_detect < args.timeout:
        if poll() and test_transfer(client):
            verified = True
            break
        time.sleep(0.25)
    t_verified = time.time()
    if not verified:
        raise SystemExit("Service did not recover within the timeout.")

    # Outage = from first failed poll until first successful poll after it.
    first_down = next(ts for ts, ok in polls if not ok)
    first_up_after = next(ts for ts, ok in polls if ok and ts > first_down)
    ok_polls = sum(1 for _, ok in polls if ok)

    r = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "mode": "auto-recovery" if args.auto else "manual-recovery",
        "detection_delay_s": round(t_detect - t_fail, 1),
        "diagnosis_s": round(t_diag - t_detect, 1),
        "recovery_s": round(t_recover_cmd - t_diag, 1),
        "verification_s": round(t_verified - t_recover_cmd, 1),
        "TTR_s": round(t_verified - t_detect, 1),
        "TTR_minutes": round((t_verified - t_detect) / 60, 2),
        "target_minutes": args.target_minutes,
        "target_met": (t_verified - t_detect) / 60 <= args.target_minutes,
        "outage_duration_s": round(first_up_after - first_down, 1),
        "availability_during_test_percent": round(100 * ok_polls / len(polls), 1),
        "diagnosis_output": diag,
    }
    print("\n=========== TTR RESULT ===========")
    for k, v in r.items():
        if k != "diagnosis_output":
            print(f"{k:36s} {v}")
    os.makedirs("results", exist_ok=True)
    path = f"results/ttr_{datetime.now():%Y%m%d_%H%M%S}.json"
    with open(path, "w") as f:
        json.dump(r, f, indent=2)
    print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()
