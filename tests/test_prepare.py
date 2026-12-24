#!/usr/bin/env python3
"""End-to-end tests for .uup/tools/prepare.py.

Run from the repository root (or anywhere):  python -m unittest discover -s tests -v
All tests operate on temporary directories via UUP_ROOT; the real work tree is untouched.
The real uupdump sample test is skipped automatically when the sample zip is absent.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_ZIP = Path(os.environ.get("UUP_SAMPLE_ZIP", r"E:\downloads\26340.10280_amd64_zh-cn_professional_653a665f_convert.zip"))
GOOD_NAME = "26340.10280_amd64_zh-cn_professional_aaaaaaaa_convert.zip"
GOOD_NAME_2 = "26340.10280_amd64_zh-cn_professional_bbbbbbbb_convert.zip"
EXPECTED_NAME = "Windows11_26H2_26340.10280"
EXPECTED_MESSAGE = "chore(uup): 上传 Windows 11 26H2 26340.10280（2026年12月更新）"

BASE_FILES = {
    "ConvertConfig.ini": b"[convert-UUP]\r\nAutoStart=1\r\nAddUpdates=1\r\nCleanup=0\r\nSkipISO=0\r\nAutoExit=0\r\n",
    "CustomAppsList.txt": b"Microsoft.WindowsStore_8wekyb3d8bbwe!App\r\n",
    "uup_download_windows.cmd": b"@echo off\r\nrem synthetic fixture for tests\r\n",
    "files/converter_windows": b"fixture converter placeholder\r\n",
    "files/get_aria2.ps1": b"# fixture placeholder\r\n",
    "readme.unix.md": b"fixture readme\r\n",
}


class PrepareTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="uup-test-")
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        self.out = base / "github_output.txt"

        ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
        shutil.copytree(REPO_ROOT / ".uup", self.root / ".uup", ignore=ignore)
        shutil.copytree(REPO_ROOT / ".github", self.root / ".github", ignore=ignore)
        shutil.copy2(REPO_ROOT / ".gitignore", self.root / ".gitignore")

    def make_zip(self, name: str, prefix: str = "", omit=(), overrides=None, extras=None) -> Path:
        files = dict(BASE_FILES)
        files.update(overrides or {})
        if prefix and not prefix.endswith("/"):
            prefix += "/"
        zip_path = self.root / name
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, data in files.items():
                if rel in omit:
                    continue
                zf.writestr(prefix + rel, data)
            for rel, data in (extras or {}).items():
                zf.writestr(prefix + rel, data)
        return zip_path

    def run_prepare(self, event: str = "push"):
        if self.out.exists():
            self.out.unlink()
        env = os.environ.copy()
        env.update(
            {
                "UUP_ROOT": str(self.root),
                "GITHUB_OUTPUT": str(self.out),
                "EVENT_NAME": event,
                "PYTHONUTF8": "1",
                "PYTHONIOENCODING": "utf-8",
            }
        )
        proc = subprocess.run(
            [sys.executable, str(self.root / ".uup" / "tools" / "prepare.py")],
            cwd=str(self.root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        outputs = {}
        if self.out.exists():
            for line in self.out.read_text(encoding="utf-8").splitlines():
                key, sep, value = line.partition("=")
                if sep:
                    outputs[key] = value
        return proc, outputs

    def assert_not_written(self) -> None:
        self.assertFalse((self.root / "ConvertConfig.ini").exists())
        self.assertFalse((self.root / ".uup" / "state.json").exists())

    def test_real_sample_flattens_with_expected_metadata(self) -> None:
        if not SAMPLE_ZIP.is_file():
            self.skipTest(f"sample zip not found: {SAMPLE_ZIP}")
        original = SAMPLE_ZIP.read_bytes()
        uploaded = self.root / SAMPLE_ZIP.name
        uploaded.write_bytes(original)

        proc, outputs = self.run_prepare()
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)

        self.assertFalse(uploaded.exists(), "source zip should be consumed")
        for rel in BASE_FILES:
            self.assertTrue((self.root / rel).is_file(), rel)
            self.assertNotIn(SAMPLE_ZIP.name, rel)
        self.assertFalse((self.root / SAMPLE_ZIP.stem).exists())

        self.assertEqual(outputs["mode"], "upload")
        self.assertEqual(outputs["build"], "26340.10280")
        self.assertEqual(outputs["build_name"], EXPECTED_NAME)
        self.assertEqual(outputs["tag"], EXPECTED_NAME)
        self.assertEqual(outputs["title"], "Windows 11 26H2 26340.10280")
        self.assertEqual(outputs["year_month"], "2026-12")
        self.assertEqual(outputs["year_month_cn"], "2026年12月")
        self.assertEqual(outputs["release_date"], "2026-12-16")
        self.assertEqual(outputs["channel"], "Experimental")
        self.assertEqual(outputs["windows"], "Windows11")
        self.assertEqual(outputs["release"], "26H2")
        self.assertEqual(outputs["source_zip"], SAMPLE_ZIP.name)
        self.assertEqual(outputs["commit_message"], EXPECTED_MESSAGE)

        state = json.loads((self.root / ".uup" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["name"], EXPECTED_NAME)
        self.assertEqual(state["commitMessage"], EXPECTED_MESSAGE)
        self.assertEqual(state["sourceZipSha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(state["prefixStripped"], "")
        with zipfile.ZipFile(SAMPLE_ZIP) as zf:
            expected_members = sorted(i.filename for i in zf.infolist() if not i.is_dir())
        self.assertEqual(state["managedFiles"], expected_members)
        self.assertIn("files/get_aria2.ps1", state["managedFiles"])
        if os.name != "nt":
            self.assertTrue(os.access(self.root / "uup_download_linux.sh", os.X_OK))

    def test_root_archive_second_upload_replaces_previous_and_keeps_user_files(self) -> None:
        user_file = self.root / "my-notes.txt"
        user_file.write_bytes(b"mine\r\n")

        first = self.make_zip(
            GOOD_NAME,
            overrides={"readme.unix.md": b"old readme\r\n"},
            extras={"oldonly/note.txt": b"old extra\r\n", "files/custom.extra": b"old\r\n"},
        )
        proc, outputs = self.run_prepare()
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(outputs["mode"], "upload")
        self.assertEqual(outputs["commit_message"], EXPECTED_MESSAGE)
        self.assertFalse(first.exists())
        self.assertEqual((self.root / "readme.unix.md").read_bytes(), b"old readme\r\n")
        self.assertTrue((self.root / "oldonly" / "note.txt").is_file())
        state = json.loads((self.root / ".uup" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["prefixStripped"], "")
        self.assertIn("oldonly/note.txt", state["managedFiles"])
        self.assertEqual(user_file.read_bytes(), b"mine\r\n")

        second = self.make_zip(
            GOOD_NAME_2,
            prefix="26340.10280_package/",
            overrides={"readme.unix.md": b"new readme\r\n"},
            extras={"newonly/new.txt": b"new\r\n"},
        )
        proc, outputs = self.run_prepare()
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(outputs["mode"], "upload")
        self.assertEqual(outputs["commit_message"], EXPECTED_MESSAGE)
        self.assertFalse(second.exists())
        self.assertEqual((self.root / "readme.unix.md").read_bytes(), b"new readme\r\n")
        self.assertFalse((self.root / "oldonly").exists(), "obsolete managed directory should be pruned")
        self.assertFalse((self.root / "files" / "custom.extra").exists())
        self.assertTrue((self.root / "newonly" / "new.txt").is_file())
        self.assertEqual(user_file.read_bytes(), b"mine\r\n")
        self.assertFalse((self.root / "26340.10280_package").exists(), "wrapper directory should be stripped")

        state = json.loads((self.root / ".uup" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["prefixStripped"], "26340.10280_package")
        self.assertEqual(state["sourceZip"], GOOD_NAME_2)
        self.assertNotIn("oldonly/note.txt", state["managedFiles"])
        self.assertNotIn("files/custom.extra", state["managedFiles"])
        self.assertIn("newonly/new.txt", state["managedFiles"])

    def test_unregistered_build_is_rejected_without_guessing(self) -> None:
        zip_path = self.make_zip("26100.1000_amd64_zh-cn_professional_aaaaaaaa_convert.zip")
        proc, outputs = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("未在 .uup/builds.json 找到构建 26100.1000", proc.stdout)
        self.assertIn(".uup/builds.json", proc.stdout)
        self.assertTrue(zip_path.is_file())
        self.assert_not_written()
        self.assertEqual(outputs, {})

    def test_invalid_archive_name_is_rejected_with_hint(self) -> None:
        zip_path = self.root / "bad_convert.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            for rel, data in BASE_FILES.items():
                zf.writestr(rel, data)
        proc, _ = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("不符合 uupdump 规范", proc.stdout)
        self.assertIn("26340.10280_amd64_zh-cn_professional_653a665f_convert.zip", proc.stdout)
        self.assertTrue(zip_path.is_file())
        self.assert_not_written()

    def test_generic_zip_name_is_reported_instead_of_ignored(self) -> None:
        zip_path = self.root / "uupdump.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            for rel, data in BASE_FILES.items():
                zf.writestr(rel, data)
        proc, _ = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("文件名不符合 uupdump 规范", proc.stdout)
        self.assertIn("uupdump.zip", proc.stdout)
        self.assertIn("_convert.zip", proc.stdout)
        self.assertTrue(zip_path.is_file())
        self.assert_not_written()

    def test_missing_required_file_is_rejected_with_paths(self) -> None:
        zip_path = self.make_zip(GOOD_NAME, omit=("files/get_aria2.ps1",))
        proc, _ = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("缺少必要文件", proc.stdout)
        self.assertIn("files/get_aria2.ps1", proc.stdout)
        self.assertTrue(zip_path.is_file())
        self.assert_not_written()

    def test_more_than_one_wrapper_level_is_rejected(self) -> None:
        zip_path = self.make_zip(GOOD_NAME, prefix="outer/inner/")
        proc, _ = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("缺少必要文件", proc.stdout)
        self.assertIn("uup_download_windows.cmd", proc.stdout)
        self.assertTrue(zip_path.is_file())
        self.assert_not_written()

    def test_zip_slip_entry_is_rejected(self) -> None:
        zip_path = self.make_zip(GOOD_NAME, extras={"../evil.txt": b"nope"})
        proc, _ = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("不安全路径", proc.stdout)
        self.assertTrue(zip_path.is_file())
        self.assertFalse((self.root.parent / "evil.txt").exists())
        self.assert_not_written()

    def test_skip_iso_config_is_rejected(self) -> None:
        zip_path = self.make_zip(
            GOOD_NAME,
            overrides={"ConvertConfig.ini": b"[convert-UUP]\r\nAutoStart=1\r\nSkipISO=1\r\n"},
        )
        proc, _ = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("SkipISO=1", proc.stdout)
        self.assertTrue(zip_path.is_file())
        self.assert_not_written()

    def test_multiple_uploads_are_rejected(self) -> None:
        first = self.make_zip(GOOD_NAME)
        second = self.make_zip(GOOD_NAME_2)
        proc, _ = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("同时存在多个", proc.stdout)
        self.assertTrue(first.is_file())
        self.assertTrue(second.is_file())
        self.assert_not_written()

    def test_collision_with_user_owned_file_is_rejected_untouched(self) -> None:
        user_config = self.root / "ConvertConfig.ini"
        user_config.write_bytes(b"my own config\r\n")
        zip_path = self.make_zip(GOOD_NAME)
        proc, _ = self.run_prepare()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("非本流程管理", proc.stdout)
        self.assertEqual(user_config.read_bytes(), b"my own config\r\n")
        self.assertTrue(zip_path.is_file())
        self.assertFalse((self.root / ".uup" / "state.json").exists())

    def test_rebuild_noop_and_missing_flattened_file(self) -> None:
        zip_path = self.make_zip(GOOD_NAME)
        proc, outputs = self.run_prepare()
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(outputs["mode"], "upload")

        proc, outputs = self.run_prepare("push")
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(outputs, {"mode": "noop", "commit_message": ""})

        proc, outputs = self.run_prepare("workflow_dispatch")
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(outputs["mode"], "rebuild")
        self.assertEqual(outputs["commit_message"], "")
        self.assertEqual(outputs["build_name"], EXPECTED_NAME)
        self.assertEqual(outputs["tag"], EXPECTED_NAME)
        self.assertEqual(outputs["year_month_cn"], "2026年12月")
        self.assertTrue((self.root / "files" / "get_aria2.ps1").is_file())
        self.assertFalse(zip_path.exists())

        (self.root / "files" / "converter_windows").unlink()
        proc, _ = self.run_prepare("workflow_dispatch")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("不完整", proc.stdout)
        self.assertIn("files/converter_windows", proc.stdout)

    def test_gitignore_keeps_upload_and_metadata_but_ignores_artifacts(self) -> None:
        if shutil.which("git") is None:
            self.skipTest("git not available")
        subprocess.run(["git", "init", "-q"], cwd=str(self.root), check=True, capture_output=True)

        def ignored(path: str) -> bool:
            proc = subprocess.run(
                ["git", "check-ignore", "-q", "--", path],
                cwd=str(self.root),
                capture_output=True,
            )
            return proc.returncode == 0

        for path in (
            SAMPLE_ZIP.name,
            GOOD_NAME,
            "ConvertConfig.ini",
            "files/converter_windows",
            ".uup/builds.json",
            ".uup/state.json",
            ".github/workflows/uup-windows.yml",
        ):
            self.assertFalse(ignored(path), f"must be committed: {path}")
        for path in (
            "release-assets/Windows11_26H2_26340.10280.7z.001",
            ".release-stage/Windows.iso",
            "UUPs/aria2_download.log",
            "build.log",
            "aria2_download.log",
            "foo.iso",
            "foo.7z",
        ):
            self.assertTrue(ignored(path), f"must stay out of git: {path}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
