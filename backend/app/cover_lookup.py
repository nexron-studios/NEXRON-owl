"""The missing cover of a Spotify track, found through Apple's public search.

Spotify sometimes publishes a track to Windows without its picture. Only then
title and artist go to Apple: no key, no account, one search per track.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx

from .config import Settings
from .normalize import now

logger = logging.getLogger(__name__)

_USER_AGENT = "nexron-owl/0.3 (local dashboard)"

#: Spotify hands in the picture a moment after the title; asking sooner would
#: send nearly every track to Apple.
GRACE = timedelta(seconds=4)

_RESULT_LIMIT = 10
#: The search returns 100 px thumbnails; the size is part of the file name.
_THUMBNAIL_SIZE = "100x100"
_COVER_SIZE = "600x600"


@dataclass(frozen=True)
class Cover:
    data: bytes
    content_type: str


def _words(text: str) -> str:
    """Both services punctuate the same title differently: "- Remastered" or "(Remastered)"."""
    return " ".join(re.findall(r"\w+", re.sub("['’]", "", text.casefold())))


def _overlaps(left: str, right: str) -> bool:
    """Apple adds suffixes such as "(feat. …)" or "& guest" that Spotify leaves out."""
    left, right = _words(left), _words(right)
    # The spaces keep "Heart" from matching inside "Heartbreak".
    return bool(left and right) and (f" {left} " in f" {right} " or f" {right} " in f" {left} ")


def pick_artwork_url(results: list[dict], title: str, artist: str) -> str | None:
    """Artwork of the matching song; ``None`` rather than somebody else's cover."""
    matches = [
        result
        for result in results
        if result.get("artworkUrl100")
        and _overlaps(result.get("trackName", ""), title)
        and _overlaps(result.get("artistName", ""), artist)
    ]
    # min() keeps Apple's order among equals; an exact title beats a remix.
    best = min(matches, key=lambda r: _words(r["trackName"]) != _words(title), default=None)
    return best["artworkUrl100"].replace(_THUMBNAIL_SIZE, _COVER_SIZE) if best else None


class CoverLookup:
    """Remembers the current track only and never makes the caller wait."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._track: tuple[str, str] | None = None
        self._missing_since: datetime | None = None
        self._task: asyncio.Task[Cover | None] | None = None

    def cover_for(self, title: str, artist: str) -> Cover | None:
        """``None`` until the search has found something; ask again on the next poll."""
        if not self._settings.cover_lookup_enabled or not title or not artist:
            return None

        if self._track != (title, artist):
            if self._task is not None:
                self._task.cancel()
            self._track = (title, artist)
            self._missing_since = now()
            self._task = None
            return None

        if self._task is None:
            if now() - self._missing_since >= GRACE:
                self._task = asyncio.create_task(self._fetch(title, artist))
            return None
        return self._task.result() if self._task.done() else None

    async def _fetch(self, title: str, artist: str) -> Cover | None:
        try:
            async with httpx.AsyncClient(
                timeout=10.0, headers={"User-Agent": _USER_AGENT}
            ) as client:
                response = await client.get(
                    self._settings.cover_lookup_url,
                    params={
                        "term": f"{artist} {title}",
                        "media": "music",
                        "entity": "song",
                        "country": "DE",
                        "limit": _RESULT_LIMIT,
                    },
                )
                response.raise_for_status()
                url = pick_artwork_url(response.json().get("results", []), title, artist)
                if url is None:
                    return None
                image = await client.get(url)
                image.raise_for_status()
                return Cover(image.content, image.headers.get("content-type", ""))
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("media.cover_lookup_failed: %s", exc)
            return None
