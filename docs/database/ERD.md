# Entity Relationship Diagrams

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — ACADEMIC DATA MODEL, DEVELOPMENT RULE item 8
Companion to: `docs/architecture/02-DOMAIN-MODEL.md`

Diagrams are logical, not final DDL. Attributes shown are those that carry an invariant or
a security property; routine descriptive fields are omitted for readability. An entity that
appears in a relationship with no attribute block is the same rule taken to its limit: it exists,
and it holds nothing this document needs to constrain.

Conventions applied to every diagram:

- `school_id` on every tenant-owned entity, non-null, with a tenant-leading composite index
- UUID primary keys on tenant data
- UTC timestamps; business dates interpreted in the school timezone
- Money as integer minor units plus ISO currency code
- No hard deletion of academic or financial rows, and none of personal data either: erasure is
  restriction plus tombstoning (§12, ADR-0017)

## 1. Tenancy and identity

```mermaid
erDiagram
    ORGANIZATION ||--o{ SCHOOL : "may own"
    SCHOOL ||--o{ CAMPUS : "may have"
    SCHOOL ||--|| SCHOOL_BRAND : "has"
    SCHOOL ||--o{ SCHOOL_CONFIGURATION_VERSION : "versions"
    PLATFORM_BRAND {
        uuid id PK
        string product_name
        string short_name
        string legal_company_name
        string support_email
        string primary_domain
    }
    ORGANIZATION {
        uuid id PK
        string name
        string status
    }
    SCHOOL {
        uuid id PK
        uuid organization_id FK "nullable"
        string name "canonical official and display name"
        string slug UK
        string status
        string timezone
        string default_currency
        string official_email
        string official_phone
        string official_website
        string mission_statement "institutional mission; may be empty"
        string address_line_1
        string address_line_2 "nullable"
        string address_locality "city or town"
        string address_region "state, province or region; nullable where not applicable"
        string address_postal_code "nullable"
        string address_country_code "ISO 3166-1 alpha-2"
    }
    CAMPUS {
        uuid id PK
        uuid school_id FK
        string name
        bool is_primary
    }
    SCHOOL_BRAND {
        uuid id PK
        uuid school_id FK
        string logo_key
        string motto
        string primary_colour "canonical #rrggbb"
        string secondary_colour "canonical #rrggbb"
    }
    SCHOOL_CONFIGURATION_VERSION {
        uuid id PK
        uuid school_id FK
        int version
        jsonb snapshot
        datetime effective_from
    }
```

### School identity and contact versus school branding

`MASTER_PRODUCT_SPEC.md` (SCHOOL BRANDING) lists the school's name, logo, motto, brand colours,
address, phone, email, website and authorised signatures in one group. That grouping is about what a
school owns and may configure, not about how the data is persisted, and the two concerns are separated
here so the model does not inherit the list's shape by accident.

- **Institutional identity and contact** live on `SCHOOL`: the canonical school name (`SCHOOL.name`,
  which is both the official name and the ordinary display name), the official email, the official
  phone, the official website, the mission statement and the school's official school-level address.
  These are the school's institutional contact data, not a person's, and not a credential.
- **Branding and presentation assets** are `SCHOOL_BRAND`: the logo, motto, and the primary and
  secondary colours. Branding does not carry the institutional contact fields, and contact fields are
  not moved into `SCHOOL_BRAND` for convenience. `SCHOOL_BRAND` is the presentation layer that
  onboarding configures; `SCHOOL` is the record the platform and other tenants' services identify the
  school by.

The mission statement (`SCHOOL.mission_statement`, PD-060) is institutional identity and is distinct
from the presentation motto (`SCHOOL_BRAND.motto`): either, both or neither may be supplied. Mission
statement is not a colour choice, logo key, CSS or markup; it is plain text.

There is one persisted school name. `SCHOOL.name` is the canonical official and display name, and no
separate legal-name or trading-name field is defined, because no repository requirement establishes two
independently meaningful names. If a later requirement does — for example a registered legal name that
differs from the name a school trades under — it is added by its own recorded decision rather than
anticipated as a second field now. `SCHOOL.slug` is not a name: it is the unique tenant-resolution
identifier used for host/subdomain resolution (`platform_core/tenancy/resolution.py`), derived from the
name when the school is created; changing the name does not silently change tenant resolution.

Contact semantics that the model must preserve:

- The official email is institutional contact data. It is not a login identity, not a `USER` account,
  and not, by itself, an address that any authentication or password-recovery flow may trust.
- The official phone is institutional contact data. It is not automatically an authentication or MFA
  number, and no flow may derive an authentication factor from it without its own recorded decision.
- The official website is stored normalised and validated when it is implemented; it is never treated as
  a trusted redirect target.

Colour representation and accessibility (PD-056):

- `SCHOOL_BRAND.primary_colour` and `SCHOOL_BRAND.secondary_colour` are independent tenant values, and
  exactly two principal colours exist for V1. The stored form is a canonical six-digit hexadecimal
  `#rrggbb`. The onboarding surface accepts RGB components (integers limited to 0-255) with an immediate
  visible swatch, and the server validates the components and normalises them losslessly to the canonical
  form. Arbitrary tenant CSS is never stored or executed.
- Exact school colours must not force inaccessible foreground/text combinations. Rendering chooses or
  warns about an accessible foreground treatment according to the project's accessibility requirements;
  it must not silently mutate the school's stored colours to achieve contrast. This is not a theme
  engine.

Address representation is deliberately compact and international-friendly for V1: address line(s),
locality, an administrative region and a postal code that are optional where they do not apply, and an
ISO 3166-1 alpha-2 country code. No Nigeria-specific field (state or local-government area) is globally
mandatory, because the first market is Nigerian but the schema is not a Nigerian schema
(INTERNATIONALIZATION; AS-01). This is not a general-purpose address subsystem, and none should be built
until a requirement demands one. The `SCHOOL` address is the school's official institutional contact
address; a `CAMPUS` may later carry its own contact details without changing the meaning of the school's
address, and no campus contact model is built prematurely.

These fields are tenant-scoped data: `SCHOOL` is the tenant root, so the fields above are isolated by the
same tenant boundary as the rest of the row. They are ordinary institutional contact data rather than
sensitive personal data, but classification for any artifact derived from them — notably authorised
signatures and their scans, which are a document, storage and configuration concern under ADR-0014 and
ADR-0022 rather than columns on `SCHOOL` — is assigned per class when that artifact is implemented.
Authorised signatures and officials are not forced into the school's identity columns.

This is the contract Prompt 8 (school onboarding and branding) must persist. Most of these columns do
not exist yet, and this document does not claim otherwise.

```mermaid
erDiagram
    USER ||--o{ USER_CREDENTIAL : "has"
    USER ||--o{ MFA_FACTOR : "enrolls"
    USER ||--o{ SESSION : "opens"
    USER ||--o{ SCHOOL_MEMBERSHIP : "holds"
    SCHOOL_MEMBERSHIP ||--o{ ROLE_ASSIGNMENT : "carries"
    ROLE ||--o{ ROLE_ASSIGNMENT : "granted via"
    ROLE ||--o{ ROLE_PERMISSION : "bundles"
    PERMISSION ||--o{ ROLE_PERMISSION : "included in"
    SCHOOL_MEMBERSHIP ||--o{ PERMISSION_GRANT : "direct grant"
    PERMISSION ||--o{ PERMISSION_GRANT : "granted"
    USER {
        uuid id PK
        string email UK
        string password_hash
        datetime last_login_at
    }
    USER_CREDENTIAL {
        uuid id PK
        uuid user_id FK
        string kind "password or webauthn"
        datetime rotated_at
    }
    MFA_FACTOR {
        uuid id PK
        uuid user_id FK
        string type "totp or webauthn or recovery"
        bool confirmed
    }
    SESSION {
        uuid id PK
        uuid user_id FK
        uuid active_school_id FK "nullable"
        string device_label "metadata on the session, not a DEVICE entity"
        datetime expires_at
        datetime step_up_at "nullable"
    }
    SCHOOL_MEMBERSHIP {
        uuid id PK
        uuid user_id FK
        uuid school_id FK
        string person_type "staff or guardian or student"
        string status
    }
    ROLE {
        uuid id PK
        uuid school_id FK "null means a system-supplied tenant role template, never a platform role"
        string name
        bool is_template
    }
    PERMISSION {
        string codename PK
        string domain
        string scope_kind
        bool is_sensitive
    }
    ROLE_ASSIGNMENT {
        uuid id PK
        uuid membership_id FK
        uuid role_id FK
        uuid scope_ref "nullable"
    }
    PERMISSION_GRANT {
        uuid id PK
        uuid membership_id FK
        string permission_codename FK
        uuid scope_ref "nullable"
        datetime expires_at "nullable"
    }
```

Note: `USER` is global because one person may be a guardian at two schools and a teacher at
a third. Tenant association lives in `SCHOOL_MEMBERSHIP`. `USER` carries **no platform-status column of
any kind**, which is what makes the required test "a compromised ordinary tenant user must not
automatically become a platform administrator" (PLATFORM SECURITY TEST) structurally true rather than
policy-dependent: there is no attribute on this row to flip.

