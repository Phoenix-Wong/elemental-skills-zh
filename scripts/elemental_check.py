#!/usr/bin/env python3
"""离线生成、校验和审计项目原则、目标及研究笔记。"""

import argparse
from collections import Counter
from datetime import date
from pathlib import Path
import re
import sys


PRINCIPLES = """# 设计原则

## P1：<原则名称>
规则：当<选项甲>与<选项乙>冲突时选<选项甲>，因为<证据>
取舍：<承担的代价>
反例：<拒绝的合理方案>

## P2：<原则名称>
规则：当<选项甲>与<选项乙>冲突时选<选项甲>，因为<证据>
取舍：<承担的代价>
反例：<拒绝的合理方案>

## P3：<原则名称>
规则：当<选项甲>与<选项乙>冲突时选<选项甲>，因为<证据>
取舍：<承担的代价>
反例：<拒绝的合理方案>

## P4：<原则名称>
规则：当<选项甲>与<选项乙>冲突时选<选项甲>，因为<证据>
取舍：<承担的代价>
反例：<拒绝的合理方案>

## P5：<原则名称>
规则：当<选项甲>与<选项乙>冲突时选<选项甲>，因为<证据>
取舍：<承担的代价>
反例：<拒绝的合理方案>

## 变更记录

<日期、证据、批准的修改>
"""

GOALS = """# 项目目标

## 项目级目标

### G1：<目标名称>
指标：<对象、单位与方向>
基线：<实测读数>
基线日期：<YYYY-MM-DD>
目标：<阈值与里程碑或常态标准>
护栏：<不可恶化指标与阈值>
测量方式：<精确命令或查询>

## 子系统目标

### SG-GW-1：<目标名称>
关联项目目标：G1
指标：<对象、单位与方向>
基线：<实测读数>
基线日期：<YYYY-MM-DD>
目标：<阈值与里程碑或常态标准>
护栏：<不可恶化指标与阈值>
测量方式：<精确命令或查询>

## 已达成目标
"""

NOTE = """# <主题>

**结论：** <唯一裁决>
**置信度：** <等级>
**日期：** <YYYY-MM-DD>
**关联编号：** <实际编号或无>
**反转条件：** <可观测条件和改判方向>

## 1. 命题与判据

<命题、证伪阈值、依据出处、预算及预留的一次挑战>

## 2. 最低成本实证记录

<提交号、命令、输入、观测值与独立推断>

## 3. 反证挑战

<最强反例、实际测试、读数及对初判的影响>

## 4. 逐条评估与裁决依据

<逐条编号、评价、证据与裁决理由>
"""


VERDICTS = {"采纳": "采纳", "调整": "调整", "拒绝": "拒绝", "升级人工": "升级人工",
            "adopt": "采纳", "adapt": "调整", "reject": "拒绝",
            "ask": "升级人工", "escalate": "升级人工"}
SECTIONS = ("1. 命题与判据", "2. 最低成本实证记录", "3. 反证挑战", "4. 逐条评估与裁决依据")
SERIAL = r"[1-9][0-9]*"
PRINCIPLE = "P" + SERIAL
GOAL = rf"(?:G|SG-[A-Z0-9]+-){SERIAL}"
IDENT = rf"(?:{PRINCIPLE}|{GOAL})"
REF = re.compile(rf"(?<![A-Za-z0-9_-]){IDENT}(?![A-Za-z0-9_-])")
EMPTY = re.compile(r"无|none|n/a|暂无|空|待定|待补|待填|待完善|[-—]+|todo|tbd", re.I)
TEMPLATE = re.compile(r"<[a-zA-Z\u3400-\u9fff][a-zA-Z\u3400-\u9fff_ /、-]*>|"
                      r"YYYY-MM-DD|(?<![a-z])(?:todo|tbd)(?![a-z])", re.I)
INLINE = re.compile(r"(`+)(.+?)\1")
PRIVATE = re.compile(r"(?<![\d.])(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)"
                     r"\.\d{1,3}\.\d{1,3}(?!\d)")
