# 离线工坊与网络任务

工坊打开后立即显示加载状态。索引、单队 JSON 和 ZIP 使用同一套持久缓存；
已有缓存先显示，默认 24 小时后在后台尝试刷新，失败保留最后有效数据。
无缓存且离线会明确提示，并提供重试。刷新按钮强制更新索引。
正在预览的 ZIP 使用首次取得的有效副本；后台更新不会重复弹出预览或替换该副本。

## 存储与完整性

Windows：`%LOCALAPPDATA%\ok-team-workshop\cache-v1`。
其他平台使用用户标准缓存目录。没有硬编码安装路径，也不把缓存放进插件源目录。
宿主没有适合插件使用的稳定公共缓存目录接口，因此采用平台目录。

每个缓存对象使用来源身份（类型、镜像 URL、预期成员）生成固定长度文件名。
同一个原子 JSON envelope 保存 schema version、来源、最后成功更新时间、
原始内容和 SHA-256。写入使用同目录临时文件、flush/fsync、`os.replace`；
失败不会替换上一份有效内容。读取重新检查大小、来源、摘要及结构。
损坏条目视为缓存未命中，重新下载后可恢复。

索引、单队 JSON、ZIP 上限分别为 5,000,000 / 2,000,000 / 20,000,000 bytes。
ZIP 额外检查成员路径、重复成员、大小、CRC、UTF-8、基本 manifest；
导入前仍调用宿主原有 `inspect_team_archive()`，显示原有预览，等待用户确认。
摘要仅检查完整性，**不证明来源可信**。缓存与本地镜像均不提升代码信任级别。

退出宿主后可备份或移走 `cache-v1` 目录来清除缓存。此目录不包含用户队伍配置；
清除它会失去离线浏览/ZIP 副本。首次使用可以先导入手动下载的镜像。

## 任务与生命周期

`WorkshopJobs.py` 使用 Qt `QProcess` 启动插件自带的纯标准库 `WorkshopData.py`。
HTTP、DNS、ZIP 下载和缓存 I/O 均在子进程中；不执行下载的 Python。
采用进程边界，是因为 Python 的 DNS 调用不能可靠地由 Qt 线程取消。

- 最多两个活跃 worker、八个排队请求；同一来源请求共享一个任务。
- 每个镜像一次尝试，socket timeout 15 秒；整个任务硬期限 40 秒。
- Qt 主线程只接收有界协议消息、转换显示数据及更新控件。
- 订阅者是 QObject；关闭工坊后取消订阅，最后订阅者离开即停止该 worker。
- `aboutToQuit` 停止本管理器创建的进程，单个等待上限 1 秒。
- 不强杀 Qt thread、不使用 `processEvents()` 循环、不创建 HTTP server。
- 同一对话框刷新期间按钮禁用；新刷新不会与旧刷新并发，ZIP 预览只触发一次。

## 本地镜像

候选交付包提供 `Import-OfflineSnapshot.ps1`。完全退出 OK-WW 后运行：

```powershell
.\Import-OfflineSnapshot.ps1 -SnapshotDirectory 'E:\WorkshopSnapshot'
```

目录以 `teams.json` 为根，可包含 `teams/<上游队伍 slug>.json` 和
`codes/<URL 中 codes/ 后的原始路径>`。使用来源 URL 路径，不信任远端 `filename`。
只读取索引引用的文件，检查路径 containment、大小和结构，整个快照验证后逐条原子写入。
导入是逐条原子的，不是跨所有条目的数据库事务；磁盘写满时可修复空间后重新运行。
该工具只准备缓存，不创建/覆盖队伍，不执行社区 Python。

也可在源码工作区直接运行（Python 3.12）：

```powershell
python .\WorkshopData.py --import-snapshot 'E:\WorkshopSnapshot'
```

## 更新与范围

打包脚本包含 `WorkshopData.py`、`WorkshopJobs.py`。自更新器只接受同时携带
新页面与这两个模块的包，缺少模块的旧包会被拒绝；缓存目录不受插件覆盖影响。
本轮没有重构自更新器自己的同步网络流程；点击「更新插件」仍可能等待其网络请求。

工坊通过宿主构造参数指定 1100 逻辑像素，在父窗口与屏幕工作区交集内调整面板，最高 820。宿主仍负责遮罩及关闭流程。跨物理屏幕移动需实机验证。

## 开发检查

```powershell
python -m pip install -r requirements-dev.txt
python tests/reproduce_baseline.py
python -m unittest discover -s tests -v
python scripts/build.py --output-dir 'work\fresh-build'
git diff --check
```

测试使用 fake transport 和离屏 Qt；Windows 额外运行隔离目录内的安装、还原、
失败回滚及离线导入脚本测试。不会操作实际安装目录。
交互宿主、WGC/PostMessage、真实分辨率及真正社区 ZIP 的用户确认不属于 mock PASS。

Windows PowerShell scripts require PowerShell 7.0+ (pwsh). The working root must contain config.py, src/char/CharFactory.py and ok/ui/qt/kit/dialogs.py. Existing plugins must identify as ok_team_workshop in manifest.json.
