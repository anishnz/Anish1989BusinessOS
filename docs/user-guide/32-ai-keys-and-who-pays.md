# 32. AI keys: DeepSeek, OpenRouter, AI order and who pays

*User guide, chapter 32 · Last updated 3 December 2026*

**Who this is for:** business admins who connect AI (Integrations), and the Super Admin who shares platform AI keys.

The AI assistant (WhatsApp answers, chapter 18) and "Generate with AI" on the website (chapter 22) can use OpenAI, Anthropic Claude, Google Gemini, **DeepSeek** or **OpenRouter**.

## 32.1 Adding DeepSeek or OpenRouter

![OpenRouter form](images/ai-keys-openrouter.png)

Open **Integrations and API keys** → **Add a connection**.

- **DeepSeek:** paste your DeepSeek API key (from platform.deepseek.com). Pick a model from the list (deepseek-flash, fast and cheap; deepseek-v4-pro, stronger) or type any DeepSeek model. **Note:** DeepSeek processes and stores data on servers in China. Check that this suits your business and the New Zealand Privacy Act before using it for customer chats.
- **OpenRouter:** one key from openrouter.ai reaches many models (OpenAI, Claude, DeepSeek, Llama and more). Model names look like `provider/model`; `openrouter/auto` lets OpenRouter choose. Click **Load models** to fill the list with OpenRouter's models that can use tools. OpenRouter passes your requests to the model's own company, so check where that company keeps data. The cost OpenRouter reports for each answer is used for your monthly limit.
- Every AI provider's model box now has a list to pick from, and you can still type any model name.

Click **Test connection** after saving.

## 32.2 AI order: which key answers first

![AI order](images/ai-keys-order.png)

Under **AI order**, all your AI keys (your own and any platform key you accepted) are listed. **Drag** a row, or use **Up** and **Down**, then click **Save order**.

The assistant uses the top key. If it fails (key refused, no credit left, provider down or too slow) or has reached its monthly limit, the next key answers. The **AI log** shows which key answered and, after a failure, why the first one did not.

## 32.3 Who pays

- **Your own keys:** the AI company bills your business directly.
- **Platform keys:** the Super Admin can offer a platform AI key to your business. It appears under **Offered by the platform** with its monthly limit. Click **Accept** to use it (the platform pays), or **Decline**. **Stop using** removes it later. You never see the platform's key.
- Business OS records an estimated cost for every answer, and who paid, in the AI log.

## 32.4 Sharing a platform key (Super Admin)

![Share a platform key](images/ai-keys-share.png)

On the platform site, open **Integrations and API keys**, add an AI key, then click **Share with businesses**.

1. Tick the businesses (only businesses with the AI module switched on are listed).
2. Optionally enter a **monthly limit per business** in NZ$ (empty = no limit). Click **Offer the key**.
3. The table shows each business's status (Offered, Accepted, Declined, Withdrawn), its limit, and its estimated use this month. Change a limit with **Save**, or **Withdraw** to stop a business using the key at once.

Every offer, decision, limit change and withdrawal is in the audit log. Keys are never shown or logged.
