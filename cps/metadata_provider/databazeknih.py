# -*- coding: utf-8 -*-

#  This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
#    Copyright (C) 2024-2026 Calibre-Web Automated contributors
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program. If not, see <http://www.gnu.org/licenses/>.

"""Databáze knih (databazeknih.cz), a Czech book database.

Searches books and short stories by title, title and author, or ISBN. A link to a book or a story
can be pasted into the search box as well.
"""

import concurrent.futures
import difflib
import html
import json
import re
import threading
import time
import unicodedata
from typing import List, Optional

import requests
from bs4 import BeautifulSoup

from cps import logger
from cps.isoLanguages import get_lang3, get_language_name
from cps.services.Metadata import MetaRecord, MetaSourceInfo, Metadata

log = logger.create()

BASE_URL = "https://www.databazeknih.cz"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; Calibre-Web)"}
TIMEOUT = (5, 15)
REQUEST_INTERVAL = 0.25  # seconds: at most 4 requests per second
MAX_BOOKS = 5
MAX_STORIES = 2
STORY_MIN_SIMILARITY = 0.9
NO_DESCRIPTION = "Popis knihy zde zatím bohužel není"
LINK = re.compile(r"databazeknih\.cz/(knihy|prehled-knihy|povidky)/([a-z0-9][a-z0-9-]*-\d+)", re.IGNORECASE)


def clean(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def comparable(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in text if not unicodedata.combining(c)).lower())


def similarity(query: str, *candidates: str) -> float:
    query = comparable(query)
    return max(difflib.SequenceMatcher(None, query, comparable(candidate)).ratio() for candidate in candidates)


def as_list(value) -> list:
    if isinstance(value, list):
        return value
    return [value] if value else []


def names(value) -> List[str]:
    """Names of schema.org people or organisations."""
    return [clean(html.unescape(item["name"])) for item in as_list(value)
            if isinstance(item, dict) and item.get("name")]


def paragraphs(tag) -> str:
    """The text of a description with its line breaks kept as HTML paragraphs."""
    if tag is None:
        return ""
    for link in tag.select("a[href='#'], .show_hide_more"):
        link.decompose()
    for line_break in tag.find_all("br"):
        line_break.replace_with("\n")
    text = tag.get_text()
    if NO_DESCRIPTION in text:
        return ""
    lines = [clean(line) for line in text.split("\n")]
    return "".join(f"<p>{html.escape(line, quote=False)}</p>" for line in lines if line)


def published(schema: dict) -> str:
    date = re.match(r"\d{4}(-\d{2}-\d{2})?", schema.get("datePublished") or "")
    if not date:
        return ""
    return date.group(0) if date.group(1) else f"{date.group(0)}-01-01"


def schema_of(soup, kind: str) -> dict:
    """The page's schema.org object of this type, or an empty dict."""
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "", strict=False)
        except ValueError:
            continue
        for item in as_list(data):
            if isinstance(item, dict) and item.get("@type") == kind:
                return item
    return {}


