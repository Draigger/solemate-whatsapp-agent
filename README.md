# SoleMate

A WhatsApp sales and support assistant for a shoe shop. It recommends shoes that are in stock, takes orders and tracks deliveries.

![SoleMate taking an order in the chat simulator](docs/screenshot.png)

StrideNest, its catalogue, orders and customers are made up. Replace `data/catalog.csv` and `data/orders.csv` with your own.

## What it does

- Asks one question at a time, then suggests in-stock shoes that fit.
- Tracks orders, and passes exchanges, refunds and hard questions to a team list.
- Includes a chat simulator, so you can try it without a WhatsApp account.

## Rules the AI cannot break

These are enforced in code, not just written in the prompt:

- **Payment link:** sent only when a clear "yes" directly follows an order summary built from the catalogue.
- **Prices:** a reply is blocked if it has a rupee amount that no lookup returned and the customer did not mention.
- **Stock:** an order for an unavailable size or colour is refused.
- **Refunds:** a reply that promises a refund, replacement or exchange in common wording is blocked. The team decides.
- **Privacy:** name, city, tracking number and payment status are shared only with the phone number on the order. Anyone with an order ID can see its product, courier, status and delivery date.

The AI can still word things badly or pair a real price with the wrong shoe in conversation. The order summary always shows the correct one.

## Run it

Needs Python 3.12 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS or Linux
pip install -r requirements.txt
uvicorn app.main:app --port 8103
```

Open http://127.0.0.1:8103. With no setup it runs in demo mode with keyword replies.

## Connect a free AI model

Copy `.env.example` to `.env`, then choose one:

- **Groq (fast, online):** create a free key at https://console.groq.com/keys and set `GROQ_API_KEY`. Free use has request limits. Customer messages are sent to Groq.
- **Ollama (private, offline):** install [Ollama](https://ollama.com), then run `ollama pull qwen3.5:4b`.

## Connect WhatsApp (optional)

1. Create an app at https://developers.facebook.com/apps and add WhatsApp. Meta gives you a test number.
2. Fill in the `WHATSAPP_` values in `.env` and restart.
3. Give the app a public HTTPS address. A free Cloudflare tunnel works: `cloudflared tunnel --url http://localhost:8103`
4. In Meta's webhook settings, enter `https://<your address>/webhook` and your verify token, then subscribe to `messages`.

Only `/webhook` answers on the public address. The simulator and team list stay on your computer.

**Cost:** Meta includes 1,000 service messages per number each month and charges after that. The app stops at 950 unless you change `WHATSAPP_MONTHLY_LIMIT`. The count covers this app only.

**Payments:** the app shares your link but cannot see payments. A person must confirm each one.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```
