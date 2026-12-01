# Why a text may not send, and the compliance you need to apply for

An order always saves. A text only reaches a phone when your Sent account is allowed to send to that country, and many countries make you register before they allow business texts. This is the usual reason an update shows "failed" or "blocked" while the app itself is fine. This page explains each cause, which registration fixes it and how to apply.

## The short version

| What you see | Why it happens | What to apply for |
| --- | --- | --- |
| Only your own number receives texts, others are `blocked` with `BUSINESS_035` | The Sent account is not onboarded yet. | Finish identity and business verification (KYC) in the Sent dashboard. |
| A text to a country fails with `DELIVERY_003` | The account has no sender set up for that country. | Add a sender for the country. Some countries need a registration or documents first. |
| Texts to US phones fail with `DELIVERY_003` | US carriers only accept business texts from registered numbers. | Register for 10DLC, the US business texting registration. |
| An update never moves to another channel | The account has only SMS, so there is nothing to fall back to. | Connect WhatsApp or RCS in the Sent dashboard. Fallback needs SMS plus one of them. |
| A customer replies and nothing happens | These updates are one way. Replies are not handled. | Reply handling is a separate feature. STOP and HELP are answered by Sent. |
| Texts stop with a balance error | The account is out of credit. | Add credit in Billing. |

## Compliance checklist

Work down this list once, in this order.

1. **Onboarding (KYC).** In the Sent dashboard, complete the verification flow and add a payment method. Check the result with the status tool in the last section. It must read `ONBOARDED`. Until then Sent only lets the account text its verified number.
2. **A sender for each country you text.** In **Channels**, add the country. Sender names (alphanumeric senders) are the simplest, they need 3 to 11 letters and they send only. Some countries need documents uploaded in the dashboard. A few countries accept a sender name through the API with no documents, and Sent's `compliance.setup_plan` tool tells you which.
3. **US registration (10DLC).** Needed before any text reaches a US phone. See the United States section.
4. **A second channel for fallback.** Connect WhatsApp (Meta login under **Channels**) or RCS. With SMS only, every update goes out on SMS and a failure ends there.
5. **Templates.** Run `python -m order_updates.cli templates` to create the five templates that put the tracking link in each text. Until Sent approves one, its status uses Sent's standard order template, which is approved on every account and has no link. The same command shows which template each status uses.
6. **A webhook.** Run `python -m order_updates.cli webhook https://your-address` so that routing steps and delivery updates reach the app. Without it the app polls Sent every few seconds.

## Error codes

When a text fails, the dashboard shows Sent's code and a hint under the update.

| Code | What Sent says | Cause | Fix |
| --- | --- | --- | --- |
| `BUSINESS_035` | Until the account is onboarded, messages can only be sent to its verified phone number. | The account has not finished onboarding. | Finish KYC, wait for `ONBOARDED`, or ask Sent support. Test with the verified number meanwhile. |
| `DELIVERY_003` | The account has no sender set up for this destination on this channel. | No sender covers the country, or the country needs a registered sender. | Add the market for the country in **Channels** or with `POST /v3/channels/sms`. For the United States, complete 10DLC. |
| `BUSINESS_029` | A number the text was pinned to is not an active sender. | The chosen number is not active on the account. | Wait until the number shows `ACTIVE` under **Channels**. |

