"""Central platform branding. The product name is configuration, never a business-logic literal.

Product branding and school branding are separate (MASTER_PRODUCT_SPEC.md, PRODUCT IDENTITY). This
module owns the platform layer: one immutable value object built from ``settings.PLATFORM_BRAND``. No
template, service or model contains the product name as a literal, so renaming the product is a settings
change rather than a code change (PRODUCT NAMING RULE, ARC-009).

School branding is tenant data and is deliberately absent here: it is configured during onboarding and
will be served by its own service. A shell renders a clearly-marked placeholder until real school brand
values exist, rather than inventing a logo or colour.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings  # type: ignore[import-untyped]


@dataclass(frozen=True, slots=True)
class PlatformBrand:
    product_name: str = ""
    short_name: str = ""
    tagline: str = ""
    legal_company_name: str = ""
    support_email: str = ""
    support_phone: str = ""
    primary_domain: str = ""
    documentation_url: str = ""
    privacy_policy_url: str = ""
    terms_url: str = ""
    theme_colour: str = ""

    @property
    def display_name(self) -> str:
        """A name safe to render even if configuration is incomplete."""
        return self.product_name or self.short_name or "Platform"


def platform_brand() -> PlatformBrand:
    raw = getattr(settings, "PLATFORM_BRAND", {}) or {}
    return PlatformBrand(
        product_name=str(raw.get("product_name", "")),
        short_name=str(raw.get("short_name", "")),
        tagline=str(raw.get("tagline", "")),
        legal_company_name=str(raw.get("legal_company_name", "")),
        support_email=str(raw.get("support_email", "")),
        support_phone=str(raw.get("support_phone", "")),
        primary_domain=str(raw.get("primary_domain", "")),
        documentation_url=str(raw.get("documentation_url", "")),
        privacy_policy_url=str(raw.get("privacy_policy_url", "")),
        terms_url=str(raw.get("terms_url", "")),
        theme_colour=str(raw.get("theme_colour", "")),
    )
