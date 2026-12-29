"""Client for the private Molekule app API (unofficial; may change)."""

from __future__ import annotations

import logging
import time
from typing import Any

from aiohttp import ClientError, ClientTimeout

_LOGGER = logging.getLogger(__name__)

BASE = "https://api.molekule.com/users/me/devices"
POOL_ID = "us-west-2_KqrEZKC6r"
CLIENT_ID = "1ec4fa3oriciupg94ugoi84kkk"
TOKEN_SECONDS = 50 * 60  # tokens last an hour
BAD_LOGIN = {
    "NotAuthorizedException",
    "UserNotFoundException",
    "UserNotConfirmedException",
    "PasswordResetRequiredException",
}
KNOWN_SENSORS = {"PM1", "PM2_5", "PM10", "TVOC", "CO2", "RH"}
# Summaries for the app's charts; the score itself is in the device list.
IGNORED_SENSORS = {"AIR_SCORE", "TOP_POLLUTANTS"}


class MolekuleError(Exception):
    """The cloud could not be reached or refused a request."""


class MolekuleAuthError(MolekuleError):
    """The email or password was rejected."""


def to_float(value: Any) -> float | None:
    """The API sends most numbers as strings, and "" for unknown."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def is_humidifier(device: dict[str, Any]) -> bool:
    """Return whether this is a Glow rather than a purifier."""
    product = (device.get("subProduct") or {}).get("product") or {}
    return product.get("name") == "AH" or "humidifier" in str(device.get("model")).lower()


class MolekuleClient:
    """Signs in through AWS Cognito, then talks to the REST API."""

    def __init__(self, session, username: str, password: str, run_in_executor) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._run = run_in_executor
        self._cognito = None
        self._token_time = 0.0
        self._token_kinds = ["access_token", "id_token"]
        self._reported: set[str] = set()

    def _sign_in(self) -> None:
        from pycognito import Cognito  # slow import, so not at module level

        cognito = Cognito(POOL_ID, CLIENT_ID, username=self._username)
        cognito.authenticate(password=self._password)
        self._cognito = cognito

    async def async_login(self, *, renew: bool = False) -> None:
        """Get tokens. A renewal that fails falls back to one full sign-in."""
        try:
            if renew and self._cognito is not None:
                try:
                    await self._run(self._cognito.renew_access_token)
                except Exception as err:  # noqa: BLE001
                    _LOGGER.debug("Token renewal failed: %s", type(err).__name__)
                    await self._run(self._sign_in)
            else:
                await self._run(self._sign_in)
        except Exception as err:
            response = getattr(err, "response", None) or {}
            code = response.get("Error", {}).get("Code")
            if code in BAD_LOGIN:
                raise MolekuleAuthError(code) from err
            raise MolekuleError(f"Sign-in failed: {code or type(err).__name__}") from err
        self._token_time = time.monotonic()

    async def _request(self, method: str, path: str = "", body: dict | None = None) -> Any:
        if self._cognito is None or time.monotonic() - self._token_time > TOKEN_SECONDS:
            await self.async_login(renew=True)
        for attempt in range(2):
            if attempt:
                await self.async_login(renew=True)
            for kind in list(self._token_kinds):
                headers = {
                    "authorization": getattr(self._cognito, kind) or "",
                    "x-api-version": "1.0",
                    "accept": "application/json",
                    "content-type": "application/json",
                }
                try:
                    async with self._session.request(
                        method, BASE + path, json=body, headers=headers,
                        timeout=ClientTimeout(total=20),
                    ) as resp:
                        if resp.status in (401, 403):
                            continue
                        if resp.status >= 400:
                            raise MolekuleError(f"{method} answered HTTP {resp.status}")
                        # Use the accepted token kind first from now on.
                        self._token_kinds.sort(key=lambda k: k != kind)
                        if method != "GET":
                            return None
                        return await resp.json(content_type=None)
                except (ClientError, TimeoutError, ValueError) as err:
                    raise MolekuleError(f"{method} failed: {type(err).__name__}") from err
        raise MolekuleError("The API refused freshly issued tokens")

    async def async_devices(self) -> dict[str, dict[str, Any]]:
        """Return every device on the account by serial number."""
        body = await self._request("GET")
        if not isinstance(body, dict) or not isinstance(body.get("content"), list):
            raise MolekuleError("Unexpected device list")
        return {str(d["serialNumber"]): d for d in body["content"] if d.get("serialNumber")}

    async def async_readings(self, serial: str) -> dict[str, float]:
        """Return the newest reading of each sensor from the last hour."""
        now = int(time.time() * 1000)
        body = await self._request(
            "GET",
            f"/{serial}/sensordata?aggregation=false&fromDate={now - 3_600_000}"
            f"&resolution=5&toDate={now}",
        )
        readings: dict[str, float] = {}
        for series in (body or {}).get("sensorData") or []:
            kind = str(series.get("type"))
            if kind in IGNORED_SENSORS or kind.startswith("AGG_"):
                continue
            for point in reversed(series.get("sensorDataValue") or []):
                value = to_float(point.get("v"))
                if value is not None and value != -1:  # -1 means no reading
                    readings[kind] = value
                    break
        for kind in readings.keys() - KNOWN_SENSORS - self._reported:
            self._reported.add(kind)
            _LOGGER.warning(
                "Molekule sensor type without an entity yet: %s = %s", kind, readings[kind]
            )
        return readings

    async def async_action(self, serial: str, action: str, body: dict | None = None) -> None:
        """Send a command."""
        await self._request("POST", f"/{serial}/actions/{action}", body)
