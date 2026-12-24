#!/usr/bin/env python3
"""Ingest a uupdump *_convert.zip into a version directory at the repository root.

Design goals:
- One archive at the repo root per run, validated before anything is modified.
- Put the configuration in one predictable folder, for example
  Windows11_26H2_26340.10280/. A single wrapper directory inside the zip is
  stripped; the configuration's own files/ subdirectory is preserved.
- Track generated files in .uup/state.json so the next upload replaces the
  previous build cleanly without touching workflow files or docs.
- Refuse to guess product/release names: the build must be registered in
  .uup/builds.json with its Windows product, marketing release and release date.

Only Python's standard library is required (runs on ubuntu-latest).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(os.environ.get("UUP_ROOT") or Path(__file__).resolve().parents[2]).resolve()
STATE_REL = ".uup/state.json"
BUILDS_REL = ".uup/builds.json"
STATE_PATH = ROOT / STATE_REL
BUILDS_PATH = ROOT / BUILDS_REL
STATE_LAYOUT = "version-directory"

# Files that must exist inside each generated version directory. These are the files the generated
# Windows download script needs to fetch the converter and the UUP set.
REQUIRED_FILES = (
    "ConvertConfig.ini",
    "CustomAppsList.txt",
    "uup_download_windows.cmd",
    "files/converter_windows",
    "files/get_aria2.ps1",
)

# Top-level repository entries owned by the automation, docs or zip handling.
PROTECTED_TOP = {
    ".git",
    ".github",
    ".uup",
    ".gitignore",
    "readme.md",
    "license",
    "release-assets",
    ".release-stage",
    "uups",
}

ZIP_NAME_RE = re.compile(
    r"^(?P<build>\d{5}\.\d+)"
    r"_(?P<arch>amd64|arm64|x64|x86)"
    r"_(?P<lang>[a-z]{2}-[a-z]{2}(?:-[a-z0-9]+)?)"
    r"_(?P<edition>[A-Za-z0-9._-]+)"
    r"_(?P<id>[0-9a-f]{8})"
    r"_convert\.zip$"
)
WINDOWS_RE = re.compile(r"^Windows(?:10|11)$")
RELEASE_RE = re.compile(r"^\d{2}H[12]$")
BUILD_NAME_RE = re.compile(r"^Windows(?:10|11)_\d{2}H[12]_\d{5}\.\d+$")
RESERVED_WINDOWS_NAMES = {"CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"}
MAX_ENTRIES = 2000
MAX_TOTAL_UNCOMPRESSED = 200 * 1024 * 1024
MAX_SINGLE_UNCOMPRESSED = 100 * 1024 * 1024


class UupError(Exception):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def emit_outputs(values: dict[str, str]) -> None:
    lines = []
    for key, value in values.items():
        value = "" if value is None else str(value)
        if "\n" in value or "\r" in value:
            raise UupError(f"output {key} contains a newline")
        lines.append(f"{key}={value}")
    text = "\n".join(lines) + "\n"
    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)


def info(message: str) -> None:
    print(f"[uup] {message}", flush=True)


def is_safe_relative(value: str) -> bool:
    if not isinstance(value, str) or not value or "\\" in value:
        return False
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        return False
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    if re.search(r'[<>:"|?*\x00-\x1f]', value):
        return False
    for part in parts:
        if part.endswith((".", " ")):
            return False
        if part.split(".")[0].upper() in RESERVED_WINDOWS_NAMES:
            return False
    return True


def is_protected(rel: str) -> bool:
    parts = rel.split("/")
    top = parts[0].casefold()
    if top in PROTECTED_TOP:
        return True
    # Any *_convert.zip at the root (including the current upload) is off limits.
    if len(parts) == 1 and top.endswith("_convert.zip"):
        return True
    return False


def load_mapping(zip_name: str) -> dict:
    match = ZIP_NAME_RE.fullmatch(zip_name)
    if not match:
        raise UupError(
            f"压缩包文件名不符合 uupdump 规范：{zip_name}\n"
            "期望格式：<内部版本号>_<架构>_<语言>_<版本>_<8位ID>_convert.zip\n"
            "例如：26340.10280_amd64_zh-cn_professional_653a665f_convert.zip"
        )
    source = match.groupdict()
    build = source["build"]

    try:
        document = json.loads(BUILDS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise UupError(f"缺少命名映射文件 {BUILDS_REL}") from exc
    except json.JSONDecodeError as exc:
        raise UupError(f"{BUILDS_REL} 不是合法 JSON：{exc}") from exc

    builds = document.get("builds") if isinstance(document, dict) else None
    meta = builds.get(build) if isinstance(builds, dict) else None
    if not isinstance(meta, dict):
        example = (
            '        "' + build + '": {\n'
            '          "windows": "Windows11",\n'
            '          "release": "26H2",\n'
            '          "channel": "Experimental",\n'
            '          "releaseDate": "YYYY-MM-DD"\n'
            "        }"
        )
        raise UupError(
            f"未在 {BUILDS_REL} 找到构建 {build} 的命名映射。\n"
            "不会猜测 Windows 代数和版本号；请先在 .uup/builds.json 的 builds 下补充，例如：\n"
            + example
            + "\n补充并提交后，根目录的压缩包仍在，工作流会再次自动处理它。"
        )

    windows = str(meta.get("windows", "")).strip()
    release = str(meta.get("release", "")).strip()
    release_date_text = str(meta.get("releaseDate", "")).strip()
    channel = str(meta.get("channel", "")).strip()

    if not WINDOWS_RE.fullmatch(windows):
        raise UupError(f"{BUILDS_REL} 中 {build}.windows 必须是 Windows10 或 Windows11，当前为 {windows!r}")
    if not RELEASE_RE.fullmatch(release):
        raise UupError(f"{BUILDS_REL} 中 {build}.release 必须形如 24H2 / 25H2 / 26H2，当前为 {release!r}")
    try:
        release_date = dt.date.fromisoformat(release_date_text)
    except ValueError as exc:
        raise UupError(f"{BUILDS_REL} 中 {build}.releaseDate 必须是 YYYY-MM-DD，当前为 {release_date_text!r}") from exc

    name = f"{windows}_{release}_{build}"
    if not BUILD_NAME_RE.fullmatch(name):
        raise UupError(f"生成的版本名称不符合规范：{name}")
    title = str(meta.get("title") or "").strip() or f"{windows.replace('Windows', 'Windows ')} {release} {build}"
    year_month = release_date.strftime("%Y-%m")
    year_month_cn = f"{release_date.year}年{release_date.month}月"
    commit_message = f"chore(uup): 上传 {title}（{year_month_cn}更新）"
    return {
        "build": build,
        "arch": source["arch"],
        "lang": source["lang"],
        "edition": source["edition"],
        "id": source["id"],
        "windows": windows,
        "release": release,
        "channel": channel,
        "name": name,
        "tag": name,
        "title": title,
        "releaseDate": release_date.isoformat(),
        "yearMonth": year_month,
        "yearMonthCn": year_month_cn,
        "commitMessage": commit_message,
    }


def read_zip_files(zip_path: Path) -> tuple[dict[str, tuple[bytes, int]], str]:
    """Read and validate every file entry before touching the work tree."""
    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise UupError(f"无法打开压缩包 {zip_path.name}：{exc}") from exc

    raw: dict[str, tuple[bytes, int]] = {}
    seen: set[str] = set()
    total = 0
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise UupError(f"压缩包条目过多（{len(infos)} > {MAX_ENTRIES}），拒绝处理")
        for entry in infos:
            name = entry.filename
            if entry.is_dir() or name.endswith("/"):
                continue
            if "\\" in name:
                raise UupError(f"压缩包包含反斜杠路径（无法安全规范化）：{name!r}")
            parts = name.split("/")
            if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or any(p in ("", ".", "..") for p in parts):
                raise UupError(f"压缩包包含不安全路径：{name!r}")
            mode = (entry.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise UupError(f"压缩包包含符号链接，拒绝处理：{name!r}")
            if entry.flag_bits & 0x1:
                raise UupError(f"压缩包包含加密条目，拒绝处理：{name!r}")
            if parts[0] == "__MACOSX" or parts[-1] == ".DS_Store":
                continue
            if entry.file_size > MAX_SINGLE_UNCOMPRESSED:
                raise UupError(f"压缩包内单个文件过大（{entry.file_size} 字节）：{name}")
            total += entry.file_size
            if total > MAX_TOTAL_UNCOMPRESSED:
                raise UupError(f"压缩包解压后总大小超过 {MAX_TOTAL_UNCOMPRESSED} 字节限制")
            folded = name.casefold()
            if folded in seen:
                raise UupError(f"压缩包包含仅大小写不同的重复路径：{name!r}")
            seen.add(folded)
            try:
                data = archive.read(entry)
            except Exception as exc:  # CRC errors, unsupported compression, etc.
                raise UupError(f"读取压缩包条目失败 {name}：{exc}") from exc
            if len(data) != entry.file_size:
                raise UupError(f"压缩包条目大小不一致：{name}")
            unix_mode = (entry.external_attr >> 16) & 0o777
            raw[name] = (data, unix_mode)

    if not raw:
        raise UupError("压缩包内没有任何文件")

    # Already flat at the archive root?
    prefix = ""
    if not all(required in raw for required in REQUIRED_FILES):
        tops = {name.split("/", 1)[0] for name in raw}
        if len(tops) == 1:
            top = next(iter(tops))
            if all("/" in name for name in raw):
                stripped = {name.split("/", 1)[1]: value for name, value in raw.items()}
                if all(required in stripped for required in REQUIRED_FILES):
                    prefix = top + "/"
                    raw = stripped

    missing = [required for required in REQUIRED_FILES if required not in raw]
    if missing:
        raise UupError(
            "压缩包缺少必要文件或目录层级过深："
            + ", ".join(missing)
            + "。支持 zip 根目录直接包含配置，或仅有单层包装目录（会自动去掉该层）；"
            "更深层级请重新打包，使 uup_download_windows.cmd、ConvertConfig.ini、CustomAppsList.txt 和 files/ 位于同一层。"
        )

    for rel in raw:
        if not is_safe_relative(rel):
                raise UupError(f"压缩包内路径不适合在 Windows 仓库使用：{rel!r}")
        if is_protected(rel):
                raise UupError(f"压缩包包含受保护的配置路径：{rel!r}")

    try:
        config_text = raw["ConvertConfig.ini"][0].decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UupError("ConvertConfig.ini 不是可识别的 UTF-8/ASCII 文本") from exc
    skip_iso = re.search(r"(?im)^\s*SkipISO\s*=\s*(\d+)", config_text)
    if skip_iso and skip_iso.group(1).strip() == "1":
        raise UupError("ConvertConfig.ini 中 SkipISO=1 会导致不生成 ISO；请改为 0 后重新上传")

    return raw, prefix


def load_state() -> dict | None:
    if not STATE_PATH.exists():
        return None
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise UupError(f"{STATE_REL} 损坏，无法读取当前构建：{exc}") from exc
    if not isinstance(state, dict):
        raise UupError(f"{STATE_REL} 必须是 JSON 对象")
    return state


def managed_targets(state: dict) -> tuple[Path, list[str]]:
    """Return the base directory and the paths listed in state, relative to that base."""
    managed = state.get("managedFiles")
    if not isinstance(managed, list) or not all(isinstance(item, str) for item in managed):
        raise UupError(f"{STATE_REL} 中 managedFiles 必须是字符串数组")
    layout = state.get("layout")
    if layout is None:
        # Upgrade compatibility: versions created before the directory layout used ROOT.
        for rel in managed:
            if not is_safe_relative(rel) or is_protected(rel):
                raise UupError(f"{STATE_REL} 中的旧受管路径不安全或受保护：{rel!r}")
        return ROOT, managed
    if layout != STATE_LAYOUT:
        raise UupError(f"{STATE_REL} 使用了不支持的目录布局：{layout!r}")
    name = state.get("name")
    if not isinstance(name, str) or not BUILD_NAME_RE.fullmatch(name) or state.get("directory") != name:
        raise UupError(f"{STATE_REL} 的版本目录名称不符合规范：{state.get('directory')!r}")
    for rel in managed:
        if not is_safe_relative(rel):
            raise UupError(f"{STATE_REL} 中的受管路径不安全：{rel!r}")
    return ROOT / name, managed


def prune_empty_parents(path: Path) -> None:
    parent = path.parent
    while parent != ROOT and ROOT in parent.parents:
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def remove_managed(base: Path, managed: list[str]) -> None:
    """Remove only recorded files and directories made empty by that removal."""
    for rel in managed:
        target = base / rel
        if target.is_symlink() or target.is_file():
            target.unlink()
            # For a version directory, base itself is also removed when empty.
            prune_empty_parents(target)


def write_files(base: Path, raw: dict[str, tuple[bytes, int]]) -> None:
    base.mkdir(parents=True, exist_ok=True)
    for rel, (data, unix_mode) in sorted(raw.items()):
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        executable = bool(unix_mode & 0o111) or rel.endswith(".sh")
        target.chmod(0o755 if executable else 0o644)


def ingest(zip_path: Path) -> dict:
    meta = load_mapping(zip_path.name)
    raw, prefix = read_zip_files(zip_path)
    old_state = load_state()
    old_base: Path | None = None
    old_managed: list[str] = []
    old_targets: set[Path] = set()
    if old_state is not None:
        old_base, old_managed = managed_targets(old_state)
        old_targets = {(old_base / rel).relative_to(ROOT) for rel in old_managed}

    build_base = ROOT / meta["name"]
    if build_base.is_symlink() or (build_base.exists() and not build_base.is_dir()):
        raise UupError(f"版本目录路径不是普通目录，无法写入：{meta['name']}/")

    # Validate every destination before changing any existing configuration.
    for rel in raw:
        target = build_base / rel
        shown = target.relative_to(ROOT).as_posix()
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise UupError(f"目标路径不是普通文件，无法覆盖：{shown}")
        if target.exists() and (target.relative_to(ROOT) not in old_targets):
            raise UupError(
                f"压缩包中的 {shown} 会覆盖仓库中非本流程管理的已有文件。"
                "已中止且未改动任何文件；请移走/重命名该文件，或确认后删除它再重试。"
            )
        parent = target.parent
        while parent != build_base:
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                raise UupError(f"目标父路径不是普通目录，无法写入：{parent.relative_to(ROOT).as_posix()}")
            parent = parent.parent

    zip_bytes = zip_path.read_bytes()
    zip_sha = sha256_bytes(zip_bytes)

    # Replace only the previous build files recorded in state; unrelated user files stay.
    if old_state is not None and old_base is not None:
        remove_managed(old_base, old_managed)
    write_files(build_base, raw)

    # Consume the upload: the bot commit contains configuration and state, not the archive.
    if not zip_path.exists():
        raise UupError(f"内部错误：压缩包在处理过程中消失：{zip_path.name}")
    zip_path.unlink()

    state = {
        "layout": STATE_LAYOUT,
        "directory": meta["name"],
        "build": meta["build"],
        "name": meta["name"],
        "tag": meta["tag"],
        "title": meta["title"],
        "windows": meta["windows"],
        "release": meta["release"],
        "channel": meta["channel"],
        "releaseDate": meta["releaseDate"],
        "yearMonth": meta["yearMonth"],
        "yearMonthCn": meta["yearMonthCn"],
        "commitMessage": meta["commitMessage"],
        "sourceZip": zip_path.name,
        "sourceZipSha256": zip_sha,
        "source": {
            "arch": meta["arch"],
            "lang": meta["lang"],
            "edition": meta["edition"],
            "id": meta["id"],
        },
        "prefixStripped": prefix.rstrip("/") if prefix else "",
        "managedFiles": sorted(raw.keys()),
    }
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    info(f"已从 {zip_path.name} 解压 {len(raw)} 个文件到 {meta['name']}/（去掉压缩包包装层：{prefix or '无'}）")
    info(f"版本目录：{meta['name']}/；提交信息：{meta['commitMessage']}")
    return {**meta, "sourceZip": zip_path.name, "mode": "upload"}


def migrate_legacy_layout() -> dict:
    """One-time migration of the old flat configuration into its named folder."""
    state = load_state()
    if state is None or state.get("layout") == STATE_LAYOUT:
        raise UupError("没有需要迁移的旧布局状态")
    old_base, old_managed = managed_targets(state)
    if old_base != ROOT or not old_managed:
        raise UupError(f"{STATE_REL} 没有可迁移的旧布局文件")
    name = state.get("name")
    if not isinstance(name, str) or not BUILD_NAME_RE.fullmatch(name):
        raise UupError(f"{STATE_REL} 中的版本名称不符合规范：{name!r}")
    missing = [rel for rel in old_managed if (ROOT / rel).is_symlink() or not (ROOT / rel).is_file()]
    if missing:
        raise UupError("旧版根目录配置不完整，缺少：" + ", ".join(missing) + "。未迁移；请重新上传 *_convert.zip。")
    required_missing = [rel for rel in REQUIRED_FILES if rel not in old_managed]
    if required_missing:
        raise UupError("旧版根目录配置缺少必要文件：" + ", ".join(required_missing) + "。未迁移；请重新上传 *_convert.zip。")
    new_base = ROOT / name
    if new_base.is_symlink() or new_base.exists():
        raise UupError(f"迁移目标 {name}/ 已存在，为保护其中内容已中止。请先移走该目录再重试。")

    copied: list[Path] = []
    try:
        for rel in sorted(old_managed):
            source = ROOT / rel
            target = new_base / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
            target.chmod(os.stat(source).st_mode & 0o777)
            copied.append(target)
    except OSError as exc:
        for target in copied:
            if target.is_file():
                target.unlink()
        if new_base.exists() and not new_base.is_symlink():
            for directory in sorted((p for p in new_base.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
                try: directory.rmdir()
                except OSError: pass
            try: new_base.rmdir()
            except OSError: pass
        raise UupError(f"迁移到 {name}/ 失败，旧配置未删除：{exc}") from exc

    migrated = {**state, "layout": STATE_LAYOUT, "directory": name, "managedFiles": sorted(old_managed)}
    try:
        STATE_PATH.write_text(json.dumps(migrated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise UupError(f"迁移副本已写入 {name}/，但更新状态失败；请勿重复构建，检查磁盘后重试：{exc}") from exc
    remove_managed(ROOT, old_managed)
    message = f"chore(uup): 将 {name} 配置整理到版本目录"
    info(f"已将 {len(old_managed)} 个旧版根目录文件迁移到 {name}/，提交信息：{message}")
    return {**migrated, "mode": "migrate", "commitMessage": message}


def load_state_for_rebuild() -> dict:
    state = load_state()
    if state is None:
        raise UupError("没有已解压的构建可用：缺少 .uup/state.json。请先上传 *_convert.zip。")
    base, managed = managed_targets(state)
    if not managed:
        raise UupError(f"{STATE_REL} 没有记录受管文件")
    missing = [rel for rel in managed if (base / rel).is_symlink() or not (base / rel).is_file()]
    if missing:
        raise UupError("已解压的配置不完整，缺少：" + ", ".join(f"{base.name}/{rel}" for rel in missing) + "。请重新上传 *_convert.zip。")
    required_missing = [rel for rel in REQUIRED_FILES if not (base / rel).is_file()]
    if required_missing:
        raise UupError("配置目录缺少必要文件：" + ", ".join(f"{base.name}/{rel}" for rel in required_missing))
    for key in ("build", "name", "tag", "title", "windows", "release", "releaseDate", "yearMonth", "yearMonthCn", "sourceZip"):
        if not state.get(key):
            raise UupError(f"{STATE_REL} 缺少字段 {key}")
    if not BUILD_NAME_RE.fullmatch(state["name"]):
        raise UupError(f"{STATE_REL} 中的版本名称不符合规范：{state['name']}")
    info(f"使用版本目录 {state['name']}/ 中的配置重建")
    return {**state, "mode": "rebuild", "commitMessage": ""}


def main() -> int:
    try:
        # 根目录的任何 zip 都是上传候选：名字不对也要给出明确提示，而不是静默忽略。
        root_zips = sorted(path for path in ROOT.glob("*.zip") if path.is_file())
        zips = [path for path in root_zips if path.name.endswith("_convert.zip")]
        event = os.environ.get("EVENT_NAME", "")
        if root_zips:
            if len(root_zips) > 1:
                names = ", ".join(path.name for path in root_zips)
                raise UupError(f"仓库根目录同时存在多个 zip：{names}。请只保留一个要处理的 uupdump 配置压缩包（*_convert.zip）。")
            if not zips:
                raise UupError(
                    f"根目录压缩包文件名不符合 uupdump 规范：{root_zips[0].name}\n"
                    "期望格式：<内部版本号>_<架构>_<语言>_<版本>_<8位ID>_convert.zip\n"
                    "例如：26340.10280_amd64_zh-cn_professional_653a665f_convert.zip。"
                    "请使用 uupdump.net 下载时的原始文件名重新上传。"
                )
            result = ingest(zips[0])
        else:
            state = load_state()
            if state is not None and state.get("layout") != STATE_LAYOUT:
                result = migrate_legacy_layout()
            elif event == "workflow_dispatch":
                result = load_state_for_rebuild()
            else:
                info("根目录没有 *_convert.zip，无需处理。")
                emit_outputs({"mode": "noop", "commit_message": ""})
                return 0

        emit_outputs(
            {
                "mode": result["mode"],
                "commit_message": result["commitMessage"],
                "build": result["build"],
                "build_name": result["name"],
                "title": result["title"],
                "tag": result["tag"],
                "year_month": result["yearMonth"],
                "year_month_cn": result["yearMonthCn"],
                "release_date": result["releaseDate"],
                "channel": result.get("channel", ""),
                "source_zip": result["sourceZip"],
                "windows": result["windows"],
                "release": result["release"],
            }
        )
        return 0
    except UupError as exc:
        message = str(exc).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error title=UUP 配置处理失败::{message}", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
