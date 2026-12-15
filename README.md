# GiftOffersBot

Telegram bot for coordinating gift offers through Telegram Business (Secretary Mode).

## What it does
- Buyers register in the bot and save recipient-account labels.
- Buyers connect the bot to their Telegram Business account using Telegram settings.
- The bot records incoming private chats that are visible through the buyer's Business connection.
- /bg gift-link stars @seller sends the offer on behalf of the buyer's connected Telegram account, with Accept / Decline buttons.
- The offer contains Accept / Decline URL buttons. Tapping one opens the bot chat with a one-time-style offer action link; the seller must start the bot if they have not used it before. The bot checks the Telegram user ID against the intended seller before changing the status.
- After acceptance, the seller receives a confirmation in the bot chat with a button opening the gift page in Telegram.
- Moderators can verify receipt and manually record a Stars payout.

## Telegram Business requirements and limits
1. Enable Business Mode for the bot in @BotFather.
2. In Telegram, open Settings → Telegram Business → Chatbots and connect this bot.
3. Grant permission to reply and include the seller's private chat in the allowed chats.
4. The bot can send only to a chat it has actually observed through that Business connection. Telegram restricts replies to eligible private chats with recent incoming activity (24 hours).
5. The seller does not need to start this bot before receiving the offer. When tapping Accept or Decline for the first time, Telegram opens the bot chat and the seller must press Start to submit the deep-link action. The seller must also have an existing private chat with the buyer's connected account, available to the Business bot.
6. Run /business in the bot chat to check the latest connection and reply permission.

The bot uses the official Telegram Business Bot API for sending messages on behalf of the connected account. The accept/decline buttons use Telegram deep links because Bot API does not expose the separate MTProto business callback update as a normal Bot API callback query. Tapping a button opens the bot chat to process the action. The project does not collect login codes, passwords, session files, or device data. Connecting or disconnecting the bot is controlled by the account owner in Telegram.

## Gift transfer and Stars
The offer is a custom message, not Telegram's native Gift Purchase Offer. Accepting it does not transfer a gift or pay Stars automatically. The seller opens the gift in Telegram and completes any supported transfer manually. A moderator must independently verify receipt and record any Stars payout. The recipient username is a user-provided destination label, not proof of account ownership.

## Run locally
1. Create a bot with BotFather and copy its token.
2. Enable Business Mode for the bot in @BotFather.
3. Copy .env.example to .env.
4. Set BOT_TOKEN, BOT_PUBLIC_USERNAME (without @), and comma-separated numeric ADMIN_IDS.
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