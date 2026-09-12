"""Control plane: platform-support operations that cross tenants deliberately.

This package is the home ADR-0016 reserves for operations that act on the platform as a whole rather
than inside one school: subscriptions and billing, provisioning, and (later) support access grants. It
is not a business domain and it must not be reached from `platform_core` (rule R1) or from `domains`
(module boundaries section 9). It may import `platform_core` and, unlike a business domain, it may
import the kernel's tenant models directly, because a control-plane operation is defined by crossing
tenant boundaries rather than by belonging to one.

The package marker is itself the port: `docs/testing/APPLICABILITY.md` section 6 makes `control_plane`
present the moment this file exists, which makes `TEN-026` - `all_tenants` is reachable only from
`control_plane` and management commands - due. That is intentional. The first control-plane operation
is where unscoped access becomes legitimate, so the guard on `all_tenants` lands in the same change.
"""
