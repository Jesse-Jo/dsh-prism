#!/usr/bin/env python3
"""Journal-style text, in English and Chinese, about an analysis that Prism ran.

Every number is copied from Prism's result pages; nothing is calculated here
except how many values each group holds.  What the pages cannot tell (what n
stands for, what the error bars are) is left as a [bracket] to be filled in.
Analyses without a writer of their own get the general method sentence and a
note to write the result from the pages.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

STARS = {"*": "0.05", "**": "0.01", "***": "0.001", "****": "0.0001"}

#: English and Chinese names of tests and corrections, found by the start of Prism's own name.
_NAMES = {
    "Unpaired t test with Welch's correction": ("unpaired t test with Welch's correction", "非配对 t 检验（Welch 校正）"),
    "Unpaired t test": ("unpaired Student's t test", "非配对 Student t 检验"),
    "Paired t test": ("paired t test", "配对 t 检验"),
    "Mann Whitney test": ("Mann–Whitney U test", "Mann-Whitney U 检验"),
    "Wilcoxon matched-pairs signed rank test": ("Wilcoxon matched-pairs signed-rank test", "Wilcoxon 配对符号秩检验"),
    "Nested t test": ("nested t test", "嵌套 t 检验"),
    "Tukey's": ("Tukey's multiple comparisons test", "Tukey 多重比较检验"),
    "Dunnett's T3": ("Dunnett's T3 multiple comparisons test", "Dunnett T3 多重比较检验"),
    "Dunnett's": ("Dunnett's multiple comparisons test", "Dunnett 多重比较检验"),
    "Holm-Šídák's": ("the Holm–Šídák multiple comparisons test", "Holm-Šídák 多重比较检验"),
    "Holm-Sidak's": ("the Holm–Šídák multiple comparisons test", "Holm-Šídák 多重比较检验"),
    "Šídák's": ("Šídák's multiple comparisons test", "Šídák 多重比较检验"),
    "Sidak's": ("Šídák's multiple comparisons test", "Šídák 多重比较检验"),
    "Bonferroni's": ("Bonferroni's multiple comparisons test", "Bonferroni 多重比较检验"),
    "Dunn's": ("Dunn's multiple comparisons test", "Dunn 多重比较检验"),
    "Games-Howell's": ("the Games–Howell multiple comparisons test", "Games-Howell 多重比较检验"),
    "Tamhane's T2": ("Tamhane's T2 multiple comparisons test", "Tamhane T2 多重比较检验"),
    "Uncorrected Fisher's LSD": ("Fisher's LSD test without correction for multiple comparisons", "Fisher LSD 检验（未做多重比较校正）"),
    "Uncorrected Dunn's": ("Dunn's test without correction for multiple comparisons", "Dunn 检验（未做多重比较校正）"),
    "Fisher's exact test": ("Fisher's exact test", "Fisher 精确检验"),
    "Chi-square": ("chi-square test", "卡方检验"),
}
_T_TESTS = list(_NAMES)[:5]


def _name(text: str) -> tuple[str, str]:
    for start, names in _NAMES.items():
        if text.startswith(start):
            return names
    return text, text


def _a(name: str) -> str:
    """With the article it needs: "an ordinary one-way ANOVA", "Fisher's exact test"."""
    if re.match(r"(the |Fisher|Tukey|Dunn|Pearson|Spearman|Welch)", name):
        return name
    return ("an " if name[0] in "aeio" else "a ") + name


class Page:
    """One exported results page.  Prism does not quote labels, and some hold commas ("t, df")."""

    def __init__(self, text: str) -> None:
        self.lines = [line.strip() for line in text.lstrip("\ufeff").splitlines()]

    def row(self, label: str, section: str = "") -> "list[str] | None":
        """Cells right of a label, at or after the line that starts with ``section``."""
        begin = 0
        if section:
            begin = next((i for i, line in enumerate(self.lines) if line.startswith(section)), -1)
            if begin < 0:
                return None
        line = next((line for line in self.lines[begin:] if line.startswith(label + ",")), None)
        if line is None:
            return None
        cells = [c.strip() for c in line[len(label) + 1:].split(",")]
        while cells and not cells[-1]:
            cells.pop()
        return cells

    def get(self, label: str, section: str = "") -> str:
        """The whole text right of a label (it may hold commas)."""
        return ", ".join(self.row(label, section) or [])

    def has(self, start: str) -> bool:
        return any(line.startswith(start) for line in self.lines)

    def heads(self) -> list[str]:
        """Names of the data sets in the first line."""
        return [c.strip() for c in self.lines[0].split(",")[1:] if c.strip()]


def _p(text: str) -> str:
    """Prism's P value as written in a paper: P = 0.0037, P < 0.0001."""
    value = text.strip().lstrip("Pp").lstrip("= ").strip()
    if not value:
        return "P not reported"
    return f"P {value[0]} {value[1:].strip()}" if value[0] in "<>" else f"P = {value}"


def _eq(text: str) -> str:
    """"t=4.050, df=8" -> "t = 4.050, df = 8"."""
    return re.sub(r"\s*=\s*", " = ", text)


def _yes(text: str) -> bool:
    return text.strip().lower().startswith("yes")


