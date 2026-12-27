---
name: origin-ole-data
description: 从 PPTX / Word 里嵌入的 Origin95.Graph（Origin OLE 对象）提取原始工作表数据，无需安装 Origin。用于需要读取 Origin 图背后的数值、曲线或数据表，或检查 PPTX 中哪些图是 Origin 对象时。
---

# 提取 Origin OLE 对象的数据

PPTX 里以"可编辑 OLE 图表"粘贴的 Origin 图不是图片：OLE 复合文档的 `Contents` 流是一个完整的
**OPJU 项目**（Origin 2018+ 的 Unicode 项目格式，以 `CPYUA` 开头），里面保存着绘图用的工作表列。
本 skill 的 CLI 直接解码这些列，不需要安装 Origin、Origin Viewer 或 COM 自动化。

## 用法

`scripts/origin_ole.py`，只用 Python 标准库（3.10+）：

```
CLI="<本 skill 目录>/scripts/origin_ole.py"

python "$CLI" list [PPTX.pptx]
python "$CLI" extract --all --out 输出目录 [PPTX.pptx]
python "$CLI" extract --object oleObject2.bin --out 输出目录 [PPTX.pptx]
```

- `list` 列出所有 `Origin95.Graph` 对象，按 `fig<页号><最近面板字母>` 命名（如 `fig2b`、`fig10a`），
  Prism 等其他 OLE 对象自动跳过。命名规则与 `graphpad-prism` skill 的提取脚本一致，但输出在独立目录，
  因此同面板的 Origin 与 Prism 对象不会互相覆盖。
- `extract` 对每个对象写出一个目录：
  - `figX.opju`：`Contents` 流原样保存，可在 Origin 中打开复核；
  - `figX_data.csv`：所有列并排，表头是 Origin dataset 名（如 `A42_A`、`blood_B`）；
  - `figX.json`：列名、数据类型、分配行数与全部单元格值。
- 单个对象失败不影响其余对象；失败清单在 stderr，退出码 1。空数值写成空单元格。
- 任何输入都做长度与边界校验；损坏或不支持的编码会跳过该列并给出错误，不会无限展开。

## 什么时候用

- 用户要"把 PPTX 里 Origin 图的数据提出来"、"这张曲线图的原始数值"、"哪些面板是 Origin 图"；
- 与 `graphpad-prism` skill 配合：前者处理 `Prism9.Document` 对象，本 skill 处理 `Origin95.Graph`。

## 工作原理与限制

格式细节见 [references/format.md](references/format.md)。要点：CFB 流 → OPJU 记录树 →
token 编码的列头 → R24 trailer → codec 05 列值 blob（变长整数、游程、FPC 压缩的 double 流）。

- 支持 codec 05 的数值与文本单元格（本仓库测试文件中的全部列）；codec 04（文本索引到字符串集）、
  复数矩阵、虚拟矩阵、公式列不解码，会跳过并在 stderr 报告。
- 列名是 Origin 内部的 dataset 名（`<工作簿>_<列>`），不是图例文字；图例、坐标轴、拟合结果、
  图形外观不在输出里。若需要图形语义，结合 PPTX 页面上的文字与预览图判断。
- `rows` 是 Origin 分配的行数，尾部常常是空单元格，属正常现象。
- 面板字母由页面上单字母文本框的坐标就近推断；同一面板有多个对象时名称加 `_2` 后缀。

## 验证过的结果

`1212-Figure.pptx` 的 20 个 Origin 对象全部成功解码（见 `test-pptx/extracted_origin/`）；
例如 `fig2b`（`oleObject2.bin`）解出 `A42_A`–`A42_I` 共 9 列 × 41 行，`fig10a`（`oleObject17.bin`）
解出 `blood_A`–`blood_G` 共 7 列。
