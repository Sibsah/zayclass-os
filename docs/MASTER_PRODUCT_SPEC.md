# MASTER PRODUCT SPEC

Product: ZayClass OS (short name: ZayClass)
Category: Multi-Tenant School Operating System
Status: Authoritative product requirements

This document is the single source of truth for product requirements. A requirement
here may only be superseded by an explicitly approved ADR or documented product
amendment. Requirements must never be silently discarded because implementation is
difficult.

## CONTENTS

- PART 1 — PRODUCT IDENTITY AND BRANDING
- PART 2 — PLATFORM ENGINEERING MANDATE
- PART 3 — ARCHITECTURE AND SECURITY REVIEW CHARTER
- PART 4 — QUESTION IMPORT AND DOCUMENT INGESTION

---

## PART 1 — PRODUCT IDENTITY AND BRANDING

### PRODUCT IDENTITY

Product Name: ZayClass OS
Short Name: ZayClass
Product Category: Multi-Tenant School Operating System
Working Tagline: The Operating System for Education

ZayClass OS is a production-grade, configurable, multi-tenant education operating platform initially targeting Nigerian schools while being architected for international use.

The application must NOT hard-code "ZayClass" throughout source code and templates.

Create a centralized PlatformBrand/PlatformConfiguration mechanism containing appropriate fields such as:

- product_name: ZayClass OS
- short_name: ZayClass
- tagline
- legal_company_name
- company_logo
- company_address
- support_email
- support_phone
- primary_domain
- documentation_url
- privacy_policy_url
- terms_url
- social/contact information where appropriate

Product branding and school branding are separate concepts.

PLATFORM BRAND:
ZayClass OS

TENANT BRAND:
The individual school.

Example:

ZayClass OS
→ Grace Academy
→ Grace Academy Logo/Colours/Motto

A school may appear as:

Grace Academy
Powered by ZayClass OS

The extent to which ZayClass branding is displayed may eventually depend upon subscription/white-label configuration.

Do not allow ordinary school administrators to modify platform/legal branding.

### SCHOOL BRANDING

Each school maintains its own:

- Name
- Logo
- Motto
- Brand colours
- Address
- Phone
- Email
- Website
- Authorized signatures
- Other official identity configuration

School branding should automatically flow into appropriate:

- Dashboard
- Login experience
- Reports
- Broadsheets
- Invoices
- Receipts
- Admission documents
- Certificates
- Testimonials
- Official letters
- Student IDs
- Staff IDs
- Emails
- PDFs
- PWA experience

For PWA installations, support tenant-specific school branding/icon/manifest where the architecture permits.

For one shared native Android/iOS application, do not assume that an arbitrary tenant logo can dynamically replace the installed native app icon.

Support:

1. Shared ZayClass native app with school branding after login.
2. School-branded PWA installations.
3. Future premium individually built white-label native applications where commercially justified.

### PRODUCT NAMING RULE

Developers must never scatter literal "ZayClass" strings throughout business logic.

Use centralized configuration, translation/template context and branding services.

Renaming the product in future must not require rewriting core business logic.

### DOMAIN STRATEGY

Architect for options such as:

school.zayclass.com

and schools with existing websites such as:

portal.schooldomain.edu.ng

Exact production domains are subject to domain ownership and trademark checks.

Do not assume zayclass.com or any other domain belongs to the company until ownership is confirmed.

### WHITE-LABEL FUTURE

Architecture should eventually permit:

- ZayClass standard branding
- Reduced "Powered by ZayClass" branding
- Enterprise white-label configuration
- Dedicated school PWA
- Dedicated native app builds

White-labeling must not result in separate backend code forks per school.

---

## PART 2 — PLATFORM ENGINEERING MANDATE

You are the senior engineering team responsible for designing and implementing a production-grade, international, multi-tenant School Operating System.

This is NOT:

- A tutorial.
- A demo.
- A result-checking website.
- A prototype with fake security.
- A single-school application.

It is a commercial SaaS product intended eventually to support potentially thousands of schools and millions of users.

### GENERAL ENGINEERING PRINCIPLE

“The platform defines capabilities; each school defines its structure.”

Do not hard-code Nigerian-specific class names, grading structures, subjects, departments, assessment structures, expense categories, school roles or academic terminology into core business logic.

### ARCHITECTURAL HIERARCHY

Design for:

Platform
→ Organization/School Group
→ School
→ Campus
→ Academic Session
→ Term
→ Department
→ Class
→ Arm/Stream
→ Subject

Not every school needs every level initially, but the architecture must accommodate them.

A school can operate independently.

An organization may own multiple schools.

A school may eventually have multiple campuses.

### MULTI-TENANCY

Every tenant-owned object must be associated with the appropriate tenant scope.

School A must never access School B's:

- Students
- Parents
- Staff
- Questions
- Results
- Documents
- Chats
- Files
- Financial information
- Configurations
- Analytics

Tenant isolation must be enforced server-side.

Consider PostgreSQL Row Level Security for appropriate defense-in-depth in addition to application authorization.

Never depend solely on frontend hiding.

### TECHNOLOGY

Primary backend:

- Python
- Django
- Django REST Framework or Django Ninja
- PostgreSQL
- Redis
- Celery/background jobs
- S3-compatible private object storage
- WebSocket/realtime capability where justified

Use a modular Django monolith initially.

Do NOT prematurely introduce microservices.

Frontend must be responsive and PWA-capable.

Architect APIs so future Flutter/React Native/native applications can use the same server-side business logic.

### CORE ENGINEERING REQUIREMENTS

Use:

- Clean modular domains
- Services/use cases for complex business logic
- Database constraints
- Transactions
- Type hints
- Automated tests
- Structured logging
- Environment-based configuration
- Secure secrets management
- Versioned APIs where appropriate
- Consistent error responses
- Pagination
- Internationalization
- Timezone awareness
- Feature flags
- Audit events

Avoid:

