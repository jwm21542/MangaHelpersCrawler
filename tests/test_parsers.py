"""Offline checks for the parser - no network needed.

    python -m tests.test_parsers        # from the repo root

tests/fixtures/ holds a trimmed copy of the live response captured on
2026-11-27: same markup/keys, long bodies shortened, neighbour items dropped.
"""
import importlib.util
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures")

spec = importlib.util.spec_from_file_location("crawler", os.path.join(ROOT, "MangaHelpersCrawler.py"))
crawler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(crawler)


def fixture(name: str) -> str:
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


class FakeFetcher:
    """Answers the crawler's reads from fixtures, keyed by URL fragment."""

    min_interval = 0.0
    verbose = False

    def __init__(self, routes):
        self.routes = routes

    def _pick(self, url: str):
        for fragment, payload in self.routes:
            if fragment in url:
                return payload
        raise AssertionError(f"FakeFetcher has no route for {url}")

    def get_text(self, url, **kwargs):
        payload = self._pick(url)
        assert isinstance(payload, str), url
        return payload

    def get_json(self, url, **kwargs):
        payload = self._pick(url)
        return json.loads(payload) if isinstance(payload, str) else payload

    def post_json(self, url, payload, **kwargs):
        return self.get_json(url)

    def close(self):
        pass


class MangaHelpersTests(unittest.TestCase):
    def test_thread_and_posts(self):
        fetcher = FakeFetcher([
            ("the-breaker-by-geuk", fixture("mangahelpers_thread.html")),
            ("webtoon-the-god-of-high-school", fixture("mangahelpers_thread.html")),
            ("/forums/manhwa.966/", fixture("mangahelpers_forum.html")),
        ])
        rows = crawler.crawl(threads=1, pages=1, fetcher=fetcher)
        self.assertEqual(len(rows), 2)
        row = rows[0]
        self.assertEqual(row["platform"], "MangaHelpers")
        self.assertRegex(row["post_created_time"], r"^\d{4}-\d{2}-\d{2} ")
        self.assertTrue(row["author"])
        self.assertTrue(row["post_detail"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
