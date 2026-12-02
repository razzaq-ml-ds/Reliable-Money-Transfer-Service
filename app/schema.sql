CREATE TABLE IF NOT EXISTS wallets (
    id          SERIAL PRIMARY KEY,
    owner_name  TEXT           NOT NULL,
    balance     NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (balance >= 0),
    created_at  TIMESTAMPTZ    NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS transfers (
    id               SERIAL PRIMARY KEY,
    idempotency_key  TEXT           NOT NULL UNIQUE,
    from_wallet_id   INTEGER        NOT NULL REFERENCES wallets(id),
    to_wallet_id     INTEGER        NOT NULL REFERENCES wallets(id),
    amount           NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    status           TEXT           NOT NULL DEFAULT 'COMPLETED',
    created_at       TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CHECK (from_wallet_id <> to_wallet_id)
);