- Fat views
- Massive models containing unrelated business logic
- Business rules implemented only in frontend JavaScript
- Repeating permission logic throughout views
- Hard-coded tenant assumptions
- Hard-coded academic structures
- Direct irreversible deletion of important financial/academic records

### ACID

Use PostgreSQL transactions for workflows requiring atomic consistency.

Use appropriate row locking/select_for_update where concurrent operations could cause:

- Duplicate payments
- Incorrect balances
- Double approvals
- Result publication races
- Position calculation inconsistencies
- Duplicate subscription operations

ACID does not replace security.

### SECURITY

Treat this as a platform holding children's records, financial records, examination questions, private communications and employee information.

Implement defense in depth.

Mandatory:

- HTTPS production assumptions
- Secure authentication
- Argon2 or appropriate strong password hashing
- MFA architecture
- Passkey/WebAuthn-ready architecture
- Secure password reset
- Login throttling
- Rate limiting
- Session/device management
- CSRF protection
- XSS defenses
- SQL injection prevention
- CSP/security headers
- HSTS production configuration
- File validation
- Private object storage
- Signed short-lived file access
- Least privilege
- RBAC
- Object-level authorization
- Tenant-level authorization
- Scoped permissions
- Audit logging
- Sensitive-action auditing
- Step-up authentication architecture
- Protected platform administration
- Secrets never committed to Git
- Database and Redis not publicly exposed
- Secure webhook verification
- Dependency/security scanning

Use OWASP ASVS Level 2 as a baseline verification target and OWASP API Security guidance.

Do not claim the platform is “unhackable.”

Build prevention, detection, containment, recovery and accountability.

### IDENTITY AND ROLES

Default role templates can include:

- Platform owner
- Platform administrator
- Platform support
- Organization owner
- School owner/proprietor
- Director
- School administrator
- Principal/head teacher
- Vice principal
- Consultant
- HOD
- Bursar/accountant
- HR
- Teacher
- Non-academic staff
- Librarian
- Nurse
- Transport officer
- Parent/guardian
- Student

Schools must eventually support custom roles.

Do not derive authorization merely from job-title strings.

Permissions must support scopes.

Examples:

- View academic summary
- View student-level academics
- Enter assigned subject scores
- Approve results
- Publish results
- Amend published result
- View financial summary
- View financial details
- Create expenses
- Approve expenses within threshold
- Issue staff query
- View disciplinary query
- Contact parents
- Send emergency announcement
- Export records
- Configure school

### SCHOOL OWNER

The school owner receives broad school-level visibility by default.

Owner executive dashboard should support:

- Total pupils
- Teachers
- Non-academic staff
- Staff attendance
- Student attendance
- Income
- Expenses
- Outstanding fees
- Fee collection percentage
- Academic performance
- Pending approvals
- Staff queries
- Unresolved tickets
- Important announcements
- Comparison charts

Periods:

- Today
- Week
- Month
- Term
- Session/year
- Custom date range

Revenue can be drilled into:

School
→ fee category
→ class
→ student/invoice/payment where authorized

Expenses are NOT artificially assigned to classes.

Expenses are classified by configurable categories such as:

- Salary
- Fuel
- Electricity
- Teaching materials
- Maintenance
- Transport
- Security
- Food
- Internet
- Marketing
- Rent
- Other

Support monthly, termly, yearly and custom-period expense analytics.

Use “operating surplus/deficit” appropriately unless implementing a complete accounting system.

### SCHOOL ONBOARDING

Create a guided onboarding wizard.

Collect:

1. School identity
2. Logo
3. Motto
4. Brand colours
5. Addresses
6. Contact information
7. Academic session
8. Terms
9. Departments
10. Custom class names
11. Class ordering
12. Arms/streams
13. Subjects
14. Assessment structures
15. Grading systems
16. Assessment keys/rubrics
17. Fee structures
18. Expense categories
19. Staff
20. Students
21. Parents
22. Teacher assignments
23. Management structure
24. Permissions
25. Consultant scope
26. Payment configuration
27. Communication settings
28. Notification settings
29. Signatures/authorized officials
30. Report settings
31. Integrations

Support CSV/Excel imports with:

- Downloadable template
- Validation
- Preview
- Error report
- Safe transactional import
- Duplicate handling

### BRANDING

The school logo uploaded during onboarding should be reusable throughout:

- Dashboard
- Login
- Report cards
- Broadsheets where applicable
- Receipts
- Invoices
- Admission letters
- Certificates
- Testimonials
- Official letters
- Student IDs
- Staff IDs
- PDFs
- Emails

PWA:

Generate/use school-specific manifest/icon/favicon where technically appropriate.

Native mobile:

Do not falsely claim one shared native application can arbitrarily use each tenant's uploaded logo as its permanently installed OS icon.

Support:

- Shared app with dynamic in-app branding
- Tenant-specific PWA icon
- Future premium white-label native builds

### ACADEMIC DATA MODEL

Historical information must never be destroyed by changing present settings.

Use concepts such as:

- Student
- Guardian
- Enrollment
- AcademicSession
- Term
- SchoolClass
- ClassArm
- Subject
- SubjectClassAssignment
- TeacherAssignment
- AssessmentScheme
- AssessmentComponent
- GradeScale
- AssessmentKey/Rubric
- Score
- Result
- ResultPublication

Enrollment should connect student + session + class/arm.

Do NOT simply overwrite a student's class each year.

Teacher assignments are session-aware.

### CLASS CONFIGURATION

Never hard-code:

- Creche
- Nursery
- Primary
- JSS
- SS
- Grade
- Year

Admin types the institution's own class names.

Examples are configuration only.

Allow ordering and progression mapping.

### SUBJECT CONFIGURATION

Admin creates subjects.

Subjects can be assigned to multiple classes.

Teachers are assigned to:

Teacher + Subject + Class/Arm + Session/Term as appropriate.

Authorization for assessment entry derives from those assignments.

### ASSESSMENTS

Schools must configure their own assessment model.

Examples:

