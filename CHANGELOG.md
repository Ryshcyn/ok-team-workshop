# 更新记录

## 1.1.8 — 2027-01-02

- **紧急修复**：修复工坊列表中命中本地「已导入」同版本配置时，因传入无效按钮样式 `variant="default"` 导致打开工坊报错 `ValueError: unknown button variant: 'default'` 的问题（更正为 OK-WW 控件库合法样式 `"secondary"`）。

## 1.1.7 — 2027-01-02

### 修复与可靠性提升
- **修复跨源重复配置**：调整去重键为 `(filename, version, author)`（不再受 fork 仓库 Git 提交时间戳差异影响），彻底消除 `coco-ww` 与 `ok-ww 镜像` 之间 30+ 条重复条目，并优先保留带 `details` 元数据的主源版本。
- **全异步非阻塞下载**：工坊「导入」与左侧「更新插件」均改为后台线程执行并回主线程弹窗/提示，下载期间自动禁用按钮防连点，避免弱网或超时导致 OK-WW 界面卡顿未响应。
- **ZIP 下载 `cdn.jsdelivr.net` 自动回退与代理复用**：下载社区配队 ZIP 时自动为 `raw.githubusercontent.com` 生成 `cdn.jsdelivr.net/gh/...` 兜底地址；插件自更新同步复用 `ok_plugin_workshop` 配置的 GitHub 代理前缀。
- **修复插件自更新覆盖新版兼容层的问题**：`merge_local_build()` 改为仅在新版压缩包缺少对应文件时才从本地兜底注入，不再用旧版 `TeamCodeCompat.py` / `WorkshopExtras.py` / `vendor/CustomCharLoader.py` 覆盖新版本修复。
- **修复 `hideEvent` 未保存改动提示**：忽略窗口最小化等系统自发隐藏事件，仅在切换标签页且用户确认放弃时真正还原编辑器内容。

### 界面与交互体验优化
- **配置详情结构化配队卡片**：双击带 `details` 元数据的配置时，在「配置详情」弹窗中展示带角色头像的「队伍配置」卡片（1/2/3 号位或位置不限、命座、武器/精炼、共鸣效率要求）。
- **本地已导入状态标注**：工坊列表自动比对本地已导入队伍，同版本操作按钮显示「已导入」并提示可重导，同队不同版本悬停提示本地版本将被覆盖；导入成功后实时刷新状态。
- **表格列宽与悬停提示优化**：「场景」列宽增至 `118`（完整显示 `矩阵/深塔/刷4C` 等多场景标签），为「场景」「作者」列补齐完整悬停提示，筛选单一来源时自动隐藏冗余的 `[coco-ww]` 后缀。
- **编辑器性能与代码清理**：代码差异高亮增加 `150ms` 防抖，避免大文件连续输入卡顿；移除启动时多余解析 `coco_annotations.json` 的废弃代码。
- **更新文档与预览图**：更新 README 功能说明与最新界面截图，并在 GitHub Actions 发版时自动从 `CHANGELOG.md` 提取对应版本更新日志写入 Release。

## 1.1.6 — 2027-01-02

- 队伍创意工坊列表「队伍」列新增角色圆角头像（本地全 59 名角色 100% 覆盖：`coco_annotations.json` + `assets/templates` 自动回退），按 `details.members` 1/2/3 号位顺序（老配置按主C/副C/奶妈顺序）展示，并支持漂泊者属性角标（光/风/暗/雷）；「角色」下拉筛选同步显示角色图标。
- 新增「场景」列与「全部场景」下拉筛选，解析 `coco-ww` 配队源 `details.scenes`（矩阵 / 深塔 / 海墟 / 刷4C / 通用），双击「配置详情」弹窗及关键词搜索同步支持场景信息。
- 新增「只看当前队伍(N)」复选框（默认不勾选），悬停可查看当前选中队伍名称，实时统计并筛选当前数据源下匹配该队伍的配置。
- 补齐宿主词库缺失的中文角色名映射（`Anna → 安娜`、`Lily → 莉莉`、`Qingxiao → 清宵`、`Suoming → 锁瞑`），编辑器顶部角色头像同步支持 `assets/templates` 回退。

## 1.1.5 — 2026-12-29

