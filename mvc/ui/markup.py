# -*- coding: utf-8 -*-
"""Safe primitives for the hand-written HTML blocks.

Everything the app renders as raw HTML comes from Scryfall — set names, card
names, image URLs. It is external input, so nothing reaches an
``unsafe_allow_html`` block without passing through here first.
"""

from __future__ import annotations

import html as _html
from urllib.parse import urlparse

# Scryfall serves card and symbol art from these hosts.
_ALLOWED_ASSET_HOSTS = ("scryfall.io", "scryfall.com")


def esc(value: object) -> str:
    """Escape text for interpolation into markup, quotes included."""
    return _html.escape(str(value), quote=True)


def compact(markup: str) -> str:
    """Collapse an HTML block onto a single line for `unsafe_allow_html`.

    Streamlit renders through CommonMark, which treats a whitespace-only line
    as the end of an HTML block and any 4-space-indented line as a code block.
    A readable, indented triple-quoted template therefore renders as source
    once two builders are concatenated (the common indent is then empty, so
    Streamlit's own dedent is a no-op). Flattening to one line removes both
    hazards. Lines are joined with a space, never glued, so prose that wraps
    across lines keeps its word breaks; HTML collapses the space anyway.
    """
    return " ".join(line.strip() for line in markup.splitlines() if line.strip())


def safe_url(url: str | None) -> str | None:
    """Return an escaped https Scryfall URL, or None if it is anything else.

    A URL is interpolated into ``href`` and into ``url()`` inside a ``style``
    attribute, so an off-host or non-https value is refused rather than
    escaped and trusted.
    """
    if not url:
        return None
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if not any(host == allowed or host.endswith("." + allowed) for allowed in _ALLOWED_ASSET_HOSTS):
        return None
    return esc(url)
