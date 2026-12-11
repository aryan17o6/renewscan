"""A tiny DOM built with the standard library, enough to ask "what text sits near this button?"."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
HIDDEN = {"script", "style", "noscript", "template", "svg", "head"}
_WS = re.compile(r"\s+")


@dataclass(eq=False)
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)
    parent: Node | None = None

    def iter(self) -> Iterator[Node]:
        yield self
        for c in self.children:
            if isinstance(c, Node):
                yield from c.iter()

    def text(self) -> str:
        if self.tag in HIDDEN:
            return ""
        parts: list[str] = []
        for c in self.children:
            parts.append(c if isinstance(c, str) else c.text())
        if self.tag == "input" and self.attrs.get("type", "").lower() in {"submit", "button"}:
            parts.append(self.attrs.get("value", ""))
        return _WS.sub(" ", " ".join(parts)).strip()

    def ancestors(self) -> Iterator[Node]:
        p = self.parent
        while p is not None:
            yield p
            p = p.parent

    def describe(self) -> str:
        bits = [self.tag]
        if self.attrs.get("id"):
            bits.append("#" + self.attrs["id"])
        if self.attrs.get("class"):
            bits.append("." + ".".join(self.attrs["class"].split()[:2]))
        return "".join(bits)


class _Builder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k.lower(): (v or "") for k, v in attrs}, parent=self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k.lower(): (v or "") for k, v in attrs}, parent=self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.stack[-1].children.append(data)


def parse(html: str) -> Node:
    b = _Builder()
    try:
        b.feed(html)
        b.close()
    except Exception:  # noqa: BLE001 - keep what parsed
        pass
    return b.root


def title(root: Node) -> str:
    for n in root.iter():
        if n.tag == "title":
            return _WS.sub(" ", " ".join(c for c in n.children if isinstance(c, str))).strip()
    return ""


def links(root: Node) -> list[tuple[str, str]]:
    return [(n.attrs.get("href", ""), n.text()) for n in root.iter() if n.tag == "a" and n.attrs.get("href")]
