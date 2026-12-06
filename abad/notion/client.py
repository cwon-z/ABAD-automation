"""Read-only client for a publicly shared Notion workspace.

It uses the same JSON endpoints the Notion web app calls for a page shared to the
web, so no integration token is needed. Every call is a read: nothing is written,
no button is pressed, nothing is duplicated.
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterable

from .records import RecordMap

log = logging.getLogger(__name__)

USER_AGENT = "abad-deck-builder/1.0 (+read-only)"


class NotionError(RuntimeError):
    pass


class NotionPublicClient:
    def __init__(self, base: str = "https://app.notion.com", timeout: float = 60.0, retries: int = 4):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.space_id: str = ""
        self.requests_made = 0

    # -- transport ---------------------------------------------------------
    def _request(self, url: str, body: dict | None = None, accept_json: bool = True) -> Any:
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"User-Agent": USER_AGENT}
        if body is not None:
            headers["Content-Type"] = "application/json"
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            req = urllib.request.Request(url, data=data, headers=headers, method="POST" if body is not None else "GET")
            try:
                self.requests_made += 1
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = resp.read()  # raises IncompleteRead if the body is cut off
                if not accept_json:
                    return payload
                try:
                    return json.loads(payload)
                except ValueError as exc:  # e.g. an HTML error page from a proxy
                    raise NotionError(f"{_short(url)} did not answer with JSON") from exc
            except urllib.error.HTTPError as exc:
                last_error = exc
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else 1.5 * (2**attempt)
                    log.warning("Notion %s on %s, retrying in %.1fs", exc.code, _short(url), delay)
                    time.sleep(min(delay, 30))
                    continue
                raise NotionError(f"HTTP {exc.code} from {_short(url)}") from exc
            except (http.client.InvalidURL, ValueError) as exc:  # a malformed link: retrying can't help
                raise NotionError(f"invalid address {_short(url)}: {exc}") from exc
            except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
                # Connection problems, timeouts, and answers cut off part-way.
                last_error = exc
                if attempt < self.retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise NotionError(f"network error for {_short(url)}: {exc}") from exc
        raise NotionError(f"giving up on {_short(url)}: {last_error}")

    def _api(self, endpoint: str, body: dict) -> dict:
        return self._request(f"{self.base}/api/v3/{endpoint}", body)

    # -- pages and blocks ----------------------------------------------------
    def load_page(self, page_id: str) -> RecordMap:
        """All blocks of a page (every chunk), plus any referenced block that was left out."""
        records = RecordMap()
        cursor: dict = {"stack": []}
        chunk = 0
        while True:
            result = self._api(
                "loadPageChunk",
                {"pageId": page_id, "limit": 100, "cursor": cursor, "chunkNumber": chunk, "verticalColumns": False},
            )
            records.merge(result.get("recordMap", {}))
            cursor = result.get("cursor") or {"stack": []}
            chunk += 1
            if not cursor.get("stack") or chunk > 50:
                break
        page = records.block(page_id)
        if not page:
            raise NotionError(f"page {page_id} is not readable (is it still shared to the web?)")
        if not self.space_id:
            self.space_id = page.get("space_id", "")
        self.fill_missing_children(records, page_id)
        return records

    def fill_missing_children(self, records: RecordMap, root_id: str, max_rounds: int = 5) -> None:
        requested: set[str] = set()
        for _ in range(max_rounds):
            known = records.tables.get("block", {})
            missing = [
                cid for cid in records.descendant_ids(root_id, stop_at_pages=True)
                if cid not in known and cid not in requested
            ]
            if not missing:
                return
            requested.update(missing)
            self.sync_blocks(missing, records)

    def sync_blocks(self, block_ids: Iterable[str], records: RecordMap) -> None:
        ids = list(dict.fromkeys(block_ids))
        for i in range(0, len(ids), 50):
            batch = ids[i : i + 50]
            result = self._api(
                "syncRecordValues",
                {"requests": [{"pointer": {"table": "block", "id": bid, "spaceId": self.space_id}, "version": -1} for bid in batch]},
            )
            records.merge(result.get("recordMap", {}))

    # -- databases -------------------------------------------------------------
    def query_collection(
        self,
        collection_id: str,
        view_id: str,
        search: str = "",
        limit: int = 500,
        sort: list | None = None,
        space_id: str = "",
    ) -> tuple[list[str], RecordMap]:
        space = space_id or self.space_id
        loader: dict[str, Any] = {
            "type": "reducer",
            "reducers": {"collection_group_results": {"type": "results", "limit": limit}},
            "searchQuery": search,
            "userTimeZone": "Asia/Seoul",
        }
        if sort:
            loader["sort"] = sort
        result = self._api(
            "queryCollection",
            {
                "source": {"type": "collection", "id": collection_id, "spaceId": space},
                "collectionView": {"id": view_id, "spaceId": space},
                "loader": loader,
            },
        )
        records = RecordMap()
        records.merge(result.get("recordMap", {}))
        group = result.get("result", {}).get("reducerResults", {}).get("collection_group_results", {})
        return list(group.get("blockIds", [])), records

    # -- files -------------------------------------------------------------------
    def signed_url(self, source: str, block_id: str) -> str:
        if source.startswith("http"):
            return source
        result = self._api(
            "getSignedFileUrls",
            {"urls": [{"url": source, "permissionRecord": {"table": "block", "id": block_id, "spaceId": self.space_id}}]},
        )
        urls = result.get("signedUrls") or []
        if not urls or not urls[0]:
            raise NotionError(f"no download link for block {block_id}")
        return urls[0]

    def download(self, source: str, block_id: str, image: bool = False) -> bytes:
        """Original bytes of an uploaded file. Images fall back to Notion's image proxy."""
        try:
            return self._request(_encode_url(self.signed_url(source, block_id)), accept_json=False)
        except NotionError:
            if not image or source.startswith("http"):
                raise
        proxy = (
            f"{self.base}/image/{urllib.parse.quote(source, safe='')}"
            f"?table=block&id={block_id}&spaceId={self.space_id}&userId=&cache=v2"
        )
        return self._request(proxy, accept_json=False)


def _encode_url(url: str) -> str:
    """Percent-encode what may not appear in a request line (spaces, non-ASCII), keeping existing escapes."""
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.quote(urllib.parse.unquote(parts.path), safe="/%")
    query, fragment = (_UNSAFE.sub(lambda m: urllib.parse.quote(m.group()), x) for x in (parts.query, parts.fragment))
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, query, fragment))


_UNSAFE = re.compile(r"[^\x21-\x7e]")


def _short(url: str) -> str:
    return url.split("?")[0][:120]
