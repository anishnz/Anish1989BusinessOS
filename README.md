# Anish1989 Business OS

**From Local Business to Intelligent Business.**

Anish1989 Business OS is a multi-tenant SaaS platform for small and medium businesses in Auckland, New Zealand. It combines ERP, CRM, e-commerce, business intelligence, AI agents, WhatsApp ordering and competitor analysis in one modular system. Each business turns on only the modules it needs.

| Item | Value |
|---|---|
| Owner | Anish Shrestha |
| Stage | Steps 1 and 2 complete; Step 3: tasks 3.1 and 3.2 done; FarmConnect: tasks F.1 to F.5 and the F.8a dashboards done (F.6, F.7 and F.8 reports later) |
| Last updated | 3 December 2026 (AI keys: DeepSeek, OpenRouter, AI order, platform keys) |
| First pilot target | Gorkha Butchery, Auckland |

## Current stage

**Step 1 (shared core) is complete.** Tasks 1.1 to 1.17 are done: setup, login and two-step verification, roles and audit log, licences, the secret vault, products and customers, orders, WhatsApp and the inbox, the dashboard, security tests, the React staff app, business web addresses, the Check system button, encrypted backups to Google Drive, tickets, the first-login setup and the in-app user guide (`/guide/`). **Step 2 (ordering flow) has started:** task 2.1 adds pickup and delivery (opening hours, time slots, delivery areas and fees), task 2.2 adds stock (orders take stock off, cancelling puts it back, low-stock alerts), task 2.3 sends customers WhatsApp messages about their orders, with Yes and No buttons to confirm an order or accept the final price, task 2.4 adds an AI assistant (OpenAI, Claude or Gemini) that takes orders on WhatsApp in English and Nepali, task 2.5 adds "Order again" and alerts when a chat needs staff, task 2.6 adds a live order board for the counter, the kitchen or a TV, task 2.7 adds a daily owner summary (WhatsApp and email) and star feedback after each order, task 2.8 lets a business use its own domain, with a DNS check and automatic HTTPS (Caddy), and task 2.9 gives each business a one-page website with an editor, drafts, publishing and "Generate with AI". **Step 3 (enquiry, quote and booking flow) has started:** task 3.1 adds event and catering enquiries from a website form (with optional Cloudflare Turnstile spam protection), from WhatsApp (the AI asks the event questions, or staff click "Make enquiry") and from staff, with the statuses New, Contacted, Quoted, Won and Lost, and task 3.2 adds per-guest packages and a quote builder (extras, one discount, GST, versions). Task 1.18 adds test data with Nepali test businesses, **Log in as** for the Super Admin and safer deleting. See [PROGRESS.md](PROGRESS.md) for the live task list and how to continue in a new session.

## Quick start

Install Docker Desktop, then **double-click `start.cmd`** (Windows), or from the project folder:

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File .\start.ps1
```
```bash
# macOS / Linux
./start.sh
```

The script creates `.env` with random passwords, pulls the same pre-built image on every laptop, and starts everything. Open http://localhost:8000/health/ to check.

Full instructions: [docs/13-developer-setup.md](docs/13-developer-setup.md).

Pilot businesses (all agreed to pay after the pilot): Gorkha Butchery, a restaurant, a catering business, an events business, an education platform and a job platform.

## Tech stack (decided)

| Layer | Choice |
|---|---|
| Backend | Python, Django + Django REST Framework |
| Frontend | React / Next.js (separate app that talks to the Django API) |
| Database | PostgreSQL, one schema per tenant (django-tenants) |
| Background jobs | Celery + Redis (crawls, reports, AI jobs, messaging) |
| Live updates | Django Channels |
| Deployment | Docker, private object storage |

## Documents

| # | Document | What it covers |
|---|---|---|
| 01 | [Mind map](docs/01-mind-map.md) | The whole platform on one page |
| 02 | [Decisions](docs/02-decisions.md) | Decisions made so far, and why |
| 03 | [Feature catalogue](docs/03-feature-catalogue.md) | Every module and feature, with phase |
| 04 | [Tenant settings and secret vault](docs/04-tenant-settings-and-secrets.md) | How each tenant manages its own API keys |
| 05 | [WhatsApp AI ordering](docs/05-whatsapp-ai-ordering.md) | Customers order by chatting on WhatsApp |
| 06 | [Business intelligence](docs/06-business-intelligence.md) | Charts, customer response and analytics |
| 07 | [Competitor intelligence](docs/07-competitor-intelligence.md) | Crawl competitors and weekly reports |
| 08 | [Open questions](docs/08-open-questions.md) | Questions still to answer |
| 09 | [Industry templates](docs/09-industry-templates.md) | Businesses the system serves, and the jobs module |
| 10 | [Delivery plan](docs/10-delivery-plan.md) | Pilot order, steps, estimates and pilot agreement |
| 11 | [Platform operations](docs/11-platform-operations.md) | Domains, website content with AI, tickets, health checks, backups |
| 12 | [User guide](docs/12-user-guide.md) | Book-style in-app guide with screenshots for every dashboard |
| 13 | [Developer setup](docs/13-developer-setup.md) | How to run the project and its tests |
| – | [User guide](docs/user-guide/) | Chapters for users, written as features are built |

### Reference specifications

The original specifications that shaped this project are kept in [`docs/reference`](docs/reference):

1. [Master prompt v1](docs/reference/01-master-prompt-v1.md): universal AI ERP/CRM platform
2. [Commercial extension](docs/reference/02-commercial-extension.md): subscriptions, e-commerce, referrals
3. [Master specification v2.0](docs/reference/03-master-spec-v2.0.md): the latest full requirements (FR-001 to FR-048, NFR-001 to NFR-052)
4. [Business brainstorm](docs/reference/04-business-brainstorm.md): the Anish1989 growth ecosystem idea
5. [Business blueprint v1.0](docs/reference/05-business-blueprint-v1.0.md): the MVP, pilot and 12-week plan
6. [Referral and rewards engine](docs/reference/06-referral-rewards-engine.md)
7. [Businesses that can use the system](docs/reference/07-businesses-that-can-use-the-system.md)
8. [Nepal Student FarmConnect NZ handover](docs/reference/08-farmconnect-handover.md): student carpools and farm jobs (tasks F.1 to F.8; F.1 accounts and verification, F.2 availability and hours, F.3 farm jobs, F.4 drivers, F.5 rides done)

When documents disagree, **Master specification v2.0** and the **Decisions** document take priority.
