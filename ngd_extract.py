"""Newgrounds audio page metadata extraction for CatchEtude's standalone downloader."""

from __future__ import annotations

import email.utils
import re

import requests
from bs4 import BeautifulSoup
from dateutil import parser


HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
USE_NG_UPLOADED_DATE = False


class NGError(Exception):
    """Raised when a Newgrounds audio page cannot be resolved."""


def parse_http_date(value: str | None) -> float | None:
    try:
        return email.utils.parsedate_to_datetime(value).timestamp() if value else None
    except Exception:
        return None


def extract_ng_uploaded_ts(soup: BeautifulSoup) -> float | None:
    try:
        stats = soup.select_one("#sidestats dl.sidestats")
        if not stats:
            return None

        for dt in stats.find_all("dt"):
            if dt.get_text(strip=True) != "Uploaded":
                continue

            date_node = dt.find_next_sibling("dd")
            time_node = date_node.find_next_sibling("dd") if date_node else None
            if not date_node or not time_node:
                return None

            raw = f"{date_node.get_text(strip=True)} {time_node.get_text(strip=True)}"
            return parser.parse(raw).timestamp()
    except Exception:
        return None

    return None


def extract_ng(song_id: str) -> dict:
    """Resolve title, artist, MP3 URL and the best available source timestamp."""
    song_id = str(song_id or "").strip()
    if not song_id.isdigit():
        raise NGError("ID no numérico")

    page_url = f"https://www.newgrounds.com/audio/listen/{song_id}"
    response = requests.get(page_url, headers=HEADERS, timeout=20)
    if response.status_code != 200:
        raise NGError(f"HTTP {response.status_code} al pedir la página NG")

    soup = BeautifulSoup(response.text, "html.parser")
    if soup.find(id="pageerror"):
        raise NGError("Audio no existe o fue eliminado (pageerror)")

    title = soup.title.get_text(strip=True) if soup.title else f"newgrounds_{song_id}"

    artist = None
    author_link = soup.select_one("div.authorlinks h4 a")
    if author_link:
        artist = author_link.get_text(strip=True) or None

    mp3_match = re.search(
        r"""https?://audio\.ngfiles\.com/[^\s"'<>]+?\.mp3""",
        response.text,
    )
    if mp3_match:
        mp3_url = mp3_match.group(0)
    else:
        escaped_match = re.search(
            r"""audio\.ngfiles\.com\\?/[^^\s"'<>]+?\.mp3""",
            response.text,
        )
        if not escaped_match:
            raise NGError("No se encontró enlace mp3 en HTML")

        raw_url = escaped_match.group(0).replace("\\/", "/")
        mp3_url = "https://" + raw_url if raw_url.startswith("audio.") else raw_url

    last_modified_ts = None
    content_length = None
    try:
        head = requests.head(
            mp3_url,
            headers=HEADERS,
            allow_redirects=True,
            timeout=15,
        )
        content_length_header = head.headers.get("Content-Length")
        if content_length_header and content_length_header.isdigit():
            content_length = int(content_length_header)

        file_timestamp = parse_http_date(
            head.headers.get("Last-Modified") or head.headers.get("Date")
        )
        uploaded_timestamp = (
            extract_ng_uploaded_ts(soup) if USE_NG_UPLOADED_DATE else None
        )
        last_modified_ts = (
            uploaded_timestamp
            if uploaded_timestamp is not None
            else file_timestamp
        )
    except requests.RequestException:
        # The MP3 GET still works on hosts that reject HEAD requests.
        pass

    return {
        "title": title,
        "artist": artist,
        "mp3_url": mp3_url,
        "content_length": content_length,
        "last_modified_ts": last_modified_ts,
    }
