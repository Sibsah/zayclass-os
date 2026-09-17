# Prompt pack

This file is a sequential implementation reference. It does not replace
`docs/MASTER_PRODUCT_SPEC.md`, the accepted ADRs, or `AGENTS.md`.

| Prompt | Title | State |
|---|---|---|
| 1 | Architecture only | Done |
| 2 | Security threat model | Done |
| 3 | Project foundation | Done on `foundation/prompt-3` at `b8fe500e6c6e0dc2d2584eab64267eaf326a80e3` |
| 4 | Multi-tenancy and identity security foundation | Implemented; re-verified in the recovered snapshot, 2026-09-11 |
| 5 | Identity, MFA, RBAC workflows | Implemented; re-verified in the recovered snapshot, 2026-09-11 |
| 6 onward | Later product modules | Prompt 6 partially started (`web/`, `platform_core/branding/`) and not complete; later prompts blocked until the preceding prompt is accepted |

Do not repeat Prompts 1 to 3. Prompts 4 and 5 are present in the recovered tree and are not to be
re-implemented. Do not extend Prompt 6 or start Prompt 7 until the recovered baseline is accepted.

The original pack text follows.

PROMPT 1 — ARCHITECTURE ONLY

“Using MASTER_PRODUCT_SPEC.md as authoritative requirements, do not implement the application yet.

Produce:
- System architecture
- Django project/module boundaries
- Domain model
- ERD
- Tenant strategy
- Authentication architecture
- Authorization architecture
- Storage architecture
- Background job architecture
- Notification architecture
- Event/outbox architecture
- Audit architecture
- Subscription architecture
- Integration/provider architecture
- Deployment architecture
- Backup/disaster recovery architecture
- Threat model
- ADR documents for major decisions
- V1/V2/Future separation

Identify contradictions or dangerous assumptions.

Prefer a modular Django monolith.

Do not simplify requirements merely to make implementation easier.

Finish with explicit acceptance criteria for Architecture Phase.”

PROMPT 2 — SECURITY THREAT MODEL

“Create the formal security architecture.

Threat-model:
- Platform admin takeover
- School admin takeover
- Broken tenant isolation
- IDOR/BOLA
- Result manipulation
- Ranking manipulation
- Exam question theft
- Question exposure through frontend/network requests
- Payment webhook fraud
- Invoice manipulation
- Expense manipulation
- Chat privacy violation
- Consultant privilege escalation
- Staff tagged-message leakage
- Parent accessing another child
- Malicious file upload
- XSS
- CSRF
- SSRF
- SQL injection
- Credential stuffing
- Password reset abuse
- MFA bypass
- Session theft
- Insider/platform-support abuse
- Ransomware
- Backup destruction
- Dependency compromise
- CI/CD compromise

Map every threat to preventative, detective and recovery controls.

Map requirements against OWASP ASVS Level 2 and OWASP API Security Top 10.

Do not implement shortcuts.

Create `docs/security/` documentation and a security testing checklist.”

PROMPT 3 — PROJECT FOUNDATION

“Now initialize the production-quality Django foundation according to approved architecture.

Implement:
- Environment configuration
- PostgreSQL
- Redis
- Celery
- Structured logging
- Health endpoints
- Secure settings split
- Object-storage interface
- API foundation
- Error handling
- Pagination
- Internationalization
- Timezone handling
- Testing framework
- Linting/formatting/type checking
- Pre-commit hooks
- Docker development environment
- CI pipeline
- Dependency/security scanning

Do not build business modules yet.

Run and report all tests.”

PROMPT 4 — MULTI-TENANCY

“Implement Platform → Organization → School → Campus tenant foundation.

Requirements:
- Strict tenant context
- Server-side scoping
- Tenant-aware services/querysets
- Object authorization
- Cross-tenant automated tests
- Tenant-safe file paths/storage
- Tenant-safe caching
- Tenant-safe Celery jobs
- Tenant-safe WebSocket design
- Tenant-safe audit events

Evaluate PostgreSQL RLS and implement it where approved by the architecture.

Create aggressive tests deliberately attempting School A → School B access.”

