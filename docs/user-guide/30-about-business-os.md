# 30. About Business OS

*User guide, chapter 30 · Last updated 3 December 2026*

**Who this is for:** anyone who wants a short picture of the whole system.

## 30.1 What it is

Anish1989 Business OS runs many small businesses from one system. Each business has its own web address (for example `test-farmconnect.localhost` on a laptop, or its own domain), its own private data and only the modules it needs.

| Module | What it is for | Chapters |
|---|---|---|
| Core | Login with two-step verification, roles, audit log, licences, secret vault, backups, this guide | 1, 2, 4, 11, 12, 14 |
| Products, orders and stock | Products and prices, stock, pickup and delivery, orders, the order board, daily summary and feedback | 5, 6, 15, 19, 20 |
| WhatsApp and AI | Customer chats, order messages, an AI assistant that takes orders in English and Nepali | 7, 17, 18 |
| Website | A one-page website per business, with drafts, publishing, AI text and an own domain | 21, 22 |
| Events | Enquiries, per-guest packages and quotes | 23, 24 |
| FarmConnect | A community for Nepali students: verified accounts, availability and hours, farm jobs, drivers and cars, shared rides | 25–29 |

## 30.2 How it fits together

1. People use a browser (staff app at `/app`, admin pages at `/admin`, the public website) or WhatsApp.
2. The web address tells the system which business you are in. Each business has its own database area, so businesses never see each other's data.
3. Background workers send emails and WhatsApp messages, run the AI, make daily summaries and backups, and send reminders.
4. Secrets (API keys) are kept encrypted in the vault; private files such as student IDs and driver licences are encrypted too.

## 30.3 FarmConnect in one minute

1. A student joins, checks their email and uploads a student ID. A Verification Officer checks it.
2. The verified student sets weekly availability, searches farm jobs and applies.
3. A student with a full NZ licence can become a driver; staff check the licence and the car.
4. Drivers offer rides; students ask for 1 to 3 seats; the driver accepts. A ride can never be overbooked, and phone numbers are shared only after acceptance.
5. FarmConnect never handles money and does not promise jobs, hours, pay or visa outcomes.

A 75-second video and a showcase page are in the `showcase` folder of the project (see its README to put it on Vercel).

## 30.4 Test businesses

Chapter 16 lists the seven test businesses, their addresses and the test logins.
