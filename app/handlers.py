import logging
import re
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from app import db
from app.config import settings
from app.keyboards import (
    account_picker,
    admin_actions,
    main_menu,
    offer_recipient_picker,
    seller_decision,
    transfer_keyboard,
)

router = Router()
GIFT_RE = re.compile(r"^https?://t\.me/nft/[A-Za-z0-9_-]+/?$")
USERNAME_RE = re.compile(r"^@[A-Za-z0-9_]{5,32}$")


def is_admin(user_id: int) -> bool:
    return user_id in settings.admins


def offer_text(offer, heading: str = "Предложение обмена") -> str:
    return (
        f"<b>{escape(heading)} №{offer['id']}</b>\n\n"
        f"Подарок: <a href=\"{offer['gift_url']}\">открыть в Telegram</a>\n"
        f"Вознаграждение: <b>{offer['stars']} Stars</b>\n"
        f"Получатель подарка: <b>{escape(offer['recipient_label'])}</b> "
        f"(@{escape(offer['recipient_username'])})\n\n"
        "Важно: это предложение от пользователя, а не системное уведомление Telegram. "
        "Передача подарка и выплата выполняются отдельно. Не передавайте коды входа или пароли."
    )


@router.business_connection()
async def business_connection_update(connection):
    owner = connection.user
    await db.upsert_user(owner.id, owner.username, owner.first_name)
    rights = connection.rights
    await db.save_business_connection(
        owner.id,
        connection.id,
        connection.is_enabled,
        bool(rights and rights.can_reply),
    )


@router.business_message()
async def business_message_update(message: Message):
    connection_id = message.business_connection_id
    sender = message.from_user
    if not connection_id or not sender or message.chat.type != "private":
        return

    owner_row = await db.get_business_owner_by_connection(connection_id)
    if not owner_row or sender.id == owner_row["owner_id"]:
        return

    await db.upsert_user(sender.id, sender.username, sender.first_name)
    await db.save_business_chat(
        owner_row["owner_id"],
        message.chat.id,
        sender.id,
        sender.username,
        int(message.date.timestamp()),
    )


@router.message(Command("business"))
async def business_status_cmd(message: Message):
    connection = await db.get_business_connection(message.from_user.id)
    if not connection or not connection["is_enabled"]:
        await message.answer(
            "Secretary Mode не подключён. Включи Business Mode для бота в @BotFather, "
            "затем в Telegram открой Настройки → Telegram для бизнеса → Чат-боты "
            "и подключи этого бота с доступом к нужным личным чатам."
        )
    elif not connection["can_reply"]:
        await message.answer(
            "Аккаунт подключён, но у бота нет права отвечать. "
            "Переподключи его с разрешением отправлять сообщения."
        )
    else:
        await message.answer(
            "Secretary Mode подключён. Бот может отправлять офферы только в личные чаты, "
            "которые доступны в настройках подключения и где недавно было входящее сообщение."
        )


@router.message(CommandStart())
async def start(message: Message):
    await db.upsert_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2:
        payload = parts[1].strip()
        match = re.fullmatch(r"offer_(accept|decline)_(\d+)", payload)
        if match:
            await process_seller_decision(
                message, match.group(1), int(match.group(2))
            )
            return

    await message.answer(
        "Привет. Здесь можно согласовать предложение по Telegram-подарку "
        "и отслеживать его статус.\n\n"
        "Для начала добавь аккаунт-получатель командой "
        "/addaccount @username Название.",
        reply_markup=main_menu(is_admin(message.from_user.id)),
    )


@router.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "<b>Команды</b>\n"
        "/bg ссылка Stars @продавец — создать оффер\n"
        "/accounts — список аккаунтов-получателей\n"
        "/addaccount @username Название — добавить аккаунт\n"
        "/delaccount ID — удалить аккаунт\n"
        "/admin — очередь модерации\n"
        "/business — статус Secretary Mode\n"
        "/cancel ID — отменить неоплаченную заявку (модератор)\n\n"
        "Для отправки офферов от имени твоего аккаунта подключи Secretary Mode и проверь /business. "
        "Оффер можно отправить только в доступный чат с недавним входящим сообщением."
    )


@router.message(Command("addaccount"))
async def add_account_cmd(message: Message):
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3 or not USERNAME_RE.fullmatch(parts[1]):
        await message.answer("Формат: /addaccount @username Название")
        return
    if not 1 <= len(parts[2].strip()) <= 50:
        await message.answer("Название должно содержать от 1 до 50 символов.")
        return
    await db.upsert_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )
    account_id = await db.add_account(message.from_user.id, parts[1], parts[2])
    await message.answer(
        f"Аккаунт добавлен: #{account_id}. "
        "Это метка получателя; владение аккаунтом бот не проверяет."
    )


