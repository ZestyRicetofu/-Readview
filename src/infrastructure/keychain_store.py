"""`SecretStore` port implementation delegating to the keychain module."""

from __future__ import annotations

from typing import Any

from . import keychain


class KeychainSecretStore:
    def get_secret(self, account: str) -> str:
        return keychain.get_secret(account)

    def get_secrets_status(self) -> dict[str, Any]:
        return keychain.get_secrets_status()

    def save_secrets(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return keychain.save_secrets(*args, **kwargs)

    def clear_secrets(self, targets: list[str] | None = None) -> dict[str, Any]:
        return keychain.clear_secrets(targets)