`SESSION.device_label` is session metadata for inventory, revocation and stolen-device response
(`../architecture/04-AUTHENTICATION.md` §5). It is not a physical `DEVICE` entity. Prompt 3 and the
identity module do not add one. WebAuthn authenticators live on `USER_CREDENTIAL` / `MFA_FACTOR`, not
on the session. `PLATFORM_SESSION.device_label` is the same rule on the control plane.

### 1.1 Control-plane identity — a separate principal type

`C-16` is **resolved** in favour of ADR-0016 as written. `USER.is_platform_principal` has been removed and
the control plane is a separate entity with its own primary key. The ERD was the document in error; the
ADR is unchanged.

```mermaid
erDiagram
    PLATFORM_PRINCIPAL ||--o{ PLATFORM_CREDENTIAL : "has"
    PLATFORM_PRINCIPAL ||--o{ PLATFORM_MFA_FACTOR : "enrolls"
    PLATFORM_PRINCIPAL ||--o{ PLATFORM_SESSION : "opens"
    PLATFORM_PRINCIPAL ||--o{ PLATFORM_ROLE_ASSIGNMENT : "carries"
    PLATFORM_ROLE ||--o{ PLATFORM_ROLE_ASSIGNMENT : "granted via"
    PLATFORM_ROLE ||--o{ PLATFORM_ROLE_PERMISSION : "bundles"
    PLATFORM_PERMISSION ||--o{ PLATFORM_ROLE_PERMISSION : "included in"
    PLATFORM_PRINCIPAL {
        uuid id PK
        string email UK "separate uniqueness domain from USER.email"
        string password_hash
        string status "active suspended departed"
        datetime last_login_at
    }
    PLATFORM_CREDENTIAL {
        uuid id PK
        uuid platform_principal_id FK
        string kind "password or webauthn"
        datetime rotated_at
    }
    PLATFORM_MFA_FACTOR {
        uuid id PK
        uuid platform_principal_id FK
        string type "totp or webauthn or recovery"
        bool confirmed
    }
    PLATFORM_SESSION {
        uuid id PK
        uuid platform_principal_id FK
        string device_label "metadata on the session, not a DEVICE entity"
        datetime expires_at
        datetime step_up_at "nullable"
    }
    PLATFORM_ROLE {
        uuid id PK
        string name
        bool is_template
    }
    PLATFORM_PERMISSION {
        string codename PK "platform.* only"
        string domain
        bool is_sensitive
    }
    PLATFORM_ROLE_ASSIGNMENT {
        uuid id PK
        uuid platform_principal_id FK
        uuid platform_role_id FK
    }
    PLATFORM_ROLE_PERMISSION {
        uuid id PK
        uuid platform_role_id FK
        string platform_permission_codename FK
    }
```

Seven properties make this the type-level boundary ADR-0016 §1 asked for, and each is checkable rather
than aspirational:

| Property | Mechanism |
|---|---|
| No foreign key exists in either direction between `PLATFORM_PRINCIPAL` and `USER` | Schema. A join is not expressible, so a permission resolver cannot accidentally traverse one |
| `PLATFORM_SESSION` has no `active_school_id` | Compare `SESSION` in §1, which has one. A platform session cannot carry tenant context, so tenant context cannot be inferred from it |
| `PLATFORM_ROLE` has no `school_id` | `ROLE.school_id` in §1 is nullable, and null now means only "a system-supplied *tenant* role template" — the sixteen templates of `../security/PERMISSION-MATRIX.md` §1. Platform roles are not rows in `ROLE` at all. The previous wording, "null means platform template", was the collapse in miniature: it put platform authority one nullable column away from a tenant role |
| `PLATFORM_PERMISSION.codename` is constrained to the `platform.*` prefix, and `PERMISSION.codename` is constrained to exclude it | Two check constraints. The namespaces of ADR-0016 §2 become disjoint by schema, not by convention |
| `PLATFORM_ROLE_ASSIGNMENT` references `PLATFORM_PRINCIPAL` directly, never `SCHOOL_MEMBERSHIP` | Schema. Tenant authority flows only through membership (§1); platform authority has no membership to flow through |
| Email uniqueness is per-table, not global | One human who is both an operator and a parent holds two accounts with the same address, and neither lookup finds the other. ADR-0016 Consequences accepts this cost explicitly |
| Nothing in `PLATFORM_PRINCIPAL` is reachable from a tenant request path | The plane is selected at authentication (`../architecture/04-AUTHENTICATION.md` §2), not per request |

The two remaining cross-plane touchpoints are named, because "separate" is only meaningful if the
exceptions are enumerated:

1. `SUPPORT_ACCESS_GRANT.platform_principal_id` (§11) — the deliberate, bounded, audited bridge of
   ADR-0016 §5. It confers scoped read for a bounded period and creates no `SCHOOL_MEMBERSHIP`,
   no `STAFF_PROFILE` and no role assignment (`PRM-067`).
2. `AUDIT_EVENT.actor_kind` plus `actor_user_id` (§9) — a single nullable actor column cannot reference
   both tables, so the column is interpreted by `actor_kind`: it resolves against `USER` when
   `tenant_user`, against `PLATFORM_PRINCIPAL` when `platform_principal`, and is null for `system`.
   Recorded here because a reader who assumes a foreign key to `USER` would reintroduce the collapse
   through the audit log.

Both are one-directional: they let the platform plane be *recorded* or *bounded*, never *promoted*.

`STAFF_PROFILE` (§3) is affected directly and is now fully constrained rather than waiting on this
decision: it carries `user_id` referencing a tenant staff principal in the same school, and
`PRM-068`'s database-constraint clause has a concrete target — the composite foreign key into
`SCHOOL_MEMBERSHIP (user_id, school_id, person_type)` in §15. A `PLATFORM_PRINCIPAL.id` cannot satisfy it,
because it is not a `USER.id` and no membership row can exist for it.

### 1.2 Owner-invitation bootstrap — a purpose-limited, pre-membership context

ADR-0025 clarifies ADR-0023 §1 event 2 by naming the surface the invited first owner authenticates on
before any `SCHOOL_MEMBERSHIP` exists. The model below is the schema that decision requires.
`OWNER_INVITATION`, `OWNER_BOOTSTRAP_SESSION` and `OWNER_EMAIL_VERIFICATION` all have models in
`domains/organization` and migrations 0006–0008, carried by `domains/organization/bootstrap.py` and the
`/owner-bootstrap` endpoints. Both bootstrap tables carry `school_id` because they are tenant-owned rows
under row-level security, not because they resolve authority from it; the invitation reference is the
binding that gives them meaning. Recording it here keeps
`../decisions/ADR-0025-owner-invitation-bootstrap-context.md` and the ERD from diverging the way `C-16`
did.

```mermaid
erDiagram
    SCHOOL ||--o{ OWNER_INVITATION : "pending for"
    USER ||--o{ OWNER_INVITATION : "intended recipient"
    SCHOOL ||--o{ OWNER_BOOTSTRAP_SESSION : "tenant key"
    SCHOOL ||--o{ OWNER_EMAIL_VERIFICATION : "tenant key"
    OWNER_INVITATION ||--o{ OWNER_BOOTSTRAP_SESSION : "opens"
    OWNER_BOOTSTRAP_SESSION ||--o{ OWNER_EMAIL_VERIFICATION : "challenges"
    SCHOOL ||--o{ SCHOOL_MEMBERSHIP : "grants on acceptance"
    USER ||--o{ SCHOOL_MEMBERSHIP : "holds on acceptance"
    OWNER_INVITATION {
        uuid id PK
        uuid school_id FK
        string recipient_email "normalised; the intended recipient binding"
        string token_hash "keyed digest; plaintext never stored"
        string status "pending accepted revoked superseded expired"
        datetime expires_at
        datetime accepted_at "nullable"
    }
    OWNER_BOOTSTRAP_SESSION {
        uuid id PK
        uuid school_id FK
        uuid owner_invitation_id FK
        string session_hash "server-side; distinct cookie from SESSION"
        string purpose "single purpose: complete the bootstrap"
        string assurance_state "opened email_verified authenticated stepped_up"
        datetime expires_at
        datetime consumed_at "nullable; set when acceptance commits"
    }
    OWNER_EMAIL_VERIFICATION {
        uuid id PK
        uuid school_id FK
        uuid owner_bootstrap_session_id FK
        string email "the bound intended email"
        string challenge_hash "keyed digest; separate from the invitation token"
        string purpose "email_control_for_owner_bootstrap"
        datetime expires_at
        datetime consumed_at "nullable"
    }
```

Six properties make the context a boundary rather than a mailbox:

| Property | Mechanism |
|---|---|
| `OWNER_BOOTSTRAP_SESSION` is not a `SESSION` | No `active_school_id`, no role assignment, and no tenant permission resolves through it. It is a distinct entity with a distinct cookie, and both the tenant API and the platform API reject it |
| `OWNER_EMAIL_VERIFICATION` is separate from `OWNER_INVITATION` | Two different keyed digests in two different rows; an invitation token cannot satisfy the email challenge, and the challenge is bound to the bootstrap, the intended email and the flow |
| `OWNER_INVITATION` binds exactly one `school_id` and one normalised recipient | The tenant boundary, not a request parameter, decides which school the invitation can activate (`TEN-038`) |
| No authority is a column on this model | Owner authority is the `SCHOOL_MEMBERSHIP` plus the owner `ROLE_ASSIGNMENT` created transactionally at acceptance; there is no `is_owner`-shaped field and no membership row before acceptance (`PRM-075`, `PRM-076`, `PRM-081`) |
| Bootstrap and challenge secrets are stored only as keyed digests | Plaintext exists once, in the delivered message; neither secret is logged or audited (`SEC-065`, `SEC-066`, `SEC-067`) |
| Consumption is recorded, not deleted | `consumed_at` and `status` transitions keep the history; an expired, revoked, superseded or consumed invitation is refused rather than removed (ADR-0017) |