Do not continue until this is solid. A tenancy mistake here could compromise your entire company.

PROMPT 5 — IDENTITY, MFA AND RBAC

“Implement authentication and authorization foundation.

Include:
- User identity
- Staff/student/guardian relationship models where appropriate
- Role templates
- Custom-role-ready architecture
- Permission definitions
- Scoped permissions
- Object-level authorization
- MFA-ready implementation
- TOTP where appropriate
- Passkey/WebAuthn-ready design
- Session/device management
- Password reset
- Login throttling
- Security event logging
- Step-up authentication abstraction

Default roles from MASTER_PRODUCT_SPEC.

Write permission-denial tests, not only success tests.”

PROMPT 6 — PLATFORM CONTROL PLANE

“Build the Platform/Programmer Dashboard as a separate privileged control plane.

Include:
- Organizations
- Schools
- Campuses
- Tenant creation
- Onboarding status
- Subscription status
- Student/staff counts
- Amount billed
- Amount paid
- Outstanding balance
- Months purchased
- Start/end dates
- Renewal
- Grace period
- Enabled modules
- Feature flags
- Domains
- Storage usage
- Integration status
- Support tickets
- Reminder history

Implement manual Send Payment Reminder and scheduled reminders.

Do not give platform support automatic unrestricted access to tenant private information.

Require stronger privileges for sensitive platform actions.

Audit every sensitive platform action.”

PROMPT 7 — SUBSCRIPTIONS

“Implement SaaS subscription/billing domain separately from school fee collection.

Support:
- Plans
- Plan versions
- Per-student pricing
- Fixed pricing
- Enterprise/custom pricing
- Billing periods
- Trials
- Discounts
- Credits
- Invoices
- Payments
- Renewals
- Grace periods
- Suspension
- Cancellation
- Expiry reminders
- Manual reminders
- Reminder logs

Historical invoices must retain historical price.

Feature/module entitlements derive safely from subscriptions but permit explicitly authorized overrides.”

PROMPT 8 — SCHOOL ONBOARDING AND BRANDING

“Implement the guided school onboarding wizard from MASTER_PRODUCT_SPEC.

Build branding:
- Logo
- Colours
- Motto
- School details
- Signatures
- Document identity
- PWA branding/icon/manifest where appropriate

Do not claim arbitrary per-tenant native installed app icons for a shared native app.

Implement draft onboarding, validation, progress state, resume later, preview and completion.

Add CSV/Excel bulk import infrastructure.”

PROMPT 9 — ACADEMIC FOUNDATION

“Implement:
- AcademicSession
- Term
- Department
- Configurable SchoolClass
- ClassArm
- Subject
- Class/subject relationships
- Teacher assignments
- Student enrollment
- Progression mappings

No hard-coded class names.

All historically significant relationships must be session-aware.

Test historical preservation when classes/subjects/teachers change.”

PROMPT 10 — STUDENTS, GUARDIANS AND STAFF

“Implement production-grade student, guardian and staff management.

Support:
- Multiple guardians per student
- Multiple children per guardian
- Relationship types
- Primary/emergency contacts
- Staff/non-academic categorization
- Departments
- Employment status
- Sensitive field permissions
- Documents
- Import/export according to permissions

Architect identity so future cross-school parent identity is possible without leaking data between schools.”

PROMPT 11 — ASSESSMENT ENGINE

“Implement configurable assessment engine.

Support numeric, key/rubric, boolean and descriptive assessment types where appropriate.

Implement:
- AssessmentScheme
- AssessmentComponent
- AssessmentKey
- GradeScale
- Weighted calculation
- Validation
- Versioning
- Session/class scope

Never hard-code CA/exam percentages.

Historical assessment configurations must remain reproducible.”

Implementation note (not part of the original pack). `domains/academics/policies.py`
`require_offering_assignment` is the object-level control PRM-020 (`docs/testing/PERMISSION_TEST_REGISTER.md`)
requires for teacher score authority: a teacher acts on a subject offering only with a live assignment to
it. Prompt 9 delivered the control and its tests but no score-entry consumer, so it is currently
unexercised; this is recorded as a deferral, not as coverage of a live score path. Prompt 11 must wire it
into every assessment score-entry and score-edit path. Until then it protects nothing at runtime and must
not be described as doing so.

