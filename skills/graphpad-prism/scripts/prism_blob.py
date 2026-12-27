#!/usr/bin/env python3
"""Lossless reader/writer for the graph part of a Prism .pzfx/.pzt file.

Data tables in a .pzfx file are plain XML.  Graphs, layouts and results live in
the ``<Template>`` element as base64(zlib(...)) of a record stream::

    "PCFFGRA4" record*
    record    = u16 tag, u32 size, payload          (tag & 0x8000: container)
    container = record header + payload, child records, u16 (tag | 0x4000)

Most colours live in a "Zval" dictionary: a self-describing, zlib-compressed
tree of named values inside the graph sheet (record 0x0852).

This module knows the syntax only; ``prism_format`` knows what the records
mean.  Parsing and serialising an unmodified file is byte-exact, and
``read_tree`` refuses a file for which that is not true, so an unknown file
version is never silently damaged.
"""

from __future__ import annotations

import base64
import os
import re
import struct
import zlib
from pathlib import Path
from typing import Any, Iterator

MAGIC = b"PCFFGRA4"
_TEMPLATE_RE = re.compile(r"(<Template\b[^>]*>)(.*?)(</Template>)", re.S)


class BlobError(ValueError):
    """The graph part of the file is missing or not in the known syntax."""


class Node:
    """One record.  ``kids`` is None for a plain record, a list for a container."""

    __slots__ = ("tag", "data", "kids", "closed")

    def __init__(self, tag: int, data: bytes = b"", kids: "list[Node] | None" = None, closed: bool = True):
        self.tag = tag
        self.data = bytearray(data)
        self.kids = kids
        self.closed = closed

    def walk(self) -> "Iterator[Node]":
        yield self
        for kid in self.kids or ():
            yield from kid.walk()

    def find(self, tag: int) -> "list[Node]":
        """All descendants with *tag*, in file order."""
        return [n for n in self.walk() if n.tag == tag and n is not self]

    def children(self, tag: int) -> "list[Node]":
        return [n for n in self.kids or () if n.tag == tag]

    def child(self, tag: int) -> "Node | None":
        return next((n for n in self.kids or () if n.tag == tag), None)

    def clone(self) -> "Node":
        kids = None if self.kids is None else [k.clone() for k in self.kids]
        return Node(self.tag, bytes(self.data), kids, self.closed)

    def get(self, fmt: str, offset: int) -> Any:
        fmt = "<" + fmt
        if offset + struct.calcsize(fmt) > len(self.data):
            raise BlobError(f"record 0x{self.tag:04x} is too short ({len(self.data)} bytes)")
        values = struct.unpack_from(fmt, self.data, offset)
        return values[0] if len(values) == 1 else values

    def put(self, fmt: str, offset: int, *values: Any) -> None:
        fmt = "<" + fmt
        if offset + struct.calcsize(fmt) > len(self.data):
            raise BlobError(f"record 0x{self.tag:04x} is too short ({len(self.data)} bytes)")
        struct.pack_into(fmt, self.data, offset, *values)


def parse(blob: bytes) -> Node:
    if blob[:8] != MAGIC:
        raise BlobError("The graph part does not start with the known signature PCFFGRA4.")
    root = Node(0, b"", [])
    stack = [root]
    i, end = 8, len(blob)
    while i < end:
        if i + 2 > end:
            raise BlobError("truncated record stream")
        tag = struct.unpack_from("<H", blob, i)[0]
        if tag & 0x4000:
            want = tag & 0x3FFF
            # Some containers are closed implicitly by their parent's end mark.
            while stack[-1].tag != want:
                stack[-1].closed = False
                stack.pop()
                if len(stack) < 2:
                    raise BlobError(f"unmatched end mark 0x{tag:04x} at {i}")
            stack.pop()
            i += 2
            continue
        if i + 6 > end:
            raise BlobError("truncated record header")
        size = struct.unpack_from("<I", blob, i + 2)[0]
        if i + 6 + size > end:
            raise BlobError(f"record 0x{tag:04x} at {i} runs past the end")
        node = Node(tag & 0x3FFF, blob[i + 6 : i + 6 + size], [] if tag & 0x8000 else None)
        stack[-1].kids.append(node)
        if tag & 0x8000:
            stack.append(node)
        i += 6 + size
    for node in stack[1:]:
        node.closed = False
    return root


def serialize(root: Node) -> bytes:
    out = bytearray(MAGIC)

    def write(node: Node) -> None:
        flag = 0x8000 if node.kids is not None else 0
        out.extend(struct.pack("<HI", node.tag | flag, len(node.data)))
        out.extend(node.data)
        if node.kids is not None:
            for kid in node.kids:
                write(kid)
            if node.closed:
                out.extend(struct.pack("<H", node.tag | 0x4000))

    for kid in root.kids or ():
        write(kid)
    return bytes(out)


# ---------------------------------------------------------------------------
# Zval: named value trees


class Val:
    """A Zval value.  t=5: list of (key, Val); t=6: list of Val; else bytes."""

    __slots__ = ("t", "v")

    def __init__(self, t: int, v: Any):
        self.t = t
        self.v = v

    def __getitem__(self, key: "str | int") -> "Val":
        if self.t == 5:
            for k, v in self.v:
                if k == key:
                    return v
            raise KeyError(key)
        return self.v[key]

    def get(self, key: "str | int") -> "Val | None":
        try:
            return self[key]
        except (KeyError, IndexError, TypeError):
            return None

    def set(self, key: str, value: "Val") -> None:
        for i, (k, _) in enumerate(self.v):
            if k == key:
                self.v[i] = (key, value)
                return
        self.v.append((key, value))

    def clone(self) -> "Val":
        if self.t == 5:
            return Val(5, [(k, v.clone()) for k, v in self.v])
        if self.t == 6:
            return Val(6, [v.clone() for v in self.v])
        return Val(self.t, bytes(self.v))


def _val(z: bytes, p: int) -> tuple[Val, int]:
    if z[p : p + 4] != b"Mval":
        raise BlobError("bad Zval value")
    t, n = struct.unpack_from("<II", z, p + 4)
    q, e = p + 12, p + 12 + n
    out: Any
    if t == 5:
        out = []
        while z[q : q + 4] == b"Dkey":
            size = struct.unpack_from("<I", z, q + 4)[0]
            key = z[q + 8 : q + 8 + size].decode("latin-1")
            q += 8 + size
            if z[q : q + 4] != b"Dval":
                raise BlobError("bad Zval dictionary")
            item, q = _val(z, q + 4)
            out.append((key, item))
        if z[q : q + 4] != b"Dfin":
            raise BlobError("bad Zval dictionary end")
        q += 4
    elif t == 6:
        if z[q : q + 4] != b"Asiz":
            raise BlobError("bad Zval array")
        count = struct.unpack_from("<I", z, q + 4)[0]
        q += 8
        out = []
        while z[q : q + 4] == b"Aval":
            item, q = _val(z, q + 4)
            out.append(item)
        if z[q : q + 4] != b"Afin" or len(out) != count:
            raise BlobError("bad Zval array end")
        q += 4
    else:
        out = bytes(z[q:e])
        q = e
    if z[q : q + 4] != b"Mend":
        raise BlobError("bad Zval value end")
    return Val(t, out), q + 4


def _val_bytes(v: Val) -> bytes:
    if v.t == 5:
        body = b"".join(
            b"Dkey" + struct.pack("<I", len(k)) + k.encode("latin-1") + b"Dval" + _val_bytes(x) for k, x in v.v
        ) + b"Dfin"
    elif v.t == 6:
        body = b"Asiz" + struct.pack("<I", len(v.v)) + b"".join(b"Aval" + _val_bytes(x) for x in v.v) + b"Afin"
    else:
        body = v.v
    return b"Mval" + struct.pack("<II", v.t, len(body)) + body + b"Mend"


class Zval:
    """The named-value tree stored inside one record."""

    def __init__(self, node: Node):
        raw = bytes(node.data)
        i = raw.find(b"Zval")
        if i < 0:
            raise BlobError("record holds no Zval tree")
        csize, rsize = struct.unpack_from("<II", raw, i + 4)
        tree = zlib.decompress(raw[i + 12 : i + 12 + csize])
        self.node = node
        self._pre = raw[:i]
        self._post = raw[i + 12 + csize :]
        self.root, stop = _val(tree, 0)
        if len(tree) != rsize or stop != len(tree) or _val_bytes(self.root) != tree:
            raise BlobError("Zval tree does not round-trip")

    def store(self) -> None:
        tree = _val_bytes(self.root)
        packed = zlib.compress(tree)
        self.node.data = bytearray(
            self._pre + b"Zval" + struct.pack("<II", len(packed), len(tree)) + packed + self._post
        )


def zval_nodes(node: Node) -> list[Node]:
    return [n for n in node.walk() if b"Zval" in n.data[:16]]


# ---------------------------------------------------------------------------
# text runs: u16 count, then per run u16 attribute count, u32 start, (u16, i32)*


def read_runs(data: bytes) -> list[tuple[int, dict[int, int]]]:
    count = struct.unpack_from("<H", data, 0)[0]
    i, out = 2, []
    for _ in range(count):
        n, start = struct.unpack_from("<HI", data, i)
        i += 6
        attrs: dict[int, int] = {}
        for _ in range(n):
            key, value = struct.unpack_from("<Hi", data, i)
            attrs[key] = value
            i += 6
        out.append((start, attrs))
    return out


def write_runs(runs: list[tuple[int, dict[int, int]]]) -> bytearray:
    out = bytearray(struct.pack("<H", len(runs)))
    for start, attrs in runs:
        out += struct.pack("<HI", len(attrs), start)
        # Prism writes the code page (10) last in a run.
        for key, value in sorted(attrs.items(), key=lambda kv: kv[0] == 10):
            out += struct.pack("<Hi", key, value)
    return out


# ---------------------------------------------------------------------------
# files


class ProjectFile:
    """A .pzfx/.pzt file split into its XML text and its record tree."""

    def __init__(self, path: "str | Path"):
        self.path = Path(path)
        try:
            self.xml = self.path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise BlobError(
                f"{self.path.name} is not an XML Prism project. Only .pzfx/.pzt files can be edited; "
                "open a .pzf or .prism file in Prism and save it as .pzfx first."
            ) from exc
        if "<GraphPadPrismFile" not in self.xml[:2000]:
            raise BlobError(f"{self.path.name} is not a Prism .pzfx project.")
        match = _TEMPLATE_RE.search(self.xml)
        if not match:
            raise BlobError(f"{self.path.name} has data tables but no graph, results or layout.")
        blob = zlib.decompress(base64.b64decode(match.group(2)))
        self.root = parse(blob)
        if serialize(self.root) != blob:
            raise BlobError(
                f"The graph part of {self.path.name} was written in a form this bridge does not know "
                "(it would not survive a round trip), so it is left untouched."
            )

    def save(self, path: "str | Path") -> Path:
        target = Path(path)
        packed = base64.b64encode(zlib.compress(serialize(self.root))).decode("ascii")
        body = "\n".join(packed[i : i + 72] for i in range(0, len(packed), 72)) + "\n"
        text = _TEMPLATE_RE.sub(lambda m: m.group(1) + body + m.group(3), self.xml, count=1)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, target)
        return target
