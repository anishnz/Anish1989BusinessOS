# Nepal Student FarmConnect NZ — Claude AI Knowledge Base Handover

## Feature template

New feature for Anish1989 Business OS: Nepal Student FarmConnect NZ — Auckland–Tauranga student carpooling, farm employment and community MIS

What it should do: Provide a free, mobile-friendly website that helps Nepali students in Auckland discover administrator-managed farm jobs around Tauranga, coordinate student-driver carpools, and manage verified profiles, bookings, availability and community information. Give administrators tools to manually verify users and documents, maintain farms and vacancies, moderate activity, and report on platform use. The first release is a web MIS; it is not a job guarantee, immigration service, payment processor or mobile app.
Who uses it: Nepali students; student drivers; Super Admin; Admin; Verification Officer; Moderator. Farms and employers are represented by administrator-managed records in Phase 1, with no employer login approved.
Which businesses: Education and agricultural employment/community services; initially Auckland-to-Tauranga farm work in New Zealand, expandable to other NZ regions.
Must have: Manual admin verification; role and object-level permissions; farm job discovery/applications and carpool trip/seat bookings; private document handling; email verification/notifications; responsive Next.js website backed by Django/DRF and PostgreSQL.
Must not: Charge platform fees or process/hold payments in Phase 1; expose private identity/visa documents or contact details publicly; allow unverified users to make confirmed bookings or restricted job applications; promise jobs, income, lawful work eligibility or a 25-hour entitlement; add native mobile apps, public non-Nepali registration, employer self-service, escrow, live GPS or AI matching to Phase 1.

## 1. Purpose, audience and document status

This file transfers the developer-ready requirements baseline to Claude AI as project knowledge. It is intended for product owners, designers, Django and Next.js developers, database engineers, QA, and deployment staff. Treat this handover as the source of project context, while checking unresolved decisions before implementation. It is a synthesis of the referenced conversation; where detailed SRS text was truncated, this file identifies the gap instead of claiming exact source wording.

### Evidence labels

- **Approved decision**: Explicitly selected by the user in the referenced conversation.
- **Baseline requirement**: Included in the finalized SRS and consistent with the user's stated project request.
- **Recommendation**: Suggested design choice, not yet approved as a business rule.
- **Outstanding**: Needs owner decision or external professional review.

## 2. Approved project decisions

| Topic | Approved decision |
|---|---|
| Name | Nepal Student FarmConnect NZ |
| Product | Web-based MIS for student carpool coordination and farm employment |
| Initial geography | Auckland to Tauranga, including surrounding farming areas |
| Future geography | Expandable to all New Zealand |
| Initial membership | Nepali students only in Phase 1 |
| Verification | Administrators manually verify submitted documents |
| Price | Free platform for users |
| Payments | Cash or bank transfer directly between users; platform does not collect or hold money in Phase 1 |
| Employment | Farm jobs only initially |
| Technology | Django + Django REST Framework, PostgreSQL, Next.js/React |
| UX/platform | Mobile-friendly responsive website; no mobile app initially |

## 3. Product scope

### Phase 1 included

- Student account registration, email ownership verification, generated public username/student identifier and profile management.
- Student-status and identity-document submission with manual administrator review.
- Driver role activation, driver-licence and vehicle information, and manual verification.
- Weekly work availability, preferred hours and regions, with date exceptions.
- Farm directory and administrator-managed farm vacancies.
- Student job search, applications and application status tracking.
- Carpool trip publishing, seat requests, driver approval, booking lifecycle and direct-payment status recording.
- Post-activity ratings/reviews, complaints/reports and moderation.
- Email and in-platform notices; optional WhatsApp/Telegram group links.
- Admin MIS dashboard, operational reports and data export.

### Explicit Phase 1 exclusions

- Native iOS or Android application.
- Payment gateway, escrow or platform custody of funds.
- Automated passport, visa or student-status verification.
- Public registration for non-Nepali students.
- Employer self-service login/portal (admin-managed farm and job records are the baseline).
- Non-farm employment, ride-hailing, live GPS tracking, AI matching, guaranteed employment, automatic wage payment or multi-country operation.

### Product principles