PROMPT 12 — RESULTS, APPROVALS, POSITION AND BROADSHEETS

This is one of your most important prompts.

“Implement secure result processing.

Requirements:
- Teacher authorization by assignment
- Score validation
- Draft
- Submit
- Review
- Return for correction
- Approve
- Publish
- Amendment workflow
- Immutable history
- Audit trail
- Server-side calculation
- Deterministic ranking
- Configurable ties
- Ranking disable option
- Transactional publication
- Safe concurrency
- Published snapshots/versioning
- Cryptographic integrity metadata where architecture specifies
- Branded report cards
- Broadsheets generated from exactly the same authoritative calculation engine

There must be NO API that lets a user manually set computed overall position.

Write adversarial tests attempting unauthorized score/result/position modification.”

PROMPT 13 — ATTENDANCE AND PROMOTION

“Implement student/staff attendance and academic promotion.

Include:
- Configurable attendance statuses
- Daily/class attendance
- Parent absence notification events
- Attendance analytics
- Bulk promotion
- Repetition
- Transfer
- Withdrawal
- Graduation

Promotion creates new enrollment history instead of overwriting old records.”

PROMPT 14 — SCHOOL FEES AND PAYMENTS

“Implement school fee/invoice/payment domain.

Include:
- Fee categories
- Fee structures
- Invoice generation
- Invoice lines
- Discounts
- Scholarships
- Sibling discounts
- Installments
- Balances
- Receipts
- Outstanding fees
- Reconciliation

Create provider architecture for Paystack/Flutterwave.

Verify signed webhooks server-side.

Idempotency is mandatory.

Create tests for duplicate/replayed/fake webhooks and mismatched amounts.”

PROMPT 15 — EXPENSES, BUDGETS AND APPROVALS

“Implement expenses separately from student revenue.

Include configurable expense categories, supporting receipts, approval states, audit history, void/reversal behavior and analytics.

Expenses must not need to be assigned to classes.

Owner dashboard must support monthly/termly/yearly/custom analysis.

Implement extensible approval thresholds and prepare for budgets/procurement.”

PROMPT 16 — OWNER EXECUTIVE DASHBOARD

“Build the owner's executive dashboard.

Show authorized aggregated:
- Student counts
- Teachers
- Non-academic staff
- Attendance
- Income
- Expenses
- Surplus/deficit
- Fee collection
- Outstanding fees
- Academic trends
- Queries
- Tickets
- Approvals

Allow date-period selection and drill-down.

Optimize queries and test performance.

Charts must correspond to authoritative backend reports.”

PROMPT 17 — ANNOUNCEMENTS AND NOTIFICATIONS

“Implement announcements and notification center.

Targeting:
- School
- Staff
- Parents
- Students
- Department
- Class
- Selected recipients

Priorities:
Normal
Important
Emergency

Implement persistent inbox, unread state, read state, acknowledgement where required, attachments, scheduling and expiry.

Create NotificationProvider abstraction.

Prepare adapters for push, email, SMS and future WhatsApp Business.

Never assume phone OS notifications can be forced on.”

PROMPT 18 — SECURE MESSAGING

“Implement communication system with strict conversation privacy.

Most important requirement:

If two staff members have a private conversation and one tags another staff member on one particular message/thread, that tagged employee can access only the shared context and replies authorized within that shared context—not historical or future unrelated messages.

Model this correctly at database authorization level.

Implement parent communication based on current student relationships and school policy.

Parent can contact authorized class/subject teachers, admin and bursar.

Consultant communication follows consultant scope.

Add attachment controls, unread counts and audit/security tests.”

PROMPT 19 — STAFF QUERY SYSTEM

“Implement formal staff Query/Accountability module separately from ordinary messaging.

Include:
- Issuer
- Recipient
- CC
- Subject
- Body
- Attachments
- Deadline
- Countdown
- Seen state
- Response
- Review
- Close
- Escalation
- Overdue
- Reminders

Owner/admin authority must follow RBAC policies.

Admin cannot query owner under default policy.

