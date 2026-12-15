"""BTWB website client: CSRF login, session cookie, member ID discovery.

BTWB has no API (JSON requests get 406), so everything is HTML fetched with a
logged-in session cookie. Redirects are followed by hand so a bounce to the
sign-in page can be seen and treated as "signed out".
"""
from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass
import logging
import re
import time
from urllib.parse import urljoin, urlparse

import aiohttp
from bs4 import BeautifulSoup

from .const import (
    BASE_URL,
    REQUEST_INTERVAL,
    REQUEST_TIMEOUT,
    SESSION_PATH,
    SIGNIN_PATH,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)

_HEADERS = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
_TIMEOUT = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
_MAX_REDIRECTS = 5
_REDIRECT_STATUSES = (301, 302, 303, 307, 308)

_ANALYZE_RE = re.compile(r"^/analyze/members/(\d+)(?:/|$)")
_HISTORY_RE = re.compile(r"^/members/(\d+)/workout_sessions(?:/|$)")
_MEMBER_RE = re.compile(r"^/members/(\d+)(?:/|$)")


class BtwbError(Exception):
    """BTWB answered in a way we don't understand."""


class BtwbConnectionError(BtwbError):
    """BTWB could not be reached, or had a server error."""


class BtwbAuthError(BtwbError):
    """BTWB rejected the email or password."""


class _SignedOut(Exception):
    """A request was bounced to the sign-in page."""


@dataclass
class _Response:
    url: str
    status: int
    location: str | None  # Location header, for redirects
    text: str  # body, read only for 200s


def _is_signin(url: str) -> bool:
    return urlparse(url).path.rstrip("/") == SIGNIN_PATH


def _csrf_token(html: str) -> str | None:
    """The Rails authenticity_token from the sign-in form (or the meta tag)."""
    soup = BeautifulSoup(html, "html.parser")
    form = soup.find("form", action=SESSION_PATH)
    if form and (field := form.find("input", attrs={"name": "authenticity_token"})):
        if value := field.get("value"):
            return value
    if meta := soup.find("meta", attrs={"name": "csrf-token"}):
        return meta.get("content") or None
    return None


def _has_signin_form(html: str) -> bool:
    return f'action="{SESSION_PATH}"' in html


def find_member_id(url: str, html: str) -> str | None:
    """Find the signed-in member's ID on a page.

    Strongest signal first: the page URL itself, then "Analyze" links (only
    ever for yourself), then workout-history links, then any profile link.
    Feeds link to other athletes too, so within a tier the most-linked ID wins.
    """
    path = urlparse(url).path
    for pattern in (_ANALYZE_RE, _HISTORY_RE, _MEMBER_RE):
        if match := pattern.match(path):
            return match.group(1)

    hrefs = [
        urlparse(urljoin(url, a["href"])).path
        for a in BeautifulSoup(html, "html.parser").find_all("a", href=True)
    ]
    for pattern in (_ANALYZE_RE, _HISTORY_RE, _MEMBER_RE):
        counts = Counter(m.group(1) for href in hrefs if (m := pattern.match(href)))
        if counts:
            _LOGGER.debug("Member ID candidates (%s): %s", pattern.pattern, counts)
            return counts.most_common(1)[0][0]
    return None


class BtwbClient:
    """A signed-in BTWB web session for one account."""

    def __init__(
        self, session: aiohttp.ClientSession, email: str, password: str
    ) -> None:
        # The session needs its own cookie jar (async_create_clientsession),
        # never HA's shared one.
        self._session = session
        self._email = email
        self._password = password
        self._login_lock = asyncio.Lock()
        self._request_lock = asyncio.Lock()
        self._last_request = 0.0
        self.member_id: str | None = None

    async def async_login(self) -> str:
        """Sign in and return the member ID.

        Raises BtwbAuthError for a wrong email/password, BtwbConnectionError
        if BTWB is unreachable, BtwbError for anything unexpected.
        """
        signin = await self._fetch(SIGNIN_PATH)
        if not (token := _csrf_token(signin.text)):
            raise BtwbError("No authenticity_token on the sign-in page")

        resp = await self._request(
            "POST",
            urljoin(BASE_URL, SESSION_PATH),
            data={
                "authenticity_token": token,
                "login": self._email,
                "password": self._password,
                "remember_me": "1",
            },
        )
        if resp.status == 422:
            raise BtwbError("BTWB rejected the sign-in form (CSRF token)")
        if resp.status not in _REDIRECT_STATUSES:
            # Rails re-renders the form on some failures instead of redirecting.
            if resp.status == 200 and _has_signin_form(resp.text):
                raise BtwbAuthError("Email or password not accepted")
            raise BtwbError(f"Unexpected sign-in response: HTTP {resp.status}")

        location = urljoin(resp.url, resp.location or "")
        if _is_signin(location):
            # Failed sign-ins redirect back to /signin with a flash message.
            raise BtwbAuthError("Email or password not accepted")

        try:
            landing = await self._fetch(location)
        except _SignedOut as err:
            raise BtwbError("Signed in, but the session cookie was not kept") from err

        if not (member_id := find_member_id(landing.url, landing.text)):
            _LOGGER.debug("No member ID found on landing page %s", landing.url)
            raise BtwbError("Signed in, but could not find the member ID")
        _LOGGER.debug("Signed in to BTWB as member %s", member_id)
        self.member_id = member_id
        return member_id

    async def async_get_html(self, path: str) -> str:
        """GET a page as the signed-in member, signing in again if needed."""
        if self.member_id is None:
            async with self._login_lock:
                if self.member_id is None:
                    await self.async_login()
        try:
            return (await self._fetch(path)).text
        except _SignedOut:
            _LOGGER.debug("BTWB session expired; signing in again")
        async with self._login_lock:
            await self.async_login()
        try:
            return (await self._fetch(path)).text
        except _SignedOut as err:
            raise BtwbError(f"Still signed out after signing in: {path}") from err

    async def _fetch(self, path_or_url: str) -> _Response:
        """GET, following redirects; raise _SignedOut on a bounce to /signin."""
        url = urljoin(BASE_URL, path_or_url)
        for _ in range(_MAX_REDIRECTS + 1):
            resp = await self._request("GET", url)
            if resp.status in _REDIRECT_STATUSES:
                url = urljoin(url, resp.location or "")
                if _is_signin(url) and not _is_signin(path_or_url):
                    raise _SignedOut(path_or_url)
                continue
            if resp.status != 200:
                raise BtwbError(f"HTTP {resp.status} for {url}")
            return resp
        raise BtwbError(f"Too many redirects for {path_or_url}")

    async def _request(self, method: str, url: str, **kwargs) -> _Response:
        # One request at a time, at least REQUEST_INTERVAL apart: be polite.
        async with self._request_lock:
            wait = self._last_request + REQUEST_INTERVAL - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                return await self._send(method, url, **kwargs)
            finally:
                self._last_request = time.monotonic()

    async def _send(self, method: str, url: str, **kwargs) -> _Response:
        try:
            async with self._session.request(
                method,
                url,
                headers=_HEADERS,
                timeout=_TIMEOUT,
                allow_redirects=False,
                **kwargs,
            ) as resp:
                text = await resp.text() if resp.status == 200 else ""
                if resp.status >= 500:
                    raise BtwbConnectionError(f"HTTP {resp.status} for {url}")
                return _Response(
                    str(resp.url), resp.status, resp.headers.get("Location"), text
                )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise BtwbConnectionError(f"Could not reach BTWB: {err}") from err