- The platform coordinates people, jobs and transport; it does not guarantee a job, a specific number of work hours, income, transport completion or immigration eligibility.
- “Approximately 25 hours” is a student preference/use case, not a guaranteed schedule or universal entitlement. Record desired, scheduled and actual hours separately. Users must check their own visa conditions with authoritative sources.
- Only show personal/contact information needed for an agreed activity and with the relevant user's consent.
- Configure regions/routes so the initial Auckland–Tauranga service can expand without hard-coding the whole country into application logic.

## 4. Stakeholders and roles

Roles below were specified in the finalized SRS. A user may have multiple roles, such as Student and Student Driver. Use least privilege and enforce ownership/object-level access in addition to role checks.

| Role | Purpose |
|---|---|
| Super Admin | Full system configuration, user/role control, audit and all modules |
| Admin | Day-to-day user, farm, job, trip, booking, content and report operations |
| Verification Officer | Review identity/student/driver documents and record decisions |
| Student | Maintain own permitted profile, availability; search/apply for jobs; request seats; review eligible completed activities; raise complaints |
| Student Driver | Student privileges plus own vehicle/trips, booking requests on own trips, and eligible passenger reviews |
| Moderator | Review reports and moderate community content/reviews within assigned scope |
| Farm/employer record | Phase 1 data maintained by admin; no independent account is approved |

### Role-permission matrix

Legend: A = full administration; CRUD = create/read/update/delete within authorized scope; V = verify; Own = own records only; R = limited read; — = no access. Every entry remains subject to field-level privacy and object ownership.

| Module | Super Admin | Admin | Verifier | Student | Driver | Moderator |
|---|---:|---:|---:|---:|---:|---:|
| Users and student profiles | A | CRUD | R | Own | Own | Limited R |
| Private documents | A | R as assigned | V | Own upload/status | Own upload/status | — |
| Driver verification | A | R/manage | V | — | Own status | — |
| Vehicles | A | CRUD | R | — | Own | — |
| Farms and jobs | A | CRUD | — | R | R | — |
| Job applications | A | R/manage | — | Own | Own | — |
| Trips | A | CRUD | — | R | Own CRUD | — |
| Bookings | A | CRUD | — | Own | Own trips | — |
| Payment records | A | R/manage | — | Own booking | Own trip | — |
| Ratings/reviews | A | R/manage | — | Eligible create/read | Eligible create/read | Moderate |
| Community posts | A | CRUD | — | R | R | CRUD assigned |
| Complaints/reports | A | CRUD | — | Create/read own | Create/read own | Manage assigned |
| Reports/exports | A | R | Limited | — | — | Limited R |
| Settings and audit logs | A | Limited R | Own verification actions | — | — | — |

**Implementation:** Django Groups/Permissions plus explicit object-level authorization, serializer field allowlists, and audited privileged actions. Never trust a client-supplied user ID or role to establish ownership.

## 5. Workflows

### 5.1 Student onboarding and verification

1. Student registers with email and required profile details.
2. System sends a verification link or one-time code and blocks duplicate email accounts.
3. After email confirmation, student uploads required documents through a private upload flow.
4. System validates file type, MIME type and size; stores documents outside public media paths.
5. Verification Officer reviews each document, approves or rejects it, and records reviewer/time/reason. Rejection must include a reason and a route to re-upload.
6. Student receives an email/in-platform status notice. When required checks pass, account status becomes approved and a verified badge may be shown.
7. Expiry dates trigger reminders and, where appropriate, disable dependent actions pending renewed verification.

Account states: `PENDING_EMAIL`, `PENDING_DOCUMENTS`, `UNDER_REVIEW`, `APPROVED`, `REJECTED`, `SUSPENDED`, `EXPIRED`. Document states: `UPLOADED`, `UNDER_REVIEW`, `APPROVED`, `REJECTED`, `EXPIRED`, `REPLACED`.

### 5.2 Student job search and application

1. Approved student sets recurring weekly availability, preferred hours, region and start date; can enter one-off exceptions.
2. Student searches published, open farm jobs and filters by location, dates, work type and pay details.
3. Student applies; system records the job version/status and sends confirmation.
4. Authorized administrator manages the application and communicates status; student can track or withdraw where allowed.
5. Job/application lifecycle should include `APPLIED`, `UNDER_REVIEW`, `SHORTLISTED`, `ACCEPTED`, `REJECTED`, `WITHDRAWN`, `COMPLETED`.
6. Record scheduled and actual work hours separately where the operational workflow supports this. Do not represent platform data as legal advice or a visa ruling.

