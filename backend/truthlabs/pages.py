"""Opens web pages and picks the passages that are about a claim.

The passages are cut from the page by code, so they are word for word what it says.
"""

import asyncio
import ipaddress
import logging
import re
import socket
from collections import Counter
from math import log as ln
from urllib.parse import urljoin, urlsplit

import httpcore2
import trafilatura

log = logging.getLogger(__name__)

TIMEOUT = 15
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 4
MAX_PASSAGES = 2
PASSAGE_CHARS = 500
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; fact-checker)",
    "Accept": "text/html",
    # Unpacking would let a small reply grow to any size.
    "Accept-Encoding": "identity",
}


class _PublicOnly(httpcore2.AsyncNetworkBackend):
    """Connects to public addresses only.

    A search result, or a redirect from it, could otherwise make the server open pages on its own
    network. The name is looked up once and the connection goes to the address that was checked, so
    a second lookup cannot give another answer.
    """

    def __init__(self):
        self._backend = httpcore2.AnyIOBackend()

    async def connect_tcp(
        self,
        host,
        port,
        timeout=None,  # noqa: ASYNC109 - the interface of httpcore
        local_address=None,
        socket_options=None,
    ):
        try:
            found = await asyncio.get_running_loop().getaddrinfo(
                host, port, type=socket.SOCK_STREAM
            )
        except OSError as exc:
            raise httpcore2.ConnectError(str(exc)) from exc
        addresses = [entry[4][0] for entry in found]
        if port not in (80, 443) or not all(_is_public(address) for address in addresses):
            raise httpcore2.ConnectError(f"{host}:{port} is not a public web address")
        return await self._backend.connect_tcp(
            addresses[0], port, timeout, local_address, socket_options
        )


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    # Addresses that carry an IPv4 address inside could lead back to a private one.
    inner = getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None)
    if inner or ip in ipaddress.ip_network("64:ff9b::/96"):
        return False
    return ip.is_global and not ip.is_multicast


class PageReader:
    def __init__(self, backend: httpcore2.AsyncNetworkBackend | None = None):
        self._pool = httpcore2.AsyncConnectionPool(
            network_backend=backend or _PublicOnly(), max_connections=20
        )

    async def close(self) -> None:
        await self._pool.aclose()

    async def passages(self, url: str, about: str) -> list[str]:
        """Return the passages of a page that fit `about` best. Empty if it cannot be read."""
        try:
            async with asyncio.timeout(TIMEOUT):
                html = await self._download(url)
                text = await asyncio.to_thread(trafilatura.extract, html) if html else None
        except (
            httpcore2.NetworkError,
            httpcore2.ProtocolError,
            httpcore2.TimeoutException,
            httpcore2.UnsupportedProtocol,
            TimeoutError,
            ValueError,
        ) as exc:
            log.info("Could not read %s: %r", url, exc)
            return []
        return best_passages(text or "", about)

    async def _download(self, url: str) -> bytes | None:
        for _ in range(MAX_REDIRECTS + 1):
            if urlsplit(url).scheme not in ("http", "https"):
                return None
            async with self._pool.stream("GET", url, headers=HEADERS) as response:
                headers = {k.lower(): v.decode("latin-1") for k, v in response.headers}
                if response.status in (301, 302, 303, 307, 308) and b"location" in headers:
                    url = urljoin(url, headers[b"location"])
                    continue
                if (
                    response.status != 200
                    or "html" not in headers.get(b"content-type", "")
                    or headers.get(b"content-encoding", "identity") != "identity"
                ):
                    return None
                body = b""
                async for chunk in response.aiter_stream():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        return None
                return body
        return None


def best_passages(text: str, about: str) -> list[str]:
    """Pick the passages that share the most telling words with `about`, in page order."""
    passages = _split(text)
    words = [_words(passage) for passage in passages]
    wanted = _words(about)
    # A word that is everywhere on the page tells little.
    seen_in = Counter(word for passage in words for word in passage & wanted)
    scores = [
        sum(ln(1 + len(passages) / seen_in[w]) for w in passage & wanted) for passage in words
    ]
    ranked = sorted(range(len(passages)), key=lambda i: -scores[i])[:MAX_PASSAGES]
    return [passages[i] for i in sorted(ranked) if scores[i] > 0]


def _split(text: str) -> list[str]:
    """Cut a text into passages of whole sentences, as long as PASSAGE_CHARS allows."""
    passages, current = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+|(?<=[。！？])|\n+", text):
        sentence = " ".join(sentence.split())[:PASSAGE_CHARS]
        if current and len(current) + len(sentence) >= PASSAGE_CHARS:
            passages.append(current)
            current = ""
        current = f"{current} {sentence}".strip()
    return [*passages, current] if current else passages


def _words(text: str) -> set[str]:
    words = set(re.findall(r"\w{3,}", text.casefold()))
    # Chinese and Japanese put no spaces between words, so compare pairs of characters.
    for run in re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]{2,}", text):
        words |= {run[i : i + 2] for i in range(len(run) - 1)}
    return words