@router.message(Command("accounts"))
async def accounts_cmd(message: Message):
    accounts = await db.list_accounts(message.from_user.id)
    if not accounts:
        await message.answer("Список пуст. Добавь аккаунт: /addaccount @username Название")
        return

    lines = ["<b>Аккаунты-получатели</b>"]
    for account in accounts:
        default_mark = " · по умолчанию" if account["is_default"] else ""
        lines.append(
            f"#{account['id']} — {escape(account['label'])} "
            f"(@{escape(account['username'])}){default_mark}"
        )
    await message.answer(
        "\n".join(lines),
        reply_markup=account_picker(accounts, "account:default:"),
    )


@router.message(Command("delaccount"))
async def delete_account_cmd(message: Message):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /delaccount ID")
        return
    ok = await db.delete_account(message.from_user.id, int(parts[1]))
    await message.answer("Аккаунт удалён." if ok else "Аккаунт не найден.")


@router.message(Command("bg"))
async def create_offer_cmd(message: Message):
    parts = (message.text or "").split()
    if (
        len(parts) != 4
        or not GIFT_RE.fullmatch(parts[1])
        or not parts[2].isdigit()
        or not USERNAME_RE.fullmatch(parts[3])
    ):
        await message.answer("Формат: /bg https://t.me/nft/GiftName 1500 @seller")
        return

    stars = int(parts[2])
    if not 1 <= stars <= 100000:
        await message.answer("Сумма должна быть от 1 до 100000 Stars.")
        return

    accounts = await db.list_accounts(message.from_user.id)
    if not accounts:
        await message.answer(
            "Сначала добавь аккаунт-получатель: /addaccount @username Название"
        )
        return

    connection = await db.get_business_connection(message.from_user.id)
    if not connection or not connection["is_enabled"] or not connection["can_reply"]:
        await message.answer("Сначала подключи Secretary Mode и выдай право отвечать. Статус: /business")
        return
    if not settings.bot_public_username:
        await message.answer("Укажи BOT_PUBLIC_USERNAME в .env — он нужен для кнопок принятия и отказа.")
        return

    seller = await db.get_business_chat_by_username(message.from_user.id, parts[3])
    if not seller:
        await message.answer(
            f"Не нашёл доступный чат с {parts[3]}. Открой личный чат с продавцом, "
            "получи от него новое сообщение и проверь, что этот чат разрешён в настройках "
            "Telegram Business. Telegram ограничивает отправку через Business API чатами "
            "с недавней входящей активностью."
        )
        return
    if seller["user_id"] == message.from_user.id:
        await message.answer("Нельзя отправить предложение самому себе.")
        return

    recipient = next(
        (account for account in accounts if account["is_default"]),
        accounts[0],
    )
    offer_id = await db.create_offer(
        message.from_user.id, seller, parts[1], stars, recipient
    )

    if len(accounts) > 1:
        async with db.connect() as conn:
            await conn.execute(
                "UPDATE offers SET status='draft' WHERE id=?",
                (offer_id,),
            )
            await conn.commit()
        await message.answer(
            f"Оффер №{offer_id}: выбери аккаунт, который должен получить подарок.",
            reply_markup=offer_recipient_picker(offer_id, accounts),
        )
        return

    await deliver_offer(message, offer_id, seller["chat_id"], seller["connection_id"])


async def deliver_offer(message: Message, offer_id: int, seller_chat_id: int, connection_id: str):
    offer = await db.get_offer(offer_id)
    try:
        await message.bot.send_message(
            chat_id=seller_chat_id,
            text=offer_text(offer, "Покупатель отправил оффер"),
            reply_markup=seller_decision(offer_id, settings.bot_public_username),
            disable_web_page_preview=True,
            business_connection_id=connection_id,
        )
    except TelegramAPIError as exc:
        logging.exception("Business offer delivery failed for offer %s", offer_id)
        # Keep the offer pending so the owner can correct Business settings and retry.
        await message.answer(
            "Telegram не принял отправку оффера. Заявка оставлена ожидающей, "
            "а не отменена.\n\n"
            f"Точная ошибка Telegram: <code>{escape(str(exc))}</code>\n\n"
            "Проверьте, что Business-подключение включено, у бота есть право "
            "отвечать, а чат продавца доступен этому подключению. "
            "Пришлите точный текст ошибки, если нужна дальнейшая диагностика."
        )
        return

    await message.answer(
        f"Оффер №{offer_id} отправлен продавцу от имени твоего Telegram-аккаунта. "
        f"Получатель: @{escape(offer['recipient_username'])}."
    )


