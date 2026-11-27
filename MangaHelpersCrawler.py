"""MangaHelpers forum (mangahelpers.com/forum) - manhwa discussion threads.

Verified live 2026-11-27 (plain ``requests``, no login, XenForo HTML):

    GET https://mangahelpers.com/forum/forums/manhwa.966/          -> 26 threads listed
    GET https://mangahelpers.com/forum/threads/<slug>.<id>/page-N  -> 20 posts per page

Selectors: ``.structItem--thread`` for the thread list (``a[href*='/threads/']``
title + ``time[datetime]`` of the latest post); ``article.message`` for posts
(``.message-name`` author, ``time[datetime]`` exact ISO timestamp,
``.bbWrapper`` body, optional ``.reactionsBar`` with reaction names).

This file is self-contained on purpose (same layout as the other *Crawler repos in
this account): the HTTP layer and the CSV schema helpers live below the crawler, so the
script runs with nothing but `requests` + `beautifulsoup4` installed.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import random
import re
import sys
import time
import urllib.parse
from typing import Any, Iterable

import requests
# ---------------------------------------------------------------------------
# HTTP layer (shared by the *Crawler repos)
# ---------------------------------------------------------------------------
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

DEFAULT_HEADERS = {
    "User-Agent": DEFAULT_UA,
    # No "br": we ask only for encodings `requests` can decode itself.
    "Accept-Encoding": "gzip, deflate",
    "Accept-Language": "en-US,en;q=0.9,ko;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


class FetchError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, url: str = ""):
        super().__init__(message)
        self.status = status
        self.url = url


class Fetcher:
    """Session wrapper with per-host spacing, retries and readable errors."""

    def __init__(
        self,
        headers: dict[str, str] | None = None,
        min_interval: float = 0.8,
        retries: int = 3,
        timeout: float = 30.0,
        verbose: bool = True,
    ):
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        if headers:
            self.session.headers.update(headers)
        self.min_interval = min_interval
        self.retries = retries
        self.timeout = timeout
        self.verbose = verbose
        self._last: dict[str, float] = {}

    # -- politeness ----------------------------------------------------
    def _wait(self, host: str) -> None:
        last = self._last.get(host)
        if last is None:
            return
        gap = time.time() - last
        if gap < self.min_interval:
            time.sleep(self.min_interval - gap + random.uniform(0, 0.2))

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"    {msg}")

    # -- requests ------------------------------------------------------
    def request(self, method: str, url: str, **kwargs) -> requests.Response:
        host = urllib.parse.urlsplit(url).netloc
        kwargs.setdefault("timeout", self.timeout)
        kwargs.setdefault("allow_redirects", True)
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            self._wait(host)
            try:
                resp = self.session.request(method, url, **kwargs)
                self._last[host] = time.time()
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    backoff = 1.5 * attempt + random.uniform(0, 1)
                    self._log(f"HTTP {resp.status_code} on {url} - retry {attempt} in {backoff:.1f}s")
                    time.sleep(backoff)
                    continue
                if resp.status_code >= 400:
                    raise FetchError(
                        f"HTTP {resp.status_code} for {method} {url}", resp.status_code, url
                    )
                return resp
            except requests.RequestException as exc:  # network error
                last_error = exc
                self._last[host] = time.time()
                if attempt < self.retries:
                    backoff = 1.5 * attempt + random.uniform(0, 1)
                    self._log(f"network error ({type(exc).__name__}) - retry {attempt} in {backoff:.1f}s")
                    time.sleep(backoff)
                    continue
        raise FetchError(f"gave up on {method} {url}: {last_error}", None, url)

    def get(self, url: str, **kwargs) -> requests.Response:
        return self.request("GET", url, **kwargs)

    def get_text(self, url: str, **kwargs) -> str:
        resp = self.get(url, **kwargs)
        if not resp.encoding or resp.encoding.lower() in ("iso-8859-1",):
            resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text

    def get_json(self, url: str, **kwargs) -> Any:
        return self.get(url, **kwargs).json()

    def post_json(self, url: str, payload: dict, **kwargs) -> Any:
        kwargs.setdefault("json", payload)
        resp = self.request("POST", url, **kwargs)
        return resp.json()

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> "Fetcher":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def soup(html: str):
    """BeautifulSoup with lxml, falling back to the stdlib parser."""
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "lxml")


# ---------------------------------------------------------------------------
# CSV schema (shared by the *Crawler repos)
# ---------------------------------------------------------------------------
FIELDS = [
    "post_detail",
    "platform",
    "post_like",
    "post_created_time",
    "post_source",
    "genre",
    "author",
    "title",
    "topic",
    "language",
    "post_id",
]

TZ_UTC = dt.timezone.utc


def utc_time(ts: float | int | None) -> str:
    """Epoch seconds/milliseconds -> 'YYYY-MM-DD HH:MM:SS' (UTC)."""
    if ts in (None, ""):
        return ""
    ts = float(ts)
    if ts > 1e11:  # milliseconds
        ts /= 1000.0
    return dt.datetime.fromtimestamp(ts, TZ_UTC).strftime("%Y-%m-%d %H:%M:%S")


_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

_DATE_PATTERNS = [
    # 2026-11-26 13:15:04 / 2026-11-26T05:05:06+09:00
    (re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?"), "ymdhms"),
    # 2026-11-26
    (re.compile(r"^(\d{4})-(\d{2})-(\d{2})$"), "ymd"),
    # Nov 10, 2026 / Apr  1, 2025
    (re.compile(r"^([A-Za-z]{3})[a-z]*\s+(\d{1,2}),\s*(\d{4})$"), "mdy"),
    # 4y / 2y / Jul 8 / 14시간 전 style relatives -> left blank
]


def loose_datetime(text: str | None) -> str:
    """Parse the date strings the sites actually print into UTC 'YYYY-MM-DD HH:MM:SS'.

    Absolute dates are taken as UTC when no zone is given (the sites print the
    viewer's zone, so the value is a date-level approximation, never a lie about
    the day). Relative labels ("2y", "14시간 전") return "" - callers keep the raw
    label in ``title``/``topic`` instead of inventing a timestamp.
    """
    if not text:
        return ""
    text = re.sub(r"\s+", " ", str(text)).strip()
    for pat, kind in _DATE_PATTERNS:
        m = pat.match(text)
        if not m:
            continue
        if kind == "ymdhms":
            y, mo, d, h, mi = (int(x) for x in m.groups()[:5])
            s = int(m.group(6) or 0)
        elif kind == "ymd":
            y, mo, d = (int(x) for x in m.groups())
            h = mi = s = 0
        else:  # mdy
            mo = _MONTHS.get(m.group(1).lower()[:3], 0)
            d, y = int(m.group(2)), int(m.group(3))
            h = mi = s = 0
        try:
            return dt.datetime(y, mo, d, h, mi, s, tzinfo=TZ_UTC).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            return ""
    return ""


def clean(value: Any, limit: int = 8000) -> Any:
    """Collapse whitespace and trim over-long bodies (keeps CSV cells sane)."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return int(value)
    text = re.sub(r"[ \t\r\f\v]+", " ", str(value))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:limit]


