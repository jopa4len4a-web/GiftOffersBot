import logging
import re
from html import escape

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from telethon import TelegramClient, events, functions, types, utils

from app import db
from app.config import settings
from app.keyboards import admin_actions


log = logging.getLogger(__name__)
CALLBACK_RE = re.compile(rb"^offer:([ad]):(\d+)$")


def accepted_text(offer) -> str:
    return (
        f"Предложение №{offer['id']} принято.\n\n"
        f"Подарок: {offer['gift_url']}\n"
        f"Получатель: @{offer['recipient_username']} "
        f"({offer['recipient_label']})\n\n"
        "Дальше продавец должен открыть подарок в Telegram и проверить, "
        "доступна ли для него передача. Само нажатие кнопки не передаёт подарок "
        "и не списывает Stars."
    )


def declined_text(offer) -> str:
    return (
        f"Предложение №{offer['id']} отклонено продавцом.\n"
        "Дальнейшие действия по этой заявке не выполняются."
    )


class BusinessCallbackService:
    def __init__(self, client: TelegramClient, bot):
        self.client = client
        self.bot = bot
        self._dc_cache: dict[str, int] = {}

    async def start(self) -> None:
        self.client.add_event_handler(self.handle_update, events.Raw)

    async def _edit_business_message(
        self,
        update: types.UpdateBusinessBotCallbackQuery,
        offer,
        action: str,
    ) -> None:
        if action == "a":
            text = accepted_text(offer)
            markup = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="Открыть подарок в Telegram",
                            url=offer["gift_url"],
                        )
                    ]
                ]
            )
        else:
            text = declined_text(offer)
            markup = None

        # Use the Bot API Business edit method for the URL keyboard.
        # This avoids relying on Telethon's generated KeyboardButtonUrl TL type.
        await self.bot.edit_message_text(
            chat_id=offer["seller_chat_id"],
            message_id=update.message.id,
            business_connection_id=update.connection_id,
            text=text,
            reply_markup=markup,
            disable_web_page_preview=True,
        )

    async def _answer(self, query_id: int, message: str, alert: bool = False) -> None:
        await self.client(
            functions.messages.SetBotCallbackAnswerRequest(
                query_id=query_id,
                message=message,
                alert=alert,
                cache_time=0,
            )
        )

    async def handle_update(self, update) -> None:
        if not isinstance(update, types.UpdateBusinessBotCallbackQuery):
            return

        match = CALLBACK_RE.fullmatch(update.data or b"")
        if not match:
            await self._answer(update.query_id, "Неизвестная кнопка.", alert=True)
            return

        action = match.group(1).decode("ascii")
        offer_id = int(match.group(2))
        offer = await db.get_offer(offer_id)

        if not offer:
            await self._answer(update.query_id, "Предложение не найдено.", alert=True)
            return

        peer_id = utils.get_peer_id(update.message.peer_id)
        if (
            update.user_id != offer["seller_user_id"]
            or update.connection_id != offer["business_connection_id"]
            or update.message.id != offer["seller_message_id"]
            or peer_id != offer["seller_chat_id"]
        ):
            await self._answer(update.query_id, "Эта кнопка не предназначена вам.", alert=True)
            return

        target = "accepted" if action == "a" else "declined"
        event = "seller_accepted" if action == "a" else "seller_declined"
        changed = False

        if offer["status"] == "pending":
            changed = await db.change_status(
                offer_id,
                update.user_id,
                ("pending",),
                target,
                event,
            )
            offer = await db.get_offer(offer_id)
        elif offer["status"] != target:
            await self._answer(update.query_id, "Предложение уже обработано.", alert=True)
            return

        if not offer or offer["status"] != target:
            await self._answer(update.query_id, "Не удалось обновить статус.", alert=True)
            return

        await self._answer(
            update.query_id,
            "Принято. Обновляю сообщение." if action == "a" else "Отказ записан.",
        )

        try:
            await self._edit_business_message(update, offer, action)
        except Exception:
            log.exception("Could not edit Business offer message %s", offer_id)

        if changed:
            for admin_id in settings.admins:
                try:
                    await self.bot.send_message(
                        admin_id,
                        (
                            f"<b>Оффер №{offer_id}: {escape(target)}</b>\n\n"
                            f"Stars: <b>{offer['stars']}</b>\n"
                            f"Продавец: <code>{offer['seller_user_id']}</code>"
                        ),
                        reply_markup=admin_actions(offer_id, target),
                        disable_web_page_preview=True,
                    )
                except Exception:
                    log.exception("Could not notify moderator %s about offer %s", admin_id, offer_id)
