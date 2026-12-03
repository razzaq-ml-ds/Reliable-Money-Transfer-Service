
import logging
import os
import threading
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Optional

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app.db import init_schema, pool

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
)
log = logging.getLogger("transfer-api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open(wait=True, timeout=30)
    init_schema()
    log.info("Service started, database ready")
    yield
    pool.close()


app = FastAPI(title="Reliable Money Transfer Service", version="1.0.0", lifespan=lifespan)


class WalletCreate(BaseModel):
    owner_name: str = Field(min_length=1, max_length=100)
    initial_balance: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)


class TransferCreate(BaseModel):
    from_wallet_id: int
    to_wallet_id: int
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


def transfer_to_json(row: dict, replayed: bool = False) -> dict:
    return {
        "transfer_id": row["id"],
        "from_wallet_id": row["from_wallet_id"],
        "to_wallet_id": row["to_wallet_id"],
        "amount": str(row["amount"]),
        "status": row["status"],
        "idempotent_replay": replayed,
    }


@app.get("/health")
def health():
    
    try:
        with pool.connection(timeout=3) as conn:
            conn.execute("SELECT 1")
    except Exception as exc:
        log.error("Health check failed: %s", exc)
        raise HTTPException(status_code=503, detail="database unreachable")
    return {"status": "ok"}


if os.getenv("ENABLE_CHAOS") == "true":

    @app.post("/chaos/crash")
    def chaos_crash():
        """Simulates a sudden application crash. Docker's restart policy should recover it."""
        log.error("CHAOS: crash requested, process will exit now")
        threading.Timer(0.2, lambda: os._exit(1)).start()
        return {"detail": "service will crash in 0.2 seconds"}



@app.post("/wallets", status_code=201)
def create_wallet(body: WalletCreate):
    with pool.connection() as conn:
        row = conn.execute(
            "INSERT INTO wallets (owner_name, balance) VALUES (%s, %s) "
            "RETURNING id, owner_name, balance",
            (body.owner_name, body.initial_balance),
        ).fetchone()
    return {"wallet_id": row["id"], "owner_name": row["owner_name"], "balance": str(row["balance"])}


@app.get("/wallets/{wallet_id}")
def get_wallet(wallet_id: int):
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT id, owner_name, balance FROM wallets WHERE id = %s", (wallet_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="wallet not found")
    return {"wallet_id": row["id"], "owner_name": row["owner_name"], "balance": str(row["balance"])}



@app.post("/transfers", status_code=201)
def create_transfer(
    body: TransferCreate,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required")
    if body.from_wallet_id == body.to_wallet_id:
        raise HTTPException(status_code=400, detail="cannot transfer to the same wallet")


    with pool.connection() as conn:
        with conn.transaction():

            wallets = conn.execute(
                "SELECT id, balance FROM wallets WHERE id IN (%s, %s) ORDER BY id FOR UPDATE",
                (body.from_wallet_id, body.to_wallet_id),
            ).fetchall()
            if len(wallets) != 2:
                raise HTTPException(status_code=404, detail="wallet not found")
            sender = next(w for w in wallets if w["id"] == body.from_wallet_id)

            claimed = conn.execute(
                "INSERT INTO transfers (idempotency_key, from_wallet_id, to_wallet_id, amount) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
                (idempotency_key, body.from_wallet_id, body.to_wallet_id, body.amount),
            ).fetchone()
            if claimed is None:
                return _handle_existing(conn, body, idempotency_key)

        
            if sender["balance"] < body.amount:
                log.warning("Transfer rejected (insufficient balance) wallet=%s", body.from_wallet_id)
                raise HTTPException(status_code=400, detail="insufficient balance")

           
            conn.execute("UPDATE wallets SET balance = balance - %s WHERE id = %s",
                         (body.amount, body.from_wallet_id))
            conn.execute("UPDATE wallets SET balance = balance + %s WHERE id = %s",
                         (body.amount, body.to_wallet_id))
            row = conn.execute("SELECT * FROM transfers WHERE id = %s", (claimed["id"],)).fetchone()

    log.info("Transfer %s completed: %s -> %s amount=%s",
             row["id"], body.from_wallet_id, body.to_wallet_id, body.amount)
    return transfer_to_json(row)


def _handle_existing(conn, body: TransferCreate, key: str):
    
    existing = conn.execute("SELECT * FROM transfers WHERE idempotency_key = %s", (key,)).fetchone()
    same_request = (
        existing["from_wallet_id"] == body.from_wallet_id
        and existing["to_wallet_id"] == body.to_wallet_id
        and existing["amount"] == body.amount
    )
    if not same_request:
        raise HTTPException(status_code=409,
                            detail="Idempotency-Key already used with a different request")
    log.info("Idempotent replay of key=%s", key)

    return transfer_to_json(existing, replayed=True)