def make_row(
    *,
    post_detail: Any = "",
    platform: str,
    post_like: Any = "",
    post_created_time: Any = "",
    post_source: str = "",
    genre: str = "",
    author: Any = "",
    title: Any = "",
    topic: Any = "",
    language: str = "",
    post_id: Any = "",
) -> dict:
    return {
        "post_detail": clean(post_detail),
        "platform": platform,
        "post_like": clean(post_like),
        "post_created_time": post_created_time or "",
        "post_source": post_source or "",
        "genre": genre,
        "author": clean(author, 200),
        "title": clean(title, 400),
        "topic": clean(topic, 400),
        "language": language,
        "post_id": clean(post_id, 120),
    }


def write_csv(rows: Iterable[dict], path: str) -> int:
    rows = list(rows)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return len(rows)


# ---------------------------------------------------------------------------
# Date window (--days / --since / --until)
# ---------------------------------------------------------------------------
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
#: How many older-than-`since` items in a row end a newest-first listing.
#: Pinned or re-ranked items sit among the newest ones, so one old date proves
#: nothing; a run of them does.
EARLY_STOP_BUFFER = 3


def parse_date_arg(value: str | None, *, end_of_day: bool = False) -> str:
    """``--since``/``--until`` value -> ``'YYYY-MM-DD HH:MM:SS'`` (UTC).

    A bare date means midnight, or 23:59:59 with ``end_of_day`` (so ``--until
    2026-11-27`` includes that whole day). A full timestamp (``2026-11-27
    09:30`` or the ``T``-separated form) is kept to the second. Empty -> ``""``;
    anything else raises ``ValueError``, which the CLI turns into a message.
    """
    if not value:
        return ""
    text = str(value).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            moment = dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
        if fmt == "%Y-%m-%d" and end_of_day:
            moment = moment.replace(hour=23, minute=59, second=59)
        return moment.strftime(DATE_FORMAT)
    raise ValueError(f"unrecognised date {value!r} - use YYYY-MM-DD")


