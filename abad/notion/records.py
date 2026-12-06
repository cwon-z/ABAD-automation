"""Helpers for Notion's record maps and rich-text arrays."""

from __future__ import annotations

from typing import Any, Iterator

TEXT_BLOCKS = {
    "text", "header", "sub_header", "sub_sub_header", "header_4", "bulleted_list", "numbered_list",
    "to_do", "toggle", "quote", "callout", "code",
}


def unwrap(record: Any) -> dict:
    """Records come as {"value": {...}} and sometimes {"value": {"value": {...}, "role": ...}}."""
    if not isinstance(record, dict):
        return {}
    value = record.get("value", record)
    if isinstance(value, dict) and isinstance(value.get("value"), dict) and "id" in value["value"]:
        value = value["value"]
    return value if isinstance(value, dict) else {}


class RecordMap:
    def __init__(self) -> None:
        self.tables: dict[str, dict[str, Any]] = {}

    def merge(self, record_map: dict) -> None:
        for table, rows in (record_map or {}).items():
            if isinstance(rows, dict):
                self.tables.setdefault(table, {}).update(rows)

    def get(self, table: str, record_id: str) -> dict:
        return unwrap(self.tables.get(table, {}).get(record_id))

    def block(self, block_id: str) -> dict:
        value = self.get("block", block_id)
        return value if value.get("alive", True) else {}

    def collection(self, collection_id: str) -> dict:
        return self.get("collection", collection_id)

    def view(self, view_id: str) -> dict:
        return self.get("collection_view", view_id)

    def children(self, block_id: str) -> list[str]:
        return list(self.block(block_id).get("content") or [])

    def descendant_ids(self, root_id: str, stop_at_pages: bool = True) -> Iterator[str]:
        """Ids in document order. Child pages are listed but not entered."""
        stack = list(reversed(self.children(root_id)))
        seen: set[str] = set()
        while stack:
            bid = stack.pop()
            if bid in seen:
                continue
            seen.add(bid)
            yield bid
            block = self.block(bid)
            if not block:
                continue
            if stop_at_pages and block.get("type") in {"page", "collection_view_page"}:
                continue
            stack.extend(reversed(block.get("content") or []))

    def page_title(self, page_id: str) -> str:
        return plain_text(self.block(page_id).get("properties", {}).get("title"), self)


def plain_text(rich: Any, records: RecordMap | None = None) -> str:
    """Flatten a Notion rich-text array. Page mentions become the page title when known."""
    if not rich:
        return ""
    out: list[str] = []
    for segment in rich:
        if not isinstance(segment, list) or not segment:
            continue
        text = segment[0] if isinstance(segment[0], str) else ""
        annotations = segment[1] if len(segment) > 1 and isinstance(segment[1], list) else []
        if text == "‣" and annotations:
            out.append(_mention_text(annotations, records))
        else:
            out.append(text)
    return "".join(out)


def mentioned_page_ids(rich: Any) -> list[str]:
    ids: list[str] = []
    for segment in rich or []:
        if isinstance(segment, list) and len(segment) > 1 and isinstance(segment[1], list):
            for ann in segment[1]:
                if isinstance(ann, list) and len(ann) > 1 and ann[0] == "p":
                    ids.append(ann[1])
    return ids


def _mention_text(annotations: list, records: RecordMap | None) -> str:
    for ann in annotations:
        if not isinstance(ann, list) or len(ann) < 2:
            continue
        kind, value = ann[0], ann[1]
        if kind == "p" and records is not None:
            title = records.page_title(value)
            return title or ""
        if kind == "d" and isinstance(value, dict):
            return value.get("start_date", "")
        if kind == "u":
            return ""
    return ""


def block_text(block: dict, records: RecordMap | None = None) -> str:
    return plain_text(block.get("properties", {}).get("title"), records)


def property_text(row: dict, prop_id: str, records: RecordMap | None = None) -> str:
    return plain_text(row.get("properties", {}).get(prop_id), records)
