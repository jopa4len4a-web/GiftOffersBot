from contextlib import asynccontextmanager
from pathlib import Path
import aiosqlite

from app.config import settings


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
    telegram_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS recipient_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    username TEXT NOT NULL,
    label TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    buyer_id INTEGER NOT NULL REFERENCES users(telegram_id),
    seller_id INTEGER REFERENCES users(telegram_id),
    seller_username TEXT NOT NULL,
    business_connection_id TEXT,
    seller_chat_id INTEGER,
    seller_user_id INTEGER,
    seller_message_id INTEGER,
    gift_url TEXT NOT NULL,
    stars INTEGER NOT NULL CHECK(stars > 0),
    recipient_username TEXT NOT NULL,
    recipient_label TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    accepted_at TEXT,
    received_at TEXT,
    paid_at TEXT,
    moderator_id INTEGER,
    note TEXT
);
CREATE INDEX IF NOT EXISTS idx_offers_buyer ON offers(buyer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_offers_seller ON offers(seller_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_offers_status ON offers(status, created_at DESC);
CREATE TABLE IF NOT EXISTS business_connections (
    owner_id INTEGER PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    is_enabled INTEGER NOT NULL DEFAULT 0,
    can_reply INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS business_chats (
    owner_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    chat_id INTEGER NOT NULL,
    user_id INTEGER,
    username TEXT,
    last_incoming_at INTEGER NOT NULL,
    PRIMARY KEY(owner_id, chat_id)
);
CREATE INDEX IF NOT EXISTS idx_business_chats_username
ON business_chats(owner_id, username, last_incoming_at DESC);
CREATE TABLE IF NOT EXISTS offer_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    offer_id INTEGER NOT NULL REFERENCES offers(id) ON DELETE CASCADE,
    actor_id INTEGER NOT NULL,
    event TEXT NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


@asynccontextmanager
async def connect():
    async with aiosqlite.connect(settings.database_path) as connection:
        connection.row_factory = aiosqlite.Row
        await connection.execute("PRAGMA foreign_keys = ON")
        yield connection


async def init_db() -> None:
    Path(settings.database_path).parent.mkdir(parents=True, exist_ok=True)
    async with connect() as db:
        await db.executescript(SCHEMA)
        # Safe additive migration for databases created by earlier versions.
        cur = await db.execute("PRAGMA table_info(offers)")
        columns = {row["name"] for row in await cur.fetchall()}
        for name, sql_type in (
            ("business_connection_id", "TEXT"),
            ("seller_chat_id", "INTEGER"),
            ("seller_user_id", "INTEGER"),
            ("seller_message_id", "INTEGER"),
        ):
            if name not in columns:
                await db.execute(f"ALTER TABLE offers ADD COLUMN {name} {sql_type}")
        await db.commit()


async def upsert_user(telegram_id: int, username: str | None, first_name: str | None) -> None:
    async with connect() as db:
        await db.execute(
            """INSERT INTO users(telegram_id, username, first_name) VALUES(?,?,?)
            ON CONFLICT(telegram_id) DO UPDATE SET username=excluded.username,
            first_name=excluded.first_name""",
            (telegram_id, username.lower() if username else None, first_name),
        )
        await db.commit()


async def get_user_by_username(username: str):
    async with connect() as db:
        cur = await db.execute("SELECT * FROM users WHERE lower(username)=?", (username.lstrip("@").lower(),))
        return await cur.fetchone()


async def save_business_connection(owner_id: int, connection_id: str,
                                   is_enabled: bool, can_reply: bool) -> None:
    async with connect() as db:
        await db.execute(
            """INSERT INTO business_connections(owner_id,connection_id,is_enabled,can_reply)
            VALUES(?,?,?,?) ON CONFLICT(owner_id) DO UPDATE SET
            connection_id=excluded.connection_id,is_enabled=excluded.is_enabled,
            can_reply=excluded.can_reply,updated_at=CURRENT_TIMESTAMP""",
            (owner_id, connection_id, int(is_enabled), int(can_reply)),
        )
        await db.commit()


async def get_business_owner_by_connection(connection_id: str):
    async with connect() as db:
        cur = await db.execute(
            "SELECT owner_id FROM business_connections WHERE connection_id=? AND is_enabled=1",
            (connection_id,),
        )
        return await cur.fetchone()


async def get_business_connection(owner_id: int):
    async with connect() as db:
        cur = await db.execute(
            "SELECT * FROM business_connections WHERE owner_id=?", (owner_id,)
        )
        return await cur.fetchone()


async def save_business_chat(owner_id: int, chat_id: int, user_id: int,
                             username: str | None, last_incoming_at: int) -> None:
    async with connect() as db:
        await db.execute(
            """INSERT INTO business_chats(owner_id,chat_id,user_id,username,last_incoming_at)
            VALUES(?,?,?,?,?) ON CONFLICT(owner_id,chat_id) DO UPDATE SET
            user_id=excluded.user_id,username=COALESCE(excluded.username,business_chats.username),
            last_incoming_at=MAX(business_chats.last_incoming_at,excluded.last_incoming_at)""",
            (owner_id, chat_id, user_id, username.lower() if username else None,
             last_incoming_at),
        )
        await db.commit()


async def get_business_chat_by_username(owner_id: int, username: str):
    async with connect() as db:
        cur = await db.execute(
            """SELECT c.chat_id,c.user_id,c.username,b.connection_id
            FROM business_chats c JOIN business_connections b ON b.owner_id=c.owner_id
            WHERE c.owner_id=? AND lower(c.username)=? AND b.is_enabled=1
            AND b.can_reply=1 AND c.last_incoming_at>=?
            ORDER BY c.last_incoming_at DESC LIMIT 1""",
            (owner_id, username.lstrip("@").lower(), int(__import__("time").time()) - 86400),
        )
        return await cur.fetchone()


async def add_account(owner_id: int, username: str, label: str) -> int:
    async with connect() as db:
        cur = await db.execute("SELECT COUNT(*) AS n FROM recipient_accounts WHERE owner_id=?", (owner_id,))
        count = (await cur.fetchone())["n"]
        cur = await db.execute(
            "INSERT INTO recipient_accounts(owner_id, username, label, is_default) VALUES(?,?,?,?)",
            (owner_id, username.lstrip("@").lower(), label.strip(), int(count == 0)),
        )
        await db.commit()
        return cur.lastrowid


async def list_accounts(owner_id: int):
    async with connect() as db:
        cur = await db.execute(
            "SELECT * FROM recipient_accounts WHERE owner_id=? ORDER BY is_default DESC, id",
            (owner_id,),
        )
        return await cur.fetchall()


async def delete_account(owner_id: int, account_id: int) -> bool:
    async with connect() as db:
        cur = await db.execute(
            "DELETE FROM recipient_accounts WHERE owner_id=? AND id=?",
            (owner_id, account_id),
        )
        changed = cur.rowcount > 0
        if changed:
            cur = await db.execute(
                "SELECT id FROM recipient_accounts WHERE owner_id=? ORDER BY id LIMIT 1", (owner_id,)
            )
            first = await cur.fetchone()
            if first:
                await db.execute("UPDATE recipient_accounts SET is_default=0 WHERE owner_id=?", (owner_id,))
                await db.execute("UPDATE recipient_accounts SET is_default=1 WHERE id=?", (first["id"],))
        await db.commit()
        return changed


async def set_default_account(owner_id: int, account_id: int) -> bool:
    async with connect() as db:
        cur = await db.execute(
            "SELECT id FROM recipient_accounts WHERE owner_id=? AND id=?", (owner_id, account_id)
        )
        if not await cur.fetchone():
            return False
        await db.execute("UPDATE recipient_accounts SET is_default=0 WHERE owner_id=?", (owner_id,))
        await db.execute("UPDATE recipient_accounts SET is_default=1 WHERE id=?", (account_id,))
        await db.commit()
        return True


async def create_offer(buyer_id: int, seller, gift_url: str, stars: int, recipient) -> int:
    async with connect() as db:
        cur = await db.execute(
            """INSERT INTO offers(buyer_id,seller_id,seller_username,business_connection_id,
            seller_chat_id,seller_user_id,gift_url,stars,recipient_username,recipient_label)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (buyer_id, seller["user_id"], seller["username"],
             seller["connection_id"], seller["chat_id"], seller["user_id"],
             gift_url, stars, recipient["username"], recipient["label"]),
        )
        offer_id = cur.lastrowid
        await db.execute(
            "INSERT INTO offer_events(offer_id,actor_id,event) VALUES(?,?,?)",
            (offer_id, buyer_id, "created"),
        )
        await db.commit()
        return offer_id


async def get_offer(offer_id: int):
    async with connect() as db:
        cur = await db.execute("SELECT * FROM offers WHERE id=?", (offer_id,))
        return await cur.fetchone()


async def set_offer_recipient(offer_id: int, owner_id: int, account_id: int) -> bool:
    async with connect() as db:
        cur = await db.execute(
            """SELECT username,label FROM recipient_accounts
            WHERE id=? AND owner_id=?""", (account_id, owner_id)
        )
        account = await cur.fetchone()
        if not account:
            return False
        cur = await db.execute(
            """UPDATE offers SET recipient_username=?, recipient_label=?, status='pending',
            updated_at=CURRENT_TIMESTAMP WHERE id=? AND buyer_id=? AND status='draft'""",
            (account["username"], account["label"], offer_id, owner_id),
        )
        if cur.rowcount:
            await db.execute(
                "INSERT INTO offer_events(offer_id,actor_id,event,details) VALUES(?,?,?,?)",
                (offer_id, owner_id, "recipient_selected", account["username"]),
            )
        await db.commit()
        return cur.rowcount > 0


async def change_status(offer_id: int, actor_id: int, expected: tuple[str, ...],
                        target: str, event: str, note: str | None = None) -> bool:
    placeholders = ",".join("?" for _ in expected)
    async with connect() as db:
        cur = await db.execute(
            f"""UPDATE offers SET status=?, updated_at=CURRENT_TIMESTAMP,
            accepted_at=CASE WHEN ?='accepted' THEN CURRENT_TIMESTAMP ELSE accepted_at END,
            received_at=CASE WHEN ?='received' THEN CURRENT_TIMESTAMP ELSE received_at END,
            paid_at=CASE WHEN ?='paid' THEN CURRENT_TIMESTAMP ELSE paid_at END,
            moderator_id=CASE WHEN ? IN ('received','paid','cancelled') THEN ? ELSE moderator_id END,
            note=COALESCE(?,note)
            WHERE id=? AND status IN ({placeholders})""",
            (target, target, target, target, target, actor_id, note, offer_id, *expected),
        )
        changed = cur.rowcount > 0
        if changed:
            await db.execute(
                "INSERT INTO offer_events(offer_id,actor_id,event,details) VALUES(?,?,?,?)",
                (offer_id, actor_id, event, note),
            )
        await db.commit()
        return changed


async def save_offer_message(offer_id: int, message_id: int) -> None:
    async with connect() as db:
        await db.execute(
            "UPDATE offers SET seller_message_id=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (message_id, offer_id),
        )
        await db.commit()


async def list_offers(status: str | None = None, limit: int = 20):
    async with connect() as db:
        if status:
            cur = await db.execute(
                "SELECT * FROM offers WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit)
            )
        else:
            cur = await db.execute("SELECT * FROM offers ORDER BY id DESC LIMIT ?", (limit,))
        return await cur.fetchall()


async def list_user_offers(user_id: int, limit: int = 10):
    async with connect() as db:
        cur = await db.execute(
            "SELECT * FROM offers WHERE buyer_id=? OR seller_id=? ORDER BY id DESC LIMIT ?",
            (user_id, user_id, limit),
        )
        return await cur.fetchall()