Sensitive records need restrictive permissions and audit history.”

PROMPT 20 — SCHOOL CALENDAR AND VIRTUAL CLASSES

“Implement School Calendar and external Virtual Classroom scheduling.

Teacher enters:
- Class
- Subject
- Topic
- Date/time
- Duration
- Provider name
- HTTPS meeting link
- Meeting ID/passcode/instructions
- Resources
- Reminder schedule

Support arbitrary controlled external providers while presenting known providers cleanly.

Join opens external app/browser.

Track link opened separately from actual attendance.

Add optional Google Calendar integration through provider abstraction.

Prepare Microsoft calendar integration architecture.”

PROMPT 21 — LMS AND ASSIGNMENTS

“Implement topics, lessons, learning resources and assignments.

Teacher can create/upload resources and assignment.

Student can submit configured content.

Teacher provides per-submission grade/comment/feedback.

Parents see only school-authorized assignment information.

Private files use safe authorization/storage.”

PROMPT 22 — CBT QUESTION VAULT

Do not let the agent simplify this prompt.

“Implement the secure CBT/question-vault architecture.

Question information must NEVER be accessible merely by inspecting hidden frontend content.

Deliver only currently authorized questions.

Use trusted server time.

Validate candidate eligibility, exam state and attempt state for every relevant request.

Use private storage.

Use short-lived access mechanisms.

Design optional encryption/KMS layer.

Support question pools, randomization, objective/manual marking, timer/reconnect rules and submission auditing.

Attempt to attack your own API through automated tests:
- Retrieve exam early
- Guess question IDs
- Change tenant
- Change candidate ID
- Replay request
- Access after expiration
- Access future questions
- Manipulate timer
- Submit twice

Report security test results.”

PROMPT 23 — DOCUMENT ENGINE

“Build branded document generation.

Support:
- Result cards
- Broadsheets
- Invoices
- Receipts
- Admission documents
- Testimonials
- Certificates
- Letters
- IDs

Use school branding automatically.

Implement signed QR/document verification architecture with minimal-information public verification.”

PROMPT 24 — ADMISSIONS

“Implement configurable admissions pipeline:

Application
→ Payment where configured
→ Forms
→ Documents
→ Screening
→ Assessment/interview
→ Review
→ Offer
→ Acceptance
→ Enrollment

Applicant conversion must preserve existing data.”

PROMPT 25 — APPOINTMENTS, CONSENT AND FORMS

“Implement:
- Parent-teacher/admin appointment booking
- Physical/phone/video appointment types
- Digital consent records
- Document/policy versioning
- Form-builder foundation

Audit legally/school-significant acknowledgements appropriately.”

PROMPT 26 — HR AND LEAVE

“Implement staff HR foundation:
- Employee records
- Departments
- Qualifications
- Documents
- Employment history
- Leave requests
- Leave approvals
- Attendance
- Performance-review foundation

Do not implement simplistic payroll unless payroll has its own specification.”

PROMPT 27 — LIBRARY, INVENTORY AND PROCUREMENT

“Implement modules independently with feature flags:
Library
Inventory
Procurement

Connect procurement to expenses/approvals through services/events rather than tight database coupling.”

PROMPT 28 — TRANSPORT, PICKUP, CLINIC AND SAFEGUARDING

“Implement these as optional restricted modules.

Transport:
Routes/vehicles/drivers/students/stops.

Pickup:
Authorized pickup identities and safe verification/logging.

Clinic:
Highly restricted health data.

Safeguarding:
Extremely restricted incident records.

Do not expose sensitive health/safeguarding records through generic student-profile APIs.”

PROMPT 29 — SEARCH, REPORTING AND EXPORTS

“Implement permission-aware global search and reporting.

Search must never reveal inaccessible object existence through results.

Exports must enforce permission, tenant scope, audit logging and safe large-export processing.

Implement foundation for future configurable report builder.”

PROMPT 30 — AUDIT AND TAMPER EVIDENCE

“Review all modules and ensure important actions emit centralized audit events.

Implement protected audit storage.

Design/export critical event streams to separately protected append-only/tamper-evident storage where architecture specifies.

