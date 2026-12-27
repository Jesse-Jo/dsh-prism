# OPJU / Origin OLE 对象格式要点

供维护 `scripts/origin_ole.py` 时参考；CLI 已实现的部分不必重复推导。

## 来源与许可

格式知识来自开源项目 [Exodus](https://github.com/john-athan/exodus) 的
`docs/format/opju.md`、`tools/re/grammar.py`、`tools/re/fpc.py`（GPL-3.0-or-later）与
[SciDAVis/liborigin](https://github.com/SciDAVis/liborigin) 的 `OriginAnyParser.cpp`（GPL）。
本 skill 只按公开的布局事实与 FPC 论文算法（Burtscher & Ratanaworabhan, IEEE TC 2009）用标准库
独立实现解码，不包含上述项目的代码；引用这些出处是为了让后续维护者能核对规则。
Exodus 文档开头明确写："No public reader parses .opju. liborigin accepts the header line and then fails"，
本机也没有 Origin COM（`Origin.Application` 等 ProgID 均不存在），所以只能按格式解码。

## OLE 容器

`ppt/embeddings/oleObjectN.bin` 是 CFB（OLE 复合文档，magic `D0CF11E0A1B11AE1`）。流：

| 流 | 内容 |
|---|---|
| `Contents` | OPJU 项目（本 skill 的输入），以 `CPYUA <version> <build>\n` 开头 |
| `\x02OlePres000` | EMF/WMF 预览（OLEPresentationStream），只是图形，不含数据表 |
| `\x01Ole` | OLE 标志，20 字节 |

## OPJU 布局

```
'CPYUA <version> <build>\n'     例：CPYUA 4.3359 169
<u8 N> <N bytes preamble> '\n'  N=30；preamble 是 token 编码的项目描述
'PrvwOPJU' <u64 LE offset T>   T=0 表示无缩略图表
<记录流>                        u32 123 + '\n' 的经典全局头开始
```

记录框架（首字节区分）：`80 <varint LL> <LL token bytes>` 为 token 编码；
`81 <varint d> <varint c> <c bytes>` 为 LZ4 块；`<varint n> <n bytes> '\n'` 为原始记录；
`<u32 n> '\n' <n bytes> '\n'` 为经典 OPJ 框架。

Token 规则：`0x00..0x7F` = 之后 n 个字面字节；`0x80..0xBF` = `(b & 0x3F)+3` 个零；
`0xC0..0xFF` = `(b & 0x3F)+3` 次重复下一个字节。

## 列（dataset）记录

扫描 `80 <varint LL>`，展开后是 >=147 字节的列头：

- `0x16` u16：数据类型，bit `0x100` 表示 codec 05 的 items 布局；
- `0x19` u32：分配行数；`0x3D`：值大小；`0x58` 起 25 字节：dataset 名（NUL 结尾）。

列头之后是 `<varint 24>`（本仓库文件中可见）+ 24 字节 R24 trailer
（`u64 24`、`u64 blob 长度`、8 字节校验和）+ `'\n'`，随后是 `blob 长度` 字节的列值；
也可能没有 trailer，直接以 `05` 或 `00 05` 开头、以 `ce fa` 结尾。

之后跟随 4 个 raw 记录（属性树），其中 `SYSTEM` 节点带工作表名/标签；本 skill 只取 dataset 名，
未解析属性树。

## codec 05 列值 blob

```
05 <varint rows>
<items 直到覆盖 rows 行>
ce fa
```

- `ff ff <varint count> <u8 kind> <runs>`：一个 segment；kind 0 数值、1 文本、3 日期（同样按数值）。
- `00 00 <value code>`：单个数值；`01 00 <varint len> <bytes>`：单个文本。
- run 是 `<varint x>`：奇数 = `(x+1)/2` 个连续存储的 cell，偶数 = 一个 cell 重复 `x/2` 次。
- kind 0 的连续存储段是 `<u8 level>` + FPC 流；其余（长度为 1 的 run、repeat、单值）是 value code。
- value code：`0x64` = 0.0，`0x65` = 缺失值 `-1.23456789e-300`，`9n+8` = 小端顺序的 double 高 n 字节
  （低位补零）。

FPC：每个值 4 bit 码，bit 3 选预测器（FCM/DFCM），低 3 位查表 `(0,1,2,3,5,6,7,8)` 得残差字节数；
两个值共用一个码字节，残差按小端紧随其后。残差 = 值 XOR 预测，按论文哈希更新
`fcm`/`dfcm` 表（本仓库文件 level 恒为 12）。

## 已知未覆盖

codec 04（文本指向 `_MSER_STRINGS_PSET` 字符串集）、无 items 布局的列（复数、文本定长、
函数/虚拟矩阵）、LZ4 属性树、缩略图 PNG、图例与拟合结果。遇到这些列时 `datasets()` 会跳过，
或者整列报解码错误；扩展时先核对 Exodus 文档的 "Column values" 与 "Cell formulas and links" 章节。