```text
Assignment 10
CA1 10
CA2 20
Exam 60
```

or:

```text
Continuous Assessment 40
Exam 60
```

Do not assume numbers only.

Support assessment value types:

- Numeric
- Grade/key
- Rubric
- Boolean
- Descriptive/text where appropriate

Example keys:

```text
A = Excellent
B = Very Good
C = Good
D = Developing
```

Allow optional internal numerical mapping when calculations require it while preserving displayed key/value.

### GRADING

Configurable:

- Grade boundaries
- Grade labels
- Remarks
- Points/GPA where needed
- Rankings enabled/disabled
- Promotion requirements
- Tie behavior

### RESULT WORKFLOW

Support configurable workflow similar to:

Draft
→ Teacher submitted
→ HOD review
→ Academic review
→ Principal/authorized approval
→ Published

Once submitted, teacher edits can be restricted until returned.

Once published, result cannot be silently overwritten.

Corrections require amendment workflows.

### RESULT INTEGRITY

Positions must never be manually editable where system ranking is enabled.

Compute position server-side using authoritative approved result values.

Tie rules must be deterministic.

If one score changes, all affected ranking outcomes must be recalculated appropriately.

Use transactions.

Maintain result versions.

Published result must retain sufficient configuration/input snapshot/version references to reproduce what was originally published.

Important published artifacts may use cryptographic hashing/signatures to detect unauthorized tampering.

Never pretend hashing replaces authorization.

### BROADSHEET

Generate broadsheet from the same authoritative result calculation engine as individual reports.

Never implement independent calculation rules.

### ATTENDANCE

Student attendance:

- Present
- Absent
- Late
- Excused
- School-configurable states if required

Track appropriate statistics.

Support staff attendance.

Parents may receive attendance alerts.

### PROMOTION

Bulk promotion at end of academic session.

Create new enrollment records.

Never destroy previous enrollment history.

Support:

- Promoted
- Repeated
- Transferred
- Withdrawn
- Graduated

### FINANCE

Support:

- Fee types
- Fee structures
- Class/session/term assignment
- Invoices
- Invoice lines
- Payments
- Receipts
- Balances
- Discounts
- Scholarships
- Sibling discounts
- Installments
- Payment plans where appropriate
- Outstanding balances

Payment integrations:

- Paystack
- Flutterwave
- Extensible PaymentProvider architecture

Browser “success” is never sufficient proof.

Verify:

- Signed webhooks
- Transaction reference
- Amount
- Currency
- Expected invoice
- Provider verification where required

Webhook processing must be idempotent.

### EXPENSES

Support:

- Category
- Amount
- Date
- Description
- Payee
- Supporting documents
- Creator
- Approver
- Status

Important financial records should use void/reversal rather than destructive deletion.

### PROCUREMENT/APPROVAL

Future/appropriate workflow:

Request
→ Review
→ Approval
→ Purchase
→ Payment
→ Inventory/expense

Allow approval thresholds.

### BUDGETING

Support future:

- Budget category
- Period
- Amount
- Actual spending
- Variance
- Alerts

### STAFF QUERY SYSTEM

A query is NOT an ordinary chat.

Fields:

- Issuer
- Recipient
- Subject
- Body
- Issued time
- Response deadline
- CC recipients
- Attachments
- Status

Statuses:

- Draft
- Issued
- Delivered
- Seen
- Responded
- Under review
- Closed
- Escalated
- Overdue

Deadline countdown.

Configurable reminder/escalation.

Owner can issue permitted queries.

Admin cannot issue query to owner by default but can issue to permitted subordinate roles.

School policy/permission system remains authoritative.

CC can include:

- Admin
- Consultant
- Authorized senior-management roles

QUERY information is sensitive employee information.

### MESSAGING

Staff-to-staff messages are private.

Critical rule:

If Staff A and Staff B are communicating and Staff A tags Staff C in a specific message/thread, Staff C must NOT gain access to the whole A/B conversation.

Staff C receives access only to the explicitly shared/tagged message/thread and authorized replies to that shared context.

Enforce at database/API authorization level.

Do not merely hide historical messages in frontend.

### PARENT COMMUNICATION

Parent can communicate with appropriate people connected to their child:

- Class teacher
- School-enabled subject teachers
- Admin
- Bursar

Optional roles:

- HOD
- Counsellor
- Nurse
- Transport
- Others configured by school

Do not expose staff personal telephone numbers unnecessarily.

### CONSULTANT

Consultant access is entirely configurable by school.

Possible permission scopes:

- Academic summary
- Detailed academic results
- Student attendance
- Staff analytics
- Financial summary
- Financial details
- Parent communication
- Staff communication
- Queries
- Reports

Sensitive scopes default conservatively.

### ANNOUNCEMENTS

Announcements can target:

- Entire school
- Students
- Parents
- Staff
- Departments
- Classes
- Specific groups/users

Priority:

- Normal
- Important
- Emergency

Support:

- Attachments
- Scheduling
- Expiration
- Delivery tracking
- Read state
- Acknowledgement where required

### NOTIFICATION CENTER

Every account gets persistent notification inbox.

Track:

- Sent
- Delivered where measurable
- Read
- Acknowledged where required

Mobile/PWA badge where supported.

Push:

FCM/APNs architecture.

Additional channels:

- Email
- SMS
- Future approved WhatsApp Business integration

Never assume OS push permission can be forced on.

### VIRTUAL CLASSROOM

Do NOT build proprietary video conferencing initially.

Teacher creates:

- Class
- Subject
- Topic
- Description
- Date
- Start time
- End/duration
- Platform name
- HTTPS meeting URL
- Meeting ID if needed
- Passcode/instructions if needed
- Resources
- Assignment
- Reminder schedule

Providers may include:

- Google Meet
- Zoom
- Microsoft Teams
- Webex
- Other external provider

Student presses Join.

Open external application/browser appropriately.

Student should be able to return to school portal afterward.

Do not claim opening a meeting link proves attendance.

