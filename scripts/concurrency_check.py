
import concurrent.futures as cf
import sys
import uuid

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
client = httpx.Client(base_url=BASE, timeout=30)


def new_wallet(name, balance="0"):
    r = client.post("/wallets", json={"owner_name": name, "initial_balance": balance})
    return r.json()["wallet_id"]


def balance(wallet_id):
    return float(client.get(f"/wallets/{wallet_id}").json()["balance"])


def pay(key, frm, to, amount):
    r = httpx.post(
        BASE + "/transfers",
        json={"from_wallet_id": frm, "to_wallet_id": to, "amount": amount},
        headers={"Idempotency-Key": key},
        timeout=30,
    )
    return r.status_code


def check(name, ok):
    print(("PASS  " if ok else "FAIL  ") + name)
    return ok


results = []

a, b = new_wallet("Sender", "200"), new_wallet("Receiver")
with cf.ThreadPoolExecutor(50) as ex:
    codes = list(ex.map(lambda _: pay(str(uuid.uuid4()), a, b, "10"), range(50)))
results.append(check(
    f"50 simultaneous transfers: {codes.count(201)} accepted, {codes.count(400)} rejected, "
    f"balances {balance(a)} / {balance(b)} (expected 20 accepted, 0 / 200)",
    codes.count(201) == 20 and balance(a) == 0 and balance(b) == 200,
))

a, b = new_wallet("Sender2", "500"), new_wallet("Receiver2")
key = str(uuid.uuid4())
with cf.ThreadPoolExecutor(30) as ex:
    list(ex.map(lambda _: pay(key, a, b, "100"), range(30)))
results.append(check(
    f"same request x30: balances {balance(a)} / {balance(b)} (expected 400 / 100)",
    balance(a) == 400 and balance(b) == 100,
))

before = balance(a) + balance(b)
with cf.ThreadPoolExecutor(40) as ex:
    codes = list(ex.map(
        lambda i: pay(str(uuid.uuid4()), a if i % 2 else b, b if i % 2 else a, "1"), range(40)))
results.append(check(
    f"opposite transfers: no server errors, total money unchanged ({before} -> {balance(a) + balance(b)})",
    all(c in (201, 400) for c in codes) and balance(a) + balance(b) == before,
))

sys.exit(0 if all(results) else 1)