### 5.3 Driver and vehicle verification

1. Approved student requests/activates the Student Driver role.
2. Driver submits licence class/expiry and required vehicle details/documents.
3. Verification Officer records approval/rejection and expiry.
4. Only eligible drivers with current required driver/vehicle checks may publish trips.
5. Driver can update own vehicle details; material changes may return the record to review.

### 5.4 Carpool trip and seat booking

1. Verified driver publishes origin, destination, departure/return times, pickup/drop-off points, seat count and optional per-seat contribution.
2. Student searches trips and requests a seat.
3. Driver accepts/rejects; accepted booking reserves one seat. Capacity checks must be atomic to prevent overbooking.
4. Booking and payment are separate state machines. The platform records the agreement and user-reported payment status only; money moves directly between users.
5. Changes/cancellations notify affected parties and release seats when applicable.
6. After a completed trip, eligible participants may submit one rating/review each for the relevant participant, subject to moderation/reporting.

Booking statuses: `PENDING_APPROVAL`, `ACCEPTED`, `REJECTED`, `CONFIRMED`, `CANCELLED`, `COMPLETED`, `NO_SHOW`.

Payment statuses: `NOT_APPLICABLE`, `UNPAID`, `DEPOSIT_PAID`, `PARTIALLY_PAID`, `FULLY_PAID`, `REFUNDED_RECORDED`. “Refunded” is a record only; the platform does not issue it.

### 5.5 Farm, job and community content administration

Admin creates/updates farm records and publishes dated vacancies or information posts. Content can include publication and expiry dates, location, contact details and visibility. Expired/closed opportunities must not appear as open search results. Employer self-service remains excluded pending a future approval.

### 5.6 Notifications and external community links

Send transactional email for account verification, password reset, verification decisions, booking changes, application confirmation/status and relevant reminders. Store delivery status/attempt metadata without logging secrets. WhatsApp/Telegram links are voluntary, admin-controlled invitations; do not add a user automatically or expose their phone number without consent.

## 6. Database specification

Use PostgreSQL with UUID primary keys for externally addressable business records unless a framework-native internal key is justified. Use UTC timestamps, explicit timezone handling for New Zealand local trip/job schedules, foreign keys, constraints and indexes. Exact column lengths/nullability should be settled during schema design; the following fields represent the SRS baseline and require migrations to preserve history.

### Common conventions