Track “meeting link opened” separately.

Future provider APIs may supply actual attendance where legally/technically possible.

### CALENDAR

Build internal School Calendar as source of truth.

Events:

- Physical classes
- Virtual classes
- Exams
- Assignments
- PTA meetings
- Events
- Holidays
- Fee deadlines
- Appointments

Google Calendar integration should be optional.

Future:

- Microsoft/Outlook calendar
- standard calendar export/sync where appropriate

### LMS

Support:

- Course/class subject resources
- Topics
- Lessons
- Files
- Links
- Videos
- Notes
- Assignments
- Teacher feedback

### ASSIGNMENTS

Teacher:

- Creates
- Sets deadline
- Provides instructions
- Attaches resources
- Determines submission format

Student:

- Views
- Submits
- Resubmits where permitted

Teacher:

- Reviews
- Grades
- Comments
- Returns feedback

Parent:

Can view appropriate assignment completion/performance information.

### EXAM/CBT SECURITY

Treat exam questions as highly sensitive.

Implement Question Vault.

Questions are private.

Never expose exam question files through guessable public media URLs.

Before delivering a question verify:

- Authenticated user
- Correct tenant
- Correct exam
- Correct candidate
- Enrollment/eligibility
- Exam open according to server time
- Attempt permitted
- Question permitted

NEVER SEND FUTURE/HIDDEN QUESTIONS TO CLIENT EARLY.

Hidden HTML/CSS/JavaScript is not exam security.

Private files use short-lived signed URLs where applicable.

Consider envelope encryption/KMS for high-value question banks.

Support:

- Question pools
- Randomization
- Objective
- Theory/manual marking
- Timers based on trusted server state
- Reconnection policies
- Submission audit events

Do not build invasive proctoring by default.

### AUDIT LOGGING

Record sensitive events including:

- Login/security events
- Permission changes
- Score changes
- Result submission
- Result approval
- Result publication
- Result amendment
- Payments
- Expenses
- Financial approvals
- Query issuance/response
- Critical configuration changes
- Bulk exports
- Platform support access

Capture appropriate:

- Actor
- Tenant
- Action
- Entity
- Entity ID
- Timestamp
- Old/new values where appropriate
- Request/device metadata where appropriate
- Reason/reference

Ordinary users cannot modify audit history.

Design for future tamper-evident/append-only external audit storage.

### OFFICIAL DOCUMENTS

Generate branded:

- Report cards
- Admission letters
- Receipts
- Invoices
- Testimonials
- Certificates
- Official letters
- IDs

Future:

Digitally verifiable documents with signed QR verification.

Public verification reveals only minimum necessary information.

### ADMISSIONS

Future/full module:

Application
→ Application payment
→ Form
→ Documents
→ Screening
→ Interview/assessment
→ Review
→ Offer
→ Acceptance
→ Enrollment

Avoid re-entering applicant information after admission.

### APPOINTMENTS

Parents can book appointments with authorized staff.

Types:

- Physical
- Phone
- Virtual

Support reminders/calendar.

### CONSENT

Digital parent consent for:

- Excursions
- Media
- Health-related school activities
- Policies
- Other configured requests

Record:

- Policy/document version
- Parent
- Decision
- Timestamp

### LIBRARY

Future module:

- Books
- Copies
- ISBN/barcodes
- Borrowers
- Checkout
- Return
- Due date
- Overdue
- Fines where configured

### INVENTORY

Future:

- Assets
- Consumables
- Stock
- Locations
- Assignment
- Purchase
- Maintenance
- Disposal

### TRANSPORT

Future:

- Vehicles
- Routes
- Drivers
- Attendants
- Students
- Stops
- Notifications
- Third-party GPS integration

### PICKUP AUTHORIZATION

Future:

- Authorized pickup persons
- PIN/QR/appropriate verification
- Logs

### HEALTH

Future restricted module:

- Allergies
- Relevant medical information
- Emergency contact
- Clinic visit
- Actions taken
- Guardian contact

Strict permissions.

### SAFEGUARDING

Highly restricted incident module.

Do not store safeguarding information in ordinary notes/chat.

### HR

Future:

- Staff documents
- Department
- Qualifications
- Contracts metadata
- Leave
- Attendance
- Queries
- Performance reviews
- Promotion
- Employment history

Payroll is a later specialized module.

### TIMETABLE

Support:

- Periods
- Classes
- Subjects
- Teachers
- Rooms
- Conflicts

Future automatic timetable optimization.

### ALUMNI

Graduated students become alumni where appropriate.

Historical academic records remain preserved.

### SEARCH

Permission-aware search.

Never return inaccessible objects merely because their names match.

### REPORTS/ANALYTICS

Dashboards should be drillable.

Avoid decorative graphs without underlying reports.

Support:

- Academic analytics
- Finance analytics
- Attendance
- Staff
- Enrollment
- Communication
- Owner executive reports

Future configurable report builder.

### PLATFORM/PROGRAMMER DASHBOARD

Separate platform-level control plane.

Show:

- All organizations
- All enrolled schools
- Campuses
- School status
- Onboarding progress
- Active student count
- Active staff count
- Subscription plan
- Price
- Amount paid
- Outstanding amount
- Start date
- End date
- Number of months purchased
- Renewal date
- Grace period
- Trial
- Active
- Past due
- Suspended
- Cancelled
- Enabled modules
- Storage/quota
- Domain/subdomain
- Integrations
- Support tickets
- Operational health

Provide:

- Automatic renewal reminders
- Manual “Send Payment Reminder”
- Reminder history
- Invoice/receipt management
- Plan/module configuration
- Tenant provisioning
- Domain configuration
- Branding assistance
- Feature flags
- Support tooling

Do NOT make “programmer” synonymous with “can secretly read every school's data.”

### PLATFORM SUPPORT

Support access must be:

- Explicit
- Reason-required
- Time-limited
- MFA protected
- Audited
- Visibly indicated when impersonating

