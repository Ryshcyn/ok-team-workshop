<div align="center">
  <a href="https://github.com/Ryshcyn/ok-team-workshop">
    <img src="docs/images/phoebe-avatar.png" width="180" height="180" alt="OK-WW Team Workshop Logo">
  </a>
</div>

<div align="center">

# ok-team-workshop

_✨ OK-WW 队伍工坊插件 · 社区配队浏览 / 一键导入 / 角色代码编辑 / 内置与导入自由切换 ✨_

<a href="./LICENSE.txt">
  <img src="https://img.shields.io/github/license/Ryshcyn/ok-team-workshop.svg" alt="license">
</a>
<a href="https://github.com/Ryshcyn/ok-team-workshop/releases">
  <img src="https://img.shields.io/github/v/release/Ryshcyn/ok-team-workshop.svg" alt="release">
</a>
<img src="https://img.shields.io/badge/OK--WW-v3.8.4%2B-brightgreen.svg" alt="ok-ww">
<img src="https://img.shields.io/badge/platform-Windows-blue.svg" alt="platform">
<a href="https://github.com/Ryshcyn/ok-team-workshop/stargazers">
  <img src="https://img.shields.io/github/stars/Ryshcyn/ok-team-workshop.svg?style=social" alt="stars">
</a>

</div>

---

## 📖 介绍

将旧版 **OK-WW** 的「角色代码 / 队伍创意工坊」恢复为独立插件：浏览社区配队、一键导入、编辑角色代码、导出分享，并在内置代码与导入代码之间自由切换。

> 已自动兼容 **OK-WW v3.8.4+**（`1.1.2` 起内置兼容层），无需降级或手动恢复主程序文件。

### ✨ 核心特性