- 接入活跃社区配队仓库 [`wk321425/coco-ww-char-code`](https://github.com/wk321425/coco-ww-char-code) 作为主数据源（支持 `raw.githubusercontent.com` 与 `cdn.jsdelivr.net` 双地址回退），并与 `ok-ww` 镜像源并发拉取、自动去重。
- 「工坊」弹窗改为秒开 + 后台异步并行加载，增加 5 分钟内存缓存、手动「刷新」按钮与「来源」筛选下拉框，并自动复用插件工坊（`ok_plugin_workshop`）配置的 GitHub 代理前缀。
- 修复 `TranslatedDialog` 未透传宽度导致「队伍创意工坊」及详情弹窗被压缩回 440px 的问题，弹窗现自适应展开至最高 `1120×680`。
- 优化窄窗与插件工坊内嵌布局：左侧按钮改为等宽两列严格对齐；右侧顶部与底部工具栏改用 `FlowLayout` 自适应换行，修复 OK-WW 最小窗口下「队伍信息 / 问 AI / 保存」被遮挡的问题。

## 1.1.4 — 2026-12-01

- 「更新插件」不再被 GitHub 匿名 API 限流卡死：遇到 403/429 时改读 `releases.atom` 与
  `releases/expanded_assets/<tag>`（普通网页，不占每 IP 每小时 60 次的 API 配额）来找最新版本
  和资产名，找到更新后照常下载、合并兼容层并暂存。
- 仍无法判定时，提示从 `403 Client Error: rate limit exceeded ...` 改为「GitHub 接口限流，
  约 N 分钟后恢复；也可以手动下载 <releases 链接>」，N 取自 `x-ratelimit-reset` 响应头。

## 1.1.3 — 2026-12-01

- 修复 1.1.2 中左侧按钮区和状态提示显示英文的问题：`CharacterCodeTab` 的 `tr()` 现在走
  `translate_ui()`，与弹窗一致；漏翻的 50 条文案补齐到 zh_CN / zh_TW / ja_JP / ko_KR / es_ES
  五套回退表（每套扩到 103 条），`Create Team`、`Teams`、`Workshop`、`Import Team`、
  `Unsaved changes` 等不再回落到英文。
- 回退表的语言匹配改为先精确匹配再按语言回退：zh_HK / zh_MO / zh_TW 用繁体表，其余 zh 用简体表，
  不再出现繁体界面拿到简体词条的情况。
- 查表时对 `message.strip()` 兜底，修掉两处跨行拼接多带一个空格、导致中文词条失效的提示文案。
- 「Ask AI」复制的提示词固定为英文，避免模型把代码注释也改成中文（按钮与提示本身照常翻译）。
- 打包时在 zip 内加一层与 `manifest.json` 的 `file_name` 同名的 `ok_team_workshop/` 目录，
  解压到 `working\ok_import` 即得到宿主要求的目录名；此前按 zip 文件名解压会得到连字符目录名，
  宿主 `scan_import_folders()` 会静默跳过插件。
- `scripts/build.py` 增加翻译覆盖率检查：页面里出现的 UI 文案缺少任一语言词条时构建失败，避免再漏翻。

## 1.1.2 — 2026-11-20

- 新增 `TeamCodeCompat.py`：自动补齐 OK-WW v3.8.4+ 移除的 `src.char.CustomCharLoader`、`CharFactory.apply_team_char_classes` 和 `BaseCombatTask.load_chars()` 中的调用，并内置 `vendor/CustomCharLoader.py` 作为兜底；导入代码从每场战斗开始就生效，不再只对当前任务生效一次。
- 新增 `WorkshopExtras.py`：队伍工坊左侧加入「更新插件」按钮，直接检查 GitHub Release、下载并把兼容层合并进新包，再交给主程序暂存，重启 OK-WW 生效；不再依赖 v3.8.4 起隐藏的 Plugins 页。
- 打包流程与 README/NOTICE 同步更新，说明兼容层与插件内更新方式。

## 1.1.1 — 2026-11-17

- README 增加工坊列表和角色代码编辑两张界面截图，并随插件包一起分发。

## 1.1.0 — 2026-11-17

- 原 `ok-oldking/ok-ww-char-code` 仓库与 CDN 下线后，工坊索引改读社区抢救镜像。
- 增加多源回退：主镜像失败时自动尝试备用镜像。
- 所有数据源都不可用时明确报错，不再静默显示 0 个配置。
- 「上传队伍」改为打开镜像仓库；更新 README 说明数据源现状。

## 1.0.0 — 2026-11-04

- 将旧版角色代码和工坊界面封装为插件自定义页面。
- 改用 GitHub raw 配队索引和 ZIP 直链。
- 保留配队预览导入、编辑、导出和内置/导入切换功能。
- 添加可复现打包、校验文件与 GitHub Release 工作流。
