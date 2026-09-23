"""Django app config so foundation system checks load."""

from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class ConfigAppConfig(AppConfig):  # type: ignore[misc]
    name = "config"
    label = "config"
    verbose_name = "Foundation configuration"

    def ready(self) -> None:
        from config import checks  # noqa: F401
        from config.cipher import default_secret_cipher
        from config.ports.email import configured_security_email_provider
        from config.ports.storage import (
            ConfidentialImageStorage,
            ConfidentialObjectStorage,
            LogoObjectStorage,
            default_storage_provider,
        )
        from platform_core.identity.authentication import configure_secret_cipher
        from platform_core.identity.security_email import configure_security_email_provider
        from platform_core.storage.runtime import (
            configure_binary_store,
            configure_classified_store,
            configure_private_image_store,
        )

        configure_secret_cipher(default_secret_cipher())
        configure_security_email_provider(configured_security_email_provider)
        configure_binary_store(lambda: LogoObjectStorage(default_storage_provider()))
        configure_classified_store(lambda: ConfidentialObjectStorage(default_storage_provider()))
        configure_private_image_store(lambda: ConfidentialImageStorage(default_storage_provider()))