- Common fields where appropriate: `id UUID`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`, `created_by FK(User, nullable for system)`, `is_active BOOLEAN`.
- Avoid storing copies of sensitive data unless there is a defined need. Encrypt particularly sensitive values at rest or store in a restricted secret field; never place them in logs or public serializers.
- Use `PROTECT`/soft deletion for records needed by bookings, applications, audit or reporting; define retention and erasure behavior before production.

### Entity inventory and fields

| Entity | Core fields and relationships |
|---|---|
| `User` | Django auth user; `id`, unique normalized `email`, password hash, `is_active`, `is_staff`, `email_verified_at`, `last_login`, created/updated timestamps. Never store plaintext password. |
| `Role` / Groups | Name, codename/permissions; Django Groups and Permissions are preferred. User-to-role many-to-many. |
| `StudentProfile` | `user_id` one-to-one FK; `public_username` unique random; `student_code` unique generated; first/middle/last name; `date_of_birth`; optional gender choice; WhatsApp phone; optional Telegram username and NZ phone; address (restricted); profile image key; emergency contact (restricted); college FK; course name; qualification level; college start/end dates; visa category and expiry/conditions metadata; account/verification status; verified_at/by. |
| `College` | Name, location/region, address/website as needed, active flag. |
| `PrivateDocument` | UUID, `user_id`, document type, private `storage_key`, original filename, MIME type, byte size, uploaded_at, status, `verified_by`, `verified_at`, rejection reason, expiry date, replaced-by reference. No public file URL. |
| `Availability` | UUID, student FK, weekday 0–6 (Mon–Sun), start/end time, type (full day/morning/afternoon/evening/custom/unavailable), effective_from/until, desired maximum hours DECIMAL(5,2), preferred region FK, active. Multiple intervals per day allowed. |
| `AvailabilityException` | Student FK, date or date range, unavailable/override type, optional start/end, reason category; used for exams/holidays/timetable changes. |
| `WorkHoursRecord` | Student FK; optional job/application FK; date; desired/scheduled/actual hours as distinct values or typed records; source/actor; notes and audit metadata. |
| `DriverProfile` | UUID, user FK, restricted/encrypted licence number, licence class, expiry, verification status/by/at, driver status, derived rating and completed-trip counters (or computed aggregates). |
| `Vehicle` | UUID, driver FK, make/model/year/colour, restricted registration number, passenger capacity, rego expiry, WoF expiry, insurance status/verification metadata, vehicle status. Available seats belong to a trip, not a vehicle master record. |
| `Farm` | UUID, farm/business name, employer/business name, optional NZBN or verification reference, contact person, address/region/geolocation, website, phone/email (restricted as appropriate), category, work types, transport/accommodation notes, verification/publication status. Admin-managed in Phase 1. |
| `Job` | UUID, farm FK, title, description, work type, location, workers required, hourly rate/currency, pay frequency, start/end dates, working days/hours, requirements, experience/physical requirements, application deadline, contact channel, transport/accommodation details, status, published_at, expiry/closed_at. |
| `JobApplication` | UUID, job FK, student FK, applied_at, cover note/answers, status, status history, withdrawn_at, decision actor/time; unique active application per student/job. |
| `Trip` | UUID, driver FK, vehicle FK, origin/destination and region IDs, pickup/drop-off description, departure/return datetime, seats offered, contribution amount/currency or free flag, recurring schedule reference if enabled, status, published_at, cancellation reason. |
| `Booking` | UUID, trip FK, passenger/student FK, requested seats, status, requested/decision/confirmed/cancelled/completed timestamps, pickup/drop-off, passenger-visible notes, agreed contribution snapshot, unique/duplicate rules. |
| `PaymentRecord` | UUID, booking FK, payer/payee user FKs, agreed total, currency NZD, payment method (`CASH`, `BANK_TRANSFER`, `OTHER_AGREED`), payment status, deposit/balance values if partial payments approved, user-reported paid_at/by, note/reference restricted, dispute flag. No card/bank credentials and no actual money movement. |
| `Rating` | UUID, activity type and booking/trip reference, reviewer/reviewee user FK, optional farm/job reference, 1–5 score, criteria JSON/typed scores, text, status/moderation metadata, created_at. Enforce eligible completed activity and one review per direction/activity. |
| `Complaint` / `Report` | UUID, reporter FK, subject type/ID, category, description, evidence keys, status, assigned moderator, resolution, timestamps. Restrict evidence. |
| `Post` / `Announcement` | UUID, title, slug, body, category, image key, author FK, published_at, expiry_at, visibility/status. |
| `CommunityLink` | Name, purpose/group category, provider (WhatsApp/Telegram), invitation URL (restricted admin setting), eligibility text, active and consent text/version. |
| `Notification` | UUID, recipient FK, type, template/context reference, channel, status, created/sent/read timestamps, safe error code. |
| `AuditEvent` | UUID, actor FK, action, object type/ID, timestamp, request/correlation ID, outcome and minimal metadata. Never include passwords, document contents, tokens or full sensitive values. |
| `Region` / `Route` | Configurable region names/codes and route endpoints; enabled flag. Allows expansion beyond Auckland–Tauranga. |

### Important constraints and indexes

- Unique normalized email, `public_username`, and generated `student_code`.
- Unique `(student_id, job_id)` active application; unique `(trip_id, passenger_id)` active booking unless multi-seat policy explicitly differs.
- `seats_offered > 0`; booked seats must never exceed seats offered; passenger capacity cannot exceed verified vehicle capacity.
- `start_at < end_at`; job deadline/date consistency; document/file maximum size; rating score between 1 and 5.
- Index status/date fields used in admin queues and searches: jobs by status/region/start date, trips by status/origin/destination/departure, bookings by trip/status, applications by job/status, documents by user/status/expiry.
- Use database transactions/locking for booking acceptance and seat allocation.

## 7. API requirements

### API conventions

- REST JSON API, versioned under `/api/v1/` using Django REST Framework.
- HTTPS only in deployed environments; authentication via secure session or short-lived access/refresh tokens selected in architecture review. Use CSRF protections if cookie-based auth.
- Pagination, filtering, ordering, stable error shape, request IDs, validation errors per field, and OpenAPI schema/documentation.
- Explicit permissions on every endpoint; serializers must omit private fields and documents by default. Private document access is a separate audited action with short-lived authorized access.
- Idempotency or duplicate protection for registration, booking requests and payment status updates where retries could create duplicate records.
- Rate-limit authentication, OTP/resend, uploads, reviews and complaint submissions.

### Endpoint groups and minimum operations

| Group | Example endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/verify-email`, `POST /auth/resend-verification`, `POST /auth/login`, `POST /auth/logout`, `POST /auth/password-reset`, `POST /auth/token/refresh` (if token strategy selected) |
| Profile | `GET/PATCH /me`, `GET/PATCH /me/student-profile`, `GET /profiles/{public_username}` (public-safe fields only) |
| Documents | `POST /me/documents`, `GET /me/documents`, `DELETE /me/documents/{id}` subject to retention; `GET /admin/documents?status=...`; `POST /admin/documents/{id}/decision` |
| Availability | `GET/POST /me/availability`, `PATCH/DELETE /me/availability/{id}`, CRUD `/me/availability-exceptions` |
| Driver/vehicle | `POST /me/driver-application`, `GET/PATCH /me/driver-profile`, CRUD `/me/vehicles`, admin verification decision endpoints |
| Farms/jobs | `GET /farms`, `GET /farms/{id}`, `GET /jobs` filters, `GET /jobs/{id}`, admin CRUD `/admin/farms` and `/admin/jobs` |
| Applications | `POST /jobs/{id}/applications`, `GET /me/applications`, `POST /applications/{id}/withdraw`, admin status update/list |
| Trips/bookings | `GET/POST /trips`, `GET/PATCH/DELETE /trips/{id}`, `POST /trips/{id}/bookings`, `GET /me/bookings`, driver accept/reject, cancellation and completion actions |
| Payment record | `GET /bookings/{id}/payment-record`, `PUT/PATCH /bookings/{id}/payment-record`; parties only; no payment execution endpoint |
| Ratings/reports | `POST /activities/{id}/ratings`, `GET /profiles/{id}/ratings` public-safe aggregate/reviews, `POST /reports`, moderator queue and decision endpoints |
| Posts/links | `GET /posts`, admin/moderator post CRUD, `GET /community-links` returns only active links and consent context |
| Notifications | `GET /me/notifications`, `POST /me/notifications/{id}/read`, notification preference endpoints |
| Admin/MIS | Admin dashboard summaries, paginated reports, CSV exports, user/role management, audit search with scoped access |

