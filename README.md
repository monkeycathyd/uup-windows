# uup-windows

在 GitHub Actions 中把 uupdump.net 的配置压缩包转成 Windows ISO，并把**可直接下载的 GitHub Release 资产**留在本仓库。

- 工作流：[`.github/workflows/uup-windows.yml`](.github/workflows/uup-windows.yml)（一个通用工作流，不为每个版本复制一份）
- 解压与元数据：[`.uup/tools/prepare.py`](.uup/tools/prepare.py)、[`.uup/builds.json`](.uup/builds.json)
- 回归测试：[`tests/test_prepare.py`](tests/test_prepare.py)

## 日常使用：只需上传 ZIP

从 [uupdump.net](https://uupdump.net/) 下载 `*_convert.zip`，将它上传到**仓库根目录的 `main` 分支**。

### 网页上传（推荐）

1. 打开 [Add file → Upload files](https://github.com/monkeycathyd/uup-windows/upload/main)。
2. 把原始 ZIP 拖到页面，保留原文件名，例如 `26340.10280_amd64_zh-cn_professional_653a665f_convert.zip`。
3. 提交到 `main`。网页手填的 commit message 不会决定版本信息，自动化会读取自己的映射。

### 用 Git 推送

```bash
git clone https://github.com/monkeycathyd/uup-windows.git
cd uup-windows
# 将 uupdump 下载的原始 ZIP 复制到当前目录
git add -- 26340.10280_amd64_zh-cn_professional_653a665f_convert.zip
git commit -m "upload uup configuration"
git push origin main
```

不要重命名 ZIP，不需要先建版本目录，也不需要手动解压。一次只放一个根目录 ZIP；请勿把压缩包放进子目录。`main` 上直接推送即可，工作流仅监听 `main`。

## 上传后发生什么

```text
main 根目录新增 *_convert.zip
        │
        ▼
Actions · prepare（ubuntu-latest，Python 3.11，仅标准库）
  校验文件名、ZIP 安全性、必需文件、构建登记表、SkipISO
  解压每个条目到 Windows11_26H2_26340.10280/（自动去掉多余的单层包装目录）
  删除旧构建的受管配置，保留非受管文件；删除已消费的源 ZIP
  写入 .uup/state.json，由 github-actions[bot] 自动提交并推送 main
        │  prepare 输出该提交的 SHA
        ▼
Actions · build（windows-latest，读取同一提交）
  进入版本目录，临时设置本次转换 AutoStart=1 / AutoExit=1
  调用原始 uup_download_windows.cmd 下载并转换
  递归收集非空 ISO、计算校验和、7-Zip 压缩为约 1900 MiB 分卷
  创建/更新 GitHub Release（tag 即版本目录名）并上传资产与构建日志 artifact
```

平铺的是**压缩包里的配置内容**：它们全部放进根目录下唯一的版本文件夹，例如

```text
uup-windows/
├── .github/workflows/uup-windows.yml
├── .uup/
│   ├── builds.json                 # 构建 → 产品/大版本/官方日期
│   ├── state.json                  # 当前构建、来源 ZIP、SHA256、受管文件清单
│   └── tools/prepare.py
├── tests/test_prepare.py
├── README.md
└── Windows11_26H2_26340.10280/     # 由上传自动生成并提交
    ├── ConvertConfig.ini
    ├── CustomAppsList.txt
    ├── uup_download_windows.cmd
    ├── uup_download_linux.sh
    ├── uup_download_macos.sh
    ├── readme.unix.md
    └── files/
        ├── converter_windows
        ├── get_aria2.ps1
        └── …
```

版本文件夹与 Release tag、压缩包主名、Release 资产前缀保持一致。下载的原始 ZIP 不留在 Git 历史中；`state.json` 记录其文件名与 SHA256。

## 版本命名与提交描述

已确认格式为 `Windows<几>_<大版本>_<内部版本>`。**不猜测**新构建属于哪个 Windows 代际或发布版本：在 [`.uup/builds.json`](.uup/builds.json) 登记后才会生成。

```json
{
  "builds": {
    "26340.10280": {
      "windows": "Windows11",
      "release": "26H2",
      "channel": "Experimental",
      "releaseDate": "2026-12-16"
    }
  }
}
```

名称为 `{windows}_{release}_{build}`。本示例 ZIP 的规范化版本目录是 **`Windows11_26H2_26340.10280/`**，Release tag 同名；提交描述模板为：

```text
chore(uup): 上传 Windows 11 26H2 26340.10280（2026年12月更新）
```

年份月份取自映射里的官方 `releaseDate`（2026-12-16 → **2026年12月**），不是上传时间；同时写入 Release 标题、说明与 `state.json`。原始 ZIP 名中的架构/语言/版本/ID 也保存在 `state.json.source`。

**新构建**：先查官方发布信息，在 `builds` 下补充该 build，再提交映射和 ZIP。缺少映射时 prepare 报错并保留 ZIP；补充映射的提交也会触发工作流重新处理。

## 边界情况与故障处理

| 情况 | 行为 |
| --- | --- |
| ZIP 根目录只有一层包装目录 | 自动去掉该层，保留内部的 `files/`，全部写入版本目录 |
| 根目录不是配置，或有两层及以上包装 | 报 `缺少必要文件或目录层级过深` 并列出缺失项；源 ZIP 保留，未改动既有配置。重新打包，使 `ConvertConfig.ini`、`CustomAppsList.txt`、`uup_download_windows.cmd` 和 `files/` 位于 ZIP 同一层后上传 |
| 文件名不符、未登记、缺必需文件、无文件、损坏/加密/符号链接、危险路径、路径冲突 | 校验在写入前失败；ZIP 保留，仓库不产生半成品。看 `prepare` 的红色步骤日志；改名/补齐/登记后重试 |
| `ConvertConfig.ini` 设置 `SkipISO=1` | 拒绝构建并提示改成 `0` 后上传 |
| 根目录同时有多个 ZIP | 拒绝并列出文件；只保留当前要处理的 ZIP |
| 目标版本目录已有同名非受管文件 | 报错并保持原样；移走/重命名该文件，或确认后删除再重试 |
| 上传新构建 | 只删除 `state.json` 记录的上一个构建的受管配置；其他文件及目录中用户文件保留。若旧版本目录已空则清理该目录 |

### 失败日志与重试

打开 [Actions](https://github.com/monkeycathyd/uup-windows/actions)，选择对应运行：

- `prepare` 失败：查看 `Extract uupdump archive into its version directory` 的 `[uup]` 提示或错误标注。ZIP 仍在根目录，修正后重新触发即可。
- `build` 失败：查看 `Run uupdump download and conversion`；总结页尾部同时显示版本目录内 `build.log` 最后 250 行。该次运行的 `uup-build-*` **artifact** 包含 `build.log`、`build.stderr.log`、`aria2_download.log`、Release notes 与校验清单（若已生成）。
- 转换脚本个别错误分支可能返回 0；工作流还会检查是否存在非空 ISO，缺失同样判失败。
- 重试：运行页面 **Re-run jobs → Re-run failed jobs**；或到 [Run workflow](https://github.com/monkeycathyd/uup-windows/actions/workflows/uup-windows.yml) 选 `main` 手动运行。没有新 ZIP 时，手动运行只验证并重建已提交的版本目录，不提交更改；普通 push 无 ZIP 是 no-op。同一构建重复发布会对同名 Release 做覆盖更新并清理过期旧资产。
- 工作流 `concurrency` 不取消正在构建的旧运行；排队时旧 pending 可能被更新触发替换。不要同时上传两个构建。

## 下载：GitHub 镜像入口

- 最新版与全部资产：<https://github.com/monkeycathyd/uup-windows/releases/latest>
- 按版本浏览：[Releases](https://github.com/monkeycathyd/uup-windows/releases)
- 当前登记的版本页：<https://github.com/monkeycathyd/uup-windows/releases/tag/Windows11_26H2_26340.10280>

ISO 通常超过 GitHub 单资产大小限制，因此 Release 里是同一归档的连续分卷（`.7z.001`、`.7z.002` …），另附 `ISO-SHA256SUMS.txt` 与 `SHA256SUMS.txt`。下载**全部**分卷到同一目录，校验后只打开 `.7z.001` 解压；7-Zip 会自动接续其余分卷。先核对分卷哈希，再核对解压得到的 ISO 哈希。

## 部署与已完成验证

公开仓库 `monkeycathyd/uup-windows` 已部署，默认分支 `main`。不需要自建服务器、PAT 或自托管 runner。

1. **仓库与权限**：已创建公开仓库并启用 Actions；`GITHUB_TOKEN` 仅通过工作流 `permissions: contents: write` 获取所需权限。
2. **受管文件**：`.github/workflows/uup-windows.yml`（准备与构建两个 job）、`.uup/tools/prepare.py`（校验/解压/状态）、`.uup/builds.json`（版本映射）、`tests/test_prepare.py`（回归测试）、`.gitignore`（忽略构建缓存，保留上传 ZIP）。README 说明使用方法。
3. **首次构建方式**：示例 ZIP 经 GitHub 网页上传到 `main`；这是 push 触发，不需手工运行 workflow。首次目录迁移属于一次性历史整理，之后的日常流程直接是“上传 ZIP → prepare → build”。
4. **验证结果**：打开 [Actions 第 6 次运行](https://github.com/monkeycathyd/uup-windows/actions/runs/51514985572) 可查看两个 job 及每一步日志。

| 验证项 | 实测结果（2026-12-24 UTC） |
| --- | --- |
| 上传触发 | 原始 ZIP 上传到 `main`（提交 `d6e5847be8ea`），自动触发 push 工作流。 |
| 自动解压、平铺与提交描述 | prepare 成功；机器人提交 `f4b795a99cf7`：`chore(uup): 上传 Windows 11 26H2 26340.10280（2026年12月更新）`。根目录仅保留一个版本目录，源 ZIP 已消费，状态记录来源。 |
| 后台编译 | build 从 `05:08:31Z` 到 `06:05:44Z`，全部步骤成功；仅下载转换步骤占 `05:08:40Z–05:48:16Z`。 |
| Release 与下载 | 已发布非 draft、非 prerelease 的同名 Release；标题为 `Windows 11 26H2 26340.10280（2026年12月更新）`。 |
| 构建日志 | 本次运行的 artifact `uup-build-logs-Windows11_26H2_26340.10280-51514985572-1` 已上传，保留 14 天。 |
| 工作流修正 | 首次发布时 PowerShell 将标题末尾紧邻的中文误并入环境变量名，导致标题括号为空；已改用显式格式化（提交 `3f425bd3d1eb`），并纠正现有 Release 标题。只改发布标题的这次提交触发的第 7 次运行成功。 |

本次 Release 的实际资产（均为 `uploaded` 状态）：

| 资产 | 大小（字节） |
| --- | ---: |
| `Windows11_26H2_26340.10280.7z.001` | 1,992,294,400 |
| `Windows11_26H2_26340.10280.7z.002` | 1,992,294,400 |
| `Windows11_26H2_26340.10280.7z.003` | 1,992,294,400 |
| `Windows11_26H2_26340.10280.7z.004` | 1,992,294,400 |
| `Windows11_26H2_26340.10280.7z.005` | 1,524,200,915 |
| `SHA256SUMS.txt` | 591 |
| `ISO-SHA256SUMS.txt` | 147 |

`SHA256SUMS.txt` 包含各分卷以及 `ISO-SHA256SUMS.txt` 的 SHA-256；后者记录从分卷解出的 ISO 文件名及哈希。GitHub API 返回的每个分卷摘要与清单逐项一致。

本地验证：在 `uup-windows` 目录运行 `python -m unittest discover -s tests -v`，16 项通过，包含真实示例 ZIP、安全校验、包装目录剥离、替换、旧布局迁移与失败保护。真实示例测试在找不到示例 ZIP 时自动跳过；CI 准备阶段另有语法检查。
