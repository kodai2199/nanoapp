"""The plugin index (M8.1 R10): the file's schema, and where the list comes from."""

from __future__ import annotations

import http.server
import threading
from datetime import date, timedelta
from pathlib import Path

import pytest

from nanoapp_core import index, updates
from nanoapp_core.index import INDEX_URL, parse

TODAY = date(2026, 12, 14)

ENTRY = """
[[plugin]]
id = "{id}"
name = {{en = "Keithley", it = "Keithley it"}}
description = {{en = "2400 and 6430.", it = "2400 e 6430."}}
git = "{git}"
first_party = {first}
min_app = "0.2.0"
"""


def _file(*ids: str, git: str = "https://github.com/lab/{id}", first: str = "false"):
    rows = (ENTRY.format(id=i, git=git.format(id=i), first=first) for i in ids)
    return "version = 1\n" + "".join(rows)


class Fetcher:
    def __init__(self, *answers: str | Exception) -> None:
        self.answers = list(answers)
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def files(tmp_path: Path) -> tuple[Path, Path]:
    release = tmp_path / "release.toml"
    release.write_text(_file("shipped"), encoding="utf-8")
    return tmp_path / "settings" / "plugins-index.json", release


def _ids(listing: index.Listing) -> list[str]:
    return [entry.id for entry in listing.entries]


# -- the schema -------------------------------------------------------------------------------


def test_a_good_file_gives_its_entries() -> None:
    entries = parse(_file("a", "b", first="true"))
    assert [e.id for e in entries] == ["a", "b"]
    first = entries[0]
    assert first.name == {"en": "Keithley", "it": "Keithley it"}
    assert first.description["it"] == "2400 e 6430."
    assert (first.git, first.first_party, first.min_app) == (
        "https://github.com/lab/a",
        True,
        "0.2.0",
    )


@pytest.mark.parametrize(
    "text",
    [
        "version = 2\n",
        "",
        "version = 1\n[[plugin]]\nid = 3\n",
        _file("a", "a"),
        _file("a", git="http://github.com/lab/{id}"),
        _file("a", git="git@github.com:lab/{id}"),
        _file("a").replace('en = "Keithley", ', ""),
        _file("a").replace(', it = "Keithley it"', ""),
        _file("a").replace('it = "2400 e 6430."', 'it = ""'),
        _file("a").replace("first_party = false", 'first_party = "yes"'),
        _file("a").replace('min_app = "0.2.0"', 'min_app = "soon"'),
        _file("a").replace('id = "a"', 'id = ""'),
        "version = 1\n[[plugin]\n",
    ],
)
def test_a_file_that_breaks_the_schema_is_refused_with_a_reason(text: str) -> None:
    with pytest.raises(ValueError, match=r"\S"):
        parse(text)


@pytest.mark.parametrize(
    ("current", "newer"),
    [
        ("0.1.9", True),
        ("0.2", False),
        ("0.2.0", False),
        ("0.10.0", False),
        ("0.0.0", True),
    ],
)
def test_an_entry_knows_when_it_asks_for_a_newer_app(current: str, newer: bool) -> None:
    (entry,) = parse(_file("a"))
    assert entry.needs_newer_app(current) is newer


# -- where the list comes from ----------------------------------------------------------------


def test_the_first_time_it_asks_the_repository_and_keeps_the_answer(files) -> None:
    cache, release = files
    fetch = Fetcher(_file("web"))
    listing = index.load(cache, release, today=TODAY, fetch=fetch)
    assert (listing.source, listing.day, _ids(listing)) == (
        "web",
        "2026-12-14",
        ["web"],
    )
    assert fetch.urls == [INDEX_URL]
    assert INDEX_URL.endswith("/master/plugins-index.toml")


def test_it_asks_at_most_once_a_day(files) -> None:
    cache, release = files
    fetch = Fetcher(_file("web"))
    index.load(cache, release, today=TODAY, fetch=fetch)
    again = index.load(cache, release, today=TODAY, fetch=fetch)
    assert (again.source, _ids(again), len(fetch.urls)) == ("web", ["web"], 1)
    index.load(cache, release, today=TODAY + timedelta(days=1), fetch=fetch)
    assert len(fetch.urls) == 2


def test_offline_it_reads_the_cached_copy_and_says_from_when(files) -> None:
    cache, release = files
    index.load(cache, release, today=TODAY, fetch=Fetcher(_file("web")))
    gone = Fetcher(OSError("offline"))
    later = index.load(cache, release, today=TODAY + timedelta(days=5), fetch=gone)
    assert (later.source, later.day, _ids(later)) == ("cache", "2026-12-14", ["web"])


def test_offline_with_no_cache_it_reads_the_copy_the_release_carries(files) -> None:
    cache, release = files
    listing = index.load(cache, release, today=TODAY, fetch=Fetcher(OSError("off")))
    assert (listing.source, listing.day, _ids(listing)) == ("release", "", ["shipped"])
    assert not cache.exists()


def test_a_failed_ask_does_not_use_up_the_day(files) -> None:
    cache, release = files
    fetch = Fetcher(OSError("off"), _file("web"))
    assert index.load(cache, release, today=TODAY, fetch=fetch).source == "release"
    assert index.load(cache, release, today=TODAY, fetch=fetch).source == "web"
    assert len(fetch.urls) == 2


def test_an_answer_that_breaks_the_schema_is_not_kept(files) -> None:
    cache, release = files
    fetch = Fetcher(_file("a", "a"))
    listing = index.load(cache, release, today=TODAY, fetch=fetch)
    assert (listing.source, _ids(listing)) == ("release", ["shipped"])
    assert not cache.exists()


def test_a_broken_cache_is_ignored(files) -> None:
    cache, release = files
    cache.parent.mkdir(parents=True)
    cache.write_text('{"day": "2026-12-14", "text": "not a list"}', encoding="utf-8")
    listing = index.load(cache, release, today=TODAY, fetch=Fetcher(OSError("off")))
    assert (listing.source, _ids(listing)) == ("release", ["shipped"])


def test_the_folder_of_the_cache_may_be_missing_or_read_only(files) -> None:
    cache, release = files
    cache.parent.parent.joinpath("settings").write_text("a file", encoding="utf-8")
    listing = index.load(cache, release, today=TODAY, fetch=Fetcher(_file("web")))
    assert _ids(listing) == ["web"]  # kept nowhere, shown all the same


# -- the one place that talks to GitHub -------------------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    seen: list[str] = []

    def do_GET(self) -> None:
        type(self).seen.append(self.headers.get("User-Agent", ""))
        body = "version = 1\n".encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


def test_the_index_is_fetched_by_the_update_checks_own_code() -> None:
    assert index.load.__kwdefaults__["fetch"] is updates.fetch_text
    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/plugins-index.toml"
        assert updates.fetch_text(url) == "version = 1\n"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert _Handler.seen == ["nanoapp-update-check"]