The bootstrap session and the email challenge are ADR-0025 concerns; the durable audit sink their events
will be written to remains PENDING (`SEC-065`), so this section records the emission points the model must
expose and does not claim durable storage exists.

## 2. Academic structure

```mermaid
erDiagram
    SCHOOL ||--o{ ACADEMIC_SESSION : "defines"
    ACADEMIC_SESSION ||--o{ TERM : "contains"
    SCHOOL ||--o{ DEPARTMENT : "defines"
    SCHOOL ||--o{ SCHOOL_CLASS : "defines"
    SCHOOL_CLASS ||--o{ CLASS_ARM : "may split into"
    SCHOOL_CLASS ||--o{ CLASS_PROGRESSION : "promotes to"
    SCHOOL ||--o{ SUBJECT : "defines"
    SUBJECT ||--o{ SUBJECT_CLASS_ASSIGNMENT : "offered as"
    SCHOOL_CLASS ||--o{ SUBJECT_CLASS_ASSIGNMENT : "offers"
    SUBJECT_CLASS_ASSIGNMENT ||--o{ TEACHER_ASSIGNMENT : "taught by"
    SCHOOL_CLASS ||--o{ CLASS_TEACHER_ASSIGNMENT : "supervised by"
    ACADEMIC_SESSION {
        uuid id PK
        uuid school_id FK
        string name
        date starts_on
        date ends_on
        bool is_current
    }
    TERM {
        uuid id PK
        uuid session_id FK
        string name
        int order_index
        date starts_on
        date ends_on
    }
    SCHOOL_CLASS {
        uuid id PK
        uuid school_id FK
        string name
        int order_index
        uuid department_id FK "nullable"
    }
    CLASS_ARM {
        uuid id PK
        uuid class_id FK
        string name
    }
    CLASS_PROGRESSION {
        uuid id PK
        uuid from_class_id FK
        uuid to_class_id FK "nullable means graduating"
    }
    SUBJECT {
        uuid id PK
        uuid school_id FK
        string name
        string code
    }
    SUBJECT_CLASS_ASSIGNMENT {
        uuid id PK
        uuid school_id FK
        uuid subject_id FK
        uuid class_id FK
        uuid arm_id FK "nullable"
        uuid session_id FK
        uuid assessment_scheme_version_id FK
    }
    TEACHER_ASSIGNMENT {
        uuid id PK
        uuid school_id FK
        uuid staff_id FK
        uuid subject_class_assignment_id FK
        uuid term_id FK "nullable"
        datetime revoked_at "nullable"
    }
    CLASS_TEACHER_ASSIGNMENT {
        uuid id PK
        uuid school_id FK
        uuid staff_id FK
        uuid class_id FK
        uuid arm_id FK "nullable"
        uuid session_id FK
    }
```

Constraints of note: one current session per school enforced by a partial unique index;
`TERM` date ranges non-overlapping within a session via an exclusion constraint;
`CLASS_PROGRESSION` is an explicit edge because progression is not always `order_index + 1`;
`TEACHER_ASSIGNMENT.revoked_at` preserves history rather than deleting the row, so past
score entry attribution survives.

## 3. People and enrollment

```mermaid
erDiagram
    SCHOOL ||--o{ STUDENT : "enrolls"
    SCHOOL ||--o{ GUARDIAN : "registers"
    STUDENT ||--o{ GUARDIAN_RELATIONSHIP : "related to"
    GUARDIAN ||--o{ GUARDIAN_RELATIONSHIP : "related to"
    STUDENT ||--o{ ENROLLMENT : "has history"
    ACADEMIC_SESSION ||--o{ ENROLLMENT : "scopes"
    SCHOOL_CLASS ||--o{ ENROLLMENT : "places in"
    SCHOOL ||--o{ STAFF_PROFILE : "employs"
    STUDENT {
        uuid id PK
        uuid school_id FK
        string admission_number
        date date_of_birth
        string status
        string restriction_state "active restricted tombstoned"
    }
    GUARDIAN {
        uuid id PK
        uuid school_id FK
        uuid user_id FK "nullable"
        string full_name
        string restriction_state "active restricted tombstoned"
    }
    GUARDIAN_RELATIONSHIP {
        uuid id PK
        uuid school_id FK
        uuid student_id FK
        uuid guardian_id FK
        string relationship
        bool is_primary_contact
        bool may_receive_communication
        bool may_authorize_pickup
    }
    ENROLLMENT {
        uuid id PK
        uuid school_id FK
        uuid student_id FK
        uuid session_id FK
        uuid class_id FK
        uuid arm_id FK "nullable"
        uuid campus_id FK "nullable"
        string status "active promoted repeated transferred withdrawn graduated"
        date enrolled_on
    }
    STAFF_PROFILE {
        uuid id PK
        uuid school_id FK
        uuid user_id FK "tenant staff principal; staff SCHOOL_MEMBERSHIP required in same school"
        uuid department_id FK "nullable"
        string employment_status
        string restriction_state "active restricted tombstoned"
    }
```

`STAFF_PROFILE.user_id` is a **tenant** principal, never a control-plane one. The record is the
employment-facing view of a person who holds a staff `SCHOOL_MEMBERSHIP` in the same `school_id`, and its
authority comes from that membership's role assignments (§1, `../architecture/02-DOMAIN-MODEL.md` §4,
ADR-0016 §1). No column here may reference a control-plane table, and no `StaffProfile` write may confer
or imply `platform.*` authority: `PRM-066`, `PRM-068` and `PRM-069` assert it, and `PRM-067` asserts the
converse — platform authority yields no membership, no staff profile and no staff-scoped permission.

`STUDENT` deliberately has no authoritative current-class column. Current placement is the
`ENROLLMENT` row for the current session, satisfying "Do NOT simply overwrite a student's
class each year" (ACADEMIC DATA MODEL). Unique constraint: one active enrollment per
student per session.

`restriction_state` is denormalized onto all three person entities so that every list, search,
export and analytics query filters on a local column rather than a join a developer can omit
(§12).

### 3.1 Daily student attendance

Added by the founder-directed attendance slice. It closes the missing-table half of `B-15`
(`../product/WORKFLOWS.md` §14); the enum gaps in that row are unrelated and remain open. Staff
attendance is deliberately **not** modelled here: `attendance.mark_staff_attendance` and
`attendance.view_staff_attendance` are registered codenames only (PD-069), and no staff-attendance table
exists.

```mermaid
erDiagram
    SCHOOL ||--o{ ATTENDANCE_STATE : "configures"
    SCHOOL ||--o{ ATTENDANCE_REGISTER : "opens per day"
    ATTENDANCE_REGISTER ||--o{ ATTENDANCE_RECORD : "holds"
    STUDENT ||--o{ ATTENDANCE_RECORD : "attends"
    ENROLLMENT ||--o{ ATTENDANCE_RECORD : "places at mark time"
    ATTENDANCE_STATE ||--o{ ATTENDANCE_RECORD : "classifies"
    ATTENDANCE_RECORD ||--o{ ATTENDANCE_CORRECTION : "corrected by"
    ATTENDANCE_STATE ||--o{ ATTENDANCE_CORRECTION : "previous or new"
    ATTENDANCE_STATE {
        uuid id PK
        uuid school_id FK
        string code
        string label
        int order_index
        bool counts_as_present
        bool is_absent
        bool is_archived
    }
    ATTENDANCE_REGISTER {
        uuid id PK
        uuid school_id FK
        date academic_date
        string status "open closed"
        timestamp created_at
        timestamp closed_at
        uuid closed_by
        string closed_reason
    }
    ATTENDANCE_RECORD {
        uuid id PK
        uuid school_id FK
        uuid register_id FK
        uuid student_id FK
        uuid enrollment_id FK "placement at mark time"
        uuid state_id FK
        string source "qr manual closure"
        timestamp marked_at
        uuid marked_by
        string note
        timestamp last_corrected_at
        uuid last_corrected_by
    }
    ATTENDANCE_CORRECTION {
        uuid id PK
        uuid school_id FK
        uuid record_id FK
        uuid previous_state_id FK
        uuid new_state_id FK
        uuid actor_id
        timestamp corrected_at
        string reason
    }
```

`ATTENDANCE_STATE` is school-configurable vocabulary, not an enum in code. Present, Late, Excused and
Absent are *seeded defaults*; a school may rename or extend them. Business logic reads
`counts_as_present` and `is_absent` and never matches a state by name
(`../architecture/02-DOMAIN-MODEL.md` §8; `../product/WORKFLOWS.md` §13).

`ATTENDANCE_REGISTER` is one school-local academic day, `open -> closed`. Closure is an explicit,
authorized, server-side act that converts remaining unmarked students to the school's absent state; it is
never a side effect of navigation.

