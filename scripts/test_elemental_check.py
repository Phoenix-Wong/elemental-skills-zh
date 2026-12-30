"""使用临时项目验证命令行的退出码和脱敏输出。"""

import os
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


def write_utf8(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")


def read_utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8")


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
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output)
        return output

    def check(self, expected=0, strict=False):
        flags = ["--strict"] if strict else []
        return self.cli("check", "--as-of", DAY, *flags, expected=expected)

    def healthy(self):
        self.note.parent.mkdir(parents=True, exist_ok=True)
        for path, content in ((self.p, principles()), (self.g, GOALS), (self.note, NOTE)):
            write_utf8(path, content)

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
        write_utf8(self.p, principles().replace("规则：", "其他："))
        self.check(1)

    def test_scaffold(self):
        self.cli("init", ".")
        skeleton = read_utf8(self.p)
        write_utf8(self.p, "保留")
        self.cli("init")
        self.assertEqual(read_utf8(self.p), "保留")
        self.cli("init", "--force")
        self.assertEqual(read_utf8(self.p), skeleton)
        args = ("new-research", "../加载?!", ".", "--date", DAY)
        self.cli(*args)
        note = read_utf8(self.note)
        self.assertIn("P5、G1、SG-GW-1", note)
        self.cli(*args, expected=1)
        self.assertEqual(read_utf8(self.note), note)
        self.assertIn("占位", self.check(1))
        write_utf8(self.p, principles())
        write_utf8(self.g, GOALS)
        self.check(1)
        write_utf8(self.note, NOTE)
        self.check(strict=True)

    def test_principles(self):
        self.healthy()
        for old, new in (("反例：", ""), ("P2", "P1"), ("接受包体增大", "TBD"),
                         ("接受包体增大", "<待填>")):
            with self.subTest(new=new):
                write_utf8(self.p, principles().replace(old, new))
                self.check(1)
        for content in (principles(4), principles(10), principles().replace("## 变更记录", "")):
            write_utf8(self.p, content)
            self.assertIn("警告", self.check())
            self.check(1, strict=True)

    def test_goals(self):
        self.healthy()
        for old, new in (("护栏：", ""), ("失败率保持 0%", "无"), ("失败率保持 0%", "none"),
                         ("关联项目目标：G1", ""), ("关联项目目标：G1", "关联项目目标：G99"),
                         ("300 ms", "估算 300 ms"), ("300 ms", "待测"),
                         ("300 ms", "预期 300 ms"), ("300 ms", "预计 300 ms"),
                         ("300 ms", "测量失败"), ("300 ms", "尚未运行"),
                         ("300 ms", "未知"), ("300 ms", "基线未知"), ("300 ms", "未知（环境不可用）"),
                         ("2026-01-01", "2026-02-30"), ("2026-01-01", "20260101")):
            with self.subTest(new=new):
                write_utf8(self.g, GOALS.replace(old, new))
                self.check(1)
        write_utf8(self.g, GOALS.replace("300 ms", "未知异常占比 0.1%"))
        self.check(strict=True)
        write_utf8(self.g, GOALS.replace("## 子系统目标", "### G2：耗时\n" + METRIC +
                                         "## 子系统目标").replace("关联项目目标：G1", "关联项目目标：G2 G1"))
        self.check(strict=True)

    def test_age(self):
        self.healthy()
        for day, rule in (("2025-12-31", "过期基线"), ("2026-04-02", "未来日期")):
            write_utf8(self.g, GOALS.replace("2026-01-01", day, 1))
            self.assertIn(rule, self.check())
            self.check(1, strict=True)
        archived = "## 已达成目标\n### G2：旧目标\n" + METRIC.replace("2026", "2020")
        write_utf8(self.g, GOALS + archived)
        self.check(strict=True)

    def test_invalid_research(self):
        self.healthy()
        for old, new in (("**结论：** 采纳", ""), ("采纳", "拒绝\n结论：采纳"),
                         ("采纳", "采纳 / 拒绝"), ("高", "极高"), ("反转条件", "其他"),
                         ("预载降低启动耗时。", ""),
                         ("## 3. 反证挑战", ""), ("清空缓存复跑仍达标。", ""),
                         ("清空缓存复跑仍达标。", "<补充>"),
                         ("清空缓存复跑仍达标。", "未知，挑战未执行"),
                         ("清空缓存复跑仍达标。", "```python\n# TODO\n```"),
                         ("G1", "G99"),
                         ("（P1）", "（P99）"), ("（P1）", "`SG-XX-9`"),
                         ("（P1）", "(G99)"), ("降低", "TODO"), ("日期", "时间"),
                         ("## 2. 最低成本实证记录", "")):
            with self.subTest(old=old, new=new):
                write_utf8(self.note, NOTE.replace(old, new))
                self.check(1)
        # 挑战未完成但升级人工允许通过
        write_utf8(
            self.note,
            NOTE.replace("**结论：** 采纳", "**结论：** 升级人工")
                .replace("清空缓存复跑仍达标。", "环境受阻，挑战未执行，待人工确认。"),
        )
        self.check(strict=True)

    def test_english_and_evidence(self):
        self.healthy()
        for verdict in ("ADOPT", "Adapt", "reject", "Ask", "escalate"):
            write_utf8(self.note, NOTE.replace("**", "").replace("采纳", verdict).replace("高", "Medium"))
            self.check(strict=True)
        for weak in ("符合预期 `P1`", "`python3 measure.py`", "计划跑 100 次。",
                     "计划实测 100 次。", "预期 150 ms", "目标 200 ms"):
            with self.subTest(weak=weak):
                write_utf8(self.note, NOTE.replace("`python3 measure.py` 300 → 150 ms", weak))
                self.assertIn("观测", self.check())
                self.check(1, strict=True)
        write_utf8(
            self.note,
            NOTE.replace("`python3 measure.py` 300 → 150 ms", "目标 200 ms，实测 150 ms。"),
        )
        self.check(strict=True)

    def test_fenced_challenge_and_thresholds(self):
        self.healthy()
        note = NOTE.replace("`python3 measure.py` 300 → 150 ms", "实测耗时 < 200 ms，吞吐 > 20")
        note = note.replace("清空缓存复跑仍达标。", "```text\n冷启动 155 ms\n```")
        write_utf8(self.note, note)
        self.check(strict=True)
        write_utf8(self.note, note.replace("冷启动 155 ms", ""))
        self.assertIn("反证挑战", self.check(1))
        for challenge in ("准备运行反证测试。", "```text\n挑战未执行\n```"):
            with self.subTest(challenge=challenge):
                write_utf8(self.note, NOTE.replace("清空缓存复跑仍达标。", challenge))
                self.assertIn("反证挑战未完成", self.check(1))

    def test_sensitive_topics_and_paths(self):
        marker = "z" * 4
        for key in ("password", "secret", "token", "api_key", "apikey", "cookie",
                    "authorization", "access_key", "private_key", "密码", "密钥", "令牌", "凭证"):
            with self.subTest(key=key):
                out = self.cli("new-research", key + "：" + marker, expected=1)
                self.assertNotIn(marker, out)
        # 短凭据与引号带空格凭据同样拒绝进入主题
        for topic in ("password=ab", 'secret="a b c"', "认证Bearer " + "x" * 16):
            with self.subTest(topic=topic):
                out = self.cli("new-research", topic, expected=1)
                self.assertNotIn("x" * 16, out)
        self.assertFalse(self.docs.exists())
        self.healthy()
        safe_examples = (
            "强制改密、密码哈希、无明文 Token\n"
            "<!-- api_key=<示例值> -->\n"
            "测量命令：`TOKEN=$TOKEN API_KEY=${API_KEY} curl -H \"Authorization: Bearer ${TOKEN}\" https://example.com`\n"
            "脱敏示例：`Authorization: Bearer ***`、`Authorization: Bearer $TOKEN`、token=`$TOKEN`\n"
        )
        write_utf8(self.note, NOTE + safe_examples)
        self.check(strict=True)
        bad = self.note.rename(self.note.with_name("cookie=" + marker + ".md"))
        write_utf8(bad, NOTE + '密码：' + marker + '\n')
        for out in (self.check(1), self.cli("audit")):
            self.assertIn("凭据赋值", out)
            self.assertNotIn(marker, out)
        self.assertNotIn(marker, self.cli("init", "token=" + marker))
        self.assertNotIn(marker, self.cli("new-research", "测试", "secret=" + marker))

    def test_section_content_and_evidence_scope(self):
        self.healthy()
        for section in ("1. 命题与判据", "2. 最低成本实证记录", "3. 反证挑战", "4. 逐条评估与裁决依据"):
            prefix, body = NOTE.split("## " + section)
            _, sep, rest = body.partition("## ")
            for empty in ("### 子标题\n结果：", "未执行", "暂无", "- **结果：** 无"):
                with self.subTest(section=section, empty=empty):
                    write_utf8(self.note, prefix + "## " + section + "\n" + empty + "\n" + sep + rest)
                    self.check(1)
        write_utf8(
            self.note,
            NOTE.replace("预载", "目标 200 ms，预载")
                .replace("`python3 measure.py` 300 → 150 ms", "复测达标。")
                .replace("清空缓存", "实测 130 ms，清空缓存"),
        )
        self.assertIn("观测", self.check())
        self.check(1, strict=True)

    def test_evaluations(self):
        self.healthy()
        for old, new in (("| SG-GW-1 | 未触及 |", ""), ("未触及", "符合"),
                         ("G1：支持", "G1：符合"), ("G1：支持", "G1：不支持"),
                         ("（P1）支持离线交付。", "P1：客户支持工单。"),
                         ("（P1）支持离线交付。", "- P1：支持离线交付。\n- P1：违背离线交付。")):
            with self.subTest(new=new):
                write_utf8(self.note, NOTE.replace(old, new))
                self.assertIn("评估", self.check(1))
        for ident in ("P99", "G99", "SG-XX-9"):
            write_utf8(self.note, NOTE + f"| {ident} | 未知 |\n")
            self.assertIn("引用", self.check(1))
        # 行内命令含管道符、行内反引号分位数 P95 均不应误报
        write_utf8(
            self.note,
            NOTE.replace("（P1）支持离线交付。", "- P1：支持，`cmd | grep a`，延迟 `P95` 降低。")
                .replace("未触及", "未知"),
        )
        self.check(strict=True)
        write_utf8(self.note, NOTE.replace("（P1）支持", "| `P1` | 违背 |")
                                  .replace("未触及", "未知"))
        self.check(strict=True)

    def test_verdict_lists(self):
        self.healthy()
        for line in ("- **结论：** 拒绝", "* 结论：采纳", "    **结论：** 拒绝"):
            write_utf8(self.note, NOTE + line + "\n")
            self.check(1)
            write_utf8(self.note, NOTE.replace("**结论：** 采纳", line) + "```\n" + line + "\n```\n")
            self.check(strict=True)

    def test_titles_history_ids_and_guardrails(self):
        self.healthy()
        for path, old, new in ((self.p, "离线交付", "<原则名称>"), (self.g, "加载", "<目标名称>"),
                               (self.p, "变更记录", "变更记录\n| YYYY-MM-DD | 待补 |"),
                               (self.p, "P5", "P0"), (self.g, "G1", "G0"),
                               (self.g, "SG-GW-1", "SG-GW-0")):
            self.healthy()
            write_utf8(path, read_utf8(path).replace(old, new))
            self.check(1)
        self.healthy()
        for value in ("暂无", "空", "待补", "-", "—", "--", "N/A", "待定"):
            write_utf8(self.g, GOALS.replace("失败率保持 0%", value))
            self.check(1)
        write_utf8(self.p, principles().replace("P5", "P51") + "| 日期 YYYY-MM-DD | 修改 |\n|---|---|\n")
        write_utf8(self.g, GOALS.replace("G1", "G61").replace("失败率保持 0%", "暂无数据的请求比例保持 0%"))
        write_utf8(self.note, NOTE.replace("G1", "G61"))
        self.check(strict=True)

    def test_active_goal_count(self):
        self.healthy()
        extra = "".join(f"### G{i}：耗时\n" + METRIC for i in range(2, 7))
        write_utf8(self.g, GOALS.replace("## 子系统目标", extra + "## 子系统目标"))
        self.assertIn("活跃项目目标数", self.check())
        self.check(1, strict=True)
        write_utf8(self.g, GOALS + "## 已达成目标\n" + extra)
        self.check(strict=True)

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other)
            for rel in ("docs", "docs/research", "docs/PRINCIPLES.md", "docs/GOALS.md",
                        "docs/research/" + DAY + "-加载.md"):
                path = self.root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                target = outside / path.name if path.suffix else outside
                try:
                    path.symlink_to(target, target_is_directory=not bool(path.suffix))
                except OSError as exc:
                    if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
                        self.skipTest("Windows 当前账户无符号链接创建权限")
                    raise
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
        write_utf8(self.note, NOTE + body)
        self.check(strict=True)
        for bad in ("`G99`", "结论依据：待定", "TODO", "<补充内容>", "无"):
            write_utf8(self.note, NOTE + body + bad + "\n")
            self.check(1)

    def test_init_preserves_root_and_shared_ids(self):
        self.healthy()
        self.note.unlink()
        for path in (self.p, self.g):
            path.rename(self.root / path.name)
        self.assertIn("跳过", self.cli("init"))
        self.assertFalse(self.p.exists() or self.g.exists())
        self.check(strict=True)
        write_utf8(self.root / self.p.name, principles() + "### P77：错层级\n## G88：错文档\n")
        write_utf8(self.root / self.g.name, GOALS + "## SG-XX-2：错层级\n### G89：错章节\n")
        self.cli("new-research", "加载", "--date", DAY)
        hint = read_utf8(self.note).split("编号速查")[1].split("-->")[0]
        self.assertIn("P5、G1、SG-GW-1", hint)
        for bad in ("P77", "G88", "SG-XX-2", "G89"):
            self.assertNotIn(bad, hint)
        self.assertIn("项目目标数 1", self.cli("audit"))

    def test_redaction(self):
        self.healthy()
        values = [".".join(map(str, parts)) for parts in
                  ((10, 12, 34, 56), (192, 168, 1, 10), (172, 16, 1, 2), (172, 31, 1, 2))]
        values += ["Bearer " + "a" * 16, "中文Bearer " + "k" * 16,
                   "sk-" + "b" * 16, "ghp_" + "c" * 20,
                   "password=" + "d" * 8, "password=ab", 'secret="a b c"', 'secret="a\'b"',
                   "token=`abcd1234`", "密码：`abcd1234`", "Authorization: Bearer `short_tok`",
                   "secret: " + "e" * 8, "token=" + "f" * 8]
        for i, value in enumerate(values):
            path = (self.p, self.g, self.note)[i % 3]
            original = read_utf8(path)
            write_utf8(path, original + "\n<!-- " + value + " -->\n")
            out = self.check(1)
            self.assertNotIn(value, out)
            if len(value) >= 12:
                self.assertNotIn(value[-8:], out)
            self.assertIn(path.name, out)
            write_utf8(path, original)
        write_utf8(self.note, NOTE + "127.0.0.1 0.0.0.0\n")
        self.check(strict=True)


if __name__ == "__main__":
    unittest.main()