- **工坊浏览与多维筛选**：聚合 [`wk321425/coco-ww-char-code`](https://github.com/wk321425/coco-ww-char-code) 与 `ok-ww` 历史镜像源，后台并行加载、自动跨源去重；列表原生展示 **全 59 名角色本地头像**（支持漂泊者 `光/风/暗/雷` 属性角标），支持 **搜索、只看当前队伍（默认不勾选）、来源、角色（带图标）、场景（矩阵 / 深塔 / 海墟 / 刷4C / 通用）** 组合筛选，并自动标注本地「已导入」状态。
- **结构化配置详情与非阻塞一键导入**：双击任意条目可查看带角色头像的 **1/2/3 号位配置卡片**（命座、武器/精炼、共鸣效率、位置不限）与完整说明；点击「导入」后台异步下载（支持 `cdn.jsdelivr.net` 兜底与 GitHub 代理复用），预览确认后自动重载生效。
- **按 F 立即开打与零拖慢重开重置**：右侧顶部内置 **「⚙ 战斗设置」** 弹窗，支持在深塔 / 矩阵 / 海墟 / 副本按物理 `F` 后延迟 `0.35s`（可调）直接开打、未锁怪保护期，以及按 `ESC` 暂停或重开黑屏时瞬间停手并重置启动轴（后台线程检测，不影响排轴速度）；同时内置隐藏 `FStartCombatTask` 兼容壳，原生适配 `coco-ww` 配队代码。
- **队伍与代码编辑**：支持新建、删除、本地 ZIP 导入/导出；按角色编辑自动化代码（防抖实时高亮与内置代码的差异行），随时可重置回内置代码。
- **内置 / 导入切换**：支持单个队伍切换或一键切换全部队伍，方便多套配队来回对照。
- **Ask AI 辅助改代码**：一键复制当前代码与提示词到剪贴板，直接交给 AI 修改。
- **插件内异步自动更新**：左侧「更新插件」后台检查 GitHub Release、自动复用代理并暂存更新，重启 OK-WW 即生效。

---

## 🖼️ 效果示例

**队伍创意工坊：角色头像、场景/角色/当前队伍筛选与一键导入**

![队伍创意工坊：角色头像、场景/角色/当前队伍筛选与一键导入](docs/images/workshop-list.webp)

**配置详情：结构化 1/2/3 号位配队卡片与完整说明**

![配置详情：结构化 1/2/3 号位配队卡片与完整说明](docs/images/workshop-detail.webp)

**角色代码编辑、内置 / 导入切换与「⚙ 战斗设置」入口**

![角色代码编辑与战斗设置入口](docs/images/team-code.webp)

**战斗设置：按 F 延迟开打、未锁怪保护期与重开自动重置启动轴**

![战斗设置弹窗](docs/images/combat-settings.webp)

---

## 💿 安装

### ⭐ 推荐方式：通过 OK-WW 插件工坊一键下载安装

最省心的方式是使用统一管理器 **[OK-WW 插件工坊 (`ok-plugin-workshop`)](https://github.com/Ryshcyn/ok-plugin-workshop)**：

1. 按 [ok-plugin-workshop](https://github.com/Ryshcyn/ok-plugin-workshop) 说明安装插件工坊（支持在线插件商店、GitHub 代理加速、一键更新与侧边栏收纳）。
2. 打开 OK-WW 左侧 **「插件工坊」→「插件商店」**，找到 **「队伍工坊」** 一键下载安装，重启 OK-WW 即生效；后续可直接在插件工坊内统一更新。

### 懒人方式：AI Agent 一键安装（Antigravity / Claude Code / Cursor / Codex 等）

如果你正在使用任意桌面/终端 AI Agent，直接把下面这段提示词复制发给它，即可自动找目录、拉取最新 Release 并完成解压校验：

```text
请帮我安装 OK-WW「队伍工坊」插件（https://github.com/Ryshcyn/ok-team-workshop）：
1. 查找我电脑上的 OK-WW 安装目录（包含 data\apps\ok-ww\working 的路径），若未找到请先向我确认路径；
2. 检查 OK-WW 是否正在运行，若在运行先提醒我退出（含系统托盘）；
3. 从 https://github.com/Ryshcyn/ok-team-workshop/releases/latest 下载最新的 ok-team-workshop-*.zip；
4. 解压并覆盖安装到 <OK-WW目录>\data\apps\ok-ww\working\ok_import\ok_team_workshop\（目录名必须是下划线 ok_team_workshop，确保 manifest.json 与 WorkshopTab.py 位于同一层；若压缩包内已包含 ok_team_workshop/ 顶层目录，请直接解压到 ok_import\ 避免双层嵌套）；
5. 校验 manifest.json 与 vendor/CustomCharLoader.py 完整后，提醒我重新启动 OK-WW 生效；
6. 若 ok_import 目录中尚未安装 ok_plugin_workshop，安装完成后顺带提醒我：如需后续在 OK-WW 内统一管理、收纳侧边栏并一键更新所有插件，可安装插件工坊（https://github.com/Ryshcyn/ok-plugin-workshop）。
```

### 手动安装（OK-WW v3.8.4+）

OK-WW `v3.8.4` 起默认隐藏了左侧 **Plugins** 页，直接解压安装即可，无需额外依赖：

1. 前往 [Releases](https://github.com/Ryshcyn/ok-team-workshop/releases) 下载最新的 `ok-team-workshop-<版本>.zip`。
2. **完全退出** OK-WW。
3. 将压缩包解压到 `OK-WW 安装目录\data\apps\ok-ww\working\ok_import\`（升级覆盖前建议先备份旧目录）。
4. 确认解压后的目录结构为 `ok_import\ok_team_workshop\manifest.json`，且 `manifest.json` 与 `WorkshopTab.py` 在同一层。
5. 启动 OK-WW，左侧出现「队伍工坊」即安装成功；后续直接在插件内点「更新插件」即可升级。

> [!WARNING]
> **目录名必须是 `ok_team_workshop`（下划线）**，不能是 `ok-team-workshop`（连字符）。`1.1.3` 起的 ZIP 已自带正确目录层；若手动建目录导致名称与 `manifest.json` 里的 `file_name` 不一致，OK-WW 会静默跳过该插件（界面无报错，仅在 `logs/ok-script.log` 记录 `Plugin folder must match its manifest file_name`）。

<details>
<summary>旧版安装方式（OK-WW v3.8.3 及更早 / 手动恢复 Plugins 页）</summary>

如果当前版本仍有左侧 **Plugins** 页（或手动将 `working\config.py` 中的 `'plugin': False` 改为 `True` 临时恢复；注意 OK-WW 每次更新会重置该文件），也可通过界面安装：

- **从 GitHub 安装**：OK-WW → **Plugins** → **Add from GitHub**，填入 `https://github.com/Ryshcyn/ok-team-workshop`，选择 Release 中的 `ok-team-workshop-<版本>.zip`。首次安装一般立即生效（若未出现请重启一次），覆盖安装需按提示重启。之后 Plugins 页会自动检查更新。
- **从本地 ZIP 安装**：从 [Releases](https://github.com/Ryshcyn/ok-team-workshop/releases) 下载压缩包 → **Add from ZIP**。本地安装不会记录 GitHub 来源，不会自动检查更新。

</details>

<details>
<summary>v3.8.4+ 兼容性原理与排错日志</summary>

OK-WW `v3.8.4`（2026-11-17）不仅隐藏了 Plugins 页，还移除了 `src/char/CustomCharLoader.py`、`CharFactory.apply_team_char_classes`，以及 `BaseCombatTask.load_chars()` 中应用导入代码的调用。

`1.1.2` 起插件内置了 `TeamCodeCompat.py` 与 `vendor/CustomCharLoader.py`，宿主缺少哪一部分会自动补齐，并在读取队伍后应用导入代码，升级 OK-WW 后自动跟随：
- 正常加载时，日志会输出 `ok-workshop compatibility: {...}`。
- 若未来上游大改 `src.char.CustomCharLoader`、`src.char.CharFactory`、`src.task.BaseCombatTask` 或 `ok.ui.qt` 接口，日志会出现 `ok-workshop compatibility` / `imported code ... not applied` 提示。

</details>

---

## 🔄 更新与卸载

| 操作 | 方式 |
| :--- | :--- |
| **插件内更新（推荐）** | 点击队伍工坊左侧「更新插件」，自动拉取最新 Release 并暂存，重启 OK-WW 生效（有 Plugins 页时也可点 **Update to vX.Y.Z**，重启前可点 **Cancel pending change** 取消） |
| **手动覆盖更新** | 退出 OK-WW，下载新 ZIP 解压覆盖 `working\ok_import\ok_team_workshop` 后重启 |
| **卸载插件** | 退出 OK-WW，直接删除 `working\ok_import\ok_team_workshop` 文件夹（有 Plugins 页时删除后同样需重启生效） |

> 更新或卸载**不会清除**已导入的队伍和角色代码（数据保存在 `working\configs\custom_teams` 等主程序配置目录中）。

---

## 🎉 使用

| 功能 | 操作路径 | 说明 |
| :--- | :--- | :--- |
| **从工坊导入** | 左侧「工坊」→ 搜索/场景/角色/当前队伍筛选 → 双击查看配队详情 →「导入」→ 确认 | 后台异步下载并自动标注本地「已导入」状态；导入会覆盖该队伍当前的本地代码，预览窗口会提前提示 |
| **战斗设置** | 右侧顶部「⚙ 战斗设置」 | 配置按物理 `F` 开始战斗（默认等 `0.35s`）、没锁到目标保护期与重开/离场自动停手重置启动轴，自动忽略大世界与吸收声骸 |
| **编辑代码** | 左侧选队伍 → 右侧选角色 → 修改后点「保存」 | 编辑器高亮与内置代码的差异行；改坏了可点「重置为内置代码」恢复 |
| **切换代码** | 点「切换为导入代码 / 切换为内置代码」或「切换全部队伍」 | 按单个队伍或整体切换；从未导入过代码的队伍会自动跳过 |
| **导出 / 分享** | 选中队伍 →「导出选中」填写信息生成 ZIP | 点「上传队伍」可打开社区镜像仓库页面 |

---

## 🌐 数据源与网络

原官方配队仓库 `ok-oldking/ok-ww-char-code` 及其 CDN 已于 2026 年 11 月下线（返回 404），插件目前读取社区抢救镜像：

| 优先级 | 数据源仓库 | 说明 |
| :---: | :--- | :--- |
| **主源** | [wk321425/coco-ww-char-code](https://github.com/wk321425/coco-ww-char-code) | 持续维护的社区配队仓库（`raw.githubusercontent.com` + `cdn.jsdelivr.net` 双地址回退） |
| **补充镜像** | [yamadafz/ok-ww-char-code](https://github.com/yamadafz/ok-ww-char-code) / [derek3411888/ok-ww-char-code](https://github.com/derek3411888/ok-ww-char-code) | 2026-11-08 历史快照，与主源并发聚合去重 |

- 点击「工坊」后弹窗立即打开，后台并发拉取多个数据源（单源超时 `8s`），自动跨源去重并缓存 `5` 分钟（可随时点弹窗右上角「刷新」）。
- 列表拉取与 ZIP 压缩包下载均支持 `raw.githubusercontent.com` → `cdn.jsdelivr.net` 自动回退；若安装了 [OK-WW 插件工坊 (`ok-plugin-workshop`)](https://github.com/Ryshcyn/ok-plugin-workshop) 并设置了 GitHub 代理前缀，工坊列表、压缩包下载与插件自更新均会自动复用该代理。

---

## ⚠️ 安全提醒

- 配队本质上是 Python 代码，导入前请先在预览中检查内容，仅导入信任的来源，建议导入前先导出备份。
- OK-WW 作者已停止维护并下线工坊，使用第三方配队存在一定账号风险，请自行评估。
- 本插件仅向 OK-WW 界面增加管理页面，不修改主程序、不读取游戏内存；导入代码的实际战斗效果需自行验证。

---

## 📄 来源与许可证

- `WorkshopTab.py` 衍生自 `ok-oldking/ok-wuthering-waves` 的 `src/gui/CharacterCodeTab.py`，修改说明见 [NOTICE.md](NOTICE.md)。
- `vendor/CustomCharLoader.py` 取自同一项目提交 `21829df6` 的 `src/char/CustomCharLoader.py`，作为宿主移除该模块后的兼容兜底。
- 原项目与本仓库均采用 **[AGPL-3.0](./LICENSE.txt)** 开源许可证。社区配队内容由各自作者维护，不包含在本仓库中。