Document request/response schemas, status transitions, permission requirements, validation rules, error codes and examples in OpenAPI. Keep public profile responses separate from authenticated self/admin representations.

## 8. Architecture and deployment

### Approved technology choices

- Frontend: Next.js + React responsive web application.
- Backend: Python Django + Django REST Framework API.
- Relational database: PostgreSQL.

### Recommendations requiring technical confirmation

- Begin as a modular monolith with modules such as accounts, verification, farms/jobs, transport/bookings, community/moderation, notifications and reporting.
- Use private object storage for uploaded documents and static/media storage with separate access rules.
- Use a background worker and queue (for example Celery with Redis) for email, reminders and exports; Redis/Celery were suggested in the SRS, not explicitly approved by the user.
- Use a managed PostgreSQL deployment, automated encrypted backups, separate development/staging/production environments, secrets manager/environment configuration, and a CI pipeline.
- Deploy Next.js and Django behind HTTPS; configure CORS/CSRF narrowly, security headers, health checks, structured logs and monitoring.
- Build repeatable migrations and seed only synthetic test data in non-production environments.

No cloud provider, hosting region, email provider, storage provider, domain, deployment topology, or CI service has been selected in the approved decisions.

## 9. Security, privacy and operational controls

- Minimize collection: passport/visa/student ID were requested for manual verification, but the necessity, acceptable alternatives, and retention period must be decided before launch. Do not collect passport number as a profile field merely because an image is uploaded.
- Restrict uploaded files to authorized verification staff and the document owner; private storage, malware scanning, extension/MIME/size validation, access logs and expiring access links are recommended.
- Encrypt traffic in transit; protect secrets and particularly sensitive fields at rest; use secure password hashing, email verification, password reset tokens with expiry, session expiry and rate limits.
- Implement account suspension, role changes and sensitive admin actions with audit events and reviewer identity.
- Apply least privilege, ownership checks and safe defaults to all APIs and exports. Protect against IDOR, CSRF/XSS, SQL injection, brute force, file upload attacks and overposting/mass assignment.
- Avoid displaying email, private phone, address, emergency contact, licence number, vehicle registration or documents on public profiles. Reveal contact only when needed for a confirmed activity and according to user consent.
- Document consent for sharing contact details and for joining external WhatsApp/Telegram groups. No automatic group additions.
- Define retention/deletion, access/correction, breach response and backup restoration processes before launch. These are requirements to resolve with appropriate NZ privacy/legal advice, not a compliance certification.
- Do not claim visa/work eligibility based only on uploaded document category. Display user-entered conditions and verification state with clear limitations; obtain appropriate review of work-hour controls.