class DateWindow:
    """Inclusive ``[since, until]`` window over UTC ``'YYYY-MM-DD HH:MM:SS'`` stamps.

    Both bounds are optional and an inactive window keeps every row. Rows whose
    date the site never printed are **kept** by default - a missing date is not
    evidence of an old item, and dropping it would quietly hide data. Pass
    ``strict=True`` (CLI: ``--drop-undated``) to drop those rows as well.
    """

    def __init__(self, since: str = "", until: str = "", *, strict: bool = False):
        self.since = since or ""
        self.until = until or ""
        self.strict = strict

    @property
    def active(self) -> bool:
        return bool(self.since or self.until)

    def contains(self, stamp: str | None) -> bool:
        if not self.active:
            return True
        if not stamp:
            return not self.strict
        if self.since and stamp < self.since:
            return False
        if self.until and stamp > self.until:
            return False
        return True

    def describe(self) -> str:
        if not self.active:
            return "off"
        parts = []
        if self.since:
            parts.append(f"since {self.since}")
        if self.until:
            parts.append(f"until {self.until}")
        return ", ".join(parts) + (" (undated rows dropped)" if self.strict else "")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"DateWindow({self.since!r}, {self.until!r}, strict={self.strict})"


def build_window(
    days: int | None = None,
    since: str | None = None,
    until: str | None = None,
    *,
    strict: bool = False,
    now: dt.datetime | None = None,
) -> DateWindow:
    """CLI values -> :class:`DateWindow`.

    ``--days 7`` starts at 00:00 UTC seven days before ``now`` (``--days 30``
    likewise), so "the last week" always covers seven whole days including
    today. ``--since`` wins over ``--days`` when both are given, though the CLI
    makes them mutually exclusive.
    """
    if days is not None:
        if days < 0:
            raise ValueError("--days cannot be negative")
        moment = now or dt.datetime.now(TZ_UTC)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=TZ_UTC)
        start = (moment.astimezone(TZ_UTC) - dt.timedelta(days=days)).strftime("%Y-%m-%d")
        since = start
    return DateWindow(parse_date_arg(since), parse_date_arg(until, end_of_day=True),
                      strict=strict)


def filter_rows(rows: Iterable[dict], window: DateWindow | None = None) -> list[dict]:
    """Rows whose ``post_created_time`` falls inside ``window`` (page order kept)."""
    window = window or DateWindow()
    return [row for row in rows if window.contains(row.get("post_created_time"))]


def crossed_window(stamps: Iterable[str], window: DateWindow | None = None,
                   *, buffer: int = EARLY_STOP_BUFFER) -> bool:
    """True once ``buffer`` dated items **in a row** are older than ``window.since``.

    Only for listings that are verifiably newest-first. Pinned items and mild
    re-ranking put an old date among the newest ones, so a single older item
    must not end pagination; a run of ``buffer`` of them does. Undated items are
    skipped - they neither confirm nor deny the order. An inactive window, or
    one with only ``until``, never stops pagination.
    """
    window = window or DateWindow()
    if not window.since:
        return False
    need = max(1, buffer)
    older = 0
    for stamp in stamps:
        if not stamp:
            continue
        if stamp < window.since:
            older += 1
            if older >= need:
                return True
        else:
            older = 0
    return False


def add_window_args(p: argparse.ArgumentParser) -> None:
    """The shared date-filter flags, identical in every *Crawler repo."""
    group = p.add_mutually_exclusive_group()
    group.add_argument("--days", type=int, default=None,
                       help="only items from the last N days (7 = last week, 30 = last month)")
    group.add_argument("--since", default=None,
                       help="only items on/after this date (YYYY-MM-DD)")
    p.add_argument("--until", default=None,
                   help="only items on/before this date (YYYY-MM-DD)")
    p.add_argument("--drop-undated", action="store_true",
                   help="also drop rows whose date the site did not print (default: keep them)")


def window_from_args(args, *, now: dt.datetime | None = None) -> DateWindow:
    """Parsed CLI args -> :class:`DateWindow`, exiting with a readable message."""
    try:
        return build_window(getattr(args, "days", None), getattr(args, "since", None),
                            getattr(args, "until", None),
                            strict=getattr(args, "drop_undated", False), now=now)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}")


def window_summary(rows: Iterable[dict], window: DateWindow | None = None,
                   total: int | None = None) -> str:
    """One line for the CLI: how many rows the window kept, and the undated ones."""
    rows = list(rows)
    window = window or DateWindow()
    undated = sum(1 for row in rows if not row.get("post_created_time"))
    if not window.active:
        return f"{len(rows)} rows (no date filter; {undated} without a printed date)"
    head = (f"{len(rows)} of {total} rows inside {window.describe()}" if total is not None
            else f"{len(rows)} rows inside {window.describe()}")
    if undated:
        head += (f"; {undated} dropped for having no printed date" if window.strict
                 else f"; {undated} kept without a printed date")
    return head


# ---------------------------------------------------------------------------
# MangaHelpersCrawler
# ---------------------------------------------------------------------------
import re


PLATFORM = "MangaHelpers"
GENRE = "manhwa"
BASE = "https://mangahelpers.com/forum"
DEFAULT_FORUM = f"{BASE}/forums/manhwa.966/"