class DatabazeKnih(Metadata):
    __name__ = "Databáze Knih"
    __id__ = "databazeknih"

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._next_request = 0.0

    def search(self, query: str, generic_cover: str = "", locale: str = "en") -> Optional[List[MetaRecord]]:
        query = (query or "").strip()
        if not self.active or not query:
            return []
        link = LINK.search(query)
        if link:
            kind = "povidky" if link.group(1).lower() == "povidky" else "prehled-knihy"
            paths = [f"/{kind}/{link.group(2).lower()}"]
        else:
            paths = self._find(query)
            if paths is None:  # failed, as opposed to found nothing
                return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            records = list(executor.map(lambda path: self._record(path, generic_cover, locale), paths))
        return [record for record in records if record]

    def _request(self, url: str, method: str = "GET", **kwargs) -> requests.Response:
        with self._lock:
            start = max(self._next_request, time.monotonic())
            self._next_request = start + REQUEST_INTERVAL
        time.sleep(max(0.0, start - time.monotonic()))
        return requests.request(method, url, headers=HEADERS, timeout=TIMEOUT, **kwargs)

    def _get(self, path: str, **kwargs) -> Optional[requests.Response]:
        try:
            response = self._request(BASE_URL + path, **kwargs)
            response.raise_for_status()
            return response
        except requests.RequestException as ex:
            log.warning("Databáze knih: %s failed: %s", path, ex)
            return None

    def _page(self, path: str, **kwargs) -> Optional[BeautifulSoup]:
        response = self._get(path, **kwargs)
        return BeautifulSoup(response.content, "lxml", from_encoding="utf-8") if response else None

    def _find(self, query: str) -> Optional[List[str]]:
        """Paths of the books and stories to offer, the best match first."""
        response = self._get("/search", params={"in": "books", "q": query})
        if response is None:
            return None
        book = LINK.search(response.url)
        if book:  # an ISBN redirects straight to its book
            return [f"/prehled-knihy/{book.group(2)}"]
        return self._find_books(query, response) + self._find_stories(query)

    @staticmethod
    def _find_books(query: str, response: requests.Response) -> List[str]:
        soup = BeautifulSoup(response.content, "lxml", from_encoding="utf-8")
        found = []
        for link in soup.select("a[type=book][href^='/prehled-knihy/']"):
            title = clean(link.get_text())
            details = link.find_next("span", class_="pozn")  # "1994, Terry Pratchett"
            author = re.sub(r"^\d{4}\s*,\s*", "", clean(details.get_text())) if details else ""
            found.append((similarity(query, title, title + author, author + title), link["href"]))
        found.sort(key=lambda item: -item[0])
        return list(dict.fromkeys(path for _, path in found))[:MAX_BOOKS]

    def _find_stories(self, query: str) -> List[str]:
        soup = self._page("/search", params={"in": "tales", "q": query})
        links = soup.select("a[type=other][href^='/povidky/']") if soup else []
        paths = [link["href"] for link in links if similarity(query, link.get_text()) >= STORY_MIN_SIMILARITY]
        return list(dict.fromkeys(paths))[:MAX_STORIES]

    def _record(self, path: str, generic_cover: str, locale: str) -> Optional[MetaRecord]:
        soup = self._page(path)
        if soup is None:
            return None
        try:
            parse = self._story if path.startswith("/povidky/") else self._book
            return parse(path, soup, generic_cover, locale)
        except (AttributeError, KeyError, TypeError, ValueError) as ex:
            log.warning("Databáze knih: could not read %s: %s", path, ex)
            return None

    def _new_record(self, path: str, title: str, authors: List[str], cover: str, language: str) -> MetaRecord:
        return MetaRecord(id=path.rsplit("-", 1)[-1], title=title, authors=authors, url=BASE_URL + path, cover=cover,
                          languages=[language] if language else [],
                          source=MetaSourceInfo(id=self.__id__, description=self.__name__, link=BASE_URL + "/"))

    def _book(self, path: str, soup, generic_cover: str, locale: str) -> Optional[MetaRecord]:
        schema = schema_of(soup, "Book")
        title = clean(soup.h1.get_text()) if soup.h1 else ""
        authors = names(schema.get("author"))
        if not title or not authors:
            return None
        language = get_language_name(locale, get_lang3(schema.get("inLanguage") or "cs"))
        record = self._new_record(path, title, authors, self._cover(soup, generic_cover), language)
        heading = soup.find(lambda tag: tag.name == "h2" and tag.get_text().strip().startswith("O knize"))
        record.description = paragraphs(heading.find_next_sibling("p") if heading else None)
        record.tags = [clean(html.unescape(genre)) for genre in as_list(schema.get("genre"))]
        record.publisher = next(iter(names(schema.get("publisher"))), "")
        record.publishedDate = published(schema) or self._year_in_details(soup)
        record.rating = round(float((schema.get("aggregateRating") or {}).get("ratingValue") or 0))
        record.series, record.series_index = self._series(soup)
        record.identifiers = {"databazeknih": path.rsplit("/", 1)[-1]}
        if schema.get("isbn"):
            record.identifiers["isbn"] = schema["isbn"]
        return record

    @staticmethod
    def _year_in_details(soup) -> str:
        details = soup.select_one("div.lineHeightMid")  # genres, line break, "1994, Talpress"
        line_break = details.find("br") if details else None
        year = re.match(r"\s*(\d{4})\b", str(line_break.next_sibling or "")) if line_break else None
        return f"{year.group(1)}-01-01" if year else ""

    @staticmethod
    def _series(soup):
        box = soup.select_one(".book_detail_serie_info")
        link = box.select_one("a[href^='/serie/']") if box else None
        if link is None:
            return None, 0
        part = re.search(r"(\d+(?:[.,]\d+)?)\.?\s*díl", box.get_text(" "))
        return clean(link.get_text()), float(part.group(1).replace(",", ".")) if part else 0

    def _cover(self, soup, generic_cover: str) -> str:
        """The largest cover there is. og:image is a 100 px thumbnail; the big_ and mid_ versions next
        to it don't exist for every book, and the site then redirects instead of answering 404."""
        tag = soup.find("meta", property="og:image")
        thumbnail = tag.get("content", "") if tag else ""
        if "/img/books/" not in thumbnail or "/empty" in thumbnail:
            return generic_cover
        folder, name = thumbnail.rsplit("/", 1)
        for prefix in ("big_", "mid_"):
            try:
                response = self._request(f"{folder}/{prefix}{name}", method="HEAD", allow_redirects=False)
            except requests.RequestException as ex:
                log.warning("Databáze knih: could not check the cover %s: %s", name, ex)
                break
            if response.status_code == 200 and response.headers.get("Content-Type", "").startswith("image/"):
                return f"{folder}/{prefix}{name}"
        return thumbnail

    def _story(self, path: str, soup, generic_cover: str, locale: str) -> Optional[MetaRecord]:
        schema = schema_of(soup, "Chapter")
        title = clean(soup.h1.get_text()) if soup.h1 else ""
        authors = names(schema.get("author"))  # the visible text declines them: "od Ivy Hoňkové"
        if not title or not authors:
            return None
        record = self._new_record(path, title, authors, generic_cover, get_language_name(locale, "ces"))
        record.description = paragraphs(soup.select_one("p.justify.new2"))
        books = names(schema.get("isPartOf"))
        if books:
            record.description += f"<p>Z knihy: {html.escape(', '.join(books), quote=False)}</p>"
        record.publishedDate = published(schema)
        rating = re.match(r"\s*(\d+)", (soup.select_one(".ratValue") or soup.new_tag("i")).get_text())  # percent
        record.rating = round(int(rating.group(1)) / 20) if rating else 0
        record.tags = ["Povídky"]
        return record