## 10. Business rules

1. Phase 1 public student membership is limited to Nepali students; the exact eligibility proof and exception process are outstanding.
2. Email must be verified before account use beyond onboarding.
3. Admin manually decides document verification; automated checks only validate file handling, not identity or legal status.
4. Confirmed bookings and restricted applications require approved account status.
5. Only verified drivers with current required documents may publish trips; expired checks can disable new trips.
6. Seat reservation must be concurrency-safe and cannot exceed available seats.
7. Booking status and payment status are separate. The platform records direct-payment arrangements only and is not a party to transfer/cash exchange.
8. Payment approach (free ride, pay-on-trip, deposit/partial) is not fully approved. A prior SRS recommendation was to begin with free ride and direct agreed contribution, leaving partial payment for later; treat as recommendation pending owner decision.
9. Reviews require an eligible completed trip/job; moderation/reporting is available; avoid retaliation and duplicate reviews.
10. Job listings have opening/closing dates and status; closed/expired listings cannot receive applications.
11. Student desired hours, scheduled hours, actual hours and visa-related conditions remain distinct.
12. Community links are optional and consent-based.
13. All privileged decisions and sensitive record access are attributable in audit logs.

## 11. Non-functional requirements and acceptance targets

The finalized SRS specifies quality requirements but numeric service targets must be agreed. Minimum testable expectations:

- Responsive, accessible interface usable on common mobile and desktop screen sizes; keyboard navigation and semantic form labels.
- Secure-by-default access control and private document handling.
- Correct persistence, referential integrity, migrations and backup/restore capability.
- Search and admin lists are paginated and indexed; performance targets and expected user volume are outstanding.
- Email failures are retried/visible to administrators without exposing secrets.
- NZ timezone behavior is explicit for trip/job schedules; store timestamps consistently and display locally.
- Production has monitoring, error reporting, backup schedules, restore runbook and incident process.
- Use supported dependency versions and patching policy; exact versions are implementation-time decisions.

## 12. Development backlog

Suggested staged backlog; priority labels are recommended and should be confirmed in planning.

### Foundation / Must

- Confirm product decisions listed in Section 14.
- Establish repository, environments, Django/DRF, PostgreSQL, Next.js, configuration, CI and OpenAPI generation.
- Implement account registration, email verification, password reset, RBAC and audit foundation.
- Implement student profile, identifier generation and private document upload/review.
- Implement admin/verifier queues, decision reasons and notifications.
- Implement availability and exception records.

### Jobs / Must

- Implement regions, farms, job listings and admin publishing workflow.
- Implement search/filter/pagination and job application lifecycle.
- Add expiry/closure handling and email notices.

### Transport / Must

- Implement driver profile and manual verification, vehicle checks and trip publishing.
- Implement trip search and booking state machine.
- Implement atomic seat reservation, cancellation and notifications.
- Implement direct-payment record model only after payment options are approved.

### Trust / Operations / Should

- Implement ratings, review eligibility, reporting and moderation.
- Implement announcements, consent-based group links, notifications and preferences.
- Build admin dashboard, CSV reports, audit review and safe exports.
- Add search improvements and operational analytics.

### Later / explicitly out of Phase 1

- Employer portal; non-Nepali onboarding; native apps; payment gateway/escrow; live GPS; AI matching; other employment categories; national expansion beyond configured regions.

## 13. Testing and release checks

The user's required loop calls for tests and break checks. The development team should cover:

- Unit tests for validation, identifier collision handling, status transitions, permissions, time/date boundaries and calculations.
- API integration tests for registration/verification, document review, job application, driver verification, bookings, seat capacity and payment-record permissions.
- Authorization matrix tests: cross-user/private document access, object ownership, role combinations, admin separation and export restrictions.
- Concurrency tests for the last available seat and duplicate applications/bookings.
- Upload tests: invalid extension/MIME, oversized file, malicious filename, inaccessible storage path and unauthorized retrieval.
- Notification tests for email contents, retries, duplicate sends and safe failure behavior.
- Frontend tests for responsive layouts, validation, loading/error/empty states and complete student/driver/admin workflows.
- End-to-end break checks for onboarding through approved account; job search/application; driver setup/trip/booking/cancellation; moderation; and expiry/suspension.
- Database migration and backup/restore checks; smoke checks after deployment.
- Use synthetic records for QA and seed data. Never use real passport/visa files as test fixtures.

Do not claim tests, CI, deployment or visual checks have passed until they have actually run and results are recorded.

## 14. Decisions and outstanding questions

### Approved

The decisions in Section 2 are approved. Workflows and modules elsewhere describe the SRS baseline unless labeled recommendation or outstanding.

### Recommendations, not approvals

- Modular monolith for Phase 1.
- Celery/Redis for asynchronous work.
- Start with a simple direct contribution/free-ride model and defer partial payments.
- Use configurable region/route entities and UUIDs for public-facing records.
- Use private object storage, expiring access links, audit logs, and least-privilege access.
- Pilot targets previously suggested (100 registered students, 20 verified drivers, 10 farms) are proposals, not commitments or guaranteed outcomes.

### Outstanding owner decisions

1. Exact Phase 1 registration eligibility: what proves Nepali student status, and is there an exception/appeal process?
2. Which documents are strictly necessary, acceptable alternatives, retention/deletion period, and who may view each type?
3. Is Nepal WhatsApp number mandatory, or can Telegram/another contact method substitute? Is an NZ number required before a ride?
4. Should public username/student ID be generated at registration or after email/document approval? What may be visible in search?
5. Booking policy: driver approval or instant confirmation; cancellation cutoffs; no-show handling; refunds/disputes; one or multiple seats per booking.
6. Payment policy: free seats, agreed direct contribution, cash/bank transfer, deposits/partial payment, and who can mark payment received. Platform still does not process funds in Phase 1.
7. Which side (student, driver, both) can review which activities, and whether farm reviews/actual work-hour recording are Phase 1.
8. Who creates farm/job records and verifies employers, pay rates and job legitimacy? Employer accounts remain excluded unless scope changes.
9. Exact work-hour warning policy and whether to include a link to authoritative visa-condition guidance; obtain appropriate NZ employment/immigration review.
10. Hosting/cloud region, email, storage, domain, monitoring, backup, CI provider, budget and expected scale.
11. Required accessibility target, service availability, response-time targets, recovery objectives, support contact and moderation escalation process.
12. Reporting/export fields and retention; whether PDF/Excel export is required or CSV is sufficient for launch.
13. Final wording and languages (English only, Nepali support, or both); translations and cultural review.

## 15. Required development work loop

Follow this loop for future implementation work, verbatim:

> ask me the design questions first, then build with tests and break checks, update the docs (decisions, user guide, developer doc, PROGRESS, README), commit and push, watch CI, copy the changed files to my laptop, add test data, and report the status with the next step.

Operational interpretation: ask the owner design questions before implementation; then implement and run tests plus break checks; update the decisions, user guide, developer documentation, `PROGRESS`, and `README`; commit and push; monitor CI; copy changed files to the user's laptop; add suitable test data; and report actual status plus the next step. Do not claim any step completed unless verified. Use synthetic test data and keep secrets/personal identity documents out of test datasets.

## 16. Handover instructions for Claude AI

- Treat approved decisions as constraints unless the owner changes them.
- Preserve the boundary between approved decisions, recommendations and outstanding questions.
- Before starting a feature implementation, ask the design questions that materially affect the data model, workflow, privacy or user experience, as required by the work loop.
- Do not invent legal/privacy compliance, visa-hour eligibility, employer verification, availability or payment policy. Flag the exact unresolved issue.
- Keep the first release within Phase 1 scope; record future ideas separately.
- Produce editable project documents and implementation artifacts that match the chosen repository conventions once those conventions are known.
- Maintain traceability from requirements to code, tests, decisions and release evidence.

---

**Handover status:** Ready for transfer to Claude as project knowledge. The listed product decisions are approved; unresolved matters remain open and should be answered during design discovery before dependent implementation.