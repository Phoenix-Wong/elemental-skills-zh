#!/usr/bin/env python3
"""Build air-gapped offline bundles (.tar.gz + .zip + .sha256) from this workspace."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import stat
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_NAMES = ("design-principles", "project-goals", "empirical-research")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def assert_safe_repo_file(path: Path) -> Path:
    root_resolved = ROOT.resolve()
    try:
        rel = path.relative_to(ROOT)
    except ValueError as exc:
        raise ValueError(f"Source path outside repository root: {path}") from exc
    cur = ROOT
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Refusing symlink in source tree: {cur}")
    if not path.is_file():
        raise FileNotFoundError(f"Missing required source file: {path}")
    try:
        path.resolve().relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"Resolved source path escapes repository root: {path}") from exc
    return path


def assert_safe_repo_dir(path: Path) -> Path:
    root_resolved = ROOT.resolve()
    try:
        rel = path.relative_to(ROOT)
    except ValueError as exc:
        raise ValueError(f"Source directory outside repository root: {path}") from exc
    cur = ROOT
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Refusing symlink in source tree: {cur}")
    if not path.is_dir():
        raise FileNotFoundError(f"Missing required source directory: {path}")
    try:
        path.resolve().relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"Resolved source directory escapes repository root: {path}") from exc
    for child in sorted(path.rglob("*")):
        if child.is_symlink():
            raise ValueError(f"Refusing symlink inside source directory: {child}")
        try:
            child.resolve().relative_to(root_resolved)
        except ValueError as exc:
            raise ValueError(f"Resolved source entry escapes repository root: {child}") from exc
    return path


def copy_lf(src: Path, dst: Path, mode: int) -> None:
    assert_safe_repo_file(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    raw = src.read_bytes().replace(b"\r\n", b"\n")
    dst.write_bytes(raw)
    dst.chmod(mode)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build offline bundles for elemental-skills-zh.")
    parser.add_argument("--version", default="v1.0.0", help="Release version tag (default: v1.0.0)")
    args = parser.parse_args()

    bundle_name = f"elemental-skills-zh-offline-{args.version}"
    dist_dir = ROOT / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="elemental-skills-stage-") as tmp:
        stage = Path(tmp) / bundle_name
        stage.mkdir(parents=True)

        # 1. Copy 3 skills (refusing symlinks and paths outside ROOT)
        for skill in SKILL_NAMES:
            src_dir = assert_safe_repo_dir(ROOT / "skills" / skill)
            assert_safe_repo_file(src_dir / "SKILL.md")
            dst_dir = stage / "skills" / skill
            shutil.copytree(
                src_dir,
                dst_dir,
                symlinks=False,
                ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "*.pyc", "._*"),
            )

        # 2. Copy checker & unit tests
        copy_lf(ROOT / "scripts" / "elemental_check.py", stage / "scripts" / "elemental_check.py", 0o755)
        copy_lf(ROOT / "scripts" / "test_elemental_check.py", stage / "scripts" / "test_elemental_check.py", 0o644)

        # 3. Copy installers, README & LICENSE
        copy_lf(ROOT / "install.sh", stage / "install.sh", 0o755)
        copy_lf(ROOT / "install.ps1", stage / "install.ps1", 0o644)
        copy_lf(ROOT / "README.md", stage / "README.md", 0o644)
        copy_lf(ROOT / "LICENSE", stage / "LICENSE", 0o644)

        # 4. Generate MANIFEST.sha256
        rel_files = sorted(
            p.relative_to(stage)
            for p in stage.rglob("*")
            if p.is_file() and p.name != "MANIFEST.sha256"
        )
        manifest_lines = [f"{sha256_file(stage / rel)}  {rel.as_posix()}" for rel in rel_files]
        write_text_lf(stage / "MANIFEST.sha256", "\n".join(manifest_lines) + "\n")

        # 5. Deterministic tar.gz
        tgz_path = dist_dir / f"{bundle_name}.tar.gz"
        with tarfile.open(tgz_path, "w:gz", format=tarfile.PAX_FORMAT) as tf:
            for p in sorted(stage.rglob("*")):
                rel = Path(bundle_name) / p.relative_to(stage)
                info = tf.gettarinfo(str(p), arcname=rel.as_posix())
                info.uid = 0
                info.gid = 0
                info.uname = "root"
                info.gname = "root"
                if p.is_file():
                    with p.open("rb") as f:
                        tf.addfile(info, f)
                else:
                    tf.addfile(info)

        # 6. Deterministic zip
        zip_path = dist_dir / f"{bundle_name}.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(stage.rglob("*")):
                if not p.is_file():
                    continue
                rel = (Path(bundle_name) / p.relative_to(stage)).as_posix()
                zi = zipfile.ZipInfo(rel)
                mode = p.stat().st_mode & 0o777
                zi.external_attr = (stat.S_IFREG | mode) << 16
                zf.writestr(zi, p.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)

        # 7. Sibling .sha256 files
        for archive in (tgz_path, zip_path):
            digest = sha256_file(archive)
            write_text_lf(archive.with_name(archive.name + ".sha256"), f"{digest}  {archive.name}\n")
            print(f"{archive.name}: {archive.stat().st_size} bytes, sha256={digest}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
