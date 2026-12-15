import logging
import re
from html import escape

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

    async def _connection_dc(self, connection_id: str) -> int:
        cached = self._dc_cache.get(connection_id)
        if cached:
            return cached

        result = await self.client(
            functions.account.GetBotBusinessConnectionRequest(
                connection_id=connection_id
            )
        )
        connection = None
        for update in getattr(result, "updates", []):
            if isinstance(update, types.UpdateBotBusinessConnect):
                connection = update.connection
                break

        if not connection or not getattr(connection, "dc_id", None):
            raise RuntimeError(
                f"Telegram did not return a DC for Business connection {connection_id}"
            )

        self._dc_cache[connection_id] = connection.dc_id
        return connection.dc_id

    async def _edit_business_message(
        self,
        update: types.UpdateBusinessBotCallbackQuery,
        offer,
        action: str,
    ) -> None:
        connection_id = update.connection_id
        dc_id = await self._connection_dc(connection_id)
        peer = await self.client.get_input_entity(update.message.peer_id)

        markup = None
        if action == "a":
            text = accepted_text(offer)
            # Some deployed Telethon builds do not expose this TL constructor.
            # Keep the offer update reliable and leave the gift URL clickable
            # in the message body when an inline URL button cannot be built.
            url_button_type = getattr(types, "KeyboardButtonUrl", None)
            if url_button_type is not None:
                markup = types.ReplyInlineMarkup(
                    rows=[
                        types.KeyboardButtonRow(
                            buttons=[
                                url_button_type(
                                    text="Открыть подарок в Telegram",
                                    url=offer["gift_url"],
                                )
                            ]
                        )
                    ]
                )
            else:
                text += f"\n\nОткрыть подарок в Telegram: {offer['gift_url']}"
                log.warning(
                    "Telethon has no KeyboardButtonUrl constructor; "
                    "using a clickable gift URL in the message text for offer %s",
                    offer["id"],
                )
        else:
            text = declined_text(offer)

        request = functions.messages.EditMessageRequest(
            peer=peer,
            id=update.message.id,
            message=text,
            no_webpage=True,
            reply_markup=markup,
        )
        wrapped = functions.InvokeWithBusinessConnectionRequest(
            connection_id=connection_id,
            query=request,
        )

        # ExportAuthorizationRequest rejects exporting to the DC the client
        # is already connected to. Reuse the primary sender in that case.
        current_dc_id = getattr(self.client.session, "dc_id", None)
        borrowed_sender = dc_id != current_dc_id
        sender = (
            await self.client._borrow_exported_sender(dc_id)
            if borrowed_sender
            else self.client._sender
        )
        try:
            await self.client._call(sender, wrapped)
        finally:
            if borrowed_sender:
                await self.client._return_exported_sender(sender)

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
