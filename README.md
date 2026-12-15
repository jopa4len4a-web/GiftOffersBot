# GiftOffersBot

Telegram bot for transparent gift-offer coordination with manual moderation.

## What it does
- Registers users who start the bot.
- Accepts offers in the format `/bg https://t.me/nft/SomeGift 1500 @seller`.
- Lets a buyer maintain recipient-account labels and choose a recipient for each offer.
- Sends the seller a custom bot offer with Accept / Decline buttons **only if the seller has previously started this bot**. After acceptance, the bot shows a transfer step with a button opening the gift page in Telegram.
- Tracks offer states and provides a moderator queue.
- Requires a moderator to confirm receipt and separately mark a Stars payout as completed.

## Important Telegram limitations
The Bot API cannot initiate a private conversation with a user who has not started the bot, cannot sign in as a user's personal account, and does not provide a general-purpose way for this bot to transfer a collectible gift between arbitrary user accounts. This project therefore does not automate account login, gift transfers, or Stars payouts. The bot coordinates the agreement; users perform any supported Telegram actions themselves, and moderators record verified outcomes.

The recipient username is a user-provided destination label, not proof of account ownership. Verify all details independently before marking receipt or payout.

## Run locally
1. Create a bot with BotFather and copy its token.
2. Copy `.env.example` to `.env`.
3. Set `BOT_TOKEN` and comma-separated numeric `ADMIN_IDS`.
4. Install dependencies: `pip install -r requirements.txt`.
5. Start: `python -m app`.

## Docker
```bash
cp .env.example .env
# edit .env
docker compose up --build -d
docker compose logs -f
```

## User commands
- `/start` — register and open menu.
- `/bg <gift-link> <stars> @seller` — create an offer.
- `/accounts` — list recipient accounts.
- `/addaccount @username Name` — add a recipient label.
- `/delaccount ID` — remove a recipient label.
- `/help` — help.

The first saved recipient account becomes the default. Choose a different account from the inline menu before creating an offer.

## Moderator commands
- `/admin` — open the moderation queue.
- `/done ID` — mark an offer completed after independently verifying receipt and payout.\n- `/cancel ID` — cancel an unpaid offer.
- `/received ID` — record verified gift receipt.
- `/paid ID` — record manually completed Stars payout.

Set `ADMIN_IDS` to numeric Telegram user IDs. Never commit `.env` or bot tokens.

## State flow
`pending → accepted → received → paid` (acceptance opens a Telegram gift-page link for the seller; receipt and payout remain manually verified)
Seller can decline a pending offer. Moderators can cancel an unpaid offer with `/cancel ID`. Draft offers require the buyer to choose a recipient before delivery. All state changes are recorded with timestamps.

## Production checklist
- Use a private repository if configuration or operational details should not be public.
- Keep the bot token only in environment variables / hosting secrets.
- Back up the SQLite database.
- Restrict admin IDs and periodically review them.
- Use HTTPS and a managed persistent volume if you later add a web dashboard.
- Add a documented dispute process before handling real-value trades.