MASK = re.compile(r"<[^>]+>|\$\{[^}]+\}|\*+")
CREDENTIALS = {
    "Bearer": re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.I),
    "sk 密钥": re.compile(r"sk-[\w-]{16,}"),
    "GitHub 凭据": re.compile(r"ghp_\w{20,}"),
    "凭据赋值": re.compile(
        r"""(?<![a-z])(?:password|secret|token|api_?key|cookie|authorization|access_key|private_key|"""
        r"""密码|密钥|令牌|凭证)["'`*]*\s*[:=：]\s*["'`*]*([^\s"'`,;，；]{4,})""", re.I),
}


def sensitive(text):
    for name, pattern in CREDENTIALS.items():
        for match in pattern.finditer(text):
            if not match.groups() or not (MASK.fullmatch(match[1]) or EMPTY.fullmatch(match[1])):
                yield name
                break
    if any(max(map(int, m[0].split("."))) <= 255 for m in PRIVATE.finditer(text)):
        yield "私有 IPv4"


def display(path):
    return "[路径已脱敏]" if any(sensitive(str(path))) else str(path)


def placeholder(value):
    value = value.strip(" \t*`。.")
    return not value or EMPTY.fullmatch(value) or TEMPLATE.search(value)


def prose_placeholder(line):
    # 代码中的常量和注释不参与自然语言占位检查。
    clean = INLINE.sub("代码", line)
    if TEMPLATE.search(clean):
        return True
    for cell in clean.strip().strip("|").split("|"):
        value = re.split(r"[:：]", cell)[-1].strip(" \t*。.")
        if EMPTY.fullmatch(value) and not re.fullmatch(r"[-—]+", value):
            return True
    return False