`ATTENDANCE_RECORD` is one student on one day, with a unique `(school, register, student)` constraint -
the database, not a client check, is what makes a duplicate or concurrent scan idempotent.
`enrollment_id` records the placement in force at mark time so a later promotion does not rewrite which
class, arm or session the attendance belonged to; it is not a writable "current class". UNMARKED is the
absence of a row, never a row whose state is "unmarked".

`ATTENDANCE_CORRECTION` is append-only history (INT-023): a correction records the previous state, the
new state, the actor, the time and a mandatory reason, and no service updates or deletes it. Qr-card
possession is identification only and never authority; the scanner's response carries the minimum
student information and the register listing is server-side paginated.

## 4. Assessment and scores

```mermaid
erDiagram
    SCHOOL ||--o{ ASSESSMENT_SCHEME : "defines"
    ASSESSMENT_SCHEME ||--o{ ASSESSMENT_SCHEME_VERSION : "versions"
    ASSESSMENT_SCHEME_VERSION ||--o{ ASSESSMENT_COMPONENT : "contains"
    SCHOOL ||--o{ RUBRIC_KEY_SET : "defines"
    RUBRIC_KEY_SET ||--o{ RUBRIC_KEY : "contains"
    SCHOOL ||--o{ GRADE_SCALE : "defines"
    GRADE_SCALE ||--o{ GRADE_SCALE_VERSION : "versions"
    GRADE_SCALE_VERSION ||--o{ GRADE_BAND : "contains"
    ASSESSMENT_COMPONENT ||--o{ SCORE : "scored by"
    ENROLLMENT ||--o{ SCORE : "receives"
    SCORE ||--o{ SCORE_REVISION : "revised as"
    ASSESSMENT_SCHEME_VERSION {
        uuid id PK
        uuid scheme_id FK
        int version
        string reconciliation_rule
        bool is_locked
    }
    ASSESSMENT_COMPONENT {
        uuid id PK
        uuid scheme_version_id FK
        string name
        int order_index
        string value_type "numeric grade_key rubric boolean descriptive"
        int max_value "nullable"
        int weight "nullable"
        uuid rubric_key_set_id FK "nullable"
        bool contributes_to_total
    }
    RUBRIC_KEY {
        uuid id PK
        uuid key_set_id FK
        string key
        string label
        int numeric_equivalent "nullable"
    }
    GRADE_BAND {
        uuid id PK
        uuid grade_scale_version_id FK
        int lower_bound
        int upper_bound
        string label
        string remark
        int points "nullable"
    }
    SCORE {
        uuid id PK
        uuid school_id FK
        uuid enrollment_id FK
        uuid subject_class_assignment_id FK
        uuid component_id FK
        uuid term_id FK
        int numeric_value "nullable"
        uuid rubric_key_id FK "nullable"
        bool boolean_value "nullable"
        text descriptive_value "nullable"
        int derived_numeric "nullable"
        uuid entered_by FK
        string status
    }
    SCORE_REVISION {
        uuid id PK
        uuid score_id FK
        jsonb previous_value
        uuid changed_by FK
        text reason
        datetime changed_at
    }
```

`SCORE` keeps the entered value in its native type and a separate `derived_numeric` used
only for calculation, preserving the displayed key or rubric exactly as configured
(ASSESSMENTS). `is_locked` on a scheme version becomes true once a publication references
it; edits then require a new version, which is what makes historical reproduction possible.

## 5. Results and publication

```mermaid
erDiagram
    ENROLLMENT ||--o{ SUBJECT_RESULT : "produces"
    ENROLLMENT ||--o{ TERM_RESULT : "produces"
    RESULT_WORKFLOW_STATE ||--o{ TERM_RESULT : "governs"
    RESULT_PUBLICATION ||--o{ TERM_RESULT : "publishes"
    RESULT_PUBLICATION ||--o{ RESULT_AMENDMENT : "amended by"
    SUBJECT_RESULT {
        uuid id PK
        uuid school_id FK
        uuid enrollment_id FK
        uuid subject_class_assignment_id FK
        uuid term_id FK
        int computed_total
        uuid grade_band_id FK
        int subject_position "engine written only"
    }
    TERM_RESULT {
        uuid id PK
        uuid school_id FK
        uuid enrollment_id FK
        uuid term_id FK
        int aggregate_total
        int average_scaled
        int overall_position "engine written only"
        string workflow_state
        int version
    }
    RESULT_PUBLICATION {
        uuid id PK
        uuid school_id FK
        uuid session_id FK
        uuid term_id FK
        uuid class_id FK
        uuid arm_id FK "nullable"
        int version
        uuid assessment_scheme_version_id FK
        uuid grade_scale_version_id FK
        jsonb configuration_snapshot
        string content_hash
        uuid published_by FK
        datetime published_at
    }
    RESULT_AMENDMENT {
        uuid id PK
        uuid publication_id FK
        int from_version
        int to_version
        text reason
        uuid requested_by FK
        uuid approved_by FK
        datetime approved_at
    }
    RESULT_WORKFLOW_STATE {
        uuid id PK
        uuid school_id FK
        string code
        int order_index
        string required_permission
    }
```

`overall_position` and `subject_position` are written exclusively by the calculation engine
inside its transaction. No serializer exposes them as writable and no service accepts them
as input, satisfying "There must not be a normal API allowing someone to directly
type/change calculated overall position" (RESULT SECURITY). `RESULT_WORKFLOW_STATE` being a
table is what makes the approval chain configurable per school rather than hard-coded.

## 6. Finance

```mermaid
erDiagram
    SCHOOL ||--o{ FEE_TYPE : "defines"
    FEE_TYPE ||--o{ FEE_STRUCTURE_LINE : "priced in"
    FEE_STRUCTURE ||--o{ FEE_STRUCTURE_LINE : "contains"
    STUDENT ||--o{ INVOICE : "billed"
    INVOICE ||--o{ INVOICE_LINE : "contains"
    INVOICE ||--o{ PAYMENT_ALLOCATION : "settled by"
    PAYMENT ||--o{ PAYMENT_ALLOCATION : "allocated to"
    PAYMENT ||--o| RECEIPT : "evidenced by"
    INVOICE ||--o{ DISCOUNT_APPLICATION : "reduced by"
    SCHOOL ||--o{ EXPENSE_CATEGORY : "defines"
    EXPENSE_CATEGORY ||--o{ EXPENSE : "classifies"
    EXPENSE ||--o{ APPROVAL_STEP : "approved via"
    SCHOOL ||--o{ LEDGER_ENTRY : "records"
    INVOICE {
        uuid id PK
        uuid school_id FK
        uuid student_id FK
        uuid session_id FK
        uuid term_id FK
        int total_minor
        string currency
        string status "draft issued part_paid paid void"
        datetime issued_at
    }
    INVOICE_LINE {
        uuid id PK
        uuid invoice_id FK
        uuid fee_type_id FK
        int amount_minor
    }
    PAYMENT {
        uuid id PK
        uuid school_id FK
        int amount_minor
        string currency
        string method
        string provider_key "nullable"
        string provider_reference UK "nullable"
        string verification_state "pending verified failed reversed"
        datetime verified_at "nullable"
    }
    PAYMENT_ALLOCATION {
        uuid id PK
        uuid payment_id FK
        uuid invoice_id FK
        int amount_minor
    }
    DISCOUNT_APPLICATION {
        uuid id PK
        uuid invoice_id FK
        string kind "discount scholarship sibling"
        int amount_minor
        uuid authorized_by FK
    }
    EXPENSE {
        uuid id PK
        uuid school_id FK
        uuid category_id FK
        int amount_minor
        string currency
        date incurred_on
        string payee
        uuid created_by FK
        string status "draft pending approved paid rejected void"
    }
    LEDGER_ENTRY {
        uuid id PK
        uuid school_id FK
        string entry_type
        uuid source_ref
        int amount_minor
        string currency
        datetime occurred_at
    }
```

`EXPENSE` has no class foreign key, by requirement: "Expenses are NOT artificially assigned
to classes" (SCHOOL OWNER, PD-012). `PAYMENT.provider_reference` is unique, giving the
database the final word on webhook idempotency so a replayed provider event cannot
double-credit (FINANCIAL SECURITY). Status transitions to `void` replace deletion
throughout (EXPENSES).

## 7. Communication

```mermaid
erDiagram
    CONVERSATION ||--o{ CONVERSATION_PARTICIPANT : "includes"
    CONVERSATION ||--o{ MESSAGE : "contains"
    MESSAGE ||--o{ MESSAGE_SHARE : "shared as"
    MESSAGE_SHARE ||--o{ SHARE_THREAD_MESSAGE : "discussed in"
    MESSAGE ||--o{ MESSAGE_ATTACHMENT : "carries"
    CONVERSATION {
        uuid id PK
        uuid school_id FK
        string kind "staff_staff parent_staff group"
    }
    CONVERSATION_PARTICIPANT {
        uuid id PK
        uuid conversation_id FK
        uuid membership_id FK
        datetime joined_at
        datetime left_at "nullable"
    }
    MESSAGE {
        uuid id PK
        uuid school_id FK
        uuid conversation_id FK
        uuid author_membership_id FK
        int sequence
        text body
        datetime created_at
    }
    MESSAGE_SHARE {
        uuid id PK
        uuid school_id FK
        uuid conversation_id FK
        int from_sequence
        int to_sequence
        uuid recipient_membership_id FK
        uuid shared_by_membership_id FK
        text reason "nullable"
        datetime created_at
    }
    SHARE_THREAD_MESSAGE {
        uuid id PK
        uuid share_id FK
        uuid author_membership_id FK
        text body
        datetime created_at
    }
```

