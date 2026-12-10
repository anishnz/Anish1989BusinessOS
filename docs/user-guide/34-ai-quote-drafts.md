# 34. AI quote drafts

*User guide, chapter 34 · Last updated 10 December 2026*

**Who this is for:** staff who prepare quotes (Catering and events – Edit or Create).

The AI can write a first draft of a quote from an enquiry. It picks packages and adds extras it thinks the event needs, then fills in the message to the customer. The result is a **draft**. Nothing is sent to the customer. A person checks it and presses **Mark as sent**.

## 34.1 What the AI is sent

When you press **Draft quote with AI**, the AI provider in your AI order gets:

- the enquiry details: type of event, date, times, number of guests, location, food and drinks, dietary needs, budget, the customer's message and the enquiry's status
- your active packages, with their prices and what is included
- your GST rate and how many days quotes are valid
- the last 40 chat messages of the enquiry (each cut to 1000 characters), if the enquiry came from a chat

Before anything is sent, phone numbers, email addresses, street addresses and card or bank numbers are removed from the text. The customer's name is sent only if it is already written in the chat.

The page shows this notice above the button:

> This sends the enquiry details, package list and the chat messages (with phone numbers and email addresses removed) to the AI provider in your AI order. Street addresses and card or bank numbers are removed too.

If you do not want this, do not use the button. Quotes can always be written by hand.

## 34.2 Before you start

- Connect an AI key on the **Integrations** page (see chapter 32). Without one, the button says "Connect an AI key in Integrations first" and nothing is made.
- This month's AI limit also applies. If it is reached, the button says so and nothing is made.

## 34.3 Making the draft

1. Open the enquiry. In the **Quotes** card, press **Draft quote with AI**.
2. Wait a few seconds. If the AI does not answer within 30 seconds, you see a message and nothing is changed.
3. The quote opens as a draft. Check it (see 34.4).

If the enquiry already has a draft, the AI replaces the **lines** of that draft only. Your message to the customer stays as you wrote it. If the enquiry only has a sent quote, the AI makes a new draft version (for example Q-0012 version 2). A sent version is never changed.

If someone else changed the draft while the AI was thinking, nothing is replaced. Reload the quote and try again.

## 34.4 Check every line

**Check every line before you mark it as sent.** The AI can be wrong.

- Packages: the price is always the current price of the package. The AI cannot change it.
- Extras: the AI suggests the price. Check it against what you would charge.
- Guests: the number on the enquiry is used for packages.
- Notes for staff: the AI notes things it dropped (for example a package name that is not on your list). They are in the enquiry's history.
- The message: the top of the message says "Drafted by AI on <date>. Check every line before you mark it as sent." **Remove that line** once you have checked the quote. Mark as sent does not work while it is still there.

Then press **Mark as sent**, as for any quote. Only then does the quote become the one the customer can see.

## 34.5 What the AI will not do

- It never sends anything to the customer.
- It never makes a discount.
- It never invents a package. A package name that is not on your list is dropped.
- It never changes a sent or accepted quote.
- If its answer is not in the right shape, or a price or quantity is absurd, nothing is made, and you see why.

## 34.6 Who pays and the AI log

The AI log (AI assistant → AI log entries, chapter 18.7) shows each draft: the provider, who paid for it (your business or the platform), the tokens and the estimated cost. The log does not show what was sent or what came back.

When a customer's personal data is removed, the AI draft's notes for staff and the descriptions of extras on their quotes are removed too.
