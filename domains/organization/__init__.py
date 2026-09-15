"""The organization business domain: school identity, branding and owner onboarding.

The canonical ``Organization``, ``School`` and ``Campus`` entities remain owned by the
``platform_core.tenancy`` kernel (ADR-0016); this package owns the Prompt-8 business surface over them
and the two resources it introduces, ``SchoolBrand`` and ``OwnerInvitation``.
"""