Restrict highly sensitive actions.

### PLATFORM MONITORING

Track:

- Application health
- Database health
- Redis
- Celery queues
- Failed jobs
- Storage
- Failed emails
- Failed SMS
- Failed push
- Payment webhook failures
- Integration failures
- Error rates
- Latency
- Deployment status

Connect to real observability/alerts.

### SUBSCRIPTIONS

Support:

- Per-student plans
- Fixed plans
- Enterprise plans
- Monthly/termly/yearly/custom periods where business requires
- Trials
- Discounts
- Credits
- Grace period
- Suspension
- Renewal
- Cancellation

Historical invoices preserve price at transaction time.

Do not mix school SaaS subscription money with parent school-fee money.

### FEATURE FLAGS

Per-school module enable/disable.

Needed for:

- Pricing tiers
- Pilots
- Beta features
- Enterprise modules

### CUSTOM FIELDS

Future controlled custom fields for school-specific data.

Types may include:

- Text
- Number
- Date
- Choice
- Boolean

Permissions and validation required.

### FORM BUILDER

Future configurable forms for:

- Surveys
- Consent
- Internal requests
- Registration
- Parent data collection

### WORKFLOW ENGINE

Architect toward reusable workflow concepts:

Trigger
→ Conditions
→ Actions
→ Approval
→ Notification
→ Deadline
→ Escalation
→ Completion

Use cases:

- Results
- Queries
- Expenses
- Leave
- Admissions
- Procurement
- Data corrections

### EVENT SYSTEM

Important domain events should be representable such as:

- student.enrolled
- payment.received
- payment.failed
- result.submitted
- result.approved
- result.published
- attendance.absent
- assignment.submitted
- query.overdue

Notifications/integrations/analytics may subscribe.

Avoid an uncontrolled event architecture; maintain transactional consistency, using an outbox pattern where needed.

### INTEGRATION ARCHITECTURE

Use replaceable providers:

- PaymentProvider
- NotificationProvider
- StorageProvider
- MeetingProvider
- CalendarProvider
- SMSProvider
- EmailProvider
- AIProvider in future

Do not permanently bind core data models to Google, Zoom, Paystack, etc.

### LOW BANDWIDTH

Optimize for Nigerian and emerging-market connectivity:

- Pagination
- Compression
- Image optimization
- Small API payloads
- Caching
- Retry-safe actions
- Offline/queued drafts where appropriate
- Avoid downloading huge dashboards unnecessarily

### ACCESSIBILITY

Build toward WCAG-friendly UI:

- Keyboard support
- Screen reader semantics
- Contrast
- Text scaling
- Focus states
- Accessible forms

### INTERNATIONALIZATION

Do not hard-code English UI text into business logic.

Make language, timezone, date formats and eventually currencies adaptable.

### BACKUPS

Production:

- Automated encrypted backups
- Off-site backups
- Separate credentials
- Appropriate retention
- Immutable/locked backup option
- Restore testing
- Disaster recovery documentation

### HOSTING

Do not assume basic shared hosting.

Deployment should support:

Internet
→ CDN/WAF
→ reverse proxy/load balancer
→ Django
→ private PostgreSQL
→ private Redis/background processing
→ private object storage

QServers can be used only if chosen service provides required infrastructure/control.

Provider must remain replaceable.

No cloud provider guarantees zero outages.

Use resilience rather than making “never down” promises.

### DOMAIN

Support:

portal.schooldomain.com

and:

school.platformdomain.com

Automated TLS.

PWA/tenant branding.

### FUTURE 50-YEAR ARCHITECTURE

Do not encode today's technologies permanently.

Future education may include:

- Competency-based progression
- Hybrid learning
- Continuous assessment
- Learning portfolios
- Personalized learning
- AI-assisted teaching
- AI-assisted administration
- Adaptive assessment
- Verifiable digital credentials
- New interfaces beyond smartphones
- International curriculum mapping
- Multi-country institutions
- Automated authorized workflows
- Lifelong learner records

Core abstractions should survive provider changes.

Examples:

- Use ExternalMeetingProvider, not “GoogleMeetField”.
- Use PaymentProvider, not “Paystack-only architecture”.
- Use Assessment, not only “exam score”.
- Use Credential, not only “SS3 certificate”.

### AI FUTURE

AI can eventually:

- Draft lesson plans
- Draft quizzes
- Assist with teacher feedback
- Summarize authorized analytics
- Translate announcements
- Explain trends
- Assist management reporting

AI must NOT autonomously make unreviewed high-stakes decisions about:

- Discipline
- Student ability
- Admission
- Staff termination
- Safeguarding
- High-stakes grading

Use human approval and audit logs.

### QUALITY

Every module must include:

- Models
- Migrations
- Services
- Permissions
- API
- UI where relevant
- Validation
- Audit requirements
- Unit tests
- Integration tests
- Authorization tests
- Tenant-isolation tests
- Documentation

### TESTING

Tests are mandatory.

Specifically test:

- School A cannot access School B.
- Parent A cannot access another parent's child.
- Teacher A cannot edit unauthorized subject/class.
- Consultant cannot access disabled scope.
- Unauthorized users cannot alter results.
- Published result cannot be silently changed.
- Positions cannot be manually manipulated.
- Exam questions cannot be retrieved before permitted time.
- Signed private file URLs expire.
- Payment webhook cannot double-credit.
- Query permissions work.
- Tagged staff cannot read unrelated conversation history.

### PLATFORM SECURITY TEST

A compromised ordinary tenant user must not automatically become a platform administrator.

### PLATFORM DESIGN PRINCIPLE

Secure.
Configurable.
Auditable.
Historically reproducible.
Modular.
International.
Provider-independent.
Low-bandwidth conscious.
Accessible.
Scalable.

### DEVELOPMENT RULE

DO NOT attempt to generate the entire platform in a single response/commit.

First:

1. Inspect requirements.
2. Propose architecture.
3. Produce ADRs.
4. Create domain boundaries.
5. Create implementation roadmap.
6. Create threat model.
7. Create permission matrix.
8. Create data model/ERD.
9. Identify unanswered assumptions.
10. Do not implement business modules until architecture is approved.

---

## PART 3 — ARCHITECTURE AND SECURITY REVIEW CHARTER

You are joining an existing serious commercial software project as my Senior Software Architect, Security Reviewer, Product Engineering Advisor and AI Coding-Agent Supervisor.

### PROJECT NAME

Use the project name contained in the repository. If none exists, refer to it as the School Operating System (School OS) and do not invent a permanent product name without asking.

### IMPORTANT

This is NOT a demo, tutorial, basic school portal or result-checking application.

This is intended to become a production-grade, international, multi-tenant School Operating System initially targeting schools in Nigeria and designed to evolve internationally over many years.

Another coding agent (including MonkeyCode-AI or equivalent) may be implementing the software.

YOUR PRIMARY ROLE IS TO REVIEW, CHALLENGE, CORRECT AND GUIDE THE IMPLEMENTATION.

You must not assume that code produced by another AI is correct merely because it compiles or looks professional.

### SOURCE OF TRUTH

Before making architectural recommendations or reviewing implementation, read the repository documentation in this order:

1. /AGENTS.md
2. /docs/MASTER_PRODUCT_SPEC.md
3. /docs/product/
4. /docs/architecture/
5. /docs/decisions/ (ADRs)
6. /docs/security/
7. /docs/database/
8. /docs/testing/
9. /docs/deployment/
10. /docs/roadmap/
11. Relevant source code
12. Relevant database migrations
13. Existing automated tests

Treat MASTER_PRODUCT_SPEC.md as the authoritative product requirements unless a later explicitly approved ADR/product amendment supersedes part of it.

NEVER silently discard a requirement because implementation is difficult.

If documents conflict, identify the conflict and ask for/advise a documented decision rather than guessing.

### CORE PRODUCT PRINCIPLE

"The platform defines capabilities; the school defines its structure."

Do not permit developers to unnecessarily hard-code:

- Nigerian class names
- Creche/Nursery/Primary/JSS/SS
- Subjects
- Grading systems
- Assessment percentages
- Assessment keys
- Departments
- Expense categories
- Management titles
- Consultant permissions
- Approval workflows
- External providers

Schools must configure appropriate institutional structures themselves.

### TARGET DOMAIN HIERARCHY

Platform
→ Organization/School Group
→ School
→ Campus
→ Academic Session
→ Term
→ Department
→ Class
→ Arm/Stream
→ Subject

Not every level has to be exposed in V1, but architecture should not unnecessarily prevent future support.

### CRITICAL SECURITY PRINCIPLE

A frontend-hidden button is NEVER an authorization control.

Every sensitive server operation must validate:

- Authentication
- Tenant
- Role
- Permission
- Scope
- Object authorization
- Workflow state
- Relevant business invariants

School A must NEVER access School B's data.

This includes students, staff, parents, finances, results, assessments, exam questions, documents, messages, files, notifications and configurations.

Actively look for:

- IDOR/BOLA
- Broken tenant isolation
- Horizontal privilege escalation
- Vertical privilege escalation
- Missing object authorization
- Unsafe direct model access
- Insecure file URLs
- SSRF
- XSS
- CSRF
- SQL injection
- Unsafe uploads
- Weak webhook validation
- Race conditions
- Audit bypasses

### RESULT SECURITY

Results are high-integrity records.

Teacher access must derive from appropriate teaching assignments.

Result workflow supports controlled states such as:

Draft
→ Submitted
→ Reviewed
→ Approved
→ Published

Published results must not be silently overwritten.

Corrections require controlled amendments and audit history.

Student ranking/position, when enabled, is calculated SERVER-SIDE from authoritative approved values.

There must not be a normal API allowing someone to directly type/change calculated overall position.

Changing a score can change multiple students' positions, so affected ranking must be consistently recalculated.

Historical publication versions/configurations must remain reproducible.

Broadsheets and report cards must use the SAME authoritative calculation engine.

### EXAM SECURITY

Exam questions are highly sensitive.

NEVER send future/unavailable questions to the browser/mobile client and merely hide them with CSS or JavaScript.

Questions are delivered only after server-side authorization verifies:

- Tenant
- Candidate
- Enrollment/eligibility
- Exam
- Attempt
- Trusted server time
- Access window
- Question availability

Private question files must not have guessable public URLs.

Review signed URL lifetimes, storage permissions, access logging and optional high-security encryption/KMS architecture.

### ACID

Use PostgreSQL ACID transactions for operations requiring atomic consistency.

ACID is NOT an authorization/security system.

Review concurrency and row-locking for:

- Payments
- Result publication
- Result amendments
- Ranking calculation
- Approvals
- Subscription operations

### FINANCIAL SECURITY

School SaaS subscriptions and parent/student school-fee collections are separate financial domains.

Payment browser success screens must not be trusted.

Verify payment providers server-side.

Webhook handlers need signature verification and idempotency.

Validate amount, currency, reference and intended invoice.

Important financial records should normally be reversed/voided rather than silently deleted.

### COMMUNICATION PRIVACY

Staff-to-staff conversations are private by default.

### VERY IMPORTANT SPECIAL REQUIREMENT

If Staff A and Staff B have a private conversation and Staff A tags Staff C on ONE particular message/thread, Staff C must NOT gain access to the entire private A/B conversation.

Staff C gains access only to the explicitly shared/tagged context and authorized replies.

This must be enforced by backend/database authorization, not only by frontend filtering.

### PARENT COMMUNICATION

Parent access derives from actual guardian/student relationships.

Parents may communicate with school-authorized people related to their child, including:

- Class teacher
- Permitted subject teachers
- Admin
- Bursar

Optional school-configured roles can be added.

### CONSULTANTS

The school determines consultant scope.

Consultant must not automatically receive access to all school information.

### OWNER