Ensure passwords, tokens and unnecessary sensitive content are never logged.

Implement integrity verification tooling for published results.”

PROMPT 31 — SECURITY HARDENING

“Perform complete production security review against MASTER_PRODUCT_SPEC and threat model.

Check:
- Tenant isolation
- Authentication
- MFA
- RBAC
- Object permissions
- IDOR/BOLA
- CSRF
- XSS
- SQL injection
- SSRF
- Uploads
- Private files
- Rate limits
- Secrets
- Webhooks
- Result tampering
- Exam leakage
- Audit tampering
- Support access
- Platform privilege escalation
- Session security
- Security headers

Generate unresolved findings with severity.

Do NOT mark a finding fixed unless a test demonstrates the control.”

PROMPT 32 — PERFORMANCE AND SCALE TEST

“Create realistic load/performance tests representing many schools using the application simultaneously.

Test peak scenarios:
- Morning attendance
- Result entry
- Result publication
- Parent result checking
- Fee payment
- Announcements
- Chat
- Assignment submission
- CBT

Find N+1 queries, locking problems, memory issues, expensive reports and queue bottlenecks.

Do not introduce microservices simply because something is slow. Optimize based on evidence.”

PROMPT 33 — LOW-CONNECTIVITY HARDENING

“Optimize for unstable/slow networks.

Review:
- API payload size
- Images
- Upload retry
- Paginated screens
- Draft score entry
- Attendance
- Assignment submission
- Caching
- Request idempotency
- Reconnection

Design safe offline/queued workflows only where conflicts can be resolved correctly.”

PROMPT 34 — ACCESSIBILITY AND INTERNATIONALIZATION

“Perform accessibility and internationalization pass.

Ensure:
- Keyboard navigation
- Screen-reader semantics
- Focus management
- Contrast
- Accessible errors
- Text resizing
- Translation-ready strings
- Timezones
- Locale/date formatting
- Currency abstraction

Do not assume Nigeria/English forever.”

PROMPT 35 — HOSTING AND PRODUCTION DEPLOYMENT

“Create production deployment architecture independent of a single host.

Initial deployment should be affordable but migratable.

Provide configurations/documentation for:
- Cloudflare
- TLS
- Reverse proxy
- Django app
- PostgreSQL
- Redis
- Celery
- Private object storage
- Monitoring
- Backups
- Secrets
- Firewall
- DNS
- Custom school domains/subdomains
- PWA

Do not expose PostgreSQL or Redis publicly.

Do not promise zero downtime.”

For your first few schools, a good deployment can still be relatively modest. You do not need AWS enterprise infrastructure on your first day.

PROMPT 36 — BACKUP AND DISASTER RECOVERY

“Implement/document:
- Automated encrypted PostgreSQL backups
- Object-storage protection
- Off-site backup
- Retention
- Backup credential separation
- Restore procedure
- Scheduled restore testing
- RPO
- RTO
- Incident procedure

Create a test restoring production-like backup into isolated environment and verifying integrity.”

PROMPT 37 — OBSERVABILITY

“Implement production observability for:
- Errors
- Latency
- Database
- Redis
- Celery
- Disk/storage
- Failed jobs
- Notifications
- Payment webhook failures
- Authentication anomalies
- Permission denials
- Infrastructure health

Create Platform Dashboard summaries and external alerts.

Never put secrets or excessive sensitive student data into logs.”

PROMPT 38 — FEATURE FLAGS AND CONFIGURATION

“Implement safe feature/module flags by school/subscription.

Allow beta/pilot rollout.

Implement configuration versioning where historical behavior depends on configuration.

Ensure disabling a module does not delete its data.”

PROMPT 39 — API AND WEBHOOK PLATFORM

“Build documented, versioned enterprise integration API foundation.

Use strong authentication, scopes, rate limits, audit logs and tenant restrictions.

Implement signed outgoing webhooks with replay protection/retries.

Do not expose internal models indiscriminately.”

PROMPT 40 — FUTURE COMPETENCY EDUCATION MODEL

“Without replacing current class-based education, design an optional future competency model supporting:
- Competencies
- Learning objectives
- Prerequisites
- Evidence
- Mastery
- Portfolios
- Progression independent of age/class

