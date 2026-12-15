# GiftOffersBot

Telegram bot for coordinating gift offers through Telegram Business (Secretary Mode).

## What it does
- Buyers register in the bot and save recipient-account labels.
- Buyers connect the bot to their Telegram Business account using Telegram settings.
- The bot records incoming private chats that are visible through the buyer's Business connection.
- /bg gift-link stars @seller sends the offer on behalf of the buyer's connected Telegram account, with Accept / Decline buttons.
- The offer contains green Accept and red Decline callback buttons in the seller's existing private chat.
- Tapping a button is handled through MTProto. The same Business message is edited in place for both sides; no bot-chat deep link is opened and no separate seller confirmation is sent to the bot chat.
- After acceptance, the edited message contains the recipient details and a button opening the gift page in Telegram.
- Moderators can verify receipt and manually record a Stars payout.

## Button appearance
Inline button colors use Telegram's official `style` field: blue (`primary`) for navigation, green (`success`) for acceptance/confirmation, and red (`danger`) for refusal. This requires aiogram 3.25 or newer and a Telegram client that supports button styles. The color is selected by Telegram and may be adapted to the user's theme.

## Telegram Business requirements and limits
1. Enable Business Mode for the bot in @BotFather.
2. In Telegram, open Settings → Telegram Business → Chatbots and connect this bot.
3. Grant permission to reply and include the seller's private chat in the allowed chats.
4. The bot can send only to a chat it has actually observed through that Business connection. Telegram restricts replies to eligible private chats with recent incoming activity (24 hours).
5. The seller does not need to start this bot or open its private chat. Accept and Decline are callback buttons attached to the Business message itself. The seller must have an existing private chat with the buyer's connected account, available to the Business bot.
6. Run /business in the bot chat to check the latest connection and reply permission.

The bot uses the official Telegram Business Bot API to send offers and a separate Telethon MTProto bot session to receive `updateBusinessBotCallbackQuery`. On acceptance or refusal, the code checks the seller's Telegram user ID, Business connection ID, chat ID, and original message ID before changing the offer state. It then edits the original Business message using `invokeWithBusinessConnection` on the Business connection's required data center. The callback query is acknowledged through `messages.setBotCallbackAnswer`. Bot API polling alone cannot receive this update.\n\nMTProto setup requires the application's `API_ID` and `API_HASH` from Telegram's developer portal, in addition to the existing `BOT_TOKEN`. Telethon logs in with the bot token and stores a bot-only session under the configured data directory; it does not require a user's personal session, login code, password, or 2FA. Keep all credentials private and never paste them into chat or commit them. Telegram may still display via-business-bot attribution, so the bot's involvement cannot be guaranteed to be invisible.

## Gift transfer and Stars
The offer is a custom message, not Telegram's native Gift Purchase Offer. Accepting it does not transfer a gift or pay Stars automatically and cannot force Telegram to open its internal transfer-confirmation screen. The edited message provides a button to open the gift page; the seller must complete any supported transfer manually in Telegram. A moderator must independently verify receipt and record any Stars payout. The recipient username is a user-provided destination label, not proof of account ownership.

## Run locally
1. Create a bot with BotFather and copy its token.
2. Enable Business Mode for the bot in @BotFather.
3. Copy .env.example to .env.
4. Set BOT_TOKEN, API_ID, API_HASH, and comma-separated numeric ADMIN_IDS. BOT_PUBLIC_USERNAME is no longer needed for seller decisions.
5. Install dependencies: pip install -r requirements.txt.
6. Start: python -m app.

## Docker
    cp .env.example .env
    # edit .env
    docker compose up --build -d
    docker compose logs -f

## User commands
- /start — register and open menu.
- /business — check Secretary Mode connection.
- /bg gift-link stars @seller — create an offer.
- /accounts — list recipient accounts.
- /addaccount @username Name — add a recipient label.
- /delaccount ID — remove a recipient label.
- /help — help.

The first saved recipient account becomes the default. Choose a different account from the inline menu before creating an offer.

## Moderator commands
- /admin — open the moderation queue.
- /done ID — mark an offer completed after independently verifying receipt and payout.
- /cancel ID — cancel an unpaid offer.
- /received ID — record verified gift receipt.
- /paid ID — record manually completed Stars payout.

Set ADMIN_IDS to numeric Telegram user IDs. Never commit .env or bot tokens.

## State flow
pending → accepted → received → paid. A seller can decline a pending offer. Moderators can cancel an unpaid offer with /cancel ID. Draft offers require the buyer to choose a recipient before delivery. All state changes are recorded with timestamps.

## Production checklist
- Use a private repository if operational details should not be public.
- Keep the bot token only in environment variables / hosting secrets.
- Back up the SQLite database.
- Restrict admin IDs and periodically review them.
- Add a documented dispute process before handling real-value trades.