def parse_date(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError
    return date.fromisoformat(value)


def locate(root, name):
    preferred = root / "docs" / name
    return preferred if preferred.exists() else root / name


def records(text, code_lines=None):
    """保留原始行号，注释和围栏代码不参与标题及字段识别。"""
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = None
            elif code_lines is not None:
                code_lines.add(number)
                yield number, "    " + line
        elif marker:
            fence = marker[1]
        else:
            yield number, line.rstrip()


def blocks(lines, level):
    start, title, body = 1, "", []
    for number, line in lines:
        if re.match(r"^#{1,%d}\s+" % level, line):
            yield start, title, body
            start, title, body = number, line, []
        else:
            body.append((number, line))
    yield start, title, body


def entries(text, name, issue=None):
    """统一识别两种权威文档的条目，速查只消费合法层级、章节和编号。"""
    principles = name == "PRINCIPLES.md"
    level = 2 if principles else 3
    prefix = "#" * level + " "
    pattern = re.compile(rf"({PRINCIPLE if principles else GOAL})\s*[:：]\s*(\S.*)")
    section = ""
    for n, title, body in blocks(records(text), level):
        if title.startswith("# "):
            section = ""
        if title.startswith("## "):
            section = title[3:]
        if not title.startswith(prefix):
            continue
        if principles and section == "变更记录":
            yield n, None, section, body
            continue
        match = pattern.fullmatch(title[len(prefix):])
        if not match:
            if issue:
                issue(n, "原则标题格式" if principles else "目标标题格式")
            continue
        ident, label = match.groups()
        if not principles and section not in (
                "已达成目标", "子系统目标" if ident.startswith("SG-") else "项目级目标"):
            if issue:
                issue(n, "目标所在章节错误")
            continue
        if issue and placeholder(label):
            issue(n, "条目名称占位")
        yield n, ident, section, body


def split_ids(value):
    return re.split(r"[,，、\s]+", value.strip())


def unlist(line):
    return re.sub(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?", "", line)


def table_header(body, index):
    return (index + 1 < len(body) and "|" in body[index][1]
            and re.fullmatch(r"[\s|:-]+", body[index + 1][1]))


def substantive(line):
    value = unlist(line).strip(" *|")
    if re.match(r"^#{1,6}\s", value) or not re.search(r"\w", value):
        return False
    value = re.sub(r"^[^:：|]+[:：]", "", value).strip(" *`。.")
    if INLINE.search(line) and value:
        return True
    return bool(value and not placeholder(value) and value not in ("未执行", "未测试", "未验证"))


def observation(line):
    if not substantive(line):
        return False
    if re.search(r"\d.*(?:→|->|=>).*\d|"
                 r"(?:实测|观测|样本|耗时|读数|结果|数据|[a-zA-Z]\w*\s*[:=]).*\d|"
                 r"\d\s*(?:ms|秒|次|条|%|毫秒|个)", line):
        return True
    return any(not re.fullmatch(IDENT, code) and re.search(r"[a-zA-Z]", code)
               for _, code in INLINE.findall(line))


def evaluations(line, defined):
    """状态只归给同一条目中的编号，防止相邻行或相邻条目借用状态。"""
    line = unlist(line).replace("`", "").replace("*", "")
    if line.startswith("#"):
        return
    table = "|" in line
    if table:
        cells = line.strip("| ").split("|")
        for ref in REF.findall(cells[0]):
            yield ref, any(cell.strip() in ("支持", "违背", "未触及", "未知")
                           for cell in cells[1:])
        return
    matches = list(REF.finditer(line))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(line)
        detail = line[match.end():end].lstrip(" ）)]】:-：—，、")
        if (match[0] not in defined and match[0] in ("P50", "P90", "P95", "P99", "P999")
                and re.search(r"延迟|耗时|分位", line)):
            continue
        yield match[0], bool(re.search(r"(?<!不)(?<!未)(?:支持|违背|未触及|未知)", detail))


class Report:
    def __init__(self, root, today):
        self.root = root
        self.today = today
        self.ids = set()
        self.errors = self.warnings = self.stale = self.notes = 0
        self.verdicts = Counter()
        self.refs = Counter()
        self.parents = []

    def issue(self, line, rule, warning=False):
        if warning:
            self.warnings += 1
        else:
            self.errors += 1
        print(f"{display(self.path)}:{line} {'警告' if warning else '错误'} {rule}")

    def read(self, path):
        self.path = path
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            self.issue(1, "文件缺失或无法读取")
            return ""
        # 脱敏先于解析，注释与代码示例同样扫描。诊断只使用固定规则名。
        for number, line in enumerate(text.splitlines(), 1):
            for name in sensitive(line):
                self.issue(number, name)
        return text

    def fields(self, body, start, names):
        result = {}
        for number, line in body:
            match = re.match(r"^(?:\*\*)?([^*：:]+?)(?:\*\*)?\s*[:：](?:\*\*)?\s*(.*)$", line)
            if not match or match[1] not in names:
                continue
            key, value = match.groups()
            if key in result:
                self.issue(number, key + "重复")
            result[key] = (number, value.strip())
        for key in names:
            number, value = result.setdefault(key, (start, ""))
            if placeholder(value) and not (key == "关联编号" and value == "无"):
                self.issue(number, key + "缺失或占位")
        return result

    def register(self, number, ident):
        if ident in self.ids:
            self.issue(number, "编号重复")
        self.ids.add(ident)

    def count(self, prefix):
        return sum(key.startswith(prefix) for key in self.ids)

    def principles(self):
        text = self.read(locate(self.root, "PRINCIPLES.md"))
        history = False
        for n, ident, _, body in entries(text, "PRINCIPLES.md", self.issue):
            if not ident:
                history = True
                for i, (line, value) in enumerate(body):
                    if table_header(body, i):
                        continue
                    if prose_placeholder(value):
                        self.issue(line, "变更记录占位")
                continue
            self.register(n, ident)
            self.fields(body, n, ("规则", "取舍", "反例"))
        if not 5 <= self.count("P") <= 9:
            self.issue(1, "原则数量超出 5–9", True)
        if not history:
            self.issue(1, "缺少变更记录", True)

    def goals(self):
        active = set()
        text = self.read(locate(self.root, "GOALS.md"))
        for n, ident, section, body in entries(text, "GOALS.md", self.issue):
            self.register(n, ident)
            sub = ident.startswith("SG-")
            if not sub and section == "项目级目标":
                active.add(ident)
            keys = ["指标", "基线", "基线日期", "目标", "护栏", "测量方式"]
            if sub:
                keys.append("关联项目目标")
            fields = self.fields(body, n, keys)
            if sub:
                self.parents.append(fields["关联项目目标"])
            line, value = fields["基线"]
            if re.search(r"估算|估计|预估|待测|未测|推测|约为|^约\s*\d|estimate", value, re.I):
                self.issue(line, "基线未经实测")
            line, value = fields["基线日期"]
            try:
                age = (self.today - parse_date(value)).days
            except ValueError:
                self.issue(line, "基线日期无效")
                continue
            if age < 0:
                self.issue(line, "未来日期", True)
            elif age > 90 and section != "已达成目标":
                self.stale += 1
                self.issue(line, "过期基线", True)
        if not self.count("G"):
            self.issue(1, "缺少项目级目标")
        if len(active) > 5:
            self.issue(1, "活跃项目目标数超过 5", True)
        for line, value in self.parents:
            if any(not ref.startswith("G") or ref not in self.ids for ref in split_ids(value)):
                self.issue(line, "关联项目目标不存在")

    def note(self, path):
        text = self.read(path)
        self.notes += 1
        code = set()
        lines = list(records(text, code))
        first = next((n for n, line in lines if line.startswith("## ")), len(text.splitlines()) + 1)
        prose = [(n, unlist(line)) for n, line in lines if n not in code]
        meta = self.fields([(n, line) for n, line in prose if n < first], 1,
                           ("结论", "置信度", "日期", "关联编号", "反转条件"))
        n, value = meta["结论"]
        verdict = VERDICTS.get(value.lower())
        if not verdict:
            self.issue(n, "结论无效")
        elif sum(bool(re.match(r"^(?:\*\*)?结论(?:\*\*)?\s*[:：]", line))
                 for _, line in prose) != 1:
            self.issue(n, "结论不唯一")
        else:
            self.verdicts[verdict] += 1
        n, value = meta["置信度"]
        if value.lower() not in ("高", "中", "低", "high", "medium", "low"):
            self.issue(n, "置信度无效")
        n, value = meta["日期"]
        try:
            parse_date(value)
        except ValueError:
            self.issue(n, "日期无效")

        n, value = meta["关联编号"]
        refs = {} if value == "无" else dict.fromkeys(split_ids(value), n)
        required = set(refs)
        assessed = set()
        seen = set()
        evidence = False
        for number, title, body in blocks(lines, 2):
            section = title[3:] if title.startswith("## ") else ""
            seen.add(section)
            content = [(i, line) for j, (i, line) in enumerate(body)
                       if i in code or not table_header(body, j)]
            if section in SECTIONS[1:] and not any(
                    line.strip() if i in code else substantive(line) for i, line in content):
                self.issue(number, section + "为空或占位")
            if section == SECTIONS[1]:
                evidence |= any(bool(line.strip()) if i in code else observation(line)
                                for i, line in content)
            if section == SECTIONS[3]:
                for i, line in body:
                    if i not in code:
                        for ref, rated in evaluations(line, self.ids):
                            refs.setdefault(ref, i)
                            if rated:
                                assessed.add(ref)
        for section in SECTIONS:
            if section not in seen:
                self.issue(1, "缺少章节 " + section)
        if required - assessed:
            self.issue(n, "关联编号缺少逐条评估状态")
        for number, line in prose:
            if number < first:
                continue
            if prose_placeholder(line):
                self.issue(number, "正文占位符")
            for _, item in INLINE.findall(line):
                if re.fullmatch(IDENT, item):
                    refs.setdefault(item, number)
        for ref, line in refs.items():
            if ref not in self.ids:
                self.issue(line, "引用编号不存在")
            else:
                self.refs[ref] += 1
        if not evidence:
            self.issue(first, "缺少实测观测痕迹", True)

    def run(self):
        self.principles()
        self.goals()
        for path in sorted((self.root / "docs/research").glob("*.md")):
            self.note(path)

    def audit(self):
        print(f"原则数 {self.count('P')}  项目目标数 {self.count('G')}  "
              f"子系统目标数 {self.count('SG-')}  过期基线数 {self.stale}")
        print("研究笔记总数", self.notes, " ".join(
            f"{key} {self.verdicts[key]}" for key in dict.fromkeys(VERDICTS.values())))
        print("引用频次（按笔记去重）", " ".join(
            f"{ref}×{count}" for ref, count in self.refs.most_common(15)) or "无")


def validate_paths(root, paths):
    """先校验所有待写路径的每一级，再允许创建目录或写入文件。"""
    base = root.resolve()
    for path in paths:
        current = root
        for part in path.relative_to(root).parts:
            current /= part
            try:
                current.resolve().relative_to(base)
            except (ValueError, RuntimeError, OSError):
                sys.exit("写入路径越界或链接无效")


def init(root, force):
    docs = root / "docs"
    research = docs / "research"
    files = [(docs / "PRINCIPLES.md", PRINCIPLES), (docs / "GOALS.md", GOALS)]
    validate_paths(root, [research] + [path for path, _ in files])
    research.mkdir(parents=True, exist_ok=True)
    for path, template in files:
        existing = locate(root, path.name)
        if not force and existing.exists():
            print("已存在，跳过", display(existing))
            continue
        with path.open("w" if force else "x", encoding="utf-8") as stream:
            stream.write(template)
        print("生成", display(path))


def new_research(root, topic, day):
    topic = " ".join(topic.split())
    if any(sensitive(topic)):
        sys.exit("主题含疑似敏感信息，已拒绝创建")
    slug = re.sub(r"[\W_]+", "-", topic.lower()).strip("-")[:60].rstrip("-") or "research"
    path = root / "docs/research" / f"{day}-{slug}.md"
    validate_paths(root, [path])
    ids = []
    for name in ("PRINCIPLES.md", "GOALS.md"):
        source = locate(root, name)
        if source.is_file():
            text = source.read_text(encoding="utf-8-sig")
            ids.extend(ident for _, ident, _, _ in entries(text, name) if ident)
    hint = "<!-- 编号速查 " + ("、".join(dict.fromkeys(ids)) or "无") + " -->"
    note = NOTE.replace("<YYYY-MM-DD>", str(day)).replace("<主题>", topic)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(note.replace("## 1.", hint + "\n\n## 1.", 1))
    print("生成", display(path))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "参数无效，请使用 --help 查看用法\n")


def main():
    parser = Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "new-research", "check", "audit"):
        sub = commands.add_parser(name)
        if name == "init":
            sub.add_argument("--force", action="store_true")
        elif name == "new-research":
            sub.add_argument("topic")
            sub.add_argument("--date", type=parse_date, default=date.today())
        else:
            sub.add_argument("--as-of", type=parse_date, default=date.today())
            if name == "check":
                sub.add_argument("--strict", action="store_true")
        sub.add_argument("dir", type=Path, nargs="?", default=Path("."))
    args = parser.parse_args()
    if args.command == "init":
        init(args.dir, args.force)
    elif args.command == "new-research":
        new_research(args.dir, args.topic, args.date)
    else:
        report = Report(args.dir, args.as_of)
        report.run()
        if args.command == "audit":
            report.audit()
        print(f"错误 {report.errors}  警告 {report.warnings}")
        if args.command == "check" and (report.errors or (args.strict and report.warnings)):
            return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except FileExistsError:
        sys.exit("目标已存在，未覆盖")
    except (OSError, UnicodeError, RuntimeError):
        sys.exit("文件读写失败，请检查目录、权限及编码")

