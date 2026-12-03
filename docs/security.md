# Security design

## Webhooks

Webhook signatures are verified in constant time. Requests older than five minutes are refused, and each event id is processed once. Deliveries with the `webhook-id` header are signed and deduplicated by that id. Older deliveries with `x-webhook-*` headers are signed with `x-webhook-id`, which is the same on every delivery, so they are deduplicated by `x-webhook-event-id` and refused when it is missing. The two header sets are never mixed.

## Admin access

The dashboard and every admin API sit behind a sign-in page when `ADMIN_PASSWORD` is set. A correct password sets an `HttpOnly` session cookie with `SameSite=Lax` that is valid for 12 hours. Five failed attempts within five minutes from one address are refused.

## Tracking page

The tracking page only returns the order that belongs to a long random token. It never lists other orders and never shows a phone number.

## Input and output

Everything a user types is escaped in the browser, and the app never builds HTML from user data. Phone numbers, names and carriers are validated before anything is sent, and one address can create a limited number of orders per hour.

## Secrets and dependencies

Secrets come only from environment variables. `.env` and the database are in `.gitignore`, and the `webhook` command writes the signing secret to `.env` with owner-only permissions. Dependabot, `pip-audit`, CodeQL and GitHub secret scanning watch the repository, and [SECURITY.md](../SECURITY.md) explains how to report a vulnerability.
