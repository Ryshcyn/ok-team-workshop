# OK-Team-Workshop 7c60661 Windows 验收说明

给项目作者：HH 已完成本轮实机操作，记录见同目录 HH-UAT-RESULTS.md。以下步骤供按需复现。已安装者可直接看第 2 节，无需再次安装。

## 1. 快速安装

仅用于本地候选版。请先确认交付来源，解压交付包，保留其中的候选 ZIP、SHA256SUMS.txt 和四个 PowerShell 脚本在同一目录。关闭 OK-WW，包括托盘。另行备份自己的设置和队伍。

在 PowerShell 7.0 或以上版本（pwsh）中运行。输入路径时不要加引号。后续命令沿用同一窗口。

~~~powershell
$PSVersionTable.PSVersion
Set-Location -LiteralPath (Read-Host '含安装脚本的交付目录') -ErrorAction Stop
$expected = '992a337403f18e7aab0c7652bcb93095fe9dd3e28dfaca603a3bb9fc333bf295'
$zip = '.\ok-team-workshop-1.1.4-candidate.zip'
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expected) { throw '候选包不匹配，请停止' }
$root = Join-Path $env:LOCALAPPDATA 'ok-ww\data\apps\ok-ww\working'
if ((Read-Host '是否使用自定义 working 目录？需要时输入 Y') -eq 'Y') { $root = Read-Host 'working 完整路径' }
.\Install-LocalCandidate.ps1 -WorkingRoot $root -WhatIf
~~~

仅在哈希匹配、预检成功且目标正确时执行下一条。保存输出的备份路径，然后启动宿主。

~~~powershell
.\Install-LocalCandidate.ps1 -WorkingRoot $root
~~~

## 2. 实机验收 Checklist

以下为空白复验表。记录日期、Windows 和宿主版本、分辨率、缩放、网络状态及候选哈希。可从 1920×1080、繁体中文开始。每项只选一个结果，未执行选 NOT RUN。备注可填耗时、错误或脱敏截图编号。

| 编号与项目 | 操作 | 预期结果 | 结果 | 备注 |
|---|---|---|---|---|
| U01 插件加载 | 启动 OK-WW，进入角色代码页并打开工坊 | 工坊界面正常显示 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U02 打开响应 | 从点击开始观察，加载时拖动窗口、切换控件 | 无持续白屏、卡死，界面能响应 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U03 窗口适配 | 放大、缩小宿主，再恢复 | 空间足够时面板约 1100 逻辑像素，小窗口内可滚动，底部按钮可用 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U04 手动列宽 | 拖动版本、日期列边界，移动宿主，缩到紧凑布局再放大 | 移动时保留列宽，空间不足可收窄，恢复后保留手动偏好 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U05 繁体中文搜索 | 切到繁体中文，输入列表中已有的繁体词，再清空 | 结果匹配，清空后恢复列表 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U06 缓存重开 | 列表加载完成后关闭工坊再打开，记录点击到出现数据行的时间 | 先显示缓存，可立即操作，目标低于 300 ms | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U07 离线刷新 | 已有缓存时在弱网或离线环境重开并刷新 | 旧列表可用，失败有提示，可重试，旧数据保留 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U08 两次取消预览 | 选已缓存的可信 ZIP，打开预览并取消，连续做两次 | 每次只弹一次，均可取消，无崩溃、无新增队伍 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U09 社区 ZIP 导入 | 核实来源，选不重名的可信队伍，预览后确认导入 | 队伍出现在本地列表，原队伍未被覆盖 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U10 下载时关闭 | 下载未结束时关闭工坊，再打开 | 宿主可操作，无过期弹窗或重复预览 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U11 退出清理 | 下载时从托盘退出宿主，按第 4 节核查进程 | 对应下载进程退出，无残留 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U12 缩放和跨屏 | 记录分辨率和缩放，在不同缩放的屏幕间移动窗口 | 布局随可用空间调整，搜索、预览和关闭均可用 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |
| U13 设置与队伍 | 重启后与安装前记录比对 WGC/PostMessage 和自定义队伍 | 原设置和原队伍保留 | [ ] PASS　[ ] FAIL　[ ] NOT RUN | ____ |

## 3. 离线缓存与手动导入

- 有缓存时先读本地数据。列表过期后刷新失败仍保留最后有效数据。列表缓存和队伍 ZIP 分开保存，看到队名不代表已下载 ZIP。
- 无缓存且离线时无法取得列表。恢复连接后重试，或使用可信镜像快照。无需清空缓存。
- 手动导入快照时先退出宿主，解压到根目录含 teams.json 的文件夹，可包含 teams 和 codes 子目录。不要直接运行里面的 Python 文件。

~~~powershell
.\Import-OfflineSnapshot.ps1 -SnapshotDirectory (Read-Host '含 teams.json 的目录')
~~~

脚本只写入通过检查的缓存。重开工坊后，选择可信队伍，核对预览再确认导入。社区 ZIP 可能包含可执行代码，来源不明或提示覆盖时请取消。没有可信样本时跳过 U09。

## 4. 常见问题与故障排除

**如何确认候选身份？** 清单版本仍为 1.1.4。第 1 节的 ZIP 哈希对应提交 7c60661e21d2bcf82598c2d4d4de505f01a3095b。已安装时可单独读取该次备份回执，无需重新安装。