@router.callback_query(F.data.startswith("menu:"))
async def menu_callbacks(callback: CallbackQuery):
    action = callback.data.split(":")[1]
    if action == "accounts":
        accounts = await db.list_accounts(callback.from_user.id)
        if not accounts:
            await callback.message.answer(
                "Добавь аккаунт командой /addaccount @username Название"
            )
        else:
            await callback.message.answer(
                "Выбери аккаунт по умолчанию:",
                reply_markup=account_picker(accounts, "account:default:"),
            )
    elif action == "offers":
        offers = await db.list_user_offers(callback.from_user.id)
        if not offers:
            await callback.message.answer("Заявок пока нет.")
        else:
            await callback.message.answer(
                "\n".join(
                    f"№{offer['id']} · {offer['stars']} Stars · статус: {offer['status']}"
                    for offer in offers
                )
            )
    elif action == "create":
        await callback.message.answer(
            "Отправь команду: /bg https://t.me/nft/GiftName 1500 @seller"
        )
    await callback.answer()


@router.callback_query(F.data.startswith("account:default:"))
async def account_default(callback: CallbackQuery):
    account_id = int(callback.data.rsplit(":", 1)[1])
    ok = await db.set_default_account(callback.from_user.id, account_id)
    await callback.answer(
        "Аккаунт выбран." if ok else "Аккаунт не найден.",
        show_alert=not ok,
    )
    if ok:
        await callback.message.edit_text("Аккаунт по умолчанию обновлён.")


@router.callback_query(F.data.startswith("offerrecipient:"))
async def choose_offer_recipient(callback: CallbackQuery):
    _, raw_offer_id, raw_account_id = callback.data.split(":")
    offer_id = int(raw_offer_id)
    account_id = int(raw_account_id)
    offer = await db.get_offer(offer_id)
    if not offer or offer["buyer_id"] != callback.from_user.id:
        await callback.answer("Это не ваша заявка.", show_alert=True)
        return

    ok = await db.set_offer_recipient(
        offer_id,
        callback.from_user.id,
        account_id,
    )
    if not ok:
        await callback.answer(
            "Заявка уже обработана или аккаунт не найден.",
            show_alert=True,
        )
        return

    await callback.answer("Получатель выбран.")
    await callback.message.edit_text(
        f"Получатель выбран для оффера №{offer_id}. Отправляю продавцу…"
    )
    await deliver_offer(callback.message, offer_id, offer["seller_chat_id"], offer["business_connection_id"])


async def process_seller_decision(message: Message, action: str, offer_id: int):
    offer = await db.get_offer(offer_id)
    if not offer or offer["seller_user_id"] != message.from_user.id:
        await message.answer("Это предложение адресовано не вам.")
        return

    if action == "accept":
        ok = await db.change_status(
            offer_id, message.from_user.id, ("pending",), "accepted", "seller_accepted"
        )
    elif action == "decline":
        ok = await db.change_status(
            offer_id, message.from_user.id, ("pending",), "declined", "seller_declined"
        )
    else:
        await message.answer("Неизвестное действие.")
        return

    if not ok:
        await message.answer("Предложение уже обработано.")
        return

    updated_offer = await db.get_offer(offer_id)
    if action == "accept":
        await message.answer(
            (
                f"<b>Оффер №{offer_id} принят</b>\n\n"
                f"Подарок: <a href=\"{updated_offer['gift_url']}\">открыть в Telegram</a>\n"
                f"Получатель: <b>{escape(updated_offer['recipient_label'])}</b> "
                f"(@{escape(updated_offer['recipient_username'])})\n\n"
                "<b>Как передать подарок</b>\n"
                "1. Нажмите «Открыть подарок в Telegram».\n"
                "2. На странице подарка откройте меню (⋯).\n"
                "3. Выберите «Передать» или «Передать другому».\n"
                "4. Выберите получателя: <b>"
                f"@{escape(updated_offer['recipient_username'])}</b>.\n"
                "5. Проверьте получателя и подтвердите передачу в самом Telegram.\n\n"
                "Если пункта передачи нет, подарок пока нельзя передать: проверьте ограничения и условия Telegram."
            ),
            reply_markup=transfer_keyboard(updated_offer["gift_url"]),
            disable_web_page_preview=True,
        )
    else:
        await message.answer(f"Вы отказались от оффера №{offer_id}.")

    try:
        await message.bot.send_message(
            updated_offer["buyer_id"],
            f"Продавец обновил статус оффера №{offer_id}: {updated_offer['status']}.",
        )
    except TelegramBadRequest:
        pass

    for admin_id in settings.admins:
        try:
            await message.bot.send_message(
                admin_id,
                offer_text(
                    updated_offer,
                    f"Оффер №{offer_id}: {updated_offer['status']}",
                ),
                reply_markup=admin_actions(offer_id, updated_offer["status"]),
                disable_web_page_preview=True,
            )
        except TelegramBadRequest:
            pass


