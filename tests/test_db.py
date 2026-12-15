import pytest

from app import db
from app.config import settings


@pytest.fixture
def test_database(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.sqlite3"))
    return tmp_path / "test.sqlite3"


@pytest.mark.asyncio
async def test_offer_lifecycle_and_audit(test_database):
    await db.init_db()
    await db.upsert_user(1001, "buyer", "Buyer")
    await db.upsert_user(1002, "seller", "Seller")

    seller = await db.get_user_by_username("@seller")
    account_id = await db.add_account(1001, "@receiver", "Main account")
    account = (await db.list_accounts(1001))[0]

    offer_id = await db.create_offer(
        1001, seller, "https://t.me/nft/TestGift", 1500, account
    )
    assert await db.change_status(
        offer_id, 1002, ("pending",), "accepted", "seller_accepted"
    )
    assert await db.change_status(
        offer_id, 9001, ("accepted",), "received", "moderator_verified_receipt"
    )
    assert await db.change_status(
        offer_id, 9001, ("received",), "paid", "moderator_marked_manual_payout"
    )

    offer = await db.get_offer(offer_id)
    assert offer["status"] == "paid"
    assert offer["accepted_at"] is not None
    assert offer["received_at"] is not None
    assert offer["paid_at"] is not None

    async with await db.connect() as conn:
        cursor = await conn.execute(
            "SELECT COUNT(*) AS n FROM offer_events WHERE offer_id=?", (offer_id,)
        )
        assert (await cursor.fetchone())["n"] == 4


@pytest.mark.asyncio
async def test_recipient_selection_is_scoped_to_owner(test_database):
    await db.init_db()
    await db.upsert_user(2001, "buyer", "Buyer")
    await db.upsert_user(2002, "seller", "Seller")
    await db.upsert_user(2003, "other", "Other")

    seller = await db.get_user_by_username("seller")
    own_account = (await db.list_accounts(2001))
    own_id = await db.add_account(2001, "@ownaccount", "Own")
    foreign_id = await db.add_account(2003, "@foreignaccount", "Foreign")
    own_account = (await db.list_accounts(2001))[0]

    offer_id = await db.create_offer(
        2001, seller, "https://t.me/nft/TestGift", 250, own_account
    )
    async with await db.connect() as conn:
        await conn.execute("UPDATE offers SET status='draft' WHERE id=?", (offer_id,))
        await conn.commit()

    assert not await db.set_offer_recipient(offer_id, 2001, foreign_id)
    assert await db.set_offer_recipient(offer_id, 2001, own_id)
    assert (await db.get_offer(offer_id))["status"] == "pending"


@pytest.mark.asyncio
async def test_status_transition_cannot_be_replayed(test_database):
    await db.init_db()
    await db.upsert_user(3001, "buyer", "Buyer")
    await db.upsert_user(3002, "seller", "Seller")
    seller = await db.get_user_by_username("seller")
    account_id = await db.add_account(3001, "@receiver", "Receiver")
    account = (await db.list_accounts(3001))[0]

    offer_id = await db.create_offer(
        3001, seller, "https://t.me/nft/TestGift", 10, account
    )
    assert await db.change_status(
        offer_id, 3002, ("pending",), "declined", "seller_declined"
    )
    assert not await db.change_status(
        offer_id, 3002, ("pending",), "accepted", "seller_accepted"
    )
    assert (await db.get_offer(offer_id))["status"] == "declined"