def list_threads(fetcher: Fetcher, forum_url: str, max_threads: int) -> list[tuple[str, str]]:
    doc = soup(fetcher.get_text(forum_url))
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in doc.select(".structItem--thread"):
        link = item.select_one("a[href*='/threads/']")
        if not link:
            continue
        href = link["href"]
        url = href if href.startswith("http") else "https://mangahelpers.com" + (
            href if href.startswith("/") else "/" + href)
        if url in seen:
            continue
        seen.add(url)
        found.append((link.get_text(" ", strip=True), url.rstrip("/") + "/"))
        if len(found) >= max_threads:
            break
    return found


def crawl_thread(fetcher: Fetcher, title: str, thread_url: str, pages: int,
                 limit: int | None, window: DateWindow | None = None) -> list[dict]:
    """Posts of one thread. XenForo pages a thread oldest-first, so there is no
    early stop here: a thread with a date window is read to the requested last
    page and filtered, and recent posts of a long thread sit on its last pages."""
    window = window or DateWindow()
    rows: list[dict] = []
    for page in range(1, max(1, pages) + 1):
        url = thread_url if page == 1 else f"{thread_url}page-{page}/"
        try:
            doc = soup(fetcher.get_text(url))
        except Exception as exc:
            if page == 1:
                print(f"  ! {url}: {exc}")
            break
        posts = doc.select("article.message")
        page_rows: list[dict] = []
        for post in posts:
            author_el = post.select_one(".message-name")
            time_el = post.select_one("time[datetime]")
            body_el = post.select_one(".bbWrapper")
            reactions = post.select_one(".reactionsBar")
            page_rows.append(
                make_row(
                    post_detail=body_el.get_text("\n", strip=True) if body_el else "",
                    platform=PLATFORM,
                    post_like=_reaction_count(reactions),
                    post_created_time=utc_time(
                        _epoch(time_el.get("datetime")) if time_el else None
                    ),
                    post_source=url,
                    genre=GENRE,
                    author=author_el.get_text(strip=True) if author_el else "",
                    title=title,
                    topic="manhwa forum",
                    language="English",
                    post_id=post.get("data-content") or "",
                )
            )
        rows.extend(filter_rows(page_rows, window))
        print(f"    {title} page {page}: {len(posts)} posts")
        if not posts or not doc.select_one("a.pageNav-jump--next"):
            break
        if limit and len(rows) >= limit:
            break
    return rows[:limit] if limit else rows


def _reaction_count(bar) -> int | str:
    """'Reactions: alice, bob and carol' -> 3 (names are not a metric)."""
    if not bar:
        return ""
    text = re.sub(r"^\s*Reactions\s*:\s*", "", bar.get_text(" ", strip=True))
    if not text:
        return ""
    parts = re.split(r"\s*,\s*|\s+and\s+", text)
    return len([p for p in parts if p.strip()])


def _epoch(iso: str | None) -> float | None:
    if not iso:
        return None
    from datetime import datetime

    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def crawl(
    forum_url: str = DEFAULT_FORUM,
    threads: int = 2,
    pages: int = 1,
    limit: int | None = None,
    fetcher: Fetcher | None = None,
    window: DateWindow | None = None,
) -> list[dict]:
    own = fetcher is None
    fetcher = fetcher or Fetcher()
    window = window or DateWindow()
    rows: list[dict] = []
    try:
        listed = list_threads(fetcher, forum_url, max(1, threads))
        print(f"  {len(listed)} threads in {forum_url}")
        for title, url in listed:
            rows.extend(crawl_thread(fetcher, title, url, pages,
                                     None if not limit else max(0, limit - len(rows)),
                                     window=window))
            if limit and len(rows) >= limit:
                break
    finally:
        if own:
            fetcher.close()
    return rows[:limit] if limit else rows

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Crawl MangaHelpers manhwa forum threads.")
    p.add_argument("--forum", default=DEFAULT_FORUM, help="forum URL (default: manhwa.966)")
    p.add_argument("--threads", type=int, default=2, help="threads to open (default 2)")
    p.add_argument("--pages", type=int, default=1, help="post pages per thread")
    p.add_argument("--limit", type=int, default=25, help="max rows (default 25)")
    p.add_argument("--out", default="MangaHelpersCrawlerResults.csv", help="output CSV path")
    p.add_argument("--quiet", action="store_true", help="less per-page logging")
    add_window_args(p)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    window = window_from_args(args)
    rows = crawl(forum_url=args.forum, threads=args.threads, pages=args.pages, limit=args.limit,
                 window=window)
    if not rows:
        print("no rows collected" + (f" for {window.describe()}" if window.active else ""))
        return 1
    write_csv(rows, args.out)
    print(f"\n{len(rows)} rows -> {args.out}  [{window_summary(rows, window)}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
