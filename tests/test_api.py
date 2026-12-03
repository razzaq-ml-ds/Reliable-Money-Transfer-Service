"""Automated tests. Run with:  python -m pytest -v   (needs the database from .env to be running)."""
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    # 'with' makes FastAPI run its startup code (opens the DB pool, creates tables)
    with TestClient(app) as c:
        yield c


def new_wallet(client, name="Test", balance="100"):
    r = client.post("/wallets", json={"owner_name": name, "initial_balance": balance})
    assert r.status_code == 201
    return r.json()["wallet_id"]


def balance(client, wallet_id):
    return float(client.get(f"/wallets/{wallet_id}").json()["balance"])


def pay(client, frm, to, amount, key=None):
    return client.post(
        "/transfers",
        json={"from_wallet_id": frm, "to_wallet_id": to, "amount": amount},
        headers={"Idempotency-Key": key or str(uuid.uuid4())},
    )


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_successful_transfer_moves_money(client):
    a, b = new_wallet(client, "A", "100"), new_wallet(client, "B", "0")
    r = pay(client, a, b, "30")
    assert r.status_code == 201
    assert r.json()["idempotent_replay"] is False
    assert balance(client, a) == 70
    assert balance(client, b) == 30


def test_insufficient_balance_returns_400_and_changes_nothing(client):
    a, b = new_wallet(client, "A", "10"), new_wallet(client, "B", "0")
    r = pay(client, a, b, "50")
    assert r.status_code == 400
    assert balance(client, a) == 10
    assert balance(client, b) == 0


def test_unknown_wallet_returns_404(client):
    a = new_wallet(client)
    assert pay(client, a, 99999999, "5").status_code == 404


def test_missing_idempotency_key_returns_400(client):
    a, b = new_wallet(client), new_wallet(client)
    r = client.post("/transfers", json={"from_wallet_id": a, "to_wallet_id": b, "amount": "5"})
    assert r.status_code == 400


def test_same_wallet_returns_400(client):
    a = new_wallet(client)
    assert pay(client, a, a, "5").status_code == 400


def test_negative_amount_rejected(client):
    a, b = new_wallet(client), new_wallet(client)
    assert pay(client, a, b, "-5").status_code == 422


def test_repeated_key_does_not_pay_twice(client):
    a, b = new_wallet(client, "A", "100"), new_wallet(client, "B", "0")
    key = str(uuid.uuid4())
    first = pay(client, a, b, "40", key)
    second = pay(client, a, b, "40", key)
    assert first.status_code == 201 and second.status_code == 201
    assert second.json()["idempotent_replay"] is True
    assert second.json()["transfer_id"] == first.json()["transfer_id"]
    assert balance(client, a) == 60
    assert balance(client, b) == 40


def test_same_key_with_different_amount_returns_409(client):
    a, b = new_wallet(client, "A", "100"), new_wallet(client, "B", "0")
    key = str(uuid.uuid4())
    assert pay(client, a, b, "10", key).status_code == 201
    assert pay(client, a, b, "20", key).status_code == 409
    assert balance(client, a) == 90


def test_concurrent_transfers_never_overspend(client):
    # 20 simultaneous payments of 10 from a wallet holding 100: exactly 10 may succeed.
    a, b = new_wallet(client, "A", "100"), new_wallet(client, "B", "0")
    with ThreadPoolExecutor(20) as ex:
        codes = list(ex.map(lambda _: pay(client, a, b, "10").status_code, range(20)))
    assert codes.count(201) == 10
    assert codes.count(400) == 10
    assert balance(client, a) == 0
    assert balance(client, b) == 100