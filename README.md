# OK-WW 队伍工坊插件

将旧版 OK-WW 的「角色代码 / 队伍创意工坊」恢复为独立插件：浏览社区配队、一键导入、编辑角色代码、导出分享，并在内置代码与导入代码之间自由切换。

> 已自动兼容 **OK-WW v3.8.4+**（1.1.2 起内置兼容层），无需降级或手动恢复主程序文件。

![队伍工坊：浏览社区配队并一键导入](docs/images/workshop-list.webp)

## 核心功能

- **工坊浏览与一键导入**：按队伍、角色、作者、描述搜索社区配队，预览确认后一键导入并自动重载。
- **队伍与代码编辑**：新建、删除、本地 ZIP 导入/导出；按角色编辑自动化代码（高亮差异），支持随时重置回内置代码。
- **内置 / 导入切换**：支持单队伍切换或一键切换全部队伍，方便多套配队来回对照。
- **Ask AI 辅助改代码**：一键复制当前代码与提示词到剪贴板，直接交给 AI 修改。
- **插件内更新**：在左侧「更新插件」直接检查 GitHub Release 并暂存更新，重启 OK-WW 即可生效。

## 安装

### 推荐方式：手动安装（OK-WW v3.8.4+）

OK-WW v3.8.4 起默认隐藏了左侧「Plugins」页，直接解压安装即可，无需额外依赖：

