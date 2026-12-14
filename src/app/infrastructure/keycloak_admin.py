"""Keycloak Admin API adapter (client credentials of `member-service-admin`)."""

import time
from functools import lru_cache

from app.core.config import Settings, get_settings
from app.core.resilience import DownstreamUnavailableError, ResilientClient
from app.domain.errors import ConflictError, ServiceUnavailableError

_UNAVAILABLE = "Keycloak trenutno ni dosegljiv, vloge ni bilo mogoče dodeliti. Poskusite znova."


class KeycloakAdminClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._http = ResilientClient(
            "keycloak",
            "",
            timeout_ms=settings.http_timeout_ms,
            retry_attempts=settings.retry_attempts,
            cb_fail_max=settings.cb_fail_max,
            cb_reset_seconds=settings.cb_reset_seconds,
        )
        self._token: str | None = None
        self._token_expires = 0.0

    async def _access_token(self) -> str:
        if self._token and time.monotonic() < self._token_expires:
            return self._token
        resp = await self._http.request(
            "POST",
            self._settings.token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": self._settings.keycloak_admin_client_id,
                "client_secret": self._settings.keycloak_admin_client_secret,
            },
        )
        if resp.status_code != 200:
            raise ServiceUnavailableError(
                "Prijava storitve v Keycloak ni uspela (preverite KEYCLOAK_ADMIN_CLIENT_SECRET).",
                "identity_provider_error",
            )
        body = resp.json()
        self._token = body["access_token"]
        self._token_expires = time.monotonic() + max(5, int(body.get("expires_in", 60)) - 15)
        return self._token

    async def assign_realm_role(self, user_sub: str, role: str) -> None:
        try:
            headers = {"Authorization": f"Bearer {await self._access_token()}"}
            base = f"{self._settings.keycloak_admin_url}/users/{user_sub}/role-mappings/realm"
            current = await self._http.request("GET", base, headers=headers)
            if current.status_code == 404:
                raise ConflictError("Uporabnik v Keycloaku ne obstaja več.", "identity_user_missing")
            if current.status_code != 200:
                raise ServiceUnavailableError(_UNAVAILABLE, "identity_provider_error")
            if any(r.get("name") == role for r in current.json()):
                return
            available = await self._http.request("GET", f"{base}/available", headers=headers)
            representation = next(
                (r for r in available.json() if r.get("name") == role), None
            ) if available.status_code == 200 else None
            if representation is None:
                raise ServiceUnavailableError(
                    f"Vloge '{role}' v Keycloaku ni mogoče dodeliti.", "identity_provider_error"
                )
            assigned = await self._http.request("POST", base, headers=headers, json=[representation])
            if assigned.status_code not in (200, 204):
                raise ServiceUnavailableError(_UNAVAILABLE, "identity_provider_error")
        except DownstreamUnavailableError as exc:
            raise ServiceUnavailableError(_UNAVAILABLE, "identity_provider_unavailable") from exc


@lru_cache
def get_identity_provider() -> KeycloakAdminClient:
    return KeycloakAdminClient(get_settings())