~~~powershell
$backup = Read-Host '本次备份目录'
$receipt = Get-Content -LiteralPath (Join-Path $backup 'receipt.json') -Raw -ErrorAction Stop | ConvertFrom-Json
$receipt.candidate_sha256
~~~

对照第 1 节哈希。回执证明当时选用的包，不能证明之后文件未变动。

**已退出仍被预检拦截？** Python 命令行不可读时，脚本可能无法排除宿主仍在运行。以下只读检查也可用于 U11。

~~~powershell
Get-CimInstance Win32_Process -ErrorAction Stop |
  Where-Object Name -Match '^pythonw?\.exe$' |
  Select-Object ProcessId, @{n='Readable';e={![string]::IsNullOrWhiteSpace($_.CommandLine)}},
    @{n='WorkshopWorker';e={$_.CommandLine -match 'WorkshopData\.py'}}
~~~

Readable 为 False 时无法判断归属。先检查托盘并正常退出自己能确认的应用。仍无法识别时停止安装，请管理员协助。不要强制结束未知 Python 进程或跳过预检。U11 需比对下载期间和退出后的进程编号，信息不足时不要判为通过。

**raw.githubusercontent.com 超时？** 可检查 HTTPS 端口连通性。

~~~powershell
Test-NetConnection raw.githubusercontent.com -Port 443 -InformationLevel Quiet
~~~

True 只代表端口可达。检查网络、代理和防火墙策略后重试。离线时按第 3 节处理。分享错误前移除用户名、私人路径、UID 和队伍内容。

**目标目录被拒绝？** 确认 working 下有 config.py、src/char/CharFactory.py 和 ok/ui/qt/kit/dialogs.py，已有插件的 manifest.json 应标识 ok_team_workshop。请核实安装位置，不要修改标识来通过检查。

## 5. 备份及还原

安装脚本备份原插件并生成逐文件校验清单。默认位置为 %LOCALAPPDATA%\ok-team-workshop\candidate-backups 下的时间戳目录。插件备份不代替个人设置和队伍备份。

退出宿主和托盘，在交付脚本目录中运行。核对回执中的工作目录和预检输出。

~~~powershell
$backup = Read-Host '安装时记录的完整备份目录'
$receipt = Get-Content -LiteralPath (Join-Path $backup 'receipt.json') -Raw -ErrorAction Stop | ConvertFrom-Json
$root = $receipt.working_root
$root
.\Restore-OriginalPlugin.ps1 -BackupDirectory $backup -WorkingRoot $root -WhatIf
~~~

确认目标正确且预检成功后执行。还原会核验原文件清单并保留候选副本，不清除缓存或撤销手动导入的队伍。失败时保留备份和错误记录。

~~~powershell
.\Restore-OriginalPlugin.ps1 -BackupDirectory $backup -WorkingRoot $root
~~~

## 6. 完整工程验证矩阵（附录）

以下保留原交付时的 A01–A20 结果和当时的实机状态。自动化使用隔离文件系统、离屏 Qt 或模拟网络。模拟故障和模拟缩放不能证明真实网络或物理跨屏表现。普通用户无需执行故障注入。最新实机记录见 HH-UAT-RESULTS.md。

| ID | 场景 | 原自动化证据 | 原实机状态 |
|---|---|---|---|
| A01 | 无缓存、连接正常 | PASS：fake HTTP，54 队／82 份 | 待测 |
| A02 | 无缓存、离线 | PASS：明确失败与重试文字 | 待测 |
| A03 | 有缓存、连接正常 | PASS：先读缓存、手动刷新 | 待测 |
| A04 | 有缓存、离线 | PASS：无网络也能读取 | 待测 |
| A05 | 过期缓存、离线 | PASS：先旧数据、失败不取代 | 待测 |
| A06 | 主源失败、备用源成功 | PASS：timeout／DNS／refused／404／429／500 | 待测 |
| A07 | 全镜像 timeout | PASS：有限尝试、硬期限停止 | 待测 |
| A08 | 缓存损坏 | PASS：摘要、schema、JSON 等损坏恢复 | 待测 |
| A09 | 下载 JSON 无效 | PASS：不取代最后有效数据 | 待测 |
| A10 | 原子写入中断 | PASS：模拟 replace 失败，旧数据保留 | 待测 |
| A11 | 重复刷新 | PASS：来源去重、两个 worker 上限 | 待测 |
| A12 | 请求途中关闭窗口 | PASS：QObject 销毁取消与停止 worker | 待测 |
| A13 | 请求途中退出应用 | PASS：真实 Qt aboutToQuit 与 worker 结束信号 | 待测 |
| A14 | 缓存 ZIP 预览导入 | PASS：原 inspector／预览／拒绝与确认边界；不执行 fixture | 待测，只选择信任的代码 |
| A15 | 无效 ZIP | PASS：非法路径、损坏 ZIP 拒绝 | 待测 |
| A16 | 既有设置保留 | PASS：隔离安装／还原，设置内容相同 | 待测 |
| A17 | 既有队伍代码保留 | PASS：隔离安装／还原，代码内容相同 | 待测 |
| A18 | timeout 中 UI heartbeat | PASS：真实 Qt timer 持续触发 | 待测，拖曳／切换／关闭 |
| A19 | 打包及更新兼容性 | PASS：模块收录、拒绝缺模块更新包 | 待测，不必为验收下载不信任版本 |
| A20 | 非 ASCII／繁中路径 | PASS：缓存与离线快照 | 待测 |