This shape is what makes the spec's "VERY IMPORTANT SPECIAL REQUIREMENT" enforceable.
Access for a tagged recipient is derived from `MESSAGE_SHARE.from_sequence` and
`to_sequence`, so messages outside the shared range are never selected by the query. There
is no participant row granting whole-conversation access to a tagged third party
(MESSAGING, COMMUNICATION PRIVACY).

## 8. Examination and question vault

```mermaid
erDiagram
    SCHOOL ||--o{ QUESTION : "owns"
    QUESTION ||--o{ QUESTION_OPTION : "offers"
    QUESTION ||--o{ QUESTION_ASSET : "references"
    QUESTION ||--o{ QUESTION_VERSION : "versions"
    QUESTION_POOL ||--o{ QUESTION_POOL_MEMBER : "contains"
    QUESTION ||--o{ QUESTION_POOL_MEMBER : "member of"
    IMPORT_BATCH ||--o{ IMPORTED_QUESTION_DRAFT : "yields"
    EXAM ||--o{ EXAM_QUESTION_SELECTION : "plans"
    EXAM ||--o{ CANDIDATE : "admits"
    CANDIDATE ||--o{ ATTEMPT : "sits"
    ATTEMPT ||--o{ ATTEMPT_QUESTION : "materializes"
    ATTEMPT ||--o{ ATTEMPT_RESPONSE : "records"
    ATTEMPT ||--o{ ATTEMPT_EVENT : "audits"
    QUESTION {
        uuid id PK
        uuid school_id FK
        uuid subject_id FK
        string question_type
        jsonb canonical_content
        int marks
        string status "draft review approved retired"
        uuid approved_by FK "nullable"
    }
    QUESTION_OPTION {
        uuid id PK
        uuid question_id FK
        jsonb canonical_content
        bool is_correct "never serialized to candidate"
    }
    IMPORT_BATCH {
        uuid id PK
        uuid school_id FK
        string source_object_key
        string file_hash
        uuid uploaded_by FK
        string parser_version
        string template_version "nullable"
        string status
        datetime confirmed_at "nullable"
    }
    IMPORTED_QUESTION_DRAFT {
        uuid id PK
        uuid batch_id FK
        jsonb extracted_content
        jsonb warnings
        int confidence "nullable"
        string review_state
    }
    EXAM {
        uuid id PK
        uuid school_id FK
        uuid subject_class_assignment_id FK
        uuid term_id FK
        datetime opens_at
        datetime closes_at
        int duration_seconds
        bool randomize
    }
    CANDIDATE {
        uuid id PK
        uuid exam_id FK
        uuid enrollment_id FK
        bool is_eligible
    }
    ATTEMPT {
        uuid id PK
        uuid school_id FK
        uuid candidate_id FK
        datetime started_at "server authoritative"
        datetime submitted_at "nullable"
        string state
        int reconnect_count
    }
    ATTEMPT_QUESTION {
        uuid id PK
        uuid attempt_id FK
        uuid question_id FK
        int order_index
        datetime delivered_at "nullable"
    }
    ATTEMPT_RESPONSE {
        uuid id PK
        uuid attempt_id FK
        uuid question_id FK
        jsonb answer
        datetime received_at
    }
```

`ATTEMPT_QUESTION.delivered_at` being null means the question has not been released to that
candidate, and the delivery endpoint returns only questions the server currently permits.
This is the structural expression of "NEVER SEND FUTURE/HIDDEN QUESTIONS TO CLIENT EARLY"
(EXAM/CBT SECURITY, PD-020). `ATTEMPT.started_at` is set by the server and remaining time
is recomputed per request, so client clocks are irrelevant.

## 9. Kernel: audit, events, notifications, storage

```mermaid
erDiagram
    AUDIT_EVENT {
        bigint id PK
        uuid school_id FK "nullable for platform events"
        uuid actor_user_id FK "nullable for system"
        string actor_kind "tenant_user platform_principal system integration"
        string action
        string entity_type
        uuid entity_id
        jsonb old_values "nullable"
        jsonb new_values "nullable"
        jsonb request_context
        text reason "nullable"
        datetime occurred_at
        string prev_hash
        string entry_hash
    }
    OUTBOX_EVENT {
        bigint id PK
        uuid school_id FK "nullable"
        string event_type
        int schema_version
        jsonb payload
        datetime created_at
        datetime dispatched_at "nullable"
        int attempts
        string status
    }
    NOTIFICATION {
        uuid id PK
        uuid school_id FK
        uuid recipient_membership_id FK
        string category
        string priority
        jsonb payload
        datetime read_at "nullable"
        datetime acknowledged_at "nullable"
    }
    NOTIFICATION_DELIVERY {
        uuid id PK
        uuid notification_id FK
        string channel
        string provider_key
        string status
        text failure_reason "nullable"
        datetime attempted_at
    }
    STORED_OBJECT {
        uuid id PK
        uuid school_id FK "nullable for platform assets"
        string storage_class "SC-1 SC-2 SC-3 SC-4 SC-5 SC-6"
        string object_key UK
        string content_type
        bigint size_bytes
        string sha256
        string scan_state
        uuid uploaded_by FK
    }
    SECURITY_NOTIFICATION {
        uuid id PK
        uuid school_id FK "nullable for platform events"
        uuid audit_event_id FK
        string subject_type "restricted_access_grant support_grant permission_change mfa_change tombstone retention_hold"
        uuid subject_id
        uuid recipient_membership_id FK "nullable for platform recipients"
        string severity "high critical"
        uuid correlation_id
        datetime created_at
        datetime acknowledged_at "nullable"
    }
    SECURITY_NOTIFICATION_DELIVERY {
        uuid id PK
        uuid security_notification_id FK
        string channel "in_app push email sms"
        string provider_key "nullable"
        string state "PENDING ATTEMPTED ACCEPTED_BY_PROVIDER DELIVERED FAILED"
        jsonb provider_confirmation "nullable"
        text failure_reason "nullable"
        int attempts
        datetime state_changed_at
    }
    NOTIFICATION ||--o{ NOTIFICATION_DELIVERY : "attempted via"
    SECURITY_NOTIFICATION ||--o{ SECURITY_NOTIFICATION_DELIVERY : "attempted via"
    AUDIT_EVENT ||--o{ SECURITY_NOTIFICATION : "obliges"
```

