"""使用临时项目验证命令行的退出码和脱敏输出。"""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().with_name("elemental_check.py")
DAY = "2026-04-01"


def principles(count=5):
    return "".join(f"""## P{i}: 离线交付
规则：可用性与包体冲突时选可用性，因为现场断网
取舍：接受包体增大
反例：安装时在线下载依赖

""" for i in range(1, count + 1)) + "## 变更记录\n"


METRIC = """指标：启动耗时
基线：300 ms
基线日期：2026-01-01
目标：首版低于 200 ms
护栏：失败率保持 0%
测量方式：python3 measure.py
"""
GOALS = ("## 项目级目标\n### G1：启动\n" + METRIC +
         "## 子系统目标\n### SG-GW-1：加载\n关联项目目标：G1\n" + METRIC)
NOTE = """# 加载

**结论：** 采纳
**置信度：** 高
**日期：** 2026-04-01
**关联编号：** P1, G1、SG-GW-1
**反转条件：** 冷启动失败则拒绝

## 1. 命题与判据
预载降低启动耗时。
## 2. 最低成本实证记录
`python3 measure.py` 300 → 150 ms
## 3. 反证挑战
清空缓存复跑仍达标。
## 4. 逐条评估与裁决依据
（P1）支持离线交付。
- G1：支持，耗时降低。
| SG-GW-1 | 未触及 |
"""


class ElementalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.docs = self.root / "docs"
        self.p = self.docs / "PRINCIPLES.md"
        self.g = self.docs / "GOALS.md"
        self.note = self.docs / "research" / (DAY + "-加载.md")

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root,
                                capture_output=True, text=True)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output)
        return output

    def check(self, expected=0, strict=False):
        flags = ["--strict"] if strict else []
        return self.cli("check", "--as-of", DAY, *flags, expected=expected)

    def healthy(self):
        self.note.parent.mkdir(parents=True, exist_ok=True)
        for path, content in ((self.p, principles()), (self.g, GOALS), (self.note, NOTE)):
            path.write_text(content, encoding="utf-8")

    def test_strict_and_audit(self):
        self.healthy()
        self.check(strict=True)
        out = self.cli("audit", "--as-of", DAY)
        for item in ("原则数 5", "项目目标数 1", "子系统目标数 1", "过期基线数 0",
                     "研究笔记总数 1", "采纳 1", "P1×1", "SG-GW-1×1"):
            self.assertIn(item, out)

    def test_lookup(self):
        self.assertIn("缺失", self.check(1))
        self.healthy()
        for path in (self.g, self.p):
            path.rename(self.root / path.name)
        self.check(strict=True)
        self.p.write_text(principles().replace("规则：", "其他："))
        self.check(1)

    def test_scaffold(self):
        self.cli("init", ".")
        skeleton = self.p.read_text()
        self.p.write_text("保留")
        self.cli("init")
        self.assertEqual(self.p.read_text(), "保留")
        self.cli("init", "--force")
        self.assertEqual(self.p.read_text(), skeleton)
        args = ("new-research", "../加载?!", ".", "--date", DAY)
        self.cli(*args)
        note = self.note.read_text()
        self.assertIn("P5、G1、SG-GW-1", note)
        self.cli(*args, expected=1)
        self.assertEqual(self.note.read_text(), note)
        self.assertIn("占位", self.check(1))
        self.p.write_text(principles())
        self.g.write_text(GOALS)
        self.check(1)
        self.note.write_text(NOTE)
        self.check(strict=True)

    def test_principles(self):
        self.healthy()
        for old, new in (("反例：", ""), ("P2", "P1"), ("接受包体增大", "TBD"),
                         ("接受包体增大", "<待填>")):
            with self.subTest(new=new):
                self.p.write_text(principles().replace(old, new))
                self.check(1)
        for content in (principles(4), principles(10), principles().replace("## 变更记录", "")):
            self.p.write_text(content)
            self.assertIn("警告", self.check())
            self.check(1, strict=True)

    def test_goals(self):
        self.healthy()
        for old, new in (("护栏：", ""), ("失败率保持 0%", "无"), ("失败率保持 0%", "none"),
                         ("关联项目目标：G1", ""), ("关联项目目标：G1", "关联项目目标：G99"),
                         ("300 ms", "估算 300 ms"), ("300 ms", "待测"),
                         ("2026-01-01", "2026-02-30"), ("2026-01-01", "20260101")):
            with self.subTest(new=new):
                self.g.write_text(GOALS.replace(old, new))
                self.check(1)
        self.g.write_text(GOALS.replace("## 子系统目标", "### G2：耗时\n" + METRIC +
                                       "## 子系统目标").replace("关联项目目标：G1", "关联项目目标：G2 G1"))
        self.check(strict=True)

    def test_age(self):
        self.healthy()
        for day, rule in (("2025-12-31", "过期基线"), ("2026-04-02", "未来日期")):
            self.g.write_text(GOALS.replace("2026-01-01", day, 1))
            self.assertIn(rule, self.check())
            self.check(1, strict=True)
        archived = "## 已达成目标\n### G2：旧目标\n" + METRIC.replace("2026", "2020")
        self.g.write_text(GOALS + archived)
        self.check(strict=True)

    def test_invalid_research(self):
        self.healthy()
        for old, new in (("**结论：** 采纳", ""), ("采纳", "拒绝\n结论：采纳"),
                         ("采纳", "采纳 / 拒绝"), ("高", "极高"), ("反转条件", "其他"),
                         ("## 3. 反证挑战", ""), ("清空缓存复跑仍达标。", ""),
                         ("清空缓存复跑仍达标。", "<补充>"), ("G1", "G99"),
                         ("（P1）", "（P99）"), ("（P1）", "`SG-XX-9`"),
                         ("（P1）", "(G99)"), ("降低", "TODO"), ("日期", "时间"),
                         ("## 2. 最低成本实证记录", "")):
            with self.subTest(old=old, new=new):
                self.note.write_text(NOTE.replace(old, new))
                self.check(1)

    def test_english_and_evidence(self):
        self.healthy()
        for verdict in ("ADOPT", "Adapt", "reject", "Ask", "escalate"):
            self.note.write_text(NOTE.replace("**", "").replace("采纳", verdict).replace("高", "Medium"))
            self.check(strict=True)
        self.note.write_text(NOTE.replace("`python3 measure.py` 300 → 150 ms", "符合预期 `P1`"))
        self.assertIn("观测", self.check())
        self.check(1, strict=True)

    def test_fenced_challenge_and_thresholds(self):
        self.healthy()
        note = NOTE.replace("`python3 measure.py` 300 → 150 ms", "实测耗时 < 200 ms，吞吐 > 20")
        note = note.replace("清空缓存复跑仍达标。", "```text\n冷启动 155 ms\n```")
        self.note.write_text(note)
        self.check(strict=True)
        self.note.write_text(note.replace("冷启动 155 ms", ""))
        self.assertIn("反证挑战", self.check(1))

    def test_sensitive_topics_and_paths(self):
        marker = "z" * 4
        for key in ("password", "secret", "token", "api_key", "apikey", "cookie",
                    "authorization", "access_key", "private_key", "密码", "密钥", "令牌", "凭证"):
            with self.subTest(key=key):
                out = self.cli("new-research", key + "：" + marker, expected=1)
                self.assertNotIn(marker, out)
        self.assertFalse(self.docs.exists())
        self.healthy()
        self.note.write_text(NOTE + '强制改密、密码哈希、无明文 Token\n<!-- api_key=<示例值> -->\n')
        self.check(strict=True)
        bad = self.note.rename(self.note.with_name("cookie=" + marker + ".md"))
        bad.write_text(NOTE + '密码：' + marker + '\n')
        for out in (self.check(1), self.cli("audit")):
            self.assertIn("凭据赋值", out)
            self.assertNotIn(marker, out)
        self.assertNotIn(marker, self.cli("init", "token=" + marker))
        self.assertNotIn(marker, self.cli("new-research", "测试", "secret=" + marker))

    def test_section_content_and_evidence_scope(self):
        self.healthy()
        for section in ("2. 最低成本实证记录", "3. 反证挑战", "4. 逐条评估与裁决依据"):
            prefix, body = NOTE.split("## " + section)
            _, sep, rest = body.partition("## ")
            for empty in ("### 子标题\n结果：", "未执行", "暂无", "- **结果：** 无"):
                with self.subTest(section=section, empty=empty):
                    self.note.write_text(prefix + "## " + section + "\n" + empty + "\n" + sep + rest)
                    self.check(1)
        self.note.write_text(NOTE.replace("预载", "目标 200 ms，预载")
                             .replace("`python3 measure.py` 300 → 150 ms", "复测达标。")
                             .replace("清空缓存", "实测 130 ms，清空缓存"))
        self.assertIn("观测", self.check())
        self.check(1, strict=True)

    def test_evaluations(self):
        self.healthy()
        for old, new in (("| SG-GW-1 | 未触及 |", ""), ("未触及", "符合"),
                         ("G1：支持", "G1：符合"), ("G1：支持", "G1：不支持")):
            self.note.write_text(NOTE.replace(old, new))
            self.assertIn("评估", self.check(1))
        for ident in ("P99", "G99", "SG-XX-9"):
            self.note.write_text(NOTE + f"| {ident} | 未知 |\n")
            self.assertIn("引用", self.check(1))
        self.note.write_text(NOTE.replace("（P1）支持", "| `P1` | 违背 |")
                             .replace("未触及", "未知"))
        self.check(strict=True)

    def test_verdict_lists(self):
        self.healthy()
        for line in ("- **结论：** 拒绝", "* 结论：采纳", "    **结论：** 拒绝"):
            self.note.write_text(NOTE + line + "\n")
            self.check(1)
            self.note.write_text(NOTE.replace("**结论：** 采纳", line) + "```\n" + line + "\n```\n")
            self.check(strict=True)

    def test_titles_history_ids_and_guardrails(self):
        self.healthy()
        for path, old, new in ((self.p, "离线交付", "<原则名称>"), (self.g, "加载", "<目标名称>"),
                               (self.p, "变更记录", "变更记录\n| YYYY-MM-DD | 待补 |"),
                               (self.p, "P5", "P0"), (self.g, "G1", "G0"),
                               (self.g, "SG-GW-1", "SG-GW-0")):
            self.healthy()
            path.write_text(path.read_text().replace(old, new))
            self.check(1)
        self.healthy()
        for value in ("暂无", "空", "待补", "-", "—", "--", "N/A", "待定"):
            self.g.write_text(GOALS.replace("失败率保持 0%", value))
            self.check(1)
        self.p.write_text(principles().replace("P5", "P51") + "| 日期 YYYY-MM-DD | 修改 |\n|---|---|\n")
        self.g.write_text(GOALS.replace("G1", "G61").replace("失败率保持 0%", "暂无数据的请求比例保持 0%"))
        self.note.write_text(NOTE.replace("G1", "G61"))
        self.check(strict=True)

    def test_active_goal_count(self):
        self.healthy()
        extra = "".join(f"### G{i}：耗时\n" + METRIC for i in range(2, 7))
        self.g.write_text(GOALS.replace("## 子系统目标", extra + "## 子系统目标"))
        self.assertIn("活跃项目目标数", self.check())
        self.check(1, strict=True)
        self.g.write_text(GOALS + "## 已达成目标\n" + extra)
        self.check(strict=True)

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other)
            for rel in ("docs", "docs/research", "docs/PRINCIPLES.md", "docs/GOALS.md",
                        "docs/research/" + DAY + "-加载.md"):
                path = self.root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.symlink_to(outside / path.name if path.suffix else outside)
                if path == self.note or not path.suffix:
                    self.cli("new-research", "加载", "--date", DAY, expected=1)
                if path != self.note:
                    self.cli("init", "--force", expected=1)
                path.unlink()
                self.assertFalse(self.p.exists() or self.g.exists())
                self.assertEqual(list(outside.iterdir()), [])

    def test_body_placeholders_and_percentiles(self):
        self.healthy()
        body = ("等待定位故障，耗时<200ms，吞吐>20。启动耗时（P95）和延迟（P99）。\n"
                "`None` 和 `# TODO`\n```python\nvalue = None  # TODO\n```\n")
        self.note.write_text(NOTE + body)
        self.check(strict=True)
        for bad in ("`G99`", "结论依据：待定", "TODO", "<补充内容>", "无"):
            self.note.write_text(NOTE + body + bad + "\n")
            self.check(1)

    def test_init_preserves_root_and_shared_ids(self):
        self.healthy()
        self.note.unlink()
        for path in (self.p, self.g):
            path.rename(self.root / path.name)
        self.assertIn("跳过", self.cli("init"))
        self.assertFalse(self.p.exists() or self.g.exists())
        self.check(strict=True)
        (self.root / self.p.name).write_text(principles() + "### P77：错层级\n## G88：错文档\n")
        (self.root / self.g.name).write_text(GOALS + "## SG-XX-2：错层级\n### G89：错章节\n")
        self.cli("new-research", "加载", "--date", DAY)
        hint = self.note.read_text().split("编号速查")[1].split("-->")[0]
        self.assertIn("P5、G1、SG-GW-1", hint)
        for bad in ("P77", "G88", "SG-XX-2", "G89"):
            self.assertNotIn(bad, hint)
        self.assertIn("项目目标数 1", self.cli("audit"))

    def test_redaction(self):
        self.healthy()
        values = [".".join(map(str, parts)) for parts in
                  ((10, 12, 34, 56), (192, 168, 1, 10), (172, 16, 1, 2), (172, 31, 1, 2))]
        values += ["Bearer " + "a" * 16, "sk-" + "b" * 16, "ghp_" + "c" * 20,
                   "password=" + "d" * 8, "secret: " + "e" * 8, "token=" + "f" * 8]
        for i, value in enumerate(values):
            path = (self.p, self.g, self.note)[i % 3]
            original = path.read_text()
            path.write_text(original + "\n<!-- " + value + " -->\n")
            out = self.check(1)
            self.assertNotIn(value, out)
            self.assertNotIn(value[-8:], out)
            self.assertIn(path.name, out)
            path.write_text(original)
        self.note.write_text(NOTE + "127.0.0.1 0.0.0.0\n")
        self.check(strict=True)


if __name__ == "__main__":
    unittest.main()
