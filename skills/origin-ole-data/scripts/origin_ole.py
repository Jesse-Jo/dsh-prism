#!/usr/bin/env python3
"""从 PPTX 的 Origin95.Graph OLE 对象里提取工作表数据。

    python origin_ole.py list  [PPTX]
    python origin_ole.py extract --all --out DIR [PPTX]
    python origin_ole.py extract --object oleObject2.bin --out DIR [PPTX]

只用标准库。OLE 嵌入的 ``Contents`` 流是一个 OPJU 项目（Origin 2018+ 的
Unicode 项目格式，以 ``CPYUA`` 开头）；其中的列值以 token 编码的记录和
FPC 压缩的 double 流保存。格式依据见 ../references/format.md。
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

FREE = 0xFFFFFFFA  # CFB FAT 链的特殊扇区号
MISSING = -1.23456789e-300  # Origin 的空数值单元格
NBYTES = (0, 1, 2, 3, 5, 6, 7, 8)  # FPC 4-bit code -> 存储的残差字节数
MASK64 = (1 << 64) - 1
MAX_ROWS = 1 << 22
MAX_VALUES = 1 << 20
MAX_TOKENS = 1 << 20


# ---------------------------------------------------------------------------
# PPTX：定位 Origin 对象并按页/面板命名


def panel_labels(xml: str) -> list[tuple[str, int, int]]:
    """面板字母文本框（a、b、…）及其坐标。"""
    out = []
    for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
        text = "".join(re.findall(r"<a:t>(.*?)</a:t>", sp, re.S)).strip()
        off = re.search(r'<a:off x="(-?\d+)" y="(-?\d+)"', sp)
        if re.fullmatch(r"[a-z]", text) and off:
            out.append((text, *map(int, off.groups())))
    return out


def fig_name(slide: str, pos: tuple[int, int] | None, labels: list[tuple[str, int, int]]) -> str:
    """fig + 页号 + 离对象最近的面板字母，如 fig2b。"""
    num = int(slide[5:])
    if pos is None or not labels:
        return f"fig{num}"
    letter = min(labels, key=lambda l: abs(pos[0] - l[1]) + abs(pos[1] - l[2]))[0]
    return f"fig{num}{letter}"


def ole_targets(z: zipfile.ZipFile) -> list[dict]:
    """按页返回 OLE 对象；只保留 Origin95.Graph（Prism 对象由别的 skill 处理）。"""
    out = []
    for name in z.namelist():
        m = re.fullmatch(r"ppt/slides/(slide\d+)\.xml", name)
        if not m:
            continue
        slide = m.group(1)
        rels = z.read(f"ppt/slides/_rels/{slide}.xml.rels").decode("utf-8")
        rmap = dict(re.findall(r'Id="(rId\d+)"[^>]*Target="([^"]+)"', rels))
        xml = z.read(name).decode("utf-8")
        labels = panel_labels(xml)
        for frame in re.findall(r"<p:graphicFrame>.*?</p:graphicFrame>", xml, re.S):
            if "p:oleObj" not in frame:
                continue
            prog = re.search(r'progId="([^"]+)"', frame)
            rid = re.search(r'r:id="(rId\d+)"', frame)
            off = re.search(r'<a:off x="(-?\d+)" y="(-?\d+)"', frame)
            if not (prog and rid and rid.group(1) in rmap) or not prog.group(1).startswith("Origin"):
                continue
            pos = tuple(map(int, off.groups())) if off else None
            out.append({
                "slide": slide,
                "prog_id": prog.group(1),
                "object": Path(rmap[rid.group(1)]).name,
                "pos": pos,
                "name": fig_name(slide, pos, labels),
            })
    seen = {(o["slide"], o["object"], o["pos"]): o for o in out}
    rows = sorted(seen.values(), key=lambda o: (int(o["slide"][5:]), o["pos"] or (0, 0)))
    used: dict[str, int] = {}
    for o in rows:
        used[o["name"]] = used.get(o["name"], 0) + 1
        if used[o["name"]] > 1:
            o["name"] = f'{o["name"]}_{used[o["name"]]}'
    return rows


# ---------------------------------------------------------------------------
# CFB (OLE 复合文档)：读取流


def ole_streams(data: bytes) -> dict[str, bytes]:
    """返回 CFB 的全部流。Origin 的 OLE 对象把项目放在 Contents 流里。"""
    if len(data) < 512 or data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("不是 OLE 复合文档")
    ss = 1 << struct.unpack_from("<H", data, 30)[0]
    sec = lambda i: data[(i + 1) * ss:(i + 2) * ss]
    nfat = struct.unpack_from("<I", data, 44)[0]
    difat = list(struct.unpack_from("<109I", data, 76))
    cur, n = struct.unpack_from("<I", data, 68)[0], struct.unpack_from("<I", data, 72)[0]
    while cur < FREE and n:
        difat += [x for x in struct.unpack(f"<{ss // 4 - 1}I", sec(cur)) if x != 0xFFFFFFFF]
        cur = struct.unpack_from("<I", sec(cur), ss - 4)[0]
        n -= 1
    fat = []
    for s in difat[:nfat]:
        if s >= FREE:
            break
        fat += list(struct.unpack(f"<{ss // 4}I", sec(s)))

    def chain(start: int) -> list[int]:
        out, cur = [], start
        while cur < FREE and cur < len(fat) and len(out) < 1_000_000:
            out.append(cur)
            cur = fat[cur]
        return out

    def full(start: int) -> bytes:
        return b"".join(sec(s) for s in chain(start))

    directory = full(struct.unpack_from("<I", data, 48)[0])
    entries, root = {}, None
    for off in range(0, len(directory), 128):
        e = directory[off:off + 128]
        if e[66] == 0:
            continue
        nm = e[:max(0, struct.unpack_from("<H", e, 64)[0] - 2)].decode("utf-16-le", "replace")
        start, size = struct.unpack_from("<I", e, 116)[0], struct.unpack_from("<Q", e, 120)[0]
        if e[66] == 5:
            root = (start, size)
        else:
            entries[nm] = (start, size)
    mini = full(root[0])[:root[1]] if root else b""
    fm = struct.unpack_from("<I", data, 60)[0]
    minifat = list(struct.unpack(f"<{len(full(fm)) // 4}I", full(fm))) if fm < FREE else []
    result = {}
    for nm, (start, size) in entries.items():
        if size >= 4096:
            result[nm] = full(start)[:size]
        elif size and minifat:
            cur, parts = start, []
            while cur < FREE and cur < len(minifat) and len(parts) < 1_000_000:
                parts.append(mini[cur * 64:(cur + 1) * 64])
                cur = minifat[cur]
            result[nm] = b"".join(parts)[:size]
        else:
            result[nm] = b""
    return result


# ---------------------------------------------------------------------------
# OPJU：记录与列值解码


def varint(d: bytes, p: int) -> tuple[int, int]:
    """LEB128 无符号变长整数。"""
    v = s = 0
    for _ in range(10):
        if p >= len(d):
            raise ValueError("varint 越界")
        b = d[p]; p += 1
        v |= (b & 0x7F) << s; s += 7
        if not b & 0x80:
            return v, p
    raise ValueError("varint 过长")


def tokens(d: bytes, p: int, end: int) -> bytes:
    """token 编码：0x00-0x7f 字面量，0x80-0xbf 零游程，0xc0-0xff 重复字节。"""
    out = bytearray()
    while p < end:
        op = d[p]; p += 1
        if op < 0x80:
            if p + op > end:
                raise ValueError("字面量越过 token span")
            out += d[p:p + op]; p += op
        elif op < 0xC0:
            out += bytes((op & 0x3F) + 3)
        else:
            if p >= end:
                raise ValueError("重复 token 缺字节")
            out += bytes([d[p]]) * ((op & 0x3F) + 3); p += 1
        if len(out) > MAX_TOKENS:
            raise ValueError("token 展开过大")
    return bytes(out)


def fpc(buf: bytes, pos: int, count: int, level: int) -> tuple[list[float], int]:
    """FPC (Burtscher & Ratanaworabhan 2009) double 预测残差流。"""
    if not 1 <= level <= 24:
        raise ValueError(f"FPC level {level} 非法")
    if count > MAX_VALUES or count > len(buf) * 2:
        raise ValueError("FPC 数量过大")
    size = 1 << level
    fcm, dfcm = [0] * size, [0] * size
    fh = dh = last = 0
    out = []
    while len(out) < count:
        if pos >= len(buf):
            raise ValueError("FPC 流越界")
        head = buf[pos]; pos += 1
        for code in (head & 0xF, head >> 4):
            if len(out) == count:
                break
            n = NBYTES[code & 7]
            if pos + n > len(buf):
                raise ValueError("FPC 残差越界")
            resid = int.from_bytes(buf[pos:pos + n], "little"); pos += n
            pred = (last + dfcm[dh]) & MASK64 if code & 8 else fcm[fh]
            val = resid ^ pred
            fcm[fh] = val
            fh = ((fh << 6) ^ (val >> 48)) & (size - 1)
            stride = (val - last) & MASK64
            dfcm[dh] = stride
            dh = ((dh << 2) ^ (stride >> 40)) & (size - 1)
            last = val
            out.append(struct.unpack("<d", struct.pack("<Q", val))[0])
    return out, pos


def value_code(buf: bytes, p: int) -> tuple[float, int]:
    """单个数值：0x64 = 0，0x65 = 缺失，9n+8 = double 的高 n 字节（低字节补零）。"""
    if p >= len(buf):
        raise ValueError("数值码越界")
    c = buf[p]; p += 1
    if c == 0x64:
        return 0.0, p
    if c == 0x65:
        return MISSING, p
    n = (c - 8) // 9
    if not (1 <= n <= 8 and c == 9 * n + 8):
        raise ValueError(f"未知数值码 {c:#x}")
    if p + n > len(buf):
        raise ValueError("数值码残差越界")
    bits = int.from_bytes(buf[p:p + n], "little") << (8 * (8 - n))
    return struct.unpack("<d", struct.pack("<Q", bits))[0], p + n


def decode_blob(blob: bytes) -> tuple[int, list]:
    """解码 codec 05 的列值 blob，返回 (行数, 值列表)。"""
    if not blob or blob[0] != 5:
        raise ValueError("不是 codec 05 列值 blob")
    rows, p = varint(blob, 1)
    if not 1 <= rows <= MAX_ROWS:
        raise ValueError(f"行数 {rows} 非法")
    vals: list = []
    while len(vals) < rows:
        if p + 2 > len(blob):
            raise ValueError("item 越界")
        head = blob[p]
        if head == 0xFF and blob[p + 1] == 0xFF:
            p += 2
            count, p = varint(blob, p)
            if p >= len(blob) or count > rows - len(vals):
                raise ValueError("segment 数量非法")
            kind = blob[p]; p += 1
            left = count
            while left > 0:
                x, p = varint(blob, p)
                if not x:
                    raise ValueError("run 为 0")
                if x & 1:
                    n = (x + 1) // 2
                    if n > left:
                        raise ValueError("run 超过 segment")
                    if kind == 1:
                        for _ in range(n):
                            ln, p = varint(blob, p)
                            if p + ln > len(blob):
                                raise ValueError("文本越界")
                            vals.append(blob[p:p + ln].decode("utf-8", "replace")); p += ln
                    else:
                        if p >= len(blob):
                            raise ValueError("FPC 缺 level")
                        level = blob[p]; p += 1
                        v, p = fpc(blob, p, n, level)
                        vals += v
                    left -= n
                else:
                    n = x // 2
                    if n > left:
                        raise ValueError("repeat 超过 segment")
                    if kind == 1:
                        ln, p = varint(blob, p)
                        if p + ln > len(blob):
                            raise ValueError("文本越界")
                        s = blob[p:p + ln].decode("utf-8", "replace"); p += ln
                        vals += [s] * n
                    else:
                        v, p = value_code(blob, p)
                        vals += [v] * n
                    left -= n
        elif head == 0 and blob[p + 1] == 0:
            v, p = value_code(blob, p + 2)
            vals.append(v)
        elif head == 1 and blob[p + 1] == 0:
            ln, p = varint(blob, p + 2)
            if p + ln > len(blob):
                raise ValueError("文本越界")
            vals.append(blob[p:p + ln].decode("utf-8", "replace")); p += ln
        else:
            raise ValueError(f"未知 item {head:#x} at {p}")
        if len(vals) > MAX_VALUES:
            raise ValueError("值数量过大")
    return rows, vals[:rows]


def datasets(d: bytes) -> list[dict]:
    """扫描 token 编码的列头，读取其后的 R24 trailer 与列值 blob。"""
    if not d.startswith(b"CPYUA") or b"PrvwOPJU" not in d:
        raise ValueError("Contents 不是 OPJU 项目")
    base = d.find(b"PrvwOPJU") + 16  # 'PrvwOPJU' + u64 缩略图表偏移
    out = []
    for i in range(base, len(d) - 4):
        if d[i] != 0x80:
            continue
        try:
            n, q = varint(d, i + 1)
            if not (2 <= n <= 255) or q + n > len(d):
                continue
            h = tokens(d, q, q + n)
            if len(h) < 147:
                continue
            rows = struct.unpack_from("<I", h, 0x19)[0]
            name = h[0x58:0x58 + 25].split(b"\0")[0].decode("utf-8", "replace")
            if not (1 <= rows <= MAX_ROWS) or not name or not all(32 <= ord(c) < 127 for c in name):
                continue
            end = q + n
            t = end
            if d[t] == 0x18 and d[t + 1:t + 9] == b"\x18" + b"\0" * 7:
                t += 1  # <varint 24> raw framing 在 R24 trailer 之前
            blob = None
            if d[t:t + 8] == b"\x18" + b"\0" * 7:  # u64 24: R24 trailer
                length = struct.unpack_from("<Q", d, t + 8)[0]
                s = t + 25  # 24 字节 trailer + '\n'
                if d[s - 1] == 0x0A and 0 < length <= len(d) - s:
                    blob = d[s:s + length]
            elif d[end] == 0x05 or d[end:end + 2] == b"\x00\x05":
                start = end + (1 if d[end] == 5 else 2)
                e = d.find(b"\xce\xfa", start)
                if e >= 0:
                    blob = d[start:e + 2]
            if blob is None:
                continue
            r, vals = decode_blob(blob)
            out.append({
                "name": name,
                "rows": r,
                "data_type": struct.unpack_from("<H", h, 0x16)[0],
                "value_size": h[0x3D],
                "values": vals,
            })
        except (ValueError, struct.error, IndexError):
            continue
    return out


# ---------------------------------------------------------------------------
# 输出


def cell(v) -> str:
    if v is None or v == "" or (isinstance(v, float) and (v == MISSING or v != v)):
        return ""
    return f"{v:.15g}" if isinstance(v, float) else str(v)


def write_outputs(target: dict, contents: bytes, cols: list[dict], out: Path) -> dict:
    work = out / target["name"]
    work.mkdir(parents=True, exist_ok=True)
    opju = work / f'{target["name"]}.opju'
    opju.write_bytes(contents)
    with (work / f'{target["name"]}_data.csv').open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([c["name"] for c in cols])
        for r in range(max((c["rows"] for c in cols), default=0)):
            w.writerow([cell(c["values"][r]) if r < len(c["values"]) else "" for c in cols])
    summary = {
        "name": target["name"], "object": target["object"], "slide": target["slide"],
        "prog_id": target["prog_id"], "opju": str(opju), "columns": cols,
    }
    (work / f'{target["name"]}.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    p_list = sub.add_parser("list", help="列出 PPTX 里的 Origin 对象及其 fig 名称")
    p_list.add_argument("pptx", nargs="?", default="1212-Figure.pptx")
    p_ext = sub.add_parser("extract", help="提取并解析列数据")
    p_ext.add_argument("pptx", nargs="?", default="1212-Figure.pptx")
    p_ext.add_argument("--all", action="store_true", help="提取全部 Origin 对象")
    p_ext.add_argument("--object", help="只提取一个嵌入对象，如 oleObject2.bin")
    p_ext.add_argument("--out", default="extracted_origin", help="输出目录")
    a = ap.parse_args()
    try:
        with zipfile.ZipFile(a.pptx) as z:
            targets = ole_targets(z)
            if a.command == "list":
                for o in targets:
                    print(f'{o["slide"]:>8}  {o["prog_id"]:<18} {o["object"]:<18} {o["name"]}')
                print(f"共 {len(targets)} 个 Origin 对象（Prism 对象跳过）")
                return 0
            want = targets if a.all else [o for o in targets if o["object"] == a.object]
            if not want:
                ap.error("用 --all 或 --object 指定对象；list 查看清单")
            out = Path(a.out)
            failed = []
            for t in want:
                try:
                    streams = ole_streams(z.read("ppt/embeddings/" + t["object"]))
                    contents = streams["Contents"]
                    cols = datasets(contents)
                    if not cols:
                        raise ValueError("没有解码出列数据")
                    r = write_outputs(t, contents, cols, out)
                    vals = sum(len(c["values"]) for c in cols)
                    print(f'{t["name"]} ({t["object"]}): {len(cols)} 列, {vals} 个单元格 -> {out / t["name"]}')
                except Exception as exc:
                    print(f'{t["name"]}: FAILED {type(exc).__name__}: {exc}', file=sys.stderr)
                    failed.append(t["name"])
            if failed:
                print(f"失败 {len(failed)} 个：{failed}", file=sys.stderr)
                return 1
            return 0
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        print(f"origin_ole: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