1. 前往 [Releases](https://github.com/Ryshcyn/ok-team-workshop/releases) 下载最新的 `ok-team-workshop-<版本>.zip`。
2. **完全退出** OK-WW。
3. 将压缩包解压到 `OK-WW 安装目录\data\apps\ok-ww\working\ok_import\`（升级覆盖前建议先备份旧目录）。
4. 确认解压后的目录结构为 `ok_import\ok_team_workshop\manifest.json`，且 `manifest.json` 与 `WorkshopTab.py` 在同一层。
5. 启动 OK-WW，左侧出现「队伍工坊」即安装成功；后续直接在插件内点「更新插件」即可升级。

> [!WARNING]
> **目录名必须是 `ok_team_workshop`（下划线）**，不能是 `ok-team-workshop`（连字符）。1.1.3 起的 ZIP 已自带正确目录层；若手动建目录导致名称与 `manifest.json` 里的 `file_name` 不一致，OK-WW 会静默跳过该插件（界面无报错，仅在 `logs/ok-script.log` 记录 `Plugin folder must match its manifest file_name`）。

<details>
<summary>旧版安装方式（OK-WW v3.8.3 及更早 / 手动恢复 Plugins 页）</summary>

如果当前版本仍有左侧 **Plugins** 页（或手动将 `working\config.py` 中的 `'plugin': False` 改为 `True` 临时恢复；注意 OK-WW 每次更新会重置该文件），也可通过界面安装：

- **从 GitHub 安装**：OK-WW → **Plugins** → **Add from GitHub**，填入 `https://github.com/Ryshcyn/ok-team-workshop`，选择 Release 中的 `ok-team-workshop-<版本>.zip`。首次安装一般立即生效（若未出现请重启一次），覆盖安装需按提示重启。之后 Plugins 页会自动检查更新。
- **从本地 ZIP 安装**：从 [Releases](https://github.com/Ryshcyn/ok-team-workshop/releases) 下载压缩包 → **Add from ZIP**。本地安装不会记录 GitHub 来源，不会自动检查更新。

</details>

<details>
<summary>v3.8.4+ 兼容性原理与排错</summary>

OK-WW v3.8.4（2026-11-17）不仅隐藏了 Plugins 页，还移除了 `src/char/CustomCharLoader.py`、`CharFactory.apply_team_char_classes`，以及 `BaseCombatTask.load_chars()` 中应用导入代码的调用。

1.1.2 起插件内置了 `TeamCodeCompat.py` 与 `vendor/CustomCharLoader.py`，宿主缺少哪一部分会自动补齐，并在读取队伍后应用导入代码，升级 OK-WW 后自动跟随：
- 正常加载时，日志会输出 `ok-workshop compatibility: {...}`。
- 若未来上游大改 `src.char.CustomCharLoader`、`src.char.CharFactory`、`src.task.BaseCombatTask` 或 `ok.ui.qt` 接口，日志会出现 `ok-workshop compatibility` / `imported code ... not applied` 提示。

</details>

## 更新与卸载

- **插件内更新（推荐）**：点击队伍工坊左侧「更新插件」，自动拉取最新 Release 并暂存，重启 OK-WW 生效（有 Plugins 页时也可点击 **Update to vX.Y.Z**，重启前可点 **Cancel pending change** 取消）。
- **手动覆盖更新**：退出 OK-WW，下载新 ZIP 解压覆盖 `working\ok_import\ok_team_workshop` 后重启。
- **卸载**：退出 OK-WW，直接删除 `working\ok_import\ok_team_workshop` 文件夹即可（有 Plugins 页时删除后同样需重启生效）。

> 更新或卸载**不会清除**已导入的队伍和角色代码（数据保存在 `working\configs\custom_teams` 等主程序配置目录中）。

## 使用说明

- **从工坊导入**：左侧「工坊」→ 搜索或按角色筛选 → 双击查看详情 →「导入」→ 确认。导入会覆盖该队伍当前的本地代码，预览窗口会给出提示。
- **编辑代码**：左侧选队伍，右侧选角色，修改后点「保存」写入导入代码；改坏了点「重置为内置代码」恢复。编辑器会高亮与内置代码不同的行。
- **切换代码**：点击「切换为导入代码 / 切换为内置代码」按队伍切换；「切换全部队伍」可整体切换（从未导入过代码的队伍会自动跳过）。
- **导出分享**：选中队伍 →「导出选中」，填写名称、描述、作者、版本即可生成 ZIP；「上传队伍」按钮会打开社区镜像仓库页面。

![角色代码编辑与内置/导入切换](docs/images/team-code.webp)

## 数据源与网络

原官方配队仓库 `ok-oldking/ok-ww-char-code` 及其 CDN 已于 2026 年 11 月下线（返回 404）。插件目前读取社区抢救镜像：

1. [yamadafz/ok-ww-char-code](https://github.com/yamadafz/ok-ww-char-code)（主源，2026-11-08 快照，约 50 个队伍 / 72 份代码）
2. [derek3411888/ok-ww-char-code](https://github.com/derek3411888/ok-ww-char-code)（备用源）

镜像为原仓库的静态快照，**不再收录新配队**。索引通过 `raw.githubusercontent.com` 拉取，需要本机能正常访问该域名（索引超时 15 秒，ZIP 超时 30 秒）；所有源不可用时会明确报错，不会静默显示空列表。

## 安全提醒

- 配队本质上是 Python 代码，导入前请先在预览中检查内容，仅导入信任的来源，建议导入前先导出备份。
- OK-WW 作者已停止维护并下线工坊，使用第三方配队存在一定账号风险，请自行评估。
- 本插件仅向 OK-WW 界面增加管理页面，不修改主程序、不读取游戏内存；导入代码的实际战斗效果需自行验证。

## 来源与许可证

- `WorkshopTab.py` 衍生自 `ok-oldking/ok-wuthering-waves` 的 `src/gui/CharacterCodeTab.py`，修改说明见 [NOTICE.md](NOTICE.md)。
- `vendor/CustomCharLoader.py` 取自同一项目提交 `21829df6` 的 `src/char/CustomCharLoader.py`，作为宿主移除该模块后的兼容兜底。
- 原项目与本仓库均采用 **AGPL-3.0** 许可证，完整文本见 [LICENSE.txt](LICENSE.txt)。社区配队内容由各自作者维护，不包含在本仓库中。
