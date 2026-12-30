"""验证安装脚本安全边界、参数一致性及离线打包完整性（仅在源码仓库运行）。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS = ("design-principles", "project-goals", "empirical-research")


def copy_repo_sandbox(dst: Path) -> Path:
    """复制最小可运行的仓库沙箱，避免污染真实仓库。"""
    dst.mkdir(parents=True, exist_ok=True)
    for rel in ("LICENSE", "README.md", "install.sh", "install.ps1"):
        shutil.copy2(REPO_ROOT / rel, dst / rel)
    (dst / "scripts").mkdir(parents=True)
    for rel in ("elemental_check.py", "test_elemental_check.py", "build_offline_bundle.py"):
        shutil.copy2(REPO_ROOT / "scripts" / rel, dst / "scripts" / rel)
    shutil.copytree(REPO_ROOT / "skills", dst / "skills")
    return dst


def find_powershell() -> str | None:
    if os.name == "nt":
        return shutil.which("powershell") or shutil.which("pwsh")
    return shutil.which("pwsh")


class PackagingAndInstallerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.sandbox = copy_repo_sandbox(self.tmp / "repo")

    def run_cmd(self, cmd: list[str], cwd: Path, env: dict[str, str] | None = None):
        full_env = dict(os.environ)
        full_env["PYTHONUTF8"] = "1"
        if env:
            full_env.update(env)
        return subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=full_env,
        )

    def test_bundle_includes_license_and_rejects_symlinks(self):
        res = self.run_cmd(
            [sys.executable, str(self.sandbox / "scripts" / "build_offline_bundle.py"), "--version", "test-v1"],
            cwd=self.sandbox,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        dist = self.sandbox / "dist"
        bundle = "elemental-skills-zh-offline-test-v1"
        expected_files = {
            "LICENSE",
            "README.md",
            "install.sh",
            "install.ps1",
            "scripts/elemental_check.py",
            "scripts/test_elemental_check.py",
            "skills/design-principles/SKILL.md",
            "skills/design-principles/templates/PRINCIPLES.md",
            "skills/project-goals/SKILL.md",
            "skills/project-goals/templates/GOALS.md",
            "skills/empirical-research/SKILL.md",
            "skills/empirical-research/templates/research-note.md",
        }
        with tarfile.open(dist / f"{bundle}.tar.gz", "r:gz") as tf:
            tgz_dir = self.tmp / "out-tgz"
            tf.extractall(tgz_dir)
        with zipfile.ZipFile(dist / f"{bundle}.zip", "r") as zf:
            zip_dir = self.tmp / "out-zip"
            zf.extractall(zip_dir)

        for root in (tgz_dir / bundle, zip_dir / bundle):
            manifest = (root / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines()
            listed = {}
            for line in manifest:
                digest, rel = line.split("  ", 1)
                listed[rel] = digest
                actual = hashlib.sha256((root / rel).read_bytes()).hexdigest()
                self.assertEqual(actual, digest, rel)
            self.assertTrue(expected_files.issubset(listed.keys()), expected_files - set(listed.keys()))

        # 源树中出现指向仓库外的符号链接时必须拒绝打包
        outside = self.tmp / "outside-secret.txt"
        outside.write_text("do-not-bundle", encoding="utf-8")
        link = self.sandbox / "skills" / "design-principles" / "leak.txt"
        try:
            link.symlink_to(outside)
        except OSError as exc:
            if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
                self.skipTest("Windows 当前账户无符号链接创建权限")
            raise
        res_bad = self.run_cmd(
            [sys.executable, str(self.sandbox / "scripts" / "build_offline_bundle.py"), "--version", "test-v2"],
            cwd=self.sandbox,
        )
        self.assertNotEqual(res_bad.returncode, 0, res_bad.stdout + res_bad.stderr)

    @unittest.skipIf(os.name == "nt", "Unix bash installer tests")
    def test_bash_installer_safety_and_semantics(self):
        fake_home = self.tmp / "home"
        fake_home.mkdir()
        env = {
            "HOME": str(fake_home),
            "DSH_HOME": str(fake_home / ".dsh"),
            "DSH_AGENTS_HOME": str(fake_home / ".agents"),
        }

        # P0-1: 在仓库根目录执行 dsh --with-checker --force 不能删掉自身脚本，也不应把技能装进当前目录
        checker_before = (self.sandbox / "scripts" / "elemental_check.py").read_bytes()
        res = self.run_cmd(["bash", "install.sh", "dsh", "--with-checker", "--force"], cwd=self.sandbox, env=env)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.sandbox / "scripts" / "elemental_check.py").read_bytes(), checker_before)
        self.assertTrue((fake_home / ".dsh" / "skills" / "design-principles" / "SKILL.md").is_file())
        self.assertFalse((self.sandbox / ".dsh").exists())

        # P0-1: --bundled-dir 指向自身 skills 目录时必须拒绝且不破坏源文件
        res = self.run_cmd(["bash", "install.sh", "--bundled-dir", "./skills", "--force"], cwd=self.sandbox, env=env)
        self.assertNotEqual(res.returncode, 0)
        for skill in SKILLS:
            self.assertTrue((self.sandbox / "skills" / skill / "SKILL.md").is_file())

        # P0-2: 项目内父级符号链接指向项目外时必须拒绝，且项目外内容不受影响
        outside = self.tmp / "outside-target"
        (outside / "design-principles").mkdir(parents=True)
        sentinel = outside / "design-principles" / "keep.txt"
        sentinel.write_text("precious", encoding="utf-8")
        proj_esc = self.tmp / "proj-escape"
        (proj_esc / ".dsh").mkdir(parents=True)
        (proj_esc / ".dsh" / "skills").symlink_to(outside)
        res = self.run_cmd(
            ["bash", "install.sh", "dsh", "--project", str(proj_esc), "--force"],
            cwd=self.sandbox,
            env=env,
        )
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "precious")

        # P1-11: 参数语义统一
        # 1) 仅传 --project 默认装到 .dsh/skills
        proj_default = self.tmp / "proj-default"
        res = self.run_cmd(["bash", "install.sh", "--project", str(proj_default)], cwd=self.sandbox, env=env)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((proj_default / ".dsh" / "skills" / "design-principles" / "SKILL.md").is_file())
        self.assertFalse((proj_default / ".agents").exists())

        # 2) gemini 与 codex 项目级统一映射到 .agents/skills
        for target in ("gemini", "codex"):
            proj_t = self.tmp / f"proj-{target}"
            res = self.run_cmd(["bash", "install.sh", target, "--project", str(proj_t)], cwd=self.sandbox, env=env)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertTrue((proj_t / ".agents" / "skills" / "design-principles" / "SKILL.md").is_file())
            self.assertFalse((proj_t / f".{target}").exists())

        # 3) all --project 去重（.dsh / .agents / .claude，不生成 .codex/.gemini，也不触发同目录备份）
        proj_all = self.tmp / "proj-all"
        res = self.run_cmd(["bash", "install.sh", "all", "--project", str(proj_all)], cwd=self.sandbox, env=env)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotIn("已备份", res.stdout)
        for sub in (".dsh/skills", ".agents/skills", ".claude/skills"):
            self.assertTrue((proj_all / sub / "design-principles" / "SKILL.md").is_file())
        self.assertFalse((proj_all / ".codex").exists())

        # 4) 拒绝空路径、纯空白路径、显式目标 + --bundled-dir 冲突及循环符号链接
        loop_a = self.tmp / "loop-a"
        loop_b = self.tmp / "loop-b"
        loop_a.symlink_to(loop_b)
        loop_b.symlink_to(loop_a)
        for bad_args in (
            ["bash", "install.sh", "--project", ""],
            ["bash", "install.sh", "--project", "   "],
            ["bash", "install.sh", "--bundled-dir", ""],
            ["bash", "install.sh", "claude", "--bundled-dir", str(self.tmp / "b1")],
            ["bash", "install.sh", "--project", str(loop_a)],
        ):
            res = self.run_cmd(bad_args, cwd=self.sandbox, env=env)
            self.assertNotEqual(res.returncode, 0, bad_args)

        # 循环链接必须在统一预检阶段失败，不能先写入 all 中排在前面的目标
        loop_home = self.tmp / "loop-home"
        loop_home.mkdir()
        (loop_home / ".codex").symlink_to(".codex")
        loop_env = {
            "HOME": str(loop_home),
            "DSH_HOME": str(loop_home / ".dsh"),
            "DSH_AGENTS_HOME": str(loop_home / ".agents"),
        }
        res = self.run_cmd(["bash", "install.sh", "all"], cwd=self.sandbox, env=loop_env)
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("循环符号链接", res.stdout + res.stderr)
        for rel in (".dsh", ".agents", ".claude", ".gemini"):
            self.assertFalse((loop_home / rel).exists(), rel)

    def test_powershell_installer_safety_and_semantics(self):
        ps = find_powershell()
        if not ps:
            self.skipTest("当前环境未安装 PowerShell")

        fake_home = self.tmp / "ps-home"
        fake_home.mkdir()
        env = {
            "HOME": str(fake_home),
            "USERPROFILE": str(fake_home),
            "DSH_HOME": str(fake_home / ".dsh"),
            "DSH_AGENTS_HOME": str(fake_home / ".agents"),
        }

        def run_ps(*args: str):
            cmd = [ps, "-NoProfile"]
            if os.name == "nt":
                cmd += ["-ExecutionPolicy", "Bypass"]
            cmd += ["-File", str(self.sandbox / "install.ps1"), *args]
            return self.run_cmd(cmd, cwd=self.sandbox, env=env)

        # P0-1: 仓库根目录运行 -Target dsh -WithChecker -Force 不删除自身脚本，技能装到 DSH_HOME
        checker_before = (self.sandbox / "scripts" / "elemental_check.py").read_bytes()
        res = run_ps("-Target", "dsh", "-WithChecker", "-Force")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.sandbox / "scripts" / "elemental_check.py").read_bytes(), checker_before)
        self.assertTrue((fake_home / ".dsh" / "skills" / "design-principles" / "SKILL.md").is_file())
        self.assertFalse((self.sandbox / ".dsh").exists())

        # P0-1: -BundledDir 指向 ./skills 必须拒绝
        res = run_ps("-BundledDir", "./skills", "-Force")
        self.assertNotEqual(res.returncode, 0)
        for skill in SKILLS:
            self.assertTrue((self.sandbox / "skills" / skill / "SKILL.md").is_file())

        # P1-11: 仅传 -ProjectDir 默认 .dsh/skills；gemini/codex -> .agents/skills；冲突参数报错
        proj_default = self.tmp / "ps-proj-default"
        res = run_ps("-ProjectDir", str(proj_default))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((proj_default / ".dsh" / "skills" / "design-principles" / "SKILL.md").is_file())

        proj_gemini = self.tmp / "ps-proj-gemini"
        res = run_ps("-Target", "gemini", "-ProjectDir", str(proj_gemini))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((proj_gemini / ".agents" / "skills" / "design-principles" / "SKILL.md").is_file())
        self.assertFalse((proj_gemini / ".gemini").exists())

        res = run_ps("-Target", "claude", "-BundledDir", str(self.tmp / "ps-b"))
        self.assertNotEqual(res.returncode, 0)

        res = run_ps("-ProjectDir", "")
        self.assertNotEqual(res.returncode, 0)

        # P0-2: 符号链接/Junction 逃逸拦截（有权限时验证）
        outside = self.tmp / "ps-outside"
        (outside / "design-principles").mkdir(parents=True)
        sentinel = outside / "design-principles" / "keep.txt"
        sentinel.write_text("precious", encoding="utf-8")
        proj_esc = self.tmp / "ps-proj-escape"
        (proj_esc / ".dsh").mkdir(parents=True)
        try:
            (proj_esc / ".dsh" / "skills").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
                return
            raise
        res = run_ps("-Target", "dsh", "-ProjectDir", str(proj_esc), "-Force")
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "precious")


if __name__ == "__main__":
    unittest.main()
