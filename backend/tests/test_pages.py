import asyncio

import httpcore2
import pytest

from truthlabs.pages import PASSAGE_CHARS, PageReader, _is_public, best_passages

ARTICLE = """
<html><body><nav>Home Shop Contact</nav><article><h1>The tower</h1>
<p>Our city has many parks, and people enjoy long walks there on summer evenings with friends.</p>
<p>The Eiffel Tower stands in Paris. It was completed in March 1889 for the world's fair.</p>
<p>Tickets are sold online. The lifts are closed on some days in winter because of the wind.</p>
</article></body></html>
"""


@pytest.fixture
async def site():
    """A web server on this machine: a map of paths to raw HTTP replies. Counts the requests."""
    pages, seen = {}, []

    async def answer(reader, writer):
        path = (await reader.readline()).split()[1].decode()
        while (await reader.readline()).strip():
            pass
        seen.append(path)
        writer.write(pages[path])
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}", pages, seen
    server.close()


def page(body: str, head: str = "Content-Type: text/html; charset=utf-8") -> bytes:
    return f"HTTP/1.1 200 OK\r\n{head}\r\nConnection: close\r\n\r\n{body}".encode()


@pytest.fixture
async def reader():
    """A reader that may open pages on this machine."""
    reader = PageReader(httpcore2.AnyIOBackend())
    yield reader
    await reader.close()


async def test_finds_the_passage_word_for_word(site, reader):
    url, pages, _ = site
    pages["/a"] = page(ARTICLE)
    [found, *_] = await reader.passages(f"{url}/a", "The Eiffel Tower was completed in 1889")
    assert "The Eiffel Tower stands in Paris. It was completed in March 1889" in found


async def test_follows_redirects_but_not_forever(site, reader):
    url, pages, seen = site
    pages["/a"] = page(ARTICLE)
    pages["/old"] = b"HTTP/1.1 301 Moved\r\nLocation: /a\r\nConnection: close\r\n\r\n"
    pages["/loop"] = b"HTTP/1.1 302 Found\r\nLocation: /loop\r\nConnection: close\r\n\r\n"
    assert await reader.passages(f"{url}/old", "Eiffel Tower")
    assert await reader.passages(f"{url}/loop", "Eiffel Tower") == []
    assert seen.count("/loop") == 5


@pytest.mark.parametrize(
    "reply",
    [
        page("%PDF-1.7 Eiffel Tower", "Content-Type: application/pdf"),
        page("Eiffel Tower", "Content-Type: text/html\r\nContent-Encoding: gzip"),
        page("<p>Eiffel Tower</p>" * 200_000),
        b"HTTP/1.1 404 Not Found\r\nContent-Type: text/html\r\nConnection: close\r\n\r\nEiffel",
        b"nonsense\r\n\r\n",
        b"",
    ],
    ids=["pdf", "packed", "huge", "missing", "broken", "empty"],
)
async def test_unusable_pages_are_skipped(site, reader, reply):
    url, pages, _ = site
    pages["/a"] = reply
    assert await reader.passages(f"{url}/a", "Eiffel Tower") == []


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "169.254.169.254", "10.0.0.1", "[::1]"])
async def test_own_network_is_off_limits(host, monkeypatch):
    async def connect(*_, **__):
        pytest.fail("connected")

    monkeypatch.setattr(httpcore2.AnyIOBackend, "connect_tcp", connect)
    reader = PageReader()
    assert await reader.passages(f"http://{host}/", "x") == []
    await reader.close()


async def test_nothing_reaches_a_private_server_even_through_a_name(site, monkeypatch):
    url, pages, seen = site
    pages["/"] = page(ARTICLE)
    port = int(url.rpartition(":")[2])
    looked_up = [(2, 1, 6, "", ("93.184.216.34", port)), (2, 1, 6, "", ("127.0.0.1", port))]

    async def lookup(*_, **__):
        return looked_up

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
    reader = PageReader()
    assert await reader.passages(f"http://innocent.example:{port}/", "Eiffel") == []
    assert await reader.passages("http://innocent.example/", "Eiffel") == []
    await reader.close()
    assert seen == []


def test_public_addresses():
    assert _is_public("93.184.216.34") and _is_public("2606:2800:220:1::1")
    for address in (
        "127.0.0.1",
        "192.168.1.1",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "::",
        "fe80::1%eth0",
        "fd00::1",
        "::ffff:10.0.0.1",
        "2002:7f00:1::",
        "64:ff9b::a00:1",
    ):
        assert not _is_public(address), address


def test_passages_are_short_and_about_the_claim():
    text = "Bread is baked. " * 100 + "The bridge opened in 1932. " + "Cakes are sweet. " * 100
    found = best_passages(text, "The bridge opened in 1950")
    assert "The bridge opened in 1932." in found[0]
    assert all(len(p) <= PASSAGE_CHARS for p in found)
    assert best_passages(text, "Quantum physics") == []
    assert best_passages("", "x") == []


def test_passages_in_a_language_without_spaces():
    text = "東京は日本の首都です。" * 60 + "富士山の高さは3776メートルです。"
    assert "富士山の高さは3776メートルです。" in "".join(best_passages(text, "富士山の高さ"))
