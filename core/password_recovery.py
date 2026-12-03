"""On-demand retrieval of one saved profile's own key.

Design rules:
- No caching: the plaintext exists only in the returned :class:`Secret`.
- No logging: this module never receives a logger and never formats the key.
- Read-only: recovery cannot create, modify or apply a profile.

This is password *recovery* for profiles the signed-in user already owns, not an
authentication attempt against any network.
"""

from __future__ import annotations

from core.backend import (
    BackendError,
    NoKeyAvailableError,
    PermissionDeniedError,
    ProfileNotFoundError,
    UnsupportedSecurityError,
)
from core.models import RecoveryResult, RecoveryStatus
from core.network_manager import NetworkManager
from utils.security import Secret
from utils.validators import ValidationError, validate_profile_name


class PasswordRecoveryService:
    def __init__(self, manager: NetworkManager) -> None:
        self._manager = manager

    def recover(self, profile_name: str) -> RecoveryResult:
        try:
            name = validate_profile_name(profile_name)
        except ValidationError as exc:
            return RecoveryResult(
                profile_name=str(profile_name or ""),
                status=RecoveryStatus.ERROR,
                message=str(exc),
            )

        try:
            key = self._manager.get_profile_key(name)
        except ProfileNotFoundError:
            return RecoveryResult(
                profile_name=name,
                status=RecoveryStatus.NOT_FOUND,
                message=f"The saved profile '{name}' was not found.",
            )
        except NoKeyAvailableError:
            return RecoveryResult(
                profile_name=name,
                status=RecoveryStatus.NO_KEY,
                message=(
                    "This profile has no stored key. Open networks and enterprise "
                    "(802.1X) profiles are managed by Windows."
                ),
            )
        except PermissionDeniedError:
            return RecoveryResult(
                profile_name=name,
                status=RecoveryStatus.ACCESS_DENIED,
                message=(
                    "Windows denied access to this profile's key. Try running the app "
                    "as administrator."
                ),
            )
        except UnsupportedSecurityError:
            return RecoveryResult(
                profile_name=name,
                status=RecoveryStatus.UNSUPPORTED,
                message="This profile type does not expose a recoverable key.",
            )
        except BackendError as exc:
            return RecoveryResult(
                profile_name=name,
                status=RecoveryStatus.ERROR,
                message=_safe_message(exc),
            )
        except Exception as exc:  # last-resort guard for driver quirks
            return RecoveryResult(
                profile_name=name,
                status=RecoveryStatus.ERROR,
                message=f"{type(exc).__name__}: {exc}",
            )

        if not key:
            return RecoveryResult(
                profile_name=name,
                status=RecoveryStatus.NO_KEY,
                message="This profile has no stored key (Windows returned an empty value).",
            )
        return RecoveryResult(
            profile_name=name,
            status=RecoveryStatus.SUCCESS,
            password=Secret(key, label=name),
            message="Password retrieved. It stays masked until you reveal or copy it.",
        )


def _safe_message(exc: BaseException) -> str:
    text = str(exc).strip()
    return text[:300] if text else "The WLAN service returned an error."