Keep behind feature flags.

Ensure current Nigerian school functionality remains unaffected.”

PROMPT 41 — AI FOUNDATION

“Design future AI integration architecture without giving AI unrestricted database access.

AI must use permission-scoped services.

Potential functions:
- Lesson-plan drafting
- Quiz drafting
- Announcement drafting
- Translation
- Academic analytics summarization
- Management reporting

Require human approval for consequential output.

Prohibit autonomous disciplinary, safeguarding, admission, termination and high-stakes grading decisions.

Audit sensitive AI actions.

Use replaceable AIProvider architecture.”

PROMPT 42 — PLATFORM OPERATIONS AND SUPPORT

“Complete Platform Operations console.

Include:
- School health
- Subscription health
- Renewal pipeline
- Payment reminders
- Failed integrations
- Failed notifications
- Support tickets
- Storage
- Background jobs
- Feature flags
- Release status
- Security warnings
- Audit events

Implement safe time-limited support access.

A platform support employee must not automatically receive unrestricted school-owner permissions.”

PROMPT 43 — PENETRATION TEST PREPARATION

“Prepare application for independent professional penetration test.

Create:
- Architecture diagram
- Asset inventory
- Endpoint inventory
- Test accounts for every role
- Tenant A/Tenant B test environments
- Threat model
- API documentation
- Security assumptions
- Known accepted risks

Do not attempt to replace independent penetration testing with self-certification.”

PROMPT 44 — PRODUCTION READINESS GATE

“Do not write new features.

Conduct a complete launch-readiness audit.

Grade:
- Security
- Privacy
- Tenant isolation
- Results integrity
- Financial integrity
- Exam security
- Backups
- Restore ability
- Monitoring
- Performance
- Accessibility
- Mobile/PWA usability
- Documentation
- Support operations
- Subscription management

Classify every issue:
BLOCKER
CRITICAL
HIGH
MEDIUM
LOW

The system must not be recommended for production while BLOCKER or unresolved CRITICAL issues remain.”

PROMPT 45 — PILOT RELEASE

“Prepare controlled pilot release for a small number of real schools.

Add:
- Onboarding checklist
- Admin training
- Teacher training
- Parent onboarding
- Data-import procedure
- Support escalation
- Feedback collection
- Feature-request tracking
- Error monitoring
- Pilot analytics

Never use real children's data in staging/testing without appropriate controls.”

PROMPT 46 — POST-PILOT REVIEW

“Analyze pilot findings.

For every issue classify:
- Bug
- Security issue
- Usability issue
- Missing configuration
- Missing feature
- Customer-specific request
- General product requirement

Do not automatically add every requested customization.

Prefer generalized configuration over school-specific code forks.”

PROMPT 47 — 50-YEAR ARCHITECTURE REVIEW

“Review architecture under the assumption the platform must evolve for decades.

Imagine current providers disappear.

Evaluate replacement of:
- Google
- Zoom
- Microsoft
- Paystack
- Flutterwave
- FCM
- Current object storage
- Current AI provider
- Current frontend/mobile technologies

Identify provider coupling.

Evaluate future support for:
- Competency education
- Hybrid schooling
- Personalized learning
- AI assistance
- International curricula
- Verifiable credentials
- Multiple countries/currencies
- Unknown future interfaces

Refactor abstractions only where evidence shows dangerous coupling.

Do not build speculative unnecessary complexity.”

There is one additional “prompt” I would use after EVERY major phase. Call it your Gate Prompt:

“Stop feature development.

Review everything implemented in this phase against MASTER_PRODUCT_SPEC.md.

Run:
- Unit tests
- Integration tests
- Authorization tests
- Tenant-isolation tests
- Security tests
- Migration checks
- Static analysis
- Type checking
- Dependency/security scans

List:
1. Requirements completely satisfied.
2. Requirements partially satisfied.
3. Requirements not implemented.
4. Security risks.
5. Technical debt.
6. Failing tests.
7. Database migration risks.
8. Changes you recommend before proceeding.

Do not hide failures and do not mark incomplete work complete.”
