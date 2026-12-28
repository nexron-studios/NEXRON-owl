import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import cover_lookup
from app.config import Settings
from app.cover_lookup import CoverLookup, pick_artwork_url

ARTWORK = "https://example.test/cover.jpg/100x100bb.jpg"


def song(title: str, artist: str, url: str = ARTWORK) -> dict:
    return {"trackName": title, "artistName": artist, "artworkUrl100": url}


def test_an_exact_title_beats_a_remix_listed_first() -> None:
    results = [song("Heart (angst remix)", "Ivo & angst", "remix/100x100bb.jpg"), song("heart", "Ivo")]

    assert pick_artwork_url(results, "Heart", "Ivo") == "https://example.test/cover.jpg/600x600bb.jpg"


def test_a_featured_guest_still_matches() -> None:
    assert pick_artwork_url([song("Marechià (feat. Celia)", "Nu Genea")], "Marechià", "Nu Genea")


def test_no_cover_rather_than_somebody_elses() -> None:
    assert pick_artwork_url([song("Heart", "Someone")], "Heart", "Ivo") is None
    assert pick_artwork_url([song("Other", "Ivo")], "Heart", "Ivo") is None
    assert pick_artwork_url([song("Heartbreak", "Ivo")], "Heart", "Ivo") is None
    assert pick_artwork_url([song("Heart", "Ivory")], "Heart", "Ivo") is None


def test_punctuation_does_not_matter() -> None:
    assert pick_artwork_url([song("Help! (Remastered 2009)", "Ivo")], "Help! - Remastered 2009", "Ivo")
    assert pick_artwork_url([song("Don’t Stop", "Ivo")], "Don't Stop", "Ivo")


@pytest.fixture
def requests(monkeypatch) -> list[str]:
    """Replaces the network; every requested host lands in the list."""
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == "example.test":
            return httpx.Response(200, content=b"\xff\xd8", headers={"content-type": "image/jpeg"})
        return httpx.Response(200, json={"results": [song("Heart", "Ivo")]})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        cover_lookup.httpx,
        "AsyncClient",
        lambda **options: client(**options, transport=httpx.MockTransport(answer)),
    )
    return seen


def test_asks_once_and_only_after_the_grace_period(requests, monkeypatch) -> None:
    clock = [datetime(2026, 12, 28, 22, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(cover_lookup, "now", lambda: clock[0])

    async def play() -> None:
        lookup = CoverLookup(Settings())
        assert lookup.cover_for("Heart", "Ivo") is None
        clock[0] += timedelta(seconds=1)
        assert lookup.cover_for("Heart", "Ivo") is None
        assert lookup._task is None

        clock[0] += cover_lookup.GRACE
        lookup.cover_for("Heart", "Ivo")
        await lookup._task

        assert lookup.cover_for("Heart", "Ivo").data == b"\xff\xd8"
        assert lookup.cover_for("Heart", "Ivo").content_type == "image/jpeg"
        assert lookup.cover_for("Next", "Ivo") is None

    asyncio.run(play())
    assert requests == ["itunes.apple.com", "example.test"]


def test_switched_off_asks_nobody(requests) -> None:
    async def play() -> None:
        lookup = CoverLookup(Settings(cover_lookup_enabled=False))
        lookup.cover_for("Heart", "Ivo")
        assert lookup._track is None

    asyncio.run(play())
    assert requests == []