`AUDIT_EVENT` is append-only with hash chaining: `entry_hash` covers the row content plus
`prev_hash`, so silent modification of history is detectable. Ordinary users hold no update
or delete privilege on the table (AUDIT LOGGING: "Ordinary users cannot modify audit
history"). `OUTBOX_EVENT` is written in the same transaction as the business change,
preserving transactional consistency while allowing asynchronous fan-out (EVENT SYSTEM).

`SECURITY_NOTIFICATION` is separate from `NOTIFICATION` on purpose, and the separation is the
mechanism, not tidiness (ADR-0020):

- It is written in the same transaction as the security-significant change and its audit event, so a
  committed grant always has its notification rows. A grant with none is a schema violation, not a
  missed background job.
- It is not subject to recipient preference, quiet hours, digesting, coalescing or SMS cost caps. A
  recipient cannot opt out of being told that someone broke glass into a child's record.
- `SECURITY_NOTIFICATION_DELIVERY.state` distinguishes `ACCEPTED_BY_PROVIDER` from `DELIVERED`.
  `DELIVERED` is set only where `provider_confirmation` holds evidence from the provider. No code path
  infers delivery, because a status that overstates certainty is worse than one that admits ignorance.
- The `in_app` channel begins at `PENDING` and is satisfied without any provider, which is why total
  external failure degrades visibility rather than losing the alert.
- `correlation_id` is shared with the audit event and the domain row, so an investigator can reconstruct
  the whole set from any one of them.

`STORED_OBJECT.storage_class` replaces the earlier `bucket_class` and takes the `SC-1` to `SC-6`
vocabulary from ADR-0022. It is derived by the storage port from the owning domain and record type;
no caller supplies it, and no operation lowers it.

## 10. Control plane: subscriptions

```mermaid
erDiagram
    PLAN ||--o{ PLAN_ENTITLEMENT : "grants"
    PLAN ||--o{ SUBSCRIPTION : "instantiated as"
    SCHOOL ||--o{ SUBSCRIPTION : "subscribes"
    SUBSCRIPTION ||--o{ SUBSCRIPTION_PERIOD : "billed over"
    SUBSCRIPTION ||--o{ SAAS_INVOICE : "invoiced"
    SAAS_INVOICE ||--o{ SAAS_PAYMENT : "settled by"
    SUBSCRIPTION ||--o{ SAAS_PAYMENT : "receives"
    SUBSCRIPTION ||--o{ SUBSCRIPTION_ACTIVATION_CODE : "authorises provisioning"
    SCHOOL ||--o{ SUBSCRIPTION_ACTIVATION_CODE : "intended for"
    SUBSCRIPTION ||--o{ SUBSCRIPTION_CAPACITY_ADJUSTMENT : "capacity changed by"
    SUBSCRIPTION ||--o{ USAGE_SNAPSHOT : "metered by"
    SUBSCRIPTION ||--o{ REMINDER_LOG : "reminded via"
    PLAN {
        uuid id PK
        string name
        string code
        string pricing_model "per_student fixed enterprise"
        int unit_price_minor
        string currency
        int billing_period_days
        bool is_active
    }
    PLAN_ENTITLEMENT {
        uuid id PK
        uuid plan_id FK
        string module_key
        int quota "nullable"
    }
    SUBSCRIPTION {
        uuid id PK
        uuid school_id FK
        uuid plan_id FK
        string status "trial active past_due grace suspended cancelled"
        int licensed_quantity "licence count, not metered usage"
        bool requires_prepayment
        date starts_on
        date ends_on
        int grace_days
    }
    SUBSCRIPTION_PERIOD {
        uuid id PK
        uuid subscription_id FK
        int sequence
        date starts_on
        date ends_on
        int licensed_quantity
        int unit_price_minor
        string currency
    }
    SAAS_INVOICE {
        uuid id PK
        uuid subscription_id FK
        string number
        int amount_minor
        int amount_paid_minor
        string currency
        int price_at_transaction_minor
        string status "draft issued partially_paid paid overdue void"
        date due_on
        timestamp paid_at
    }
    SAAS_PAYMENT {
        uuid id PK
        uuid subscription_id FK
        uuid invoice_id FK "nullable until allocation"
        int amount_minor
        string currency
        string method "bank_transfer cash cheque other"
        string reference
        string recording_reason "**[R]** required when recording"
        string status "recorded verified rejected reversed"
        uuid recorded_by FK "PLATFORM_PRINCIPAL"
        timestamp recorded_at
        uuid verified_by FK "PLATFORM_PRINCIPAL, nullable"
        timestamp verified_at
        string reversal_reason "**[R]** required when reversed"
        timestamp reversed_at
    }
    SUBSCRIPTION_ACTIVATION_CODE {
        uuid id PK
        uuid subscription_id FK
        uuid school_id FK "the intended school"
        string code_hash "keyed digest; plaintext never stored"
        string status "issued redeemed revoked expired"
        uuid issued_by FK "PLATFORM_PRINCIPAL"
        timestamp issued_at
        timestamp expires_at
        timestamp redeemed_at
        timestamp revoked_at
    }
    SUBSCRIPTION_CAPACITY_ADJUSTMENT {
        uuid id PK
        uuid subscription_id FK
        string kind "addition correction"
        int previous_quantity
        int delta "signed; additions/extensions only"
        int corrected_quantity "nullable; corrections only"
        uuid actor_id FK "PLATFORM_PRINCIPAL"
        timestamp changed_at
        string reason "**[R]** required"
        uuid provisioning_context_id FK "nullable"
    }
    USAGE_SNAPSHOT {
        uuid id PK
        uuid subscription_id FK
        date captured_on
        int active_students
        int active_staff
        bigint storage_bytes
    }
```

Entirely separate from `domains/finance`. "Do not mix school SaaS subscription money with
parent school-fee money" (SUBSCRIPTIONS, PD-021). `SAAS_INVOICE.price_at_transaction_minor`
preserves the price charged at the time, satisfying "Historical invoices preserve price at
transaction time".

### 10.1 Payment verification (PD-048, PD-052)

A `SAAS_PAYMENT` row is a *claim* while its status is `recorded`. It becomes money only when a
platform principal holding `platform.verify_subscription_payment` - an authority distinct from
`platform.record_subscription_payment` - sets it to `verified` and stamps `verified_by` and
`verified_at`. Reversal is a third authority, `platform.reverse_subscription_payment`, so a principal
who may verify is not thereby able to undo money. `rejected` and `reversed` are terminal displayed
states; the row is never deleted (ADR-0017). `(subscription_id, reference)` is unique, so one bank
reference cannot be posted to a subscription twice. `SAAS_INVOICE.amount_paid_minor` and its status
are derived from the sum of the subscription's `verified` payments, never assigned by a client
(PD-051).

Recording and reversal are reason-mandatory (`[R]`). Because the append-only audit kernel is not
installed yet (`../testing/APPLICABILITY.md` §4), the required reason is stored durably on the row it
concerns - `recording_reason` when recording and `reversal_reason` when reversing, both refused blank
by a database check constraint - and must be written to the audit ledger when it is installed. This is
not a claim that a central audit record exists today; it is the human reason being captured now rather
than deferred (`../security/PERMISSION-MATRIX.md` §14 note 6).

### 10.2 Activation codes (PD-048)

A `SUBSCRIPTION_ACTIVATION_CODE` is a single-use provisioning credential. The plaintext is generated
from a CSPRNG, returned once at issuance and stored only as a keyed HMAC-SHA256 digest in
`code_hash`; possession of the database is not possession of a redeemable code. It carries an
intended `school_id`, so an intercepted code is not a wildcard. Redemption is conditional and
atomic, so the same code cannot be redeemed twice. A code grants no platform authority and is not an
authentication credential (SUBSCRIPTIONS section 9).

### 10.3 Not yet built

`USAGE_SNAPSHOT`, `REMINDER_LOG` and `SUBSCRIPTION_CAPACITY_ADJUSTMENT` remain in the target model but
have no table in this tree. Metering is deferred (PD-050), so the platform reports the licensed quantity
it knows and no active usage at all; it never reports a fabricated zero. Reminder delivery is likewise
unimplemented and attests nothing.

### 10.4 Student-capacity entitlement (PD-055)

`SUBSCRIPTION.licensed_quantity` is the school's effective licensed student capacity: a commercial
entitlement recorded in the provisioning/subscription context, not tenant authorization and not a
student record. A school buys capacity once (for example 1,000) and is not charged per registration;
`SUBSCRIPTION_PERIOD.licensed_quantity` snapshots the quantity for each billed term. Capacity may later
be increased or corrected by an operator holding `platform.adjust_subscription_entitlement`
(`../security/PERMISSION-MATRIX.md` §14), a sensitive, step-up, reason-mandatory action.

The authoritative record is append-only and immutable: each change preserves the previous effective
capacity, the added delta or the corrected capacity, the actor, the timestamp, the required reason and
the associated provisioning context. `SUBSCRIPTION.licensed_quantity` is the authoritative current
effective value that future runtime enforcement reads directly; the adjustment rows are historical
evidence explaining the value, and a consumer must not be required to sum the complete history to
discover current capacity. A supported change atomically locks/validates the subscription, creates the
immutable adjustment row, and updates `licensed_quantity` to the resulting effective value; it is never
an unaudited overwrite. An addition/extension and a correction of an erroneous entitlement are distinct
kinds and are not silently converted into each other, and a correction (for example 1,500 -> 1,400) is
never recorded as a purchase. When the append-only audit kernel is installed, every change is also
written to it; until then the reason is stored on the adjustment row, exactly as the `SAAS_PAYMENT`
reasons are (section 10.1).

Consumption and enforcement are not implemented. Prompt 8 records the entitlement only; the platform
reports the licensed quantity it knows and never a fabricated usage figure (PD-050). Once
Student/Enrollment exists, a reduction below current usage must not delete, deactivate, reassign or
corrupt existing students: the safe behaviour is to block further capacity-consuming registrations while
preserving existing records and requiring an entitlement resolution (PD-055).

## 11. Control plane: support access

```mermaid
erDiagram
    SUPPORT_TICKET ||--o{ SUPPORT_ACCESS_GRANT : "justifies"
    SUPPORT_ACCESS_GRANT ||--o{ SUPPORT_ACCESS_EVENT : "produces"
    SUPPORT_TICKET {
        uuid id PK
        uuid school_id FK
        string subject
        string status
        uuid raised_by FK
    }
    SUPPORT_ACCESS_GRANT {
        uuid id PK
        uuid school_id FK
        uuid platform_principal_id FK "control-plane principal; never a tenant USER"
        uuid ticket_id FK
        text reason
        jsonb permitted_scopes
        datetime granted_at
        datetime expires_at
        uuid approved_by FK
        bool tenant_notified
    }
    SUPPORT_ACCESS_EVENT {
        uuid id PK
        uuid grant_id FK
        string action
        string entity_type
        uuid entity_id "nullable"
        datetime occurred_at
    }
```

A platform principal reaching tenant data requires a live grant: reason recorded, scope
enumerated, time-limited, approved, and visible to the tenant. Every access under it is
individually logged. This implements "Support access must be: Explicit, Reason-required,
Time-limited, MFA protected, Audited, Visibly indicated when impersonating"
(PLATFORM SUPPORT) and PD-022.

`SUPPORT_ACCESS_GRANT.platform_principal_id` is the control-plane principal, never a tenant `USER`. A
grant is the *only* route from the platform plane to tenant data, and it confers read within the
enumerated scopes for a bounded period — it never confers a `SchoolMembership`, a role assignment, a
`STAFF_PROFILE` or any tenant permission, which is what `PRM-067` asserts. The column name matters here
because it is the one place in the schema where the two planes touch, and a name that reads like a tenant
user invites exactly the wrong foreign key. It is a foreign key to `PLATFORM_PRINCIPAL` (§1.1), which
`C-16` settled (`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §4).

## 12. Restriction and tombstoning

Erasure is satisfied by restriction and tombstoning, never by hard deletion (PD-031, ADR-0017).
That decision needs storage, because "the record is excluded from operational use" is a query
property, not a policy statement.

```mermaid
erDiagram
    SCHOOL ||--o{ SUBJECT_RESTRICTION : "records"
    SUBJECT_RESTRICTION ||--o{ RESTRICTION_TRANSITION : "has history"
    SUBJECT_RESTRICTION {
        uuid id PK
        uuid school_id FK
        string subject_type "student guardian staff_profile"
        uuid subject_id
        string state "restricted tombstoned lifted"
        text reason
        uuid requested_by FK
        uuid approved_by FK
        datetime applied_at
        datetime tombstoned_at "nullable"
        string tombstone_ref "nullable"
    }
    RESTRICTION_TRANSITION {
        uuid id PK
        uuid restriction_id FK
        string from_state
        string to_state
        text reason
        uuid actor_membership_id FK
        datetime occurred_at
    }
```

Design points that the diagram alone does not convey:

- **`restriction_state` is denormalized onto each restrictable entity.** `STUDENT`, `GUARDIAN` and
  `STAFF_PROFILE` each carry a `restriction_state` column, defaulting to `active`. The lifecycle lives
  in `SUBJECT_RESTRICTION`; the column exists because every list, search, export and analytics query
  must filter on it, and a join that a developer can forget is not an isolation control. It is the same
  reasoning that puts `school_id` on every tenant table rather than deriving it.
- **Tombstoning mutates the subject row in place.** Name, contact details, address, photograph
  reference and guardian contact details are overwritten with the `tombstone_ref`. The primary key,
  `school_id`, enrollment periods and all inbound foreign keys survive, so no dependent row is
  orphaned and `PROTECT` on delete is never tested (ADR-0017 §3).
- **The retention override moved out of this table.** An earlier version carried `retention_basis` and
  `retention_until` here. Both are gone, because an override recorded on the restriction row is
  asserted by whoever performs the restriction, at the moment of restriction — and the actor with a
  motive to destroy a record is frequently the actor raising the request. Retention is now an
  independent `RETENTION_HOLD` record created by a separate act (§13, PD-035, ADR-0021). Restriction
  remains permitted while a hold is active; only tombstoning is blocked.
- **Two-person control on the irreversible half.** `requested_by` and `approved_by` must differ for a
  transition into `tombstoned`. Restriction itself is reversible and needs only one authorized actor,
  which is deliberate: restriction applied in error must be cheap to undo (ADR-0017 §8).
- **Audit rows are redacted in place, never removed.** `AUDIT_EVENT.old_values` and `new_values` have
  personal identifiers replaced; `actor_user_id`, `action`, `entity_id`, `occurred_at`, `prev_hash` and
  `entry_hash` are untouched, so the chain still verifies. The redaction is itself an audited action
  (`../architecture/10-AUDIT.md` §8).

## 13. Retention holds

A hold blocks destruction. It is deliberately not a field on `SUBJECT_RESTRICTION`, because the actor
with a motive to destroy a record is often the actor raising the erasure request, and a control that
depends on that actor filling in a field correctly is not a control (PD-035, ADR-0021).

```mermaid
erDiagram
    SCHOOL ||--o{ RETENTION_HOLD : "records"
    RETENTION_HOLD ||--o{ RETENTION_HOLD_TRANSITION : "has history"
    RETENTION_HOLD ||--o{ DESTRUCTION_REFUSAL : "causes"
    RETENTION_HOLD {
        uuid id PK
        uuid school_id FK
        string subject_type "student guardian staff_profile invoice payment expense restricted_record audit_range tenant"
        uuid subject_id "nullable when scope is a range or the tenant"
        string scope "identifiers financial academic restricted audit all"
        string basis "safeguarding_concern financial_dispute legal_dispute regulatory_retention audit_requirement litigation_hold other_lawful_obligation"
        text justification
        string authority_name
        bool is_automatic
        string state "active released expired"
        uuid created_by FK "nullable when automatic"
        uuid released_by FK "nullable"
        date holds_until "nullable for open-ended"
        datetime created_at
        datetime released_at "nullable"
    }
    RETENTION_HOLD_TRANSITION {
        uuid id PK
        uuid hold_id FK
        string from_state
        string to_state
        text reason
        uuid actor_membership_id FK "nullable when automatic or expiry"
        datetime occurred_at
    }
    DESTRUCTION_REFUSAL {
        bigint id PK
        uuid school_id FK
        uuid hold_id FK
        string attempted_operation "tombstone tenant_purge object_delete audit_prune backup_expiry"
        string subject_type
        uuid subject_id
        uuid actor_membership_id FK "nullable for system jobs"
        bool basis_disclosed
        datetime occurred_at
    }
```

Design points:

- **A hold is created by a different act from the erasure it blocks**, and often by a different actor
  at a different time. That ordering is the whole control (ADR-0021 §1).
- **`basis` is a closed vocabulary.** A free-text basis is a basis nobody can query, and "how many
  subjects are held for financial dispute" is a question a school will need answered.
- **`is_automatic` marks the holds the platform creates itself.** Raising a safeguarding concern and
  disputing an invoice or payment both create holds without anyone remembering to (ADR-0021 §7). The
  common abuse cases therefore do not depend on human diligence.
- **`DESTRUCTION_REFUSAL` is append-only** on the same terms as `AUDIT_EVENT`. An attempt to destroy
  held evidence is itself evidence, and silent no-ops are forbidden: an operator who believes they
  erased a record and did not is in a worse position than one who was refused.
- **`basis_disclosed` records whether the refusal named its reason.** Where the basis is
  `safeguarding_concern`, the existence of the concern is itself restricted (ADR-0018 §6), so an
  unprivileged actor receives a non-specific refusal. The column exists so that a later review can tell
  a discreet refusal from a leak.
- **Holds do not block restriction.** A held subject can still be excluded from lists, search, exports,
  analytics and notifications, so a school can honour the operational part of an erasure request while
  retaining what it must (ADR-0021 §4).
- **An expired hold destroys nothing.** State moves to `expired`; destruction still requires the
  separate tombstoning act with its own two-person control. A date typed once should not become an
  irreversible destruction trigger.
- **Release requires a different principal from creation**, enforced as a check that `released_by`
  differs from `created_by`, and emits a security notification (ADR-0020 §8).

## 14. Restricted category: safeguarding and health

Reserved shape. The modules are scheduled after V1, but the tables are designed now because
retrofitting isolation onto an existing student record is how this data ends up in the wrong place
(PD-032, ADR-0018).

```mermaid
erDiagram
    STUDENT ||--o{ RESTRICTED_RECORD : "subject of"
    RESTRICTED_RECORD ||--o{ RESTRICTED_RECORD_SUBJECT_LINK : "names"
    SCHOOL ||--o{ RESTRICTED_ACCESS_GRANT : "authorizes"
    RESTRICTED_ACCESS_GRANT ||--o{ RESTRICTED_ACCESS_EVENT : "produces"
    RESTRICTED_RECORD {
        uuid id PK
        uuid school_id FK
        string category "safeguarding health"
        uuid student_id FK
        string record_type
        text content
        uuid created_by FK
        datetime created_at
    }
    RESTRICTED_RECORD_SUBJECT_LINK {
        uuid id PK
        uuid record_id FK
        uuid staff_membership_id FK
        string link_kind "named_in_concern"
    }
    RESTRICTED_ACCESS_GRANT {
        uuid id PK
        uuid school_id FK
        uuid actor_membership_id FK
        string access_class "A_safeguarding B_emergency_clinical"
        string category "safeguarding health"
        uuid student_id FK
        text reason
        datetime step_up_verified_at
        datetime granted_at
        datetime expires_at
        uuid correlation_id
        string review_state "not_required outstanding reviewed"
        uuid reviewed_by FK "nullable"
        datetime reviewed_at "nullable"
        datetime closed_at "nullable"
    }
    RESTRICTED_ACCESS_EVENT {
        bigint id PK
        uuid school_id FK
        uuid grant_id FK "nullable when standing access"
        uuid actor_membership_id FK
        string access_class "A_safeguarding B_emergency_clinical C_ordinary_clinical"
        uuid record_id FK
        string action "read create amend"
        datetime occurred_at
    }
```

Design points:

- **`RESTRICTED_RECORD` is not a column on `STUDENT`.** Separate table, separate module, separate
  permission namespace. The spec forbids ordinary notes as a location for this content, and a
  field-level permission on a shared table leaks through serializers, search indexes and exports
  (ADR-0018, alternatives).
- **`grant_id` nullable is the standing-access case.** A designated lead reads without a grant, and the
  event still records the read with `access_class = C_ordinary_clinical`. Reads are audited, not only
  writes, because "who has been reading this child's file" is the question that matters here
  (ADR-0018 §9).
- **`access_class` is derived, never submitted.** It follows from the actor's standing permissions and
  the category being accessed (ADR-0019 §4). Class C is the designated lead's ordinary work and raises
  no alert; Class B is emergency clinical access; Class A is safeguarding exceptional access. Storing
  the class per event is what makes the three volumes separately reportable, and reporting them as one
  number would hide both signals it is meant to expose.
- **`RESTRICTED_ACCESS_GRANT` covers only Classes A and B.** Class C needs no grant, which is the point
  of separating it: routine clinical work is not break-glass, and treating it as such trains people to
  ignore the alerts that matter (PD-034).
- **`RESTRICTED_ACCESS_EVENT` is append-only** on the same terms as `AUDIT_EVENT`: no update or delete
  privilege for the application role.
- **`RESTRICTED_RECORD_SUBJECT_LINK` implements subject-of-concern protection.** A staff member named
  in a concern is excluded by policy from reading it, seeing that it exists, or invoking Class A access
  against it, even while holding a designated role (ADR-0018 §7). The link table exists so that
  exclusion is a join the policy layer can evaluate, rather than a procedure someone is trusted to
  follow.
- **There is no `alerted_at` column, and its absence is deliberate.** An earlier version of this
  document carried one and claimed that making it non-null meant "an unalerted grant cannot be written
  at all". That reasoning was wrong: a NOT NULL timestamp proves a value was written, not that anything
  was transmitted, and enforcing a synchronous send inside the transaction would make emergency clinical
  access depend on an SMS provider being reachable. Alert state now lives in `SECURITY_NOTIFICATION`
  (§9), written in the same transaction as the grant, with delivery states that distinguish provider
  acceptance from confirmed delivery (PD-036, ADR-0020).
- **`review_state` implements Class A post-hoc review.** A Class A grant is created `outstanding` and
  stays visible as such until a designated lead records an outcome (ADR-0019 §3). Class B is
  `not_required`; prior approval would make emergency access useless, so review is after the fact.
- **`correlation_id` ties the grant to its audit event and its security notifications**, so an
  investigator reconstructing an incident starts from any one of the three.
- **`RESTRICTED_RECORD` carries no retention columns.** An earlier version had `retention_basis` and
  `retention_until` here, mirroring the fields removed from `SUBJECT_RESTRICTION`. Retention for a
  restricted record is a `RETENTION_HOLD` with basis `safeguarding_concern`, created automatically when
  the concern is raised, so the protection does not depend on whoever files the record remembering to
  set a date (§13, ADR-0021 §7).
- **Restricted content is out of scope for platform support grants.** No `SUPPORT_ACCESS_GRANT` scope
  value admits `safeguarding` or `health`, and the check is a deny in the policy layer rather than an
  omission in a scope list (ADR-0016 §8).

## 15. Index and constraint summary

| Table group | Required constraints |
|---|---|
| All tenant tables | Non-null `school_id`; composite index leading on `school_id`; RLS policy |
| `ACADEMIC_SESSION` | Partial unique index on `(school_id)` where `is_current` |
| `TERM` | Exclusion constraint preventing overlapping date ranges within a session |
| `ENROLLMENT` | Unique `(student_id, session_id)` where status is active |
| `ASSESSMENT_COMPONENT` | Check that weights reconcile per the scheme rule; check `max_value` positive |
| `SCORE` | Unique `(enrollment_id, component_id, subject_class_assignment_id, term_id)`; check exactly one typed value populated |
| `TERM_RESULT` | Unique `(enrollment_id, term_id, version)` |
| `RESULT_PUBLICATION` | Unique `(school_id, term_id, class_id, arm_id, version)` |
| `PAYMENT` | Unique `provider_reference` where not null; check `amount_minor` positive |
| `INVOICE` | Check `total_minor` non-negative; `PROTECT` on delete |
| `MESSAGE` | Unique `(conversation_id, sequence)` |
| `AUDIT_EVENT` | No update or delete privilege for application role; append-only |
| `OUTBOX_EVENT` | Index on `(status, created_at)` for dispatcher polling |
| `STORED_OBJECT` | Unique `object_key`; non-null `storage_class` from the `SC-1` to `SC-6` vocabulary; check `scan_state` before any download authorization |
| `SECURITY_NOTIFICATION` | Non-null `audit_event_id` and `correlation_id`; at least one `SECURITY_NOTIFICATION_DELIVERY` row per notification, enforced by a deferred constraint or trigger inside the same transaction |
| `SECURITY_NOTIFICATION_DELIVERY` | Check `provider_confirmation` present when `state` is `DELIVERED`; unique `(security_notification_id, channel)` |
| `SUPPORT_ACCESS_GRANT` | Check `expires_at` greater than `granted_at` |
| `SUBJECT_RESTRICTION` | Unique `(subject_type, subject_id)` where state is not `lifted`; check `approved_by` differs from `requested_by` when state is `tombstoned` |
| `RETENTION_HOLD` | Index on `(school_id, subject_type, subject_id)` where state is `active`; check `released_by` differs from `created_by`; check `justification` and `authority_name` present when `basis` is `other_lawful_obligation`; check `released_at` present when state is `released` |
| `DESTRUCTION_REFUSAL` | No update or delete privilege for application role; append-only; index on `(school_id, occurred_at)` |
| `STUDENT`, `GUARDIAN`, `STAFF_PROFILE` | Non-null `restriction_state` defaulting to `active`; index on `(school_id, restriction_state)` to keep the exclusion filter cheap |
| `STAFF_PROFILE` | `user_id` must resolve to a `USER` holding a staff `SCHOOL_MEMBERSHIP` in the same `school_id`; no column references a control-plane table. Enforced as a composite foreign key into `SCHOOL_MEMBERSHIP (user_id, school_id, person_type)` with `person_type = 'staff'` (`PRM-068`). `C-16` is resolved, so this is a concrete constraint rather than a deferred one: a `PLATFORM_PRINCIPAL.id` cannot satisfy it because no `SCHOOL_MEMBERSHIP` row can reference one |
| `USER` | No column carries platform status, and no foreign key to any `PLATFORM_*` table exists (§1.1). An added column of that kind is a schema-level regression of `PRM-047`, asserted by `ARC-017` |
| `PLATFORM_PRINCIPAL` | Own primary key; no foreign key to or from `USER`; `email` unique within this table only. Mandatory MFA is enforced at the service layer, and at least one confirmed `PLATFORM_MFA_FACTOR` is required before any `platform.*` permission resolves (`../architecture/04-AUTHENTICATION.md` §4) |
| `PLATFORM_PERMISSION` | Check constraint: `codename` matches `^platform\.`. Mirror constraint on `PERMISSION`: `codename` does **not** match `^platform\.`. The two namespaces are disjoint by schema (ADR-0016 §2, `PRM-048`, `ARC-018`) |
| `PLATFORM_ROLE_ASSIGNMENT` | References `PLATFORM_PRINCIPAL` directly; no `membership_id` column and no reference to `SCHOOL_MEMBERSHIP`, `SCHOOL` or `ROLE` |
| `PLATFORM_SESSION` | No `active_school_id` column, and no other column carrying tenant context. Distinct from `SESSION`, which has one |
| `RESTRICTED_RECORD` | Index on `(school_id, category, student_id)`; no privilege for the general application role, only the restricted-module role |
| `RESTRICTED_ACCESS_GRANT` | Non-null `step_up_verified_at`, `access_class` and `correlation_id`; check `expires_at` greater than `granted_at`; check `review_state` is `outstanding` or `reviewed` when `access_class` is `A_safeguarding`; no `alerted_at` column exists |
| `RESTRICTED_ACCESS_EVENT` | No update or delete privilege for application role; append-only; non-null `access_class` |

Partitioning candidates deferred until volume justifies: `AUDIT_EVENT`,
`NOTIFICATION_DELIVERY`, `SCORE`, `ATTEMPT_EVENT`.

## 16. What would prove this model correct

The ERD is a design artifact, so its verification is a set of assertions that must hold against the
migrations once they exist. Named here because a diagram nobody checks drifts from the schema within
one sprint.

| Assertion | How it is checked |
|---|---|
| Every tenant-owned table has non-null `school_id`, a tenant-leading composite index, and an RLS policy | Schema introspection test iterating `django.apps` models against the tenant registry |
| No academic or financial model permits cascade delete | Introspection asserts `on_delete=PROTECT` on every foreign key into results, scores, invoices and payments |
| No model exposes a writable rank field | Introspection asserts no serializer or form field maps to a position column (ADR-0008) |
| Money columns are integer, never float or decimal-as-float | Introspection asserts `amount_minor` style integer columns plus a currency column on every monetary model (ADR-0005) |
| Declared unique constraints exist in the database | Migration test compares §14 against `pg_constraint`, failing on any row present here but absent there |
| Audit and restricted-access tables have no `UPDATE` or `DELETE` grant | Privilege test connects as the application role and asserts both statements are refused |
| Every restrictable entity is excluded when restricted | Query test asserts list, search, export and analytics selectors return nothing for a restricted subject (ADR-0017) |
| Tombstoning leaves no orphan | Referential test tombstones a student and asserts every dependent row still resolves |
| No employment record references a control-plane principal | Introspection asserts no `STAFF_PROFILE` foreign key targets a control-plane table, and a service test asserts a platform-only principal is refused as `user_id` (`PRM-068`) |
| This document matches the schema | A generated ERD is diffed against this file in CI; divergence fails the build |

The last row is the one that keeps the rest honest. Without it, every other assertion tests the
schema and none of them test the document.