def _zh(text: str) -> str:
    """Chinese commas, but not inside the degrees of freedom of F(2, 12)."""
    return re.sub(r", (?![^()（]*\))", "，", text)


def _spaced(text: str) -> str:
    """A space between Chinese and Latin letters (only for our own wording, not for the user's names)."""
    return re.sub(r"(?<=[\u4e00-\u9fff])(?=[A-Za-z])", " ", text)


def _numbers(text: str, zh: bool = False) -> str:
    text = re.sub(r"(?<![\w.])-(?=[\d.])", "\u2212", text)  # a true minus sign
    return re.sub(r"(?<=\d) to (?=[\u2212+\w])", " 至 ", text).replace("CI very wide", "CI 很宽") if zh else text


class _Writer:
    def __init__(self, pages: list[Page], groups: list[tuple[str, int]]) -> None:
        self.pages, self.groups = pages, groups
        self.p = pages[0]
        self.test = ("", "")
        self.methods = ("", "")
        self.results: list[tuple[str, str]] = []
        self.cautions: list[str] = []
        self.stars: set[str] = set()
        self.alpha = "0.05"
        self.sided: "tuple[str, str] | None" = None
        self.post: "tuple[str, str] | None" = None
        self.ranks = False  # a test on ranks: describe medians, not means

    def note_stars(self, text: str) -> None:
        if text in STARS or text == "ns":
            self.stars.add(text)

    def tails(self, section: str = "") -> None:
        text = (self.p.get("One- or two-tailed P value?", section) or self.p.get("One- or two-sided")).lower()
        self.sided = ("two-sided", "双侧")
        if text.startswith("one"):
            self.sided = ("one-sided", "单侧")
            self.cautions.append("A one-sided P value was used. Journals expect a reason that was fixed before seeing the data.")

    def say(self, en: str, zh: str) -> None:
        self.results.append((en, zh))

    # -- comparisons after ANOVA ------------------------------------------
    def comparisons(self) -> "tuple[str, str] | None":
        for page in self.pages:
            for i, line in enumerate(page.lines):
                head = [h.strip() for h in line.split(",")]
                if "Summary" in head and any("P Value" in h for h in head):
                    return self._comparison_table(head, page.lines[i + 1:])
        return None

    def _comparison_table(self, head: list[str], lines: list[str]) -> "tuple[str, str] | None":
        name = _name(head[0]) if head[0] else ("multiple comparisons", "多重比较")
        p_at, s_at = next(k for k, h in enumerate(head) if "P Value" in h), head.index("Summary")
        adjusted = "adjusted" in head[p_at].lower()
        ci_at = next((k for k, h in enumerate(head) if "CI of" in h), None)
        diff_at = next((k for k, h in enumerate(head) if h.lower().startswith(("mean diff", "predicted", "mean rank diff", "rank sum diff"))), None)
        found, family = [], ""
        for line in lines:
            cells = [c.strip() for c in line.split(",")]
            if line.startswith("Test details"):
                break
            if not any(cells):
                continue
            if len(cells) <= p_at or not cells[p_at]:
                family = cells[0]  # the row or column of a two-way table
                continue
            self.note_stars(cells[s_at])
            en, zh = [], []
            if diff_at is not None and cells[diff_at]:
                rank = "rank" in head[diff_at].lower()
                en.append(f"{'rank' if rank else 'mean'} difference {cells[diff_at]}")
                zh.append(f"{'秩次' if rank else '均值'}差 {cells[diff_at]}")
            if ci_at is not None and cells[ci_at]:
                level = re.sub(r"\.0+$", "", head[ci_at].split("%")[0])
                en.append(f"{level}% CI {cells[ci_at]}")
                zh.append(en[-1])
            en.append(("adjusted " if adjusted else "") + _p(cells[p_at]))
            zh.append(("校正后 " if adjusted else "") + _p(cells[p_at]))
            who = (f"{family}: " if family else "") + cells[0]
            found.append((f"{who}, {', '.join(en)}", f"{who.replace(': ', '：')}，{'，'.join(zh)}"))
        if not found:
            return None
        extra = ("", "")
        if len(found) > 10:
            extra = (f" (first 10 of {len(found)} comparisons; the rest is on the results page)", f"（此处列出 {len(found)} 个比较中的前 10 个，其余见结果页）")
        self.say(
            f"Pairwise comparisons: {'; '.join(f[0] for f in found[:10])}{extra[0]}.",
            f"两两比较：{'；'.join(f[1] for f in found[:10])}{extra[1]}。",
        )
        if "without correction" in name[0]:
            self.cautions.append("The pairwise P values are not corrected for multiple comparisons; say so, or use a corrected test.")
        self.post = name
        return name

    # -- tests: each returns False when the pages do not look as expected ---
    def t_tests(self) -> bool:
        p = self.p
        kind = next((k for k in _T_TESTS if p.has(k + ",")), None)
        if kind is None:
            return False
        self.test = _name(kind)
        self.tails(kind)
        letters = sorted((m[1] for line in p.lines if (m := re.match(r"Column ([A-Z]{1,3}),", line))), key=lambda c: (len(c), c))[:2]
        if len(letters) < 2:
            return False
        one, two = letters  # A and B, or the columns that were chosen
        a, b = p.get(f"Column {one}"), p.get(f"Column {two}")
        self.note_stars(p.get("P value summary", kind))
        value = _p(p.get("P value", kind))
        differ = _yes(p.get("Significantly different (P < 0.05)?", kind))
        self.ranks = kind.startswith(("Mann", "Wilcoxon"))
        if kind.startswith("Mann"):
            m = [p.row(f"Median of column {c}") or [""] for c in letters]
            exact = p.get("Exact or approximate P value?").lower()
            sizes = " and ".join(x[1].replace("n=", "n = ") for x in m if len(x) > 1)
            en = f"median {m[0][0]} vs. {m[1][0]}; U = {p.get('Mann-Whitney U')}, {sizes}, {exact} {value}"
            zh = f"中位数 {m[0][0]} 对 {m[1][0]}；U = {p.get('Mann-Whitney U')}，{sizes.replace(' and ', ' 和 ')}，{'精确' if exact == 'exact' else '近似'} {value}"
        elif kind.startswith("Wilcoxon"):
            exact, middle = p.get("Exact or approximate P value?").lower(), p.get("Median", "Median of differences")
            w, n = p.get("Sum of signed ranks (W)"), p.get("Number of pairs")
            en = f"median of differences {middle}; W = {w}, n = {n} pairs, {exact} {value}"
            zh = f"差值中位数 {middle}；W = {w}，n = {n} 对，{'精确' if exact == 'exact' else '近似'} {value}"
        else:
            stat, ci = _eq(p.get("Welch-corrected  t, df") or p.get("t, df", kind)), p.get("95% confidence interval")
            if kind.startswith("Paired"):
                way = f"{two} - {one}" if p.has(f"Mean of differences ({two} - {one})") else f"{one} - {two}"
                diff, n = p.get(f"Mean of differences ({way})"), p.get("Number of pairs")
                order = f"{b} − {a}" if way.startswith(two) else f"{a} − {b}"
                en = f"mean of differences ({order}) {diff}, 95% CI {ci}; {stat}, n = {n} pairs, {value}"
                zh = f"差值均值（{order}）{diff}，95% CI {ci}；{_zh(stat)}，n = {n} 对，{value}"
                if p.get("Was the pairing significantly effective?").lower().startswith("no"):
                    self.cautions.append("Pairing was not effective in this sample. Keep the paired test if the design is paired; do not switch because of the result.")
            else:
                way = f"{two} - {one}" if p.has(f"Difference between means ({two} - {one}) ± SEM") else f"{one} - {two}"
                diff = p.get(f"Difference between means ({way}) ± SEM")
                order = f"{b} − {a}" if way.startswith(two) else f"{a} − {b}"
                means = p.get(f"Mean of column {one}"), p.get(f"Mean of column {two}")
                n1, n2 = p.get(f"Sample size, column {one}"), p.get(f"Sample size, column {two}")
                n_en, n_zh = (f"n = {n1} per group", f"每组 n = {n1}") if n1 == n2 else (f"n = {n1} and {n2}", f"n = {n1} 和 {n2}")
                en = f"mean {means[0]} vs. {means[1]}; difference ({order}) {diff} (SEM), 95% CI {ci}; {stat}, {n_en}, {value}"
                zh = f"均值 {means[0]} 对 {means[1]}；差值（{order}）{diff}（SEM），95% CI {ci}；{_zh(stat)}，{n_zh}，{value}"
                if kind == "Unpaired t test" and _yes(p.get("Significantly different (P < 0.05)?", "F test to compare variances")):
                    self.cautions.append("Prism's F test found different variances. Consider Welch's correction (control '#2460').")
        self.say(
            f"{a} and {b} {'differed' if differ else 'did not differ'} significantly ({en}).",
            f"{a} 与 {b} 的差异{'有' if differ else '无'}统计学意义（{zh}）。",
        )
        self.methods = (
            f"The two groups were compared with {_a(self.sided[0] + ' ' + self.test[0])}.",
            f"两组间差异采用{self.sided[1]}{self.test[1]}进行比较。",
        )
        return True

    def one_way_anova(self) -> bool:
        p = self.p
        if p.has("Kruskal-Wallis test"):
            section, self.test = "Kruskal-Wallis test", ("Kruskal–Wallis test", "Kruskal-Wallis 检验")
            stat = f"H = {p.get('Kruskal-Wallis statistic')}"
        elif p.has("Friedman test"):
            section, self.test = "Friedman test", ("Friedman test", "Friedman 检验")
            stat = f"Friedman statistic = {p.get('Friedman statistic')}"
        elif p.has("Welch's ANOVA test"):
            section, self.test = "Welch's ANOVA test", ("Welch's one-way ANOVA", "Welch 单因素方差分析")
            m = re.match(r"(\S+) \((.*)\)", p.get("W (DFn, DFd)", section))
            stat = f"W({m[2]}) = {m[1]}" if m else "W not read"
        elif p.has("Repeated measures ANOVA summary") or p.has("ANOVA summary"):
            repeated = p.has("Repeated measures ANOVA summary")
            section = "Repeated measures ANOVA summary" if repeated else "ANOVA summary"
            self.test = ("repeated-measures one-way ANOVA", "重复测量单因素方差分析") if repeated else ("ordinary one-way ANOVA", "普通单因素方差分析")
            if repeated and p.get("Assume sphericity?").lower() == "no":
                self.test = (self.test[0] + " with the Geisser–Greenhouse correction", self.test[1] + "（Geisser-Greenhouse 校正）")
            m = re.search(r"F \(([^)]*)\)\s*=\s*([\d.]+)", p.get("Treatment (between columns)"))
            stat = (f"F({m[1]}) = {m[2]}" if m else f"F = {p.get('F', section)}") + f", R² = {p.get('R squared', section)}"
        else:
            return False
        self.ranks = section.startswith(("Kruskal", "Friedman"))
        stars, value = p.get("P value summary", section), _p(p.get("P value", section))
        differ = stars not in ("ns", "")
        sizes = {count for _, count in self.groups}
        subjects = p.get("Number of subjects (rows)")
        if subjects:
            n_en, n_zh = f"; n = {subjects} matched sets", f"；n = {subjects} 个配对单元"
        elif len(sizes) == 1:
            n_en, n_zh = f"; n = {self.groups[0][1]} per group", f"；每组 n = {self.groups[0][1]}"
        else:
            listed = ", ".join(f"{count} ({name})" for name, count in self.groups)
            n_en, n_zh = (f"; n = {listed}", f"；n = {listed.replace(', ', '、')}") if listed else ("", "")
        self.say(
            f"The groups {'differed' if differ else 'did not differ'} significantly overall ({stat}, {value}{n_en}).",
            f"各组间总体差异{'有' if differ else '无'}统计学意义（{_zh(stat)}，{value}{n_zh}）。",
        )
        post = self.comparisons()
        self.methods = (
            f"Differences among the groups were assessed with {_a(self.test[0])}" + (f", followed by {post[0]}" if post else "") + ".",
            f"多组间差异采用{self.test[1]}进行比较" + (f"，并以 {post[1]}进行两两比较" if post else "") + "。",
        )
        if post is None:
            self.note_stars(stars)
            self.cautions.append("Only the overall test was run. It does not say which groups differ: add a multiple comparisons test (tab 'Multiple Comparisons').")
        if section == "ANOVA summary" and _yes(p.get("Are SDs significantly different (P < 0.05)?", "Brown-Forsythe test")):
            self.cautions.append("The Brown-Forsythe test found different SDs. Consider the Brown-Forsythe and Welch ANOVA (control '#2505').")
        return True

    def _factors(self, en: str, zh: str) -> bool:
        """Two-way and three-way ANOVA: every factor in the ANOVA table."""
        p, rows = self.p, []
        start = next((i for i, line in enumerate(p.lines) if line.startswith("ANOVA table")), None)
        for line in p.lines[start + 1:] if start is not None else []:
            if not line.strip(","):
                break
            m = re.search(r"F \(([^)]*)\)\s*=\s*([\d.]+),\s*(P\s*[=<>]\s*[\d.]+)", line)
            if m:
                rows.append((line.split(",")[0], f"F({m[1]}) = {m[2]}", _p(m[3])))
        if not rows:  # a mixed-effects model has another table; leave it to the agent
            return False
        kind = (p.get("Two-way ANOVA") or p.get("Three-way ANOVA") or p.get("Two-way RM ANOVA")).lower()
        if "ordinary" not in kind:
            en, zh = en.replace("ordinary", "repeated-measures"), zh.replace("普通", "重复测量")
        self.test = (en, zh)
        self.alpha = p.get("Alpha") or "0.05"
        names = {"Interaction": ("interaction", "交互作用"), "Time": ("time", "时间"), "Row Factor": ("row factor", "行因素"), "Column Factor": ("column factor", "列因素")}
        parts = [(names.get(r[0], (r[0], r[0])), f"{r[1]}, {r[2]}") for r in rows]
        self.say(
            f"Effects: {'; '.join(f'{n[0]}, {s}' for n, s in parts)}.",
            f"各因素效应：{'；'.join(f'{n[1]}，{_zh(s)}' for n, s in parts)}。",
        )
        post = self.comparisons()
        self.methods = (
            f"The effects of the factors and their interaction were assessed with {_a(en)}" + (f", followed by {post[0]}" if post else "") + ".",
            f"各因素及其交互作用采用{zh}进行分析" + (f"，并以 {post[1]}进行两两比较" if post else "") + "。",
        )
        if any(r[0] in ("Row Factor", "Column Factor") for r in rows):
            self.cautions.append("Replace 'row factor' and 'column factor' by their real names (what the rows and the data sets of the table stand for).")
        if post is None:
            self.cautions.append("No multiple comparisons were run; these are overall effects only.")
        return True

    def two_way_anova(self) -> bool:
        return self._factors("ordinary two-way ANOVA", "普通双因素方差分析")

    def three_way_anova(self) -> bool:
        return self._factors("ordinary three-way ANOVA", "普通三因素方差分析")

    def chi_square(self) -> bool:
        p, section = self.p, "P value and statistical significance"
        if not p.has(section):
            return False
        self.test = _name(p.get("Test", section))
        self.note_stars(p.get("P value summary", section))
        if self.test[0].startswith("Fisher"):
            self.tails()
        total = (p.row("Total", "Data analyzed") or [""])[-1]
        stat = p.row("Chi-square, df", section) or []
        inner = ", ".join(x for x in (
            f"χ² = {stat[0]}, df = {stat[1]}" if len(stat) > 1 else "", f"N = {total}" if total else "", _p(p.get("P value", section)),
        ) if x)
        linked = _yes(p.get("Statistically significant (P < 0.05)?", section))
        self.say(
            f"Rows and columns were {'' if linked else 'not '}significantly associated ({inner}).",
            f"行变量与列变量的关联{'有' if linked else '无'}统计学意义（{_zh(inner)}）。",
        )
        name = f"{self.sided[0]} {self.test[0]}" if self.sided else self.test[0]
        self.methods = (
            f"The association between the two categorical variables was assessed with {_a(name)}.",
            f"两个分类变量之间的关联采用{self.sided[1] if self.sided else ''}{self.test[1]}进行分析。",
        )
        self.cautions.append("Replace 'rows and columns' by the two variables of the table.")
        return True

    def correlation(self) -> bool:
        p = self.p
        kind = next((k for k in ("Pearson r", "Spearman r") if p.has(k)), None)
        heads = p.heads()
        if kind is None or len(heads) != 1:
            return False  # several pairs, or a matrix
        self.test = ("Pearson's correlation", "Pearson 相关分析") if kind == "Pearson r" else ("Spearman's rank correlation", "Spearman 秩相关分析")
        one = p.get("P (one-tailed)")
        self.sided = ("one-sided", "单侧") if one else ("two-sided", "双侧")
        self.note_stars(p.get("P value summary"))
        ci = p.get("95% confidence interval", kind)
        inner = f"{'r' if kind == 'Pearson r' else 'rₛ'} = {p.get('r', kind)}" + (f", 95% CI {ci}" if ci else "")
        inner += f", {_p(one or p.get('P (two-tailed)'))}, n = {p.get('Number of XY Pairs')}"
        x, y = heads[0], next((line for line in p.lines[1:4] if line.strip(",") and line.strip(",") != "vs."), "Y").strip(",")
        linked = _yes(p.get("Significant? (alpha = 0.05)"))
        self.say(
            f"{x} and {y} were {'' if linked else 'not '}significantly correlated ({inner} pairs).",
            f"{x} 与 {y} 的相关{'有' if linked else '无'}统计学意义（{_zh(inner)} 对）。",
        )
        self.methods = (
            f"The association between the variables was assessed with {self.test[0]} ({self.sided[0]} P value).",
            f"变量间的相关性采用 {self.test[1]}（{self.sided[1]}检验）。",
        )
        self.cautions.append("Correlation does not show causation.")
        return True

    def simple_linear_regression(self) -> bool:
        p, names = self.p, self.p.heads()
        if not names or not p.has("Best-fit values") or not p.has("Is slope significantly non-zero?"):
            return False

        def cell(label: str, section: str, i: int) -> str:
            row = p.row(label, section) or []
            return row[i] if i < len(row) else ""

        for i, name in enumerate(names[:8]):
            dof = ", ".join((p.row("DFn, DFd", "Is slope") or [])[2 * i:2 * i + 2])  # two cells for each data set
            rest = (
                f" {cell('Slope', 'Best-fit values', i)}, 95% CI {cell('Slope', '95% Confidence Intervals', i)}, "
                f"R² = {cell('R squared', 'Goodness of Fit', i)}, F({dof}) = {cell('F', 'Is slope', i)}, {_p(cell('P value', 'Is slope', i))}"
            )
            differ = cell("Deviation from zero?", "Is slope", i).lower() == "significant"
            self.say(
                f"{name}: the slope {'differed' if differ else 'did not differ'} significantly from zero (slope{rest}).",
                f"{name}：斜率与零的差异{'有' if differ else '无'}统计学意义（斜率{_zh(rest)}）。",
            )
        self.test = ("simple linear regression", "简单线性回归")
        self.methods = (
            "The relationship between X and Y was fitted by simple linear regression; an F test showed whether the slope differed from zero.",
            "采用简单线性回归拟合 X 与 Y 的关系，并以 F 检验判断斜率是否与零有差异。",
        )
        self.cautions.append("Replace X and Y by the names of the variables.")
        return True

    def nonlinear_regression(self) -> bool:
        p, names = self.p, self.p.heads()
        begin = next((i for i, line in enumerate(p.lines) if line.startswith("Best-fit values")), None)
        if not names or not begin:
            return False
        model = p.lines[1].strip(" ,")
        labels = []
        for line in p.lines[begin + 1:]:
            if not line.partition(",")[2].strip(" ,"):
                break
            labels.append(line.split(",")[0])
        ci_head = next((line.strip(" ,") for line in p.lines if line.startswith("95% C")), "")
        for i, name in enumerate(names[:8]):
            parts = []
            for label in labels[:8]:
                best = p.row(label, "Best-fit values") or []
                ci = (p.row(label, ci_head) or []) if ci_head else []
                if i < len(best):
                    parts.append(f"{label} = {best[i]}" + (f" (95% CI {ci[i]})" if i < len(ci) and " to " in ci[i] else ""))
            r2 = p.row("R squared", "Goodness of Fit") or []
            fit = f"R² = {r2[i]}" if i < len(r2) else "R² not reported"
            self.say(f"{name}: {', '.join(parts)}; {fit}.", f"{name}：{'，'.join(parts)}；{fit}。")
        self.test = (f"nonlinear regression ({model})", f"非线性回归（{model}）")
        ci_en = ci_zh = ""
        if ci_head:
            likelihood = "profile" in ci_head
            ci_en = f" Best-fit values are given with 95% confidence intervals{' (profile likelihood)' if likelihood else ''}."
            ci_zh = f"最佳拟合值附 95% 置信区间{'（轮廓似然法）' if likelihood else ''}。"
        self.methods = (
            f"Curves were fitted by nonlinear regression with the model “{model}”.{ci_en}",
            f"采用非线性回归以“{model}”模型拟合曲线。{ci_zh}",
        )
        self.cautions.append("If a special fitting method or weighting was chosen on the 'Method' tab, add it to the methods. Check in the picture that the curve follows the points.")
        return True

    def kaplan_meier(self) -> bool:
        p = next((page for page in self.pages if page.has("Comparison of Survival Curves")), None)
        section = "Log-rank (Mantel-Cox) test"
        if p is None or not p.has(section):
            return False
        self.note_stars(p.get("P value summary", section))
        differ = _yes(p.get("Are the survival curves sig different?", section))
        self.test = ("log-rank (Mantel–Cox) test", "log-rank（Mantel-Cox）检验")
        en = f"χ² = {p.get('Chi square', section)}, df = {p.get('df', section)}, {_p(p.get('P value', section))}"
        zh = _zh(en)
        names = [name for name, _ in self.groups]
        if p.has("Hazard Ratio (logrank)") and len(names) == 2:
            ratio = (p.row("Ratio (and its reciprocal)", "Hazard Ratio (logrank)") or [""])[0]
            ci = (p.row("95% CI of ratio", "Hazard Ratio (logrank)") or [""])[0]
            en += f"; hazard ratio ({names[0]}/{names[1]}, log-rank) {ratio}, 95% CI {ci}"
            zh += f"；风险比（{names[0]}/{names[1]}，log-rank 法）{ratio}，95% CI {ci}"
        medians = [f"{n} {p.row(n, 'Median survival')[0]}" for n in names if p.has("Median survival") and p.row(n, "Median survival")]
        if medians:
            en += "; median survival " + ", ".join(medians)
            zh += "；中位生存时间 " + "，".join(medians)
        self.say(
            f"The survival curves {'differed' if differ else 'did not differ'} significantly ({en}).",
            f"各组生存曲线的差异{'有' if differ else '无'}统计学意义（{zh}）。",
        )
        self.methods = (
            "Survival was estimated by the Kaplan–Meier method and the curves were compared with the log-rank (Mantel–Cox) test.",
            "生存率采用 Kaplan-Meier 法估计，组间生存曲线采用 log-rank（Mantel-Cox）检验比较。",
        )
        self.cautions.append("The log-rank test assumes proportional hazards; look whether the curves cross.")
        if len(names) > 2:
            self.cautions.append("With more than two curves this is the overall test; it does not say which curves differ.")
        return True

    def _columns(self, label: str, section: str, stat: str, step: int = 1) -> list[tuple[str, str, str]]:
        """Name, statistic and P value of every data set."""
        values, stats = self.p.row(label, section) or [], self.p.row(stat, section) or []
        return [
            (n, ", ".join(stats[step * i:step * (i + 1)]), values[i])
            for i, n in enumerate(self.p.heads()) if i < len(values) and values[i]
        ]

    def one_sample_t(self) -> bool:
        section = "One sample t test"
        rows = self._columns("P value (two tailed)", section, "t, df", 2)
        if not rows:
            return False
        for cell in self.p.row("P value summary", section) or []:
            self.note_stars(cell)
        self.test, self.sided = ("one-sample t test", "单样本 t 检验"), ("two-sided", "双侧")
        mean = (self.p.row("Theoretical mean") or [""])[0]
        self.say(
            f"Compared with the hypothetical value {mean}: {'; '.join(f'{n}, {_eq(s)}, {_p(v)}' for n, s, v in rows)}.",
            f"与理论值 {mean} 比较：{'；'.join(f'{n}，{_zh(_eq(s))}，{_p(v)}' for n, s, v in rows)}。",
        )
        self.methods = (
            f"The mean of each group was compared with the hypothetical value {mean} by a two-sided one-sample t test.",
            f"各组均值与理论值 {mean} 的差异采用双侧单样本 t 检验。",
        )
        if not mean.strip("0."):
            self.cautions.append("The hypothetical value is Prism's default 0. Is that what the user means (often it is 1 or 100)?")
        if len(rows) > 1:
            self.cautions.append("Several one-sample tests were run without correction for multiple comparisons.")
        return True

    def normality(self) -> bool:
        rows = self._columns("P value", "Shapiro-Wilk test", "W")
        if not rows:
            return False
        self.test = ("Shapiro–Wilk test", "Shapiro-Wilk 检验")
        self.say(
            f"Shapiro–Wilk test: {'; '.join(f'{n}, W = {s}, {_p(v)}' for n, s, v in rows)}.",
            f"Shapiro-Wilk 检验：{'；'.join(f'{n}，W = {s}，{_p(v)}' for n, s, v in rows)}。",
        )
        self.methods = ("Normality was assessed with the Shapiro–Wilk test.", "数据正态性采用 Shapiro-Wilk 检验评估。")
        self.cautions.append("With few values a normality test has little power: P > 0.05 does not prove a normal distribution.")
        return True

    def nested_t_test(self) -> bool:
        p, kind = self.p, "Nested t test"
        if not p.has(kind):
            return False
        self.test = _name(kind)
        self.tails(kind)
        self.note_stars(p.get("P value summary", kind))
        differ = _yes(p.get("Significantly different (P < 0.05)?", kind))
        a, b = p.get("Column A"), p.get("Column B")
        diff, ci = p.get("Difference between means (B - A) ± SEM"), p.get("95% confidence interval")
        stat, value = _eq(p.get("t, df", kind)), _p(p.get("P value", kind))
        subs, total = p.get("Number of subjects (subcolumns)"), p.get("Total number of values")
        self.say(
            f"{a} and {b} {'differed' if differ else 'did not differ'} significantly (difference {b} − {a} {diff} (SEM), 95% CI {ci}; {stat}, {value}; {total} values in {subs} subcolumns).",
            f"{a} 与 {b} 的差异{'有' if differ else '无'}统计学意义（差值 {b} − {a} {diff}（SEM），95% CI {ci}；{_zh(stat)}，{value}；{subs} 个子列共 {total} 个数值）。",
        )
        self.methods = (
            f"The groups were compared with {_a(self.sided[0] + ' nested t test')}, with the subcolumns as a random factor.",
            f"组间比较采用{self.sided[1]}嵌套 t 检验，以子列作为随机因素。",
        )
        self.cautions.append("Replace 'subcolumns' by what they stand for (animals, wells, litters...).")
        return True

    def roc_curve(self) -> bool:
        section = "Area under the ROC curve"
        p = next((page for page in self.pages if page.has(section)), None)
        if p is None:
            return False
        self.test = ("ROC curve analysis", "ROC 曲线分析")
        counts = [line.rsplit(",", 1) for line in p.lines if line.startswith(("Controls", "Patients"))]
        inner = f"AUC = {p.get('Area', section)}, 95% CI {p.get('95% confidence interval', section)}, {_p(p.get('P value', section))}"
        inner += "".join(f", {c[0].lower()} n = {c[1]}" for c in counts if len(c) == 2)
        self.say(f"ROC analysis: {inner}.", f"ROC 分析：{_zh(inner)}。")
        self.methods = (
            "Discrimination between the groups was assessed by receiver operating characteristic (ROC) analysis.",
            "采用受试者工作特征（ROC）曲线评估区分能力。",
        )
        return True

    def multiple_t_tests(self) -> bool:
        head = [c.strip() for c in self.p.lines[0].split(",")]
        if "P value" not in head or "t ratio" not in head:
            return False
        corrected = next((h for h in head if h.lower() in ("q value", "adjusted p value")), None)
        rows = [dict(zip(["", *head[1:]], (c.strip() for c in line.split(",")))) for line in self.p.lines[1:] if line.strip(",")]
        parts = [
            f"{r['']}, t = {r['t ratio']}, df = {r.get('df')}, {_p(r['P value'])}" + (f", {corrected} = {r[corrected]}" if corrected else "")
            for r in rows[:10]
        ]
        extra = (f" (first 10 of {len(rows)} rows)", f"（此处列出 {len(rows)} 行中的前 10 行）") if len(rows) > 10 else ("", "")
        self.test = ("multiple t tests, one for each row", "逐行多重 t 检验")
        self.say(f"Row by row: {'; '.join(parts)}{extra[0]}.", f"逐行结果：{'；'.join(_zh(x) for x in parts)}{extra[1]}。")
        self.methods = ("The groups were compared row by row with multiple t tests{correction}.", "各行的组间差异采用多重 t 检验{correction}。")
        self.cautions.append("Say which threshold was used (the false discovery rate Q, or the adjusted P value).")
        return True


_WRITERS = {
    "t_tests", "one_way_anova", "two_way_anova", "three_way_anova", "chi_square", "correlation", "simple_linear_regression",
    "nonlinear_regression", "kaplan_meier", "one_sample_t", "normality", "nested_t_test", "roc_curve", "multiple_t_tests",
}


def table_groups(project: "str | Path", table: int = 1) -> list[tuple[str, int]]:
    """Names of the data sets of a data table and how many values each holds (excluded ones not counted)."""
    text = Path(project).read_text(encoding="utf-8-sig", errors="replace")
    tables = re.findall(r"<(?:Huge)?Table .*?</(?:Huge)?Table>", text, re.S)
    if not 1 <= table <= len(tables):
        return []
    out = []
    for column in re.findall(r"<YColumn\b.*?</YColumn>", tables[table - 1], re.S):
        title = re.search(r"<Title>(.*?)</Title>", column, re.S)
        name = html.unescape(re.sub(r"<[^>]+>", "", title[1] if title else "")).strip()
        count = sum(
            1 for attrs, value in re.findall(r"<d(\s[^>]*)?>(.*?)</d>", column, re.S)
            if value.strip() and 'Excluded="1"' not in attrs
        )
        if count:
            out.append((name, count))
    return out


def _prism_version(project: "str | Path") -> str:
    with open(project, encoding="utf-8-sig", errors="replace") as f:
        found = re.findall(r'CreatedByVersion="(\d+\.\d+\.\d+)', f.read(3000))
    return found[-1] if found else "10"


def build(
    analysis: str, label: str, pages: list[str], project: "str | Path", *, groups: "list[tuple[str, int]] | None" = None, summary: Any = None
) -> dict[str, Any]:
    """Methods, results and legend of one analysis; see the module text."""
    groups = groups or []
    w = _Writer([Page(t) for t in pages if t.strip()] or [Page(" ")], groups)
    done = analysis in _WRITERS and getattr(w, analysis)()
    software = _prism_version(project)
    prism_en = f"Analyses were performed in GraphPad Prism version {software} (GraphPad Software, Boston, MA, USA)."
    prism_zh = f"统计分析使用 GraphPad Prism {software}（GraphPad Software, Boston, MA, USA）完成。"
    if not done:
        return {
            "complete": False,
            "methods_en": f"[One sentence: what “{label}” was used for, and the options chosen.] {prism_en}",
            "methods_zh": f"[用一句话说明“{label}”的用途和所选选项。]{prism_zh}",
            "to_do": "There is no ready text for this analysis. Write results from 'pages' in the language(s) of the returned methods, in the form of prism_manual topic 'reporting'. Copy numbers; never calculate any.",
        }
    methods = list(w.methods)
    if "{correction}" in methods[0]:
        steps = [s.strip(" -.\n") for s in "\n".join(summary or []).split("\n")[2:] if s.strip()]
        text = "; ".join(steps)
        methods[0] = methods[0].replace("{correction}", f" ({text})" if text else "")
        methods[1] = methods[1].replace("{correction}", f"（{text}）" if text else "")
        if not steps:
            w.cautions.append("Name the correction for multiple testing that was chosen, or say that there was none.")
    if w.stars or w.sided or analysis in ("kaplan_meier", "simple_linear_regression", "two_way_anova", "three_way_anova"):
        methods[0] += f" P < {w.alpha} was considered statistically significant."
        methods[1] += f"以 P < {w.alpha} 为差异有统计学意义。"
    symbols = sorted(s for s in w.stars if s != "ns")
    key_en, key_zh = [f"{s} P < {STARS[s]}" for s in symbols], [f"{s} P < {STARS[s]}" for s in symbols]
    if "ns" in w.stars:
        key_en.append("ns, not significant")
        key_zh.append("ns 表示差异无统计学意义")
    n_en, n_zh = "n = [number and unit per group]", "n = [每组数量和单位]"
    if groups and analysis in ("t_tests", "one_way_anova", "one_sample_t", "normality"):  # one value = one sample
        sizes = {n for _, n in groups}
        if len(sizes) == 1:
            n_en, n_zh = f"n = {groups[0][1]} [unit] per group", f"每组 n = {groups[0][1]} [单位]"
        else:
            n_en = "n = " + ", ".join(f"{n} ({g})" for g, n in groups) + " [unit]"
            n_zh = "n = " + "、".join(f"{n}（{g}）" for g, n in groups) + " [单位]"
        if min(sizes) < 3:
            w.cautions.insert(0, "A group has fewer than 3 values, too few for a meaningful test; tell the user.")
    test_en = (w.sided[0] + " " if w.sided else "") + w.test[0]
    test_zh = (w.sided[1] if w.sided else "") + w.test[1]
    if w.post:
        test_en, test_zh = f"{test_en} with {w.post[0]}", f"{test_zh}及 {w.post[1]}"
    if w.ranks:
        what = ("Data are [median with interquartile range, as drawn]; ", "数据以[中位数和四分位距，与图中误差线一致]表示；")
    else:
        what = ("Data are [mean ± SD or SEM, as drawn]; ", "数据以[均值 ± SD 或 SEM，与图中误差线一致]表示；")
    if analysis in ("chi_square", "kaplan_meier", "roc_curve"):
        what = ("", "")
    return {
        "complete": True,
        "test": test_en,
        "methods_en": f"{methods[0]} {prism_en}",
        "methods_zh": _spaced(f"{methods[1]}{prism_zh}"),
        "results_en": _numbers(" ".join(r[0] for r in w.results)),
        "results_zh": _numbers("".join(r[1] for r in w.results), zh=True),
        "legend_en": f"{what[0]}{n_en}; {test_en}" + (f". {'; '.join(key_en)}" if key_en else "") + ".",
        "legend_zh": _spaced(f"{what[1]}{n_zh}；{test_zh}" + (f"。{'；'.join(key_zh)}" if key_zh else "") + "。"),
        "check_first": w.cautions,
        "to_do": "Show methods, results and legend in the language(s) returned, in the form of prism_manual topic 'reporting'. Fill every [bracket] from what the user said, or ask; never guess.",
    }