For any other code, search the [Sent error catalog](https://docs.sent.dm/reference/api/error-catalog).

## Adding a country

A sender is added per country, in the dashboard under **Channels** or with `client.channels.sms.create({ country, number_type, sender_value })`. Sender names send only. A real number can also receive replies.

| Country group | What to expect |
| --- | --- |
| Many countries in Europe, the Middle East, Africa and Latin America, plus Japan, South Korea and Hong Kong | A sender name was added through the API without documents. These send only. |
| Countries such as the United Kingdom, Australia, Singapore, France and Italy | Documents must be uploaded in the Sent dashboard. The API refuses them. |
| United States | A plain local number is not enough. Register for 10DLC. |

A number from one country cannot send to another country. A US number sending to a phone elsewhere fails with `DELIVERY_003`, so each country you serve needs its own sender.

## United States: why it is rejected, and how to fix it

A text to a US phone fails with `DELIVERY_003` ("the account has no sender set up for this destination on this channel") until your account has a registered US sender. US carriers only accept business texts from numbers registered with The Campaign Registry. This is called 10DLC. A plain local US number cannot send to US phones, so the app does not count a US or Canada local number as able to send.

### Register in the Sent dashboard

1. Open **Compliance** in the sidebar and select **Apply** on the US 10DLC notice, or go straight to https://app.sent.dm/dashboard/brand-registration.
2. Fill in the form. The sections below say what to enter.
3. Sent's compliance team reviews it and gives feedback, then submits it to the registry. Most registrations are approved within 1 to 3 business days. Support at support@sent.dm usually answers within one business day.
4. When it is approved, open **Channels**, then the SMS tab, and check that the United States shows `ACTIVE`. New texts to US phones then deliver, and nothing in the app changes.

Fees: the registry's pass-through fees are waived for the first 12 months (low-volume mixed is $1.50 a month and standard is $10 a month afterwards). Sent charges its own campaign fee as well. The dashboard shows the exact amount before you confirm.

### What to enter

| Field | What to enter for this app |
| --- | --- |
| Brand name | The name customers know, for example `Maple Street Goods`. Do not use a legal entity suffix if your website and receipts do not. |
| Business details | Legal business name, business type, tax ID (EIN), address, website, and a contact name, email and phone. These come from your KYC form. |
| Campaign type | Delivery notifications. For a small shop pick low-volume mixed, which allows up to 2,000 messages a day. |
| Campaign description | One or two sentences: `Maple Street Goods sends order confirmations and shipping and delivery updates to customers who place an order on its website.` |
| Opt-in method | Web form. Give the address of your checkout page, where the customer ticks the consent box next to their mobile number. |
| Privacy and terms | Links to your privacy policy and terms of service. Show them next to the consent box at checkout. |

Sent's guide says a web form is rejected when any of these is missing before the customer submits: the program name, the message frequency, "Msg and data rates may apply", how to opt out, links to the privacy policy and terms, an explicit consent box that is not pre-checked. This repo is the operator side, so the consent box belongs on your checkout page. Use wording like: `I agree to receive order and delivery text messages from Maple Street Goods at this number. Up to five texts per order. Msg and data rates may apply. Reply STOP to opt out or HELP for help.` Add your privacy and terms links before you submit.

### Autoresponses and sample messages

Every campaign needs three documented autoresponses. Replace the brand name with yours.

| Autoresponse | Text |
| --- | --- |
| Opt-in confirmation | `Maple Street Goods: Welcome! Reply HELP for help. Message frequency varies. Msg and data rates may apply. Reply STOP to opt out.` |
| Opt-out confirmation | `Maple Street Goods: You have been unsubscribed and will not receive more messages.` |
| Help response | `Maple Street Goods: For help, email help@yourdomain.com or call 555 0100.` |

Delivery notifications need at least one sample message with the brand name. Use texts like the ones the app sends:

- `Maple Street Goods: Hi Emily, your order MS-10042 has been shipped and is on the way.`
- `Maple Street Goods: Your order MS-10042 is out for delivery and is expected to arrive by Nov 28, 2026.`

The `STOP`, `START` and `HELP` keywords are answered by Sent. You can only send what your registered use case covers, so do not use this number for marketing.

### If it is rejected

Sent's compliance team tells you what to correct and how to resubmit. The most common cause is the opt-in form, so check that every element listed above is visible on your checkout page.

## Channel fallback

Each update is sent without a channel, which tells Sent to pick one per customer. Sent tries WhatsApp where the customer has it and your account has it connected, and it reroutes when a route fails, up to three routes. The app records every routing step from the webhooks and shows the final route under each update.

- A pinned channel (the SMS only, WhatsApp only and RCS only choices on an order) never falls back. If that channel fails, the update fails.
- With only SMS on the account there is nothing to reroute to. The readiness card on the dashboard says so.
- WhatsApp rejects some messages because Sent's own sending number hit Meta's limit. Sent reroutes those to SMS when an SMS route exists. Each reroute is charged as one attempt.
- Sandbox responses are sample data, so reading a sandbox message back returns 404 and the app has no routing steps to show.

## Test in this order

1. Run with `SENT_SANDBOX=true`. Sent validates every request and sends nothing, so you can try numbers from any country.
2. Switch sandbox off and create an order for your verified number. Check that the confirmation arrives and the dashboard shows `delivered`.
3. Create an order for a number in a country where you added a sender. Check the update for a code if it fails.
4. With WhatsApp connected, create an order for a phone that has WhatsApp, then one for a phone that does not. Check that the second one reroutes to SMS in the route log.

## Look at the account from the command line

The Sent MCP server accepts your API key and answers the questions above without opening the dashboard:

```bash
curl -s https://mcp.sent.dm/mcp -H 'content-type: application/json' -H 'accept: application/json, text/event-stream' -H "x-api-key: $SENT_DM_API_KEY" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"onboarding.status","arguments":{}}}'
```

Use `numbers.list` for your senders, `balance.get` for credit and `compliance.setup_plan` with a country and a sender type for the steps a country needs.