@router.message(Command("admin"))
async def admin_cmd(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Доступ запрещён.")
        return
    await show_admin_queue(message)


async def show_admin_queue(message: Message):
    accepted = await db.list_offers("accepted", 20)
    received = await db.list_offers("received", 20)
    offers = list(accepted) + list(received)
    if not offers:
        await message.answer("Очередь пуста.")
        return

    for offer in offers:
        await message.answer(
            offer_text(offer, f"Модерация · статус {offer['status']}"),
            reply_markup=admin_actions(offer["id"], offer["status"]),
            disable_web_page_preview=True,
        )


@router.callback_query(F.data == "admin:queue")
async def admin_queue_callback(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Доступ запрещён.", show_alert=True)
        return
    await show_admin_queue(callback.message)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:"))
async def admin_action_callback(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Доступ запрещён.", show_alert=True)
        return

    _, action, raw_id = callback.data.split(":")
    offer_id = int(raw_id)
    if action == "received":
        ok = await db.change_status(
            offer_id,
            callback.from_user.id,
            ("accepted",),
            "received",
            "moderator_verified_receipt",
        )
        result = (
            "Получение отмечено. Перед выплатой ещё раз проверьте детали вручную."
        )
    elif action == "paid":
        ok = await db.change_status(
            offer_id,
            callback.from_user.id,
            ("received",),
            "paid",
            "moderator_marked_manual_payout",
        )
        result = (
            "Выплата отмечена как выполненная. "
            "Убедитесь, что Stars действительно отправлены."
        )
    else:
        await callback.answer("Неизвестное действие.", show_alert=True)
        return

    await callback.answer(
        result if ok else "Статус уже изменён или действие недоступно.",
        show_alert=True,
    )
    if not ok:
        return

    offer = await db.get_offer(offer_id)
    await callback.message.edit_reply_markup(
        reply_markup=admin_actions(offer_id, offer["status"])
    )
    for user_id in (offer["buyer_id"], offer["seller_id"]):
        if not user_id:
            continue
        try:
            await callback.bot.send_message(
                user_id,
                f"Оффер №{offer_id}: статус обновлён — {offer['status']}.",
            )
        except TelegramBadRequest:
            pass


async def moderator_status_command(message: Message, target: str):
    if not is_admin(message.from_user.id):
        await message.answer("Доступ запрещён.")
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Укажи ID заявки.")
        return

    offer_id = int(parts[1])
    if target == "received":
        ok = await db.change_status(
            offer_id,
            message.from_user.id,
            ("accepted",),
            "received",
            "moderator_verified_receipt",
        )
    else:
        ok = await db.change_status(
            offer_id,
            message.from_user.id,
            ("received",),
            "paid",
            "moderator_marked_manual_payout",
        )
    await message.answer(
        "Статус обновлён."
        if ok
        else "Заявка не найдена или имеет неподходящий статус."
    )


@router.message(Command("received"))
async def received_cmd(message: Message):
    await moderator_status_command(message, "received")


@router.message(Command("paid"))
async def paid_cmd(message: Message):
    await moderator_status_command(message, "paid")


@router.message(Command("done"))
async def done_cmd(message: Message):
    await moderator_status_command(message, "paid")


@router.message(Command("cancel"))
async def cancel_cmd(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Доступ запрещён.")
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /cancel ID")
        return

    offer_id = int(parts[1])
    ok = await db.change_status(
        offer_id,
        message.from_user.id,
        ("pending", "accepted", "received"),
        "cancelled",
        "moderator_cancelled",
    )
    await message.answer(
        "Заявка отменена."
        if ok
        else "Заявка не найдена или уже завершена."
    )
