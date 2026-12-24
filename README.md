# uup-windows

在 GitHub 上传一个 uupdump.net 配置压缩包，自动平铺配置、生成带版本的提交，并在 GitHub 的 Windows 运行器上下载组件、编译 ISO、分卷并发布到 Release。

比参考 fork 少做几件事：不用为每个 Windows 版本维护一个 workflow，不把镜像或配置副本提交进 Git，也不需要预先准备几十个版本目录。核心只有 **一个 workflow + 一个标准库 Python 脚本 + 一个版本登记表**。

> 发布仓库：[monkeycathyd/uup-windows](https://github.com/monkeycathyd/uup-windows)。命名、官方发布年月、Release 镜像与 Actions 自动触发口径均已确认；每次构建的实际结果以 [Actions 运行记录](https://github.com/monkeycathyd/uup-windows/actions/workflows/uup-windows.yml) 为准。

## 当前默认方案

| 项目 | 当前实现 |
| --- | --- |
| 平台 | GitHub Actions 托管运行器，不需要自备 Windows 机器；本仓库为公开仓库 |
| 上传 | 网页 **Add file → Upload files** 上传到 `main` 根目录，或 `git push` 到 `main`，只接受 `*_convert.zip` |
| 触发 | push 到 `main` 且改动包含根目录 `*.zip` 等路径；或 Actions 页面手动 `Run workflow` |
| 解压 | `prepare.py` 将文件直接写到仓库根目录，保留 `files/` 子目录；不保留一个额外的版本目录 |
| 命名 | 例如 `Windows11_26H2_26340.10280`，用于 Release tag、资产前缀和版本标识 |
| 提交信息 | `chore(uup): 上传 Windows 11 26H2 26340.10280（2026年12月更新）` |
| 构建 | `windows-latest` 调用 uupdump 自带的 `uup_download_windows.cmd` 下载并转换 |
| 发布 | GitHub Release，ISO 用 7-Zip 按 1900 MiB 分卷，绕过 Release 单资产约 2 GiB 的限制 |
| GitHub 下载入口 | `https://github.com/monkeycathyd/uup-windows/releases/latest`（部署并首次发布后可用） |

**语义说明：**「文件夹名符合格式」与「内容平铺到根目录」不能同时理解为在根目录留下一个以该名字命名的文件夹。已确认采用的方式是：仓库根目录直接放解压内容，`Windows11_26H2_26340.10280` 作为规范版本名，用于 Release 标签、标题与资产前缀，不额外创建同名目录。

## 示例的预期结果

示例文件名：`26340.10280_amd64_zh-cn_professional_653a665f_convert.zip`。

- 从文件名解析：内部版本 `26340.10280`、架构 `amd64`、语言 `zh-cn`、版本 `professional`、下载 ID `653a665f`。
- 从 `.uup/builds.json` 读取：Windows 11、`26H2`、渠道 `Experimental`、官方发布日期 `2026-12-16`。
- 生成名称：`Windows11_26H2_26340.10280`。
- 生成标题：`Windows 11 26H2 26340.10280`；发布标题为 `Windows 11 26H2 26340.10280（2026年12月更新）`。
- 生成提交信息：`chore(uup): 上传 Windows 11 26H2 26340.10280（2026年12月更新）`。
- 年月取登记表中的 Microsoft 发布日期，而非上传日期，保证延迟上传仍表示正确的更新月份。

`26H2`、官方发布日期等元数据集中登记在 `.uup/builds.json`，已经确认。脚本不会从文件名猜测这些信息；后续新构建也要先登记。

## 仓库结构

```text
uup-windows/
├─ .github/
│  └─ workflows/
│     └─ uup-windows.yml       # 唯一 workflow：校验 → 提交 → 编译 → 分卷 → 发布
├─ .uup/
│  ├─ builds.json             # 版本登记：内部版本 → 名称字段、渠道、官方发布日期
│  ├─ tools/
│  │  └─ prepare.py           # 校验 zip、平铺/剥离包装层、生成命名与提交信息、写 state
│  └─ state.json              # 首次成功后自动生成并提交：当前版本与受管文件清单
├─ tests/
│  └─ test_prepare.py         # 配置处理回归测试，含真实示例与各类失败夹具
├─ .gitignore                 # 忽略 ISO、7z、日志、暂存目录；绝不忽略 *.zip
└─ README.md
```

首次上传并成功处理后，仓库根目录会出现类似下面的**被跟踪文件**（实际清单以 zip 为准）：

```text
ConvertConfig.ini
CustomAppsList.txt
uup_download_windows.cmd
uup_download_linux.sh
uup_download_macos.sh
readme.unix.md
files/...
```

ISO、7z 分卷、构建日志、`UUPs/` 下载缓存不属于源码，留在 runner 上或发布为 Release 资产/日志 artifact，不提交进仓库。原始上传 zip 在配置成功落库后的自动提交中从工作区删除；它仍会存在于最初上传它的 Git 历史中，这是正常的版本记录。

## 部署一次即可

准备：一个已登录且有 `repo` 权限的 GitHub 账号，以及本机 `git`。可选安装 `gh` CLI；不安装也能做，只是需要在网页上先建一个空仓库。

### 方式 A：GitHub CLI

在 PowerShell 中执行（将 `--public` 换成 `--private` 即可建私有仓库；公开仓库才方便匿名下载）：

```powershell
gh auth login
Set-Location E:\Develop\fan-Project\uup-windows
git init -b main
git add .
git commit -m "chore: bootstrap uup-windows automation"
gh repo create monkeycathyd/uup-windows --public --source . --remote origin --push
```

### 方式 B：网页建空仓库 + git push

1. 在 GitHub 账号 `monkeycathyd` 下新建空仓库 `uup-windows`，不勾选自动生成 README、`.gitignore` 或 License，默认分支设为 `main`。
2. 在本目录执行，把已有远端地址换成你的认证方式（HTTPS 配 PAT，或 SSH）：

```powershell
Set-Location E:\Develop\fan-Project\uup-windows
git init -b main
git add .
git commit -m "chore: bootstrap uup-windows automation"
git remote add origin https://github.com/monkeycathyd/uup-windows.git
git push -u origin main
```

部署检查：

- 仓库 **Settings → Actions → General** 允许 Actions；个人仓库默认可用。
- workflow 已声明 `permissions: contents: write` 供内置 `GITHUB_TOKEN` 提交配置、创建 Release 和上传资产，无需把 PAT 写进仓库或 Secrets。若组织策略限制 token 权限，或 `main` 有禁止 `github-actions[bot]` 直推的分支保护，需要允许该自动化推送后再用。
- 不需要预建 Release、标签、镜像目录或任何 Secret。
- 源码推送后 Actions 会对不涉及 zip 的初始化提交走 `noop`，不会启动昂贵的编译。

## 每次使用

### 1. 上传压缩包（二选一）

**网页上传：** 打开仓库 **Code → Add file → Upload files**，选择从 uupdump.net 下载的原始 `*_convert.zip`，提交到 `main`。不要先解压，不要重命名，不要把它放进子目录。网页会先留下一个 GitHub 自己生成的普通上传提交；workflow 随后生成一个带版本说明的自动提交，所以 `main` 最新提交的说明包含年月。

**git push：**

```powershell
Set-Location E:\Develop\fan-Project\uup-windows
git pull --rebase origin main
Copy-Item "E:\downloads\26340.10280_amd64_zh-cn_professional_653a665f_convert.zip" .
git add "26340.10280_amd64_zh-cn_professional_653a665f_convert.zip"
git commit -m "chore: upload uupdump configuration"
git push origin main
```

只提交 zip 即可，不要自行解压后提交、不要手改 `.uup/state.json`、不要同时留两个根目录 zip。之后由 workflow 提交平铺文件和状态。

### 2. 先登记新版本（示例已登记，新 build 才需要）

文件名里的 `26340.10280` 必须对应 `.uup/builds.json` 的键；未登记时流程会拒绝并给出模板，不会猜 Windows 代数或功能更新名称。新版本在同一提交里追加一项，例如：

```json
"26341.10000": {
  "windows": "Windows11",
  "release": "26H2",
  "channel": "Experimental",
  "releaseDate": "YYYY-MM-DD"
}
```

`windows` 目前接受 `Windows10` 或 `Windows11`；`release` 形如 `24H2 / 25H2 / 26H2`；`releaseDate` 为官方发布日期的 `YYYY-MM-DD`。若只是想换标题，可在该项增加可选 `title`。修改登记表本身不会重建已平铺的版本；下一次上传或在 Actions 手动 `Run workflow` 重建。

### 3. 自动流程实际执行的内容

| 阶段 | 位置 | 做什么 |
| --- | --- | --- |
| 触发与排队 | `uup-windows.yml → on`、`concurrency` | 仅 `main` 上的相关 push 或手动 dispatch；同一分支不取消正在运行的构建，新运行排队 |
| 校验与平铺 | `prepare` job（Ubuntu）→ `.uup/tools/prepare.py` | 读取根目录 zip，检查名称/大小/条目路径/必需文件/配置；平铺或剥离唯一包装层；校验通过后才替换旧受管文件并删除 zip |
| 提交版本 | `prepare` job → `Commit flattened configuration` | `git add -A` 后以 `github-actions[bot]` 身份提交，提交信息来自 `commit_message`，推送到 `main` |
| 下载与转换 | `build` job（Windows）→ 修改 runner 上的 `ConvertConfig.ini` | 设置 `AutoStart=1`、`AutoExit=1`；运行 `uup_download_windows.cmd`，日志写到 `build.log`；自动接受 `pause` 不等待键盘 |
| 收集与打包 | `build` job → `Collect ISO, verify, compress and checksum` | 找非空 ISO，生成 `ISO-SHA256SUMS.txt`，7-Zip 固实压缩 `-t7z -mx=5 -mmt=on -v1900m`，对分卷生成 `SHA256SUMS.txt` |
| 发布 | `build` job → `Publish or update GitHub Release` | 用 `gh` 创建/更新 tag 对应 Release、标题、正文和全部资产；已有 Release 更新时移除本次不再产出的旧资产 |
| 留档 | `build` job → `Upload build logs and checksums` | 即使失败也尽量上传日志与当前校验文件为 Actions artifact，保留 14 天 |

构建与发布只针对 `prepare` 输出的精确提交，不针对手动上传后可能仍在移动的 `main` 最新提交。自动提交使用内置 token，不会再递归触发相同 workflow；后续 `build` 由 `needs` 驱动。

相关文件：

- `.github/workflows/uup-windows.yml`：触发、权限、提交、构建、打包与 Release 全部编排。
- `.uup/tools/prepare.py`：纯标准库，可在本地用 `UUP_ROOT` 指向隔离副本测试，不写远端。
- `.uup/builds.json`：版本命名与年月唯一人工登记点。
- `.uup/state.json`：成功后自动生成，记录版本、zip 名与哈希、`managedFiles`，用于下次安全替换和手动重建。不要手改。
- `.gitignore`：阻止大型产物误入 Git，同时保持 `*.zip` 可被跟踪。

## GitHub 下载入口与使用

- 始终下载最新发布：**https://github.com/monkeycathyd/uup-windows/releases/latest**
- 查看全部版本：**https://github.com/monkeycathyd/uup-windows/releases**
- 示例首次成功后的 Release 页面形态：`https://github.com/monkeycathyd/uup-windows/releases/tag/Windows11_26H2_26340.10280`；资产名形如 `Windows11_26H2_26340.10280.7z.001`、`Windows11_26H2_26340.10280.7z.002`……，另有 `ISO-SHA256SUMS.txt` 与 `SHA256SUMS.txt`。在首次发布前这些地址还没有可下载产物。

下载该 Release 的全部 `.7z.0xx`、`ISO-SHA256SUMS.txt` 和 `SHA256SUMS.txt` 到同一目录：

1. 校验下载的发布资产。Linux：`sha256sum -c SHA256SUMS.txt`。Windows PowerShell 可用 `Get-FileHash -Algorithm SHA256` 逐个与校验文件比对，或安装 `sha256sum` 后运行同一命令。
2. 用 7-Zip 只打开第一卷，例如 `7z x Windows11_26H2_26340.10280.7z.001 -o.extracted`；Windows 图形界面中右键第一卷解压即可，其他卷同目录会自动找到。不要逐个解压分卷。
3. 在输出目录得到 ISO 与归档内附带的 `ISO-SHA256SUMS.txt`。Linux 在该目录运行 `sha256sum -c ISO-SHA256SUMS.txt`；Windows 可用 `certutil -hashfile <ISO 文件名> SHA256` 对照。确认通过后再挂载或安装。

发布产物由 UUP dump 转换脚本在 runner 上生成，是社区转换产物，不是 Microsoft 官方直发 ISO；Release 正文自动附带该说明。当前「GitHub 镜像下载」仅指 GitHub Release 托管的分卷资产与上述直达入口，不包含另建镜像仓库或第三方对象存储。

## 边界情况与处理方式

### 压缩包层级：平铺与剥离规则

- zip 内文件全部位于根：全部写到仓库根；`files/` 等必要子目录保留。
- 只有一个顶层包装目录，例如整个 zip 都包在 `26340.10280_amd64_zh-cn_professional_653a665f/` 内：自动剥离这一层，将其中内容平铺到仓库根，并在 `.uup/state.json` 的 `prefixStripped` 记录。若包装层内再嵌目录（例如 `外层/内层/ConvertConfig.ini`），视为多层嵌套并拒绝。
- 同一层同时混放必需文件和任意松散文件、或存在多个顶层来源：不猜哪个是配置根，直接报错并给出应保留的层级。
- 如果需要自行重打包，先完整解压，再进入“包含 `ConvertConfig.ini` 的那一层”选择其全部内容压缩成 zip；不要连外层文件夹一起压缩。Linux 可在该目录执行 `zip -r ../<原始文件名> .`；Windows 可在该目录全选内容后 Send to → Compressed folder，再改成 uupdump 原始文件名。不能为了跳过检查而自行改名；若重命名了，至少保留 `<内部版本>_<架构>_<语言>_<版本>_<8位ID>_convert.zip` 的合法格式和真实 ID。

### 命名、内容和状态校验失败

校验在删除任何已平铺文件之前完成。失败时 workflow 的 `prepare` job 变红并显示带 `::error` 的中文原因；根目录 zip 和旧配置保持原样，不会进入编译，也不会留下半套新文件。修复后重新上传或提交即可触发新运行。

| 情况 | 结果与修复 |
| --- | --- |
| 根目录出现任何名称不合法的 `*.zip` | `prepare` 明确报“文件名不符合 uupdump 规范”，列出实际文件名、期望格式和示例。用 uupdump 原始名字重新上传，不能只把任意 zip 加个后缀 |
| 根目录同时有多个 zip | 报错列出全部文件；只保留一个待处理 `*_convert.zip` |
| 文件名含多个版本或压缩包损坏/加密 | 按 uupdump 文件名规则解析或读取失败即拒绝；重新从 uupdump 下载，不要用系统压缩工具改坏 |
| 内部版本不在 `builds.json` | 给出待填 JSON 模板；补登记与 zip 同次推送，之后自动处理。缺渠道/日期/合法名称字段也会说明字段 |
| 缺少 `ConvertConfig.ini`、`CustomAppsList.txt`、`uup_download_windows.cmd`、`files/get_aria2.ps1` 或 `files/converter_windows` | 报错列出缺失路径；重新获取完整配置，不要用示例之外的精简包 |
| `ConvertConfig.ini` 设 `SkipISO=1` | 拒绝，否则根本不会产出 ISO；改回 `0`。构建机只临时启用 `AutoStart/AutoExit`，不提交这些运行期改动 |
| zip 路径越界（`../`、绝对路径）、反斜杠/冒号等不适于 Windows 平铺的路径、符号链接、加密条目、大小写仅大小写不同的重复路径、解压炸弹或空包 | 明确拒绝并说明条目；从可信 uupdump 重新下载。限制为单 zip 100 MiB、解压总大小 200 MiB、2000 个条目 |
| 新文件会覆盖非受管文件、`.github/`、`.uup/`、`README` 等 | 拒绝覆盖并给出冲突路径；不会偷偷改自动化或用户文件。上次由脚本管理的旧文件则可安全替换 |
| 手动重建但 `state.json` 缺失或受管文件被手删 | `prepare` 报缺失文件并提示重新上传配置 zip；不要伪造 state |

上传同一版本的新配置可以重复执行：脚本只清理自己上次登记的 `managedFiles`，保留其他 tracked 用户文件，再写入本次新文件并更新 state。

### 编译或发布失败

- **日志在哪：** 打开仓库 **Actions → UUP Windows Builder → 对应运行 → build job**。下载/转换的尾部日志会直接输出在 `Run uupdump download and conversion` 步骤；完整日志在失败的运行页面 **Artifacts → `uup-build-logs-<版本>-<run_id>-<attempt>`**，包含 `build.log`、`build.stderr.log`、`aria2_download.log`、`release-notes.md`、ISO 校验文件以及发布前/失败时已生成的校验文件。artifact 保留 14 天；更久以前的调试看 Actions 步骤原始日志，ISO 本身在失败时不会保留在 GitHub。
- **常见定位：** 无 ISO 或脚本非零退出通常是上游 UUP 下载/转换暂时失败、网络波动或磁盘空间；缺少 `7z` 会直接报可执行文件不存在；Release 发布失败看 `Publish or update GitHub Release` 的 `gh` 输出和 token 权限。本地没有实际构建机，不应把配置测试通过当作 ISO 已编译成功。
- **如何重试：** 临时性失败在同一运行右上角 **Re-run jobs → Re-run failed jobs**，会重新执行构建与发布；无需重新上传 zip。已在 runner 上丢失的临时下载不能跨 run 复用。也可以在 Actions 选择该 workflow → **Run workflow** 分支 `main`，从已平铺配置和 `state.json` 完整重建；已有同名 Release 会更新，本次资产重新生成、校验与发布。不要手动创建同名 tag 指向别的提交，除非你明确想改变发布目标。
- **配置校验失败不能靠 Re-run 解决：** 按错误修正 zip/`builds.json` 后再上传或 push。每次 job 只保留一次上传的明确状态；快速连续上传可能排队并依次执行，建议等失败或成功明确后再换下一个。

## 本地验证

在本目录运行：

```powershell
python -m unittest discover -s tests -v
python -c "import yaml, pathlib; yaml.safe_load(pathlib.Path('.github/workflows/uup-windows.yml').read_text(encoding='utf-8')); print('workflow YAML OK')"
```

`tests/test_prepare.py` 使用 `UUP_ROOT` 隔离临时副本，不会改正在使用的配置；真实示例用于验证 11 个文件被平铺、zip 被消费、提交文案与状态正确。其余夹具覆盖包装层剥离、重复上传保留用户文件、未知版本、坏名、缺文件、多层嵌套、路径穿越、禁用 ISO、多 zip、冲突保护、手动重建/noop、忽略规则。本机测试只验证配置处理与工作流静态结构；真实 UUP 下载、ISO 编译与 Release 资产由 GitHub 运行器执行，需以 Actions 实际记录验收。

## 已确认口径

1. **名称：** 使用 `Windows11_26H2_26340.10280`（下划线分隔），作为规范版本名与 Release 标签；内容仍平铺到仓库根目录。
2. **年月：** 取 Microsoft 官方发布日期。示例 `2026-12-16` 对应 `2026年12月`，不随上传日期改变；新版本发布日期与名称字段由维护者登记。
3. **镜像入口：** GitHub Release 分卷资产 + `releases/latest` 直达链接 + SHA-256 校验。不设仓库内大型二进制镜像、第三方网盘或额外镜像仓库。
4. **自动化与上传：** 采用 GitHub Actions；上传到 `main` 自动触发，网页上传和 `git push` 均可，保留手动重建入口。
5. **可见性：** 仓库公开；任何人都可打开 Release 下载。
6. **凭据：** 不需要把 PAT 写入仓库或 Secrets。自动提交和 Release 发布使用 workflow 的内置 `GITHUB_TOKEN`（`contents: write`）；维护者通过自己已登录的 GitHub 网页或本机 git 凭据上传 zip/登记表，不要把密码、cookie 或 PAT 发进聊天或写进文件。
