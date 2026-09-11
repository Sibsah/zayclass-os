"""Presentation layer: server-rendered application shells and the PWA foundation.

The API is the product boundary (``docs/architecture/00-SYSTEM-ARCHITECTURE.md`` section 9). These
views render the smallest possible HTML shell and contain no business or authorization logic: the
shell's permissions and identity are fetched by progressive TypeScript from the authenticated
``/auth/me`` endpoint, and every protected operation still enforces authorization on the server.

No view imports a kernel or domain model (ARC-001 R5). Any database-backed value — a school's display
name, the platform brand — is obtained through a service or a value object.
"""