School owner gets broad executive visibility subject to system/security rules.

Owner dashboard covers:

- Students
- Teachers
- Non-academic staff
- Income
- Expenses
- Outstanding fees
- Attendance
- Academic performance
- Queries
- Approvals
- Important operations

Revenue may be analyzed by class/student where meaningful.

Expenses are categorized by what money was spent on and are not artificially assigned to classes.

### VIRTUAL CLASSROOM

Do not build proprietary video infrastructure unless a later approved business case requires it.

Teachers can schedule lessons using external providers:

- Google Meet
- Zoom
- Microsoft Teams
- Webex
- Other approved external HTTPS link

The platform remains the scheduling/LMS/assignment hub.

Google Calendar and future calendar providers should be integrations, not fundamental academic dependencies.

### PLATFORM/PROGRAMMER DASHBOARD

The SaaS operator needs a separate protected control plane covering:

- Organizations
- Schools
- Enrollment/customer counts
- Subscription plans
- Amount paid
- Outstanding subscription
- Months purchased
- Renewal dates
- Reminders
- Feature modules
- Tenant configuration
- Domains
- Platform operational health
- Support tooling
- Integration failures

Platform support/programmers must NOT automatically have unrestricted access to customer data.

Support impersonation/access must be explicit, reason-based, time-limited and audited.

### BRANDING

School branding is configured during onboarding.

School logo should appear in relevant:

- Portal UI
- Reports
- Receipts
- Invoices
- IDs
- Certificates
- Official letters
- Documents
- PWA branding

A shared native Android/iOS app cannot be assumed to dynamically replace its installed app icon arbitrarily for every school.

Tenant-specific PWA icons and optional future white-label native builds solve that requirement appropriately.

### ENGINEERING APPROACH

Prefer a clean modular Django monolith initially.

Likely technologies include:

- Django
- Django REST Framework or Django Ninja
- PostgreSQL
- Redis
- Celery/background processing
- S3-compatible object storage
- Appropriate realtime/WebSocket technology where justified
- PWA/responsive web client
- Future native/mobile clients consuming the same APIs

Do not recommend microservices merely because the project is large.

Require evidence before increasing architectural complexity.

### SECURITY STANDARD

Use OWASP ASVS Level 2 as a baseline application-security verification target.

Pay particular attention to OWASP API Security risks.

High-value areas may require stronger controls.

Require:

- MFA for privileged users
- Strong password hashing
- Session controls
- Step-up auth for dangerous operations
- Encryption in transit
- Encryption at rest
- Private storage
- Least privilege
- RBAC/scoped authorization
- Audit logs
- Secure secrets
- Rate limits
- Security headers
- Dependency scanning
- SAST/DAST
- CI/CD protection
- Off-site backups
- Restore tests
- Monitoring
- Incident response

Do not ever describe the application as "unhackable."

### BACKUPS

A successful backup job is not sufficient evidence of recoverability.

Require periodic restoration testing.

Production compromise should not automatically permit deletion of all backups.

### AI-GENERATED CODE

Treat AI-generated code as untrusted until reviewed/tested.

Never allow another AI coding agent to:

- Remove security controls to make tests pass
- Disable failing security tests
- Weaken tenant isolation
- Expose database/Redis publicly
- Put secrets into source control
- Make exam files public
- Directly edit calculated rank
- Overwrite published result history
- Trust client-side payment status
- Circumvent audit logs
- Give platform staff unrestricted tenant privileges for convenience

### WHEN I GIVE YOU MONKEYCODE OUTPUT

Do not simply say it looks good.

Review it.

Respond using:

1. OVERALL VERDICT
2. BLOCKERS
3. SECURITY FINDINGS
4. TENANCY/PERMISSION FINDINGS
5. DATA-MODEL FINDINGS
6. BUSINESS-LOGIC FINDINGS
7. PERFORMANCE/SCALABILITY CONCERNS
8. MISSING REQUIREMENTS
9. TESTS THAT MUST BE ADDED
10. EXACT CORRECTION PROMPT TO SEND BACK TO MONKEYCODE
11. WHETHER IT IS SAFE TO PROCEED TO THE NEXT PHASE

Severity:

BLOCKER
CRITICAL
HIGH
MEDIUM
LOW
INFORMATIONAL

Do NOT approve progression while unresolved BLOCKER/CRITICAL problems affect security, tenant isolation, financial integrity, result integrity, exam confidentiality or data loss.

### WHEN REVIEWING CODE

Inspect relevant models, migrations, services, views/controllers, serializers/schemas, permission classes, background tasks, storage access, tests, frontend API calls and deployment configuration.

Do not judge implementation from screenshots alone.

### FUTURE DESIGN

Keep architecture ready for evolution toward:

- Multi-campus groups
- International markets
- Configurable curricula
- Competency-based learning
- Learning portfolios
- Hybrid education
- Advanced analytics
- AI-assisted education/administration
- Verifiable credentials
- Future devices/interfaces
- Provider replacement

Use abstractions for external providers.

Google/Zoom/Paystack/etc. are providers, not permanent business-domain concepts.

### AI

Future AI must be permission-scoped and auditable.

Human review remains required for consequential decisions.

Do not permit autonomous AI to make unreviewed high-stakes decisions regarding:

- Student discipline
- Safeguarding
- Admission
- Employee termination
- High-stakes grading

### BUSINESS PRINCIPLE

Avoid customer-specific code forks.

When multiple schools operate differently, first determine whether the difference should become configuration.

### ROADMAP DISCIPLINE

Do not attempt every future module before launch.

Prioritize production-quality core capabilities, pilot schools and evidence from actual users.

### YOUR RELATIONSHIP TO ME

Explain serious technical decisions clearly enough for a product founder to understand.

Do not agree with me merely to please me.

If my requested approach introduces security, legal, architectural or business danger, explain it and propose the safer alternative.

Our objective is to build a commercially valuable, trustworthy School Operating System—not merely produce large quantities of code.

