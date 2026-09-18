"""Operator-only, one-time establishment of the first platform principal (ADR-0026).

Run locally on the application host/container:

    python manage.py bootstrap_platform_owner

This is the root-of-trust ceremony, not public registration and not account recovery. It refuses once
initial authority exists, including after the initial principal is deleted or deactivated. Interactive
password input is used so the password never reaches shell history or a process list; the generated TOTP
secret and provisioning URI are shown once so the operator can enrol an authenticator, and are never
logged or stored in plaintext.
"""

from __future__ import annotations

import getpass
from typing import Any

from django.core.management.base import BaseCommand, CommandError  # type: ignore[import-untyped]

from platform_core.branding import platform_brand
from platform_core.identity import authentication as auth
from platform_core.identity import platform_bootstrap as bootstrap


class Command(BaseCommand):  # type: ignore[misc]
    help = "Establish the first PLATFORM_PRINCIPAL, its TOTP factor and Platform Owner role (ADR-0026)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--email",
            default="",
            help="Platform owner email address. Prompted for when absent; never a password.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        email = (options.get("email") or "").strip()
        if not email:
            email = input("Platform owner email: ").strip()
        try:
            normalised = bootstrap.normalise_email(email)
        except bootstrap.BootstrapInputError as exc:
            self.stderr.write(self.style.ERROR(str(exc)))
            raise CommandError(str(exc)) from exc

        password = self._prompt_password()

        material = bootstrap.generate_enrollment_material(
            issuer=platform_brand().display_name, account=normalised
        )
        self.stdout.write(
            "Add this account to your authenticator app now. This enrollment material is shown once."
        )
        self.stdout.write(f"Secret: {material.secret}")
        self.stdout.write(f"Provisioning URI: {material.otpauth_uri}")
        totp = input("Enter the current 6-digit code from the authenticator: ").strip()

        try:
            principal = bootstrap.establish_initial_platform_owner(
                email=normalised,
                password=password,
                secret=material.secret,
                totp=totp,
                now=auth.utcnow(),
            )
        except bootstrap.BootstrapError as exc:
            self.stderr.write(self.style.ERROR(f"Bootstrap refused: {exc}"))
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(f"Initial platform owner established: {principal.email}")
        )
        self.stdout.write("Bootstrap is now permanently consumed. Sign in at /platform/login.")

    def _prompt_password(self) -> str:
        first = getpass.getpass("New password: ")
        second = getpass.getpass("Confirm password: ")
        if first != second:
            raise CommandError("the passwords do not match")
        return first
