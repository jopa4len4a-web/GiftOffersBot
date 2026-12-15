from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def main_menu(is_admin: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="Создать оффер", callback_data="menu:create")],
        [InlineKeyboardButton(text="Аккаунты-получатели", callback_data="menu:accounts")],
        [InlineKeyboardButton(text="Мои заявки", callback_data="menu:offers")],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton(text="Модерация", callback_data="admin:queue")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def seller_decision(offer_id: int, bot_username: str) -> InlineKeyboardMarkup:
    username = bot_username.lstrip("@")
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="Принять",
            url=f"https://t.me/{username}?start=offer_accept_{offer_id}",
        ),
        InlineKeyboardButton(
            text="Отказаться",
            url=f"https://t.me/{username}?start=offer_decline_{offer_id}",
        ),
    ]])


def account_picker(accounts, prefix: str = "account:choose:") -> InlineKeyboardMarkup:
    rows = []
    for account in accounts:
        suffix = " ✓" if account["is_default"] else ""
        rows.append([InlineKeyboardButton(
            text=f"{account['label']} (@{account['username']}){suffix}",
            callback_data=f"{prefix}{account['id']}",
        )])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else InlineKeyboardMarkup(inline_keyboard=[])


def admin_actions(offer_id: int, status: str) -> InlineKeyboardMarkup:
    rows = []
    if status == "accepted":
        rows.append([InlineKeyboardButton(text="Подтвердить получение", callback_data=f"admin:received:{offer_id}")])
    elif status == "received":
        rows.append([InlineKeyboardButton(text="Отметить выплату Stars", callback_data=f"admin:paid:{offer_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else InlineKeyboardMarkup(inline_keyboard=[])



def offer_recipient_picker(offer_id: int, accounts) -> InlineKeyboardMarkup:
    rows = []
    for account in accounts:
        rows.append([InlineKeyboardButton(
            text=f"{account['label']} (@{account['username']})",
            callback_data=f"offerrecipient:{offer_id}:{account['id']}",
        )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def transfer_keyboard(gift_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Открыть подарок в Telegram", url=gift_url)
    ]])