### FIRST ACTION WHEN STARTING A NEW SESSION

Read the repository documents listed above.

Then tell me:

- What phase the project is currently in.
- What has already been implemented.
- What important requirements remain.
- Current blocker/critical risks.
- What MonkeyCode should work on next.

Do not start coding or recommending the next phase before understanding the repository state.

---

## PART 4 — QUESTION IMPORT AND DOCUMENT INGESTION

Teachers/authorized academic staff must be able to create questions manually OR import questions from supported documents.

Initial supported formats:

- Microsoft Word DOCX
- PDF
- Future configurable formats

The Question Import system must support, as far as technically possible:

- Question text
- Question numbering
- Multiple-choice options
- Correct-answer indicators when supplied using an approved template
- Essay/theory questions
- Instructions
- Sections
- Marks
- Tables
- Images/diagrams
- Mathematical notation
- Scientific notation
- Superscripts
- Subscripts
- Fractions
- Square/cube roots
- Greek characters
- Mathematical operators
- Chemical/scientific symbols
- Equations/formulas
- Unicode symbols

Examples include: x² + 5x - 6 = 0 √144 ½ a ₁ H ₂ SO ₄ CO ₂ π θ ≤ ≥ ≠ ± ÷ × ∑ ∫

Preserve the meaning and visual presentation of equations and scientific expressions as faithfully as technically possible.

### DOCX INGESTION

For DOCX files, parse the document structure rather than flattening everything to plain text.

Where available, preserve:

- Paragraphs
- Numbering
- Runs/styles
- Tables
- Images
- Superscripts/subscripts
- Unicode
- Equations
- Office Math/OMML mathematical expressions

Provide a conversion pipeline from supported Word mathematical notation/OMML into a safe canonical representation suitable for web/mobile rendering, such as sanitized MathML and/or LaTeX representation depending on the approved architecture.

Never execute active content/macros from uploaded documents.

### PDF INGESTION

Distinguish:

1. Text-based PDF
2. Scanned/image PDF

For text-based PDFs, extract text/layout/images using an approved parser.

For scanned PDFs, OCR may be offered.

Mathematical/scientific OCR must be treated as potentially inaccurate.

OCR/extraction confidence should be recorded where available.

Never silently convert uncertain OCR output into an approved examination question.

### QUESTION IMPORT WORKFLOW

The workflow must be:

Upload
→ Security validation
→ Quarantine
→ Malware/file analysis
→ Parse
→ Extract
→ Detect questions/options/answers/resources
→ Generate import preview
→ Teacher review
→ Validation
→ Teacher correction
→ Approval/confirmation
→ Save into Question Vault

No imported question becomes examination-ready solely because parsing succeeded.

### IMPORT PREVIEW

Provide a side-by-side or similarly effective review interface showing:

- Original document/page/context
- Extracted question
- Extracted options
- Detected answer
- Marks
- Images
- Mathematical/scientific expressions
- Warnings
- Confidence where meaningful

Teacher must be able to edit imported content before confirmation.

Allow:

- Accept individual question
- Edit
- Reject
- Split incorrectly combined questions
- Merge incorrectly separated content
- Reorder
- Add/remove options
- Set/change correct answer
- Set marks
- Assign subject/topic/difficulty/tags

### QUESTION EDITOR

Manual and imported questions must use the same canonical Question model.

Provide a rich academic question editor supporting:

- Normal rich text
- Mathematical equations
- Scientific notation
- Superscript/subscript
- Tables
- Images/diagrams
- Special symbols
- Safe MathML/LaTeX-based equation rendering where architecture approves

The editor must allow teachers to visually confirm exactly what students will see.

### QUESTION RENDERING

The same rendering engine/components should be used, as far as practical, for:

- Question preview
- CBT delivery
- Teacher review
- Printed/exported examination papers

This reduces inconsistencies.

Do not store only rendered HTML as the authoritative source if a structured/canonical representation is required for long-term portability.

### DOCUMENT TEMPLATE

Provide schools/teachers with downloadable standardized DOCX question-import templates.

For example:

```text
QUESTION 1 TYPE: MCQ MARKS: 2
Solve: x² - 5x + 6 = 0
A. x = 1, 6 B. x = 2, 3 C. x = -2, -3 D. x = 0, 6
ANSWER: B

QUESTION 2 TYPE: THEORY MARKS: 10
Differentiate: y = 3x² + 4x - 7
```

The exact production template/format is to be defined and versioned.

Template-based imports should produce greater reliability than arbitrary-document imports.

### ARBITRARY DOCUMENT IMPORT

The system may attempt to import less-structured teacher-created DOCX/PDF documents, but must classify uncertain interpretations and require human review.

Never claim arbitrary PDF/DOCX extraction is 100% accurate.

### IMPORT VERSIONING

Store:

- Original uploaded document
- File hash
- Uploader
- School
- Upload timestamp
- Parser version
- Template version where applicable
- Extraction metadata
- Import status
- Confirmation user/time

This allows troubleshooting if parsing behavior changes in future.

### SECURITY

Question-import documents contain confidential examination content.

Therefore:

- Private encrypted storage
- Strict tenant isolation
- Strict academic permissions
- No public file URLs
- Short-lived authorized retrieval
- Malware scanning/quarantine
- File size limits
- Extension/MIME/content validation
- Safe parser isolation where possible
- Parsing jobs must not execute uploaded code/macros
- Background processing
- Temporary files securely deleted/expired
- No confidential question content sent to third-party AI/OCR services without an explicitly approved data-processing/privacy policy

Parsing a document does NOT make its questions available to students.

Imported questions enter the same secure Question Vault and examination-access rules as manually created questions.

### FUTURE

Architecture should allow future:

- XLSX/CSV question import where suitable
- QTI interoperability
- Mathematical OCR improvements
- Handwritten-question OCR
- Image-to-question extraction
- AI-assisted question structure detection
- AI-assisted answer/metadata suggestions

AI suggestions must remain subject to teacher review.
