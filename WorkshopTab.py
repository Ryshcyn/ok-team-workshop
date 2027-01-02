# Derived from ok-oldking/ok-wuthering-waves; see NOTICE.md and LICENSE.txt.
# Modified 2026-11-04: standalone plugin page and GitHub raw data sources.
import difflib
import importlib.util
import json
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urlparse
from urllib.request import Request, urlopen

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QSize, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath, QPalette,
    QPixmap, QTextCursor, QTextFormat, QTextLayout,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QAbstractItemView, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QSizePolicy,
    QSplitter, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget,
)
from ok.ui.qt.kit.buttons import Button
from ok.ui.qt.kit.dialogs import Dialog
from ok.ui.qt.kit.feedback import show_toast
from ok.ui.qt.kit.icons import icon
from ok.ui.qt.kit.inputs import ComboBox, NumberBox
from ok.ui.qt.kit.layout import FlowLayout
from ok.ui.qt.kit.theme import theme

from ok import Logger, og
from ok.ui.qt.tasks.EditTaskTab import CodeEditor
from ok.ui.qt.tasks.PythonHighlighter import PythonHighlighter
from ok.ui.qt.widget.CustomTab import CustomTab

# >>> ok-workshop compatibility (kept by the self-update merge)
def _load_workshop_local_module(name):
    """Execute a module that ships next to this page (see LOCAL_PATCH.md)."""
    module_path = Path(__file__).with_name(name + '.py')
    spec = importlib.util.spec_from_file_location('ok_team_workshop_' + name.lower(), module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    TEAM_CODE_COMPAT = _load_workshop_local_module('TeamCodeCompat')
    TEAM_CODE_COMPAT_STATUS = TEAM_CODE_COMPAT.install()
except Exception as compat_error:  # a compatibility problem must never hide the page
    TEAM_CODE_COMPAT = None
    TEAM_CODE_COMPAT_STATUS = None
    Logger.get_logger(__name__).error('team code compatibility install failed', compat_error)
# <<< ok-workshop compatibility

from src.char.BaseChar import CharType
from src.char.CharFactory import apply_team_char_classes, char_dict
from src.char.CustomCharLoader import (
    TEAM_CODE_MODE_BUILTIN, TEAM_CODE_MODE_IMPORT, TEAM_CODE_STATE_NONE,
    changed_import_members, create_custom_team, delete_custom_team, drifted_team_members,
    export_custom_team, get_english_char_name,
    import_custom_team, inspect_team_archive, list_custom_teams, normalize_custom_teams,
    normalize_team, read_builtin_char_code, read_team_char_code, read_team_manifest,
    save_team_code_as_import, switch_all_teams_code_mode, switch_team_code_mode, team_code_state,
)

BASE_CHAR_URL = "https://raw.githubusercontent.com/ok-oldking/ok-wuthering-waves/refs/heads/master/src/char/BaseChar.py"
# Primary community workshop (wk321425/coco-ww-char-code) plus legacy ok-ww snapshots.
UPLOAD_TEAM_URL = "https://github.com/wk321425/coco-ww-char-code"
WORKSHOP_SOURCES = (
    (
        "coco-ww",
        (
            "https://raw.githubusercontent.com/wk321425/coco-ww-char-code/main/teams.json",
            "https://cdn.jsdelivr.net/gh/wk321425/coco-ww-char-code@main/teams.json",
        ),
    ),
    (
        "ok-ww 镜像",
        (
            "https://raw.githubusercontent.com/yamadafz/ok-ww-char-code/main/teams.json",
            "https://raw.githubusercontent.com/derek3411888/ok-ww-char-code/main/teams.json",
        ),
    ),
)
WORKSHOP_INDEX_URLS = tuple(url for _name, urls in WORKSHOP_SOURCES for url in urls)
WORKSHOP_TEAM_URLS = tuple(
    url.replace("/teams.json", "/teams/{slug}.json") for url in WORKSHOP_INDEX_URLS)
WORKSHOP_TEAMS_ALL_URL = WORKSHOP_INDEX_URLS[0]
WORKSHOP_TEAM_URL = WORKSHOP_TEAM_URLS[0]
WORKSHOP_ARCHIVE_HOSTS = {
    "cfokwwchar.ok-script.com",
    "raw.githubusercontent.com",
    "cdn.jsdelivr.net",
    "github.com",
    "wk321425.github.io",
}
WORKSHOP_USER_AGENT = "ok-wuthering-waves"
WORKSHOP_CACHE_TTL = 300.0
_WORKSHOP_CACHE = {"codes": None, "fetched_at": 0.0}
logger = Logger.get_logger(__name__)

# The team list marks each team with a haloed dot, and both switch buttons wear the
# color of the state they switch to, so the buttons double as the legend for the
# dots. Switching always moves a whole team, so a team is blue exactly when its
# members run imported code; a never imported team runs built in code and looks alike.
TEAM_CODE_STATE_COLORS = {
    # state: (light theme, dark theme)
    TEAM_CODE_MODE_IMPORT: ("#0F6CBD", "#479EF5"),
    TEAM_CODE_MODE_BUILTIN: ("#D13438", "#F1707B"),
}
STATE_DOT_SIZE = 14
STATE_DOT_CORE_SIZE = 8
STATE_DOT_HALO_ALPHA = 60
TEAM_CODE_STATE_ROLE = Qt.UserRole + 1
TEAM_AVATAR_SIZE = 26
TEAM_AVATAR_GAP = 3
TEAM_AVATARS_ROLE = Qt.UserRole + 2

WORKSHOP_SCENE_ORDER = ("matrix", "tower", "wastes", "farm4c", "general")
WORKSHOP_SCENE_KEYS = {
    "matrix": "Matrix",
    "tower": "Tower",
    "wastes": "Wastes",
    "farm4c": "Farm 4C",
    "general": "General",
}
ROVER_FORM_BADGES = {
    "spectro": ("光", "#D49B1A"),
    "aero": ("风", "#269B78"),
    "havoc": ("暗", "#8A46B8"),
    "electro": ("雷", "#7B52D6"),
}
_ROVER_FORM_HINTS = (
    ("spectro", ("光主", "衍射主", "光漂", "spectro")),
    ("aero", ("风主", "气动主", "风漂", "aero")),
    ("havoc", ("暗主", "湮灭主", "暗漂", "havoc")),
    ("electro", ("雷主", "导电主", "雷漂", "electro")),
)


def _state_colors(state):
    return TEAM_CODE_STATE_COLORS[TEAM_CODE_MODE_IMPORT if state == TEAM_CODE_MODE_IMPORT else TEAM_CODE_MODE_BUILTIN]


def team_state_color(state):
    """Return the color of `state` in the current theme."""
    light, dark = _state_colors(state)
    return QColor(dark if theme.is_dark() else light)


def _text_middle_y(option, text_rect):
    """Y of the middle of a full height glyph, laid out the way QCommonStyle lays out a
    single line of item text: the line box is centered with integer math."""
    layout = QTextLayout(option.text, option.font)
    layout.beginLayout()
    line = layout.createLine()
    layout.endLayout()
    top = text_rect.y() + int((text_rect.height() - int(line.height())) / 2)
    glyph = QFontMetricsF(option.font).tightBoundingRect("中")
    return top + line.ascent() + glyph.center().y()


class TeamListDelegate(QStyledItemDelegate):
    """Paints the code state dot of a team level with the middle of its name.

    An icon would be centered on the row, while the text lands up to two pixels lower
    depending on the font and the scale factor, so the dot is painted here instead.
    """

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.data(TEAM_CODE_STATE_ROLE) is not None:
            # keep the room of an icon in front of the name, paint() fills it
            option.features |= QStyleOptionViewItem.HasDecoration
            option.decorationSize = QSize(STATE_DOT_SIZE, STATE_DOT_SIZE)

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        super().paint(painter, option, index)
        state = index.data(TEAM_CODE_STATE_ROLE)
        if state is None:
            return
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        icon_rect = style.subElementRect(QStyle.SE_ItemViewItemDecoration, opt, opt.widget)
        text_rect = style.subElementRect(QStyle.SE_ItemViewItemText, opt, opt.widget)
        # snap the core onto device pixels so it stays crisp at any scale factor
        ratio = painter.device().devicePixelRatioF()
        radius = STATE_DOT_CORE_SIZE / 2
        x = round((icon_rect.x() + icon_rect.width() / 2 - radius) * ratio) / ratio + radius
        y = round((_text_middle_y(opt, text_rect) - radius) * ratio) / ratio + radius
        color = team_state_color(state)
        halo = QColor(color)
        halo.setAlpha(STATE_DOT_HALO_ALPHA)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(x, y), STATE_DOT_SIZE / 2, STATE_DOT_SIZE / 2)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(x, y), radius, radius)
        painter.restore()


def team_state_tooltip(state):
    if state == TEAM_CODE_MODE_IMPORT:
        return translate_ui("Imported code is in effect")
    if state == TEAM_CODE_MODE_BUILTIN:
        return translate_ui("Built in code is in effect")
    return translate_ui("Never imported code, skipped by Switch All")


_TRADITIONAL_CHINESE_LOCALES = {"zh_HK", "zh_MO", "zh_TW"}


def _locale_table(fallbacks, locale_str):
    """Return the fallback table for ``locale_str``, or None when there is none.

    Mirrors ``ok.util.i18n.get_language_fallbacks``: zh_HK/zh_MO/zh_TW share the
    zh_TW table, every other zh locale shares zh_CN, and a ``language_REGION``
    locale falls back to its ``language`` key.
    """
    if not locale_str:
        return None
    canonical = str(locale_str).replace("-", "_")
    language = canonical.split("_", 1)[0].lower()
    if language == "zh":
        return fallbacks.get("zh_TW" if canonical in _TRADITIONAL_CHINESE_LOCALES else "zh_CN")
    for key, table in fallbacks.items():
        if key.lower() in (canonical.lower(), language):
            return table
    return None


def translate_ui(message):
    from ok import og
    locale_str = ""
    if og.app:
        # Check current language/locale
        if hasattr(og.app, "locale") and og.app.locale:
            locale_str = og.app.locale.name() if hasattr(og.app.locale, "name") else str(og.app.locale)
        elif hasattr(og.app, "config") and og.app.config:
            locale_str = str(og.app.config.get("locale", "") or og.app.config.get("language", ""))

        translated = og.app.tr(message)
        if translated and translated != message:
            return translated

    # Fallback dictionaries for all officially supported locales in ok-ww:
    # zh_CN (Simplified Chinese), zh_TW (Traditional Chinese), ja_JP (Japanese), ko_KR (Korean), es_ES (Spanish)
    _locale_fallbacks = {
        "zh_CN": {
            "Search by team, character, author or description...": "搜索队伍、角色、作者或描述...",
            "All Characters": "全部角色",
            "Character:": "角色:",
            "Scene": "场景",
            "All Scenes": "全部场景",
            "All Sources": "全部来源",
            "Source": "来源",
            "Refresh": "刷新",
            "Loading...": "加载中…",
            "Downloading...": "下载中…",
            "Imported": "已导入",
            "Team Loadout": "队伍配置",
            "Any Slot": "位置不限",
            "Slot {slot}": "{slot}号位",
            "Signature": "专武",
            "Any Weapon": "武器不限",
            "ER {er}%": "共效 {er}%",
            "S{chain}": "{chain}链",
            "R{refine}": "精{refine}",
            "Already imported this version. Click to re-import.": "本地已导入该版本，点击可重新导入。",
            "Local team has imported code ({info}). Importing will override it.": "本地已有该队伍的导入代码（{info}），导入将覆盖。",
            "Combat Settings": "战斗设置",
            "Start combat on F key": "按 F 开始战斗",
            "Start immediately when pressing physical F in Tower, Matrix, Wastes or domains (Open World and Echo absorb are ignored).": "在深塔 / 矩阵 / 海墟 / 副本中按下物理 F 后，不等锁怪或血条出现直接开打（自动忽略大世界与吸收声骸）。",
            "Delay after F (s)": "F 之后等待 (秒)",
            "Wait before starting the rotation to align with enemy spawn (0 = immediate).": "按下 F 到开始跑轴之间的等待秒数，用于对齐刷怪（0 = 按下立即开打，推荐 0.35）。",
            "No-target grace (s)": "没锁到目标最多撑 (秒)",
            "Keep running the rotation while waiting for initial lock-on (0 = hold indefinitely).": "按 F 开打后尚未锁到怪时，此时间内不判脱战、不停手找怪（0 = 一直撑到锁到目标）。",
            "Auto stop & reset on restart": "重开 / 离场自动停手并重置启动轴",
            "Stop immediately on pause menu or loading screen and reset character instances so the next fight restarts cleanly.": "检测到暂停菜单、重开加载黑屏或战斗结束时自动清空队伍状态，下次按 F 始终从启动轴重跑，无需手动开关自动战斗。",
            "Combat settings saved.": "战斗设置已保存，立即生效。",
            "F-start: On ({delay:.2f}s, grace {grace:.0f}s)": "按 F 开打：开启（等 {delay:.2f}s · 保护 {grace:.0f}s）",
            "F-start: Off": "按 F 开打：关闭",
            "Current team only ({count})": "只看当前队伍({count})",
            "Current team: {team}": "当前队伍：{team}",
            "Matrix": "矩阵",
            "Tower": "深塔",
            "Wastes": "海墟",
            "Farm 4C": "刷4C",
            "General": "通用",
            "Anna": "安娜",
            "Lily": "莉莉",
            "Qingxiao": "清宵",
            "Suoming": "锁瞑",
            "{count} configurations": "{count} 个配置",
            "No shared code matches the search criteria.": "未找到符合搜索条件的配置。",
            "Team Workshop": "队伍创意工坊",
            "{team_name} - Team Workshop": "{team_name} - 队伍工坊",
            "Configuration Details": "配置详情",
            "Team": "队伍",
            "Description": "描述",
            "Author": "作者",
            "Version": "版本",
            "Modified": "修改时间",
            "Action": "操作",
            "Import": "导入",
            "Close": "关闭",
            "Switch to Built In Code": "切换为内置代码",
            "Switch to Imported Code": "切换为导入代码",
            "Switch Character Code": "切换角色代码",
            "Switch the whole team to built in code?": "将整个队伍切换为内置代码？",
            "Switch the whole team to imported code?": "将整个队伍切换为导入代码？",
            "Switch": "切换",
            "Switched to {target}.": "已切换为{target}。",
            "Switched to {target} and reloaded for the matching team.": "已切换为{target}，并已为匹配的队伍重新加载。",
            "built in code": "内置代码",
            "imported code": "导入代码",
            "Save and Switch": "保存并切换",
            "Discard and Switch": "不保存并切换",
            "Save the current character code changes before switching?": "切换前是否保存当前角色代码的更改？",
            "Switch All to Built In Code": "切换全部队伍角色为内置代码",
            "Switch All to Imported Code": "切换全部队伍角色为导入代码",
            "Switch All Team Code": "切换所有队伍代码",
            "Switch all teams to built in code?": "将所有队伍切换为内置代码？",
            "Switch all teams to imported code?": "将所有队伍切换为导入代码？",
            "No team has imported code to switch.": "没有已导入代码的队伍可切换。",
            "Switched {count} teams to {target}.": "已将 {count} 个队伍切换为{target}。",
            "Skipped {count} teams that never imported code.": "已跳过 {count} 个未导入代码的队伍。",
            "Failed {count} teams.": "{count} 个队伍切换失败。",
            "Switch every team between imported and built in code": "在所有队伍的导入代码与内置代码之间一键切换",
            "Imported code is in effect": "生效代码：导入代码",
            "Built in code is in effect": "生效代码：内置代码",
            "Never imported code, skipped by Switch All": "未导入过代码，切换全部时会跳过",
            "Reset this character to built in code for this team?": "将此角色在此队伍中重置为内置代码？",
            "The whole team's current code is now its imported code.": "整个队伍的当前代码已成为导入代码。",
            "Replace Imported Code": "替换导入代码",
            "This team runs built in code. Saving makes the whole team's current code its imported code and replaces the imported code of: {names}": "该队伍当前使用内置代码。保存后，整个队伍的当前代码将成为导入代码，并替换以下角色的导入代码：{names}",
            "The current code of {names} is neither the built in nor the imported code of this team and is lost when switching.": "{names} 的当前代码既不是该队伍的内置代码，也不是导入代码，切换后将丢失。",
            "Keep as Imported Code and Switch": "保存为导入代码并切换",
            "Skipped {count} teams whose current code is not kept as imported code, switch them one by one.": "已跳过 {count} 个当前代码未保存为导入代码的队伍，请逐个切换。",
            "Partially Completed": "部分完成",
            "Workshop data source is unavailable. The original repository is offline and no mirror responded.": "工坊数据源不可用：原仓库已下线，镜像也没有响应。",
            "All fields are required.": "所有字段都必须填写。",
            "Ask AI": "问 AI",
            "Ask AI template copied. Paste it into an AI chatbot.": "已复制 Ask AI 模板，粘贴到 AI 对话窗口即可。",
            "Character Code": "角色代码",
            "Choose Export Folder": "选择导出文件夹",
            "Confirm Import": "确认导入",
            "Copied": "已复制",
            "Create Team": "新建队伍",
            "Create or import a team to edit character code.": "新建或导入队伍后即可编辑角色代码。",
            "Delete Team": "删除队伍",
            "Discard unsaved character code changes?": "放弃未保存的角色代码改动？",
            "Export Current": "导出当前",
            "Export Selected": "导出选中",
            "Export Team": "导出队伍",
            "Import Team": "导入队伍",
            "Importing will override the local code for this team.": "导入会覆盖该队伍的本地代码。",
            "Missing Information": "信息不完整",
            "Name": "名称",
            "No current team detected.": "没有检测到当前队伍。",
            "Permanently delete the team {team}?": "永久删除队伍 {team}？",
            "Reset to Built In": "重置为内置代码",
            "Save changes before exporting.": "请先保存改动再导出。",
            "Saved and reloaded": "已保存并重新加载",
            "Select 3 different characters": "选择 3 个不同的角色",
            "Team Info": "队伍信息",
            "Team character code saved and reloaded for the matching team.": "队伍角色代码已保存，并已为匹配的队伍重新加载。",
            "Team character code saved.": "队伍角色代码已保存。",
            "Team created.": "队伍已创建。",
            "Team deleted.": "队伍已删除。",
            "Team exported to {path}": "队伍已导出到 {path}",
            "Team imported and reloaded for the matching team.": "队伍已导入，并已为匹配的队伍重新加载。",
            "Team imported.": "队伍已导入。",
            "Teams": "队伍",
            "The archive is for a different team.": "该压缩包属于另一支队伍。",
            "Unsaved Changes": "未保存的改动",
            "Unsaved changes": "未保存的改动",
            "Upload Team": "上传队伍",
            "Workshop": "工坊",
            "Workshop Error": "工坊错误",
            "Workshop archive is too large.": "工坊压缩包过大。",
            "Workshop download URL is invalid.": "工坊下载地址无效。",
            "Workshop response is invalid.": "工坊响应无效。",
            "Workshop response is too large.": "工坊响应过大。",
            "Workshop returned a different team.": "工坊返回的是另一支队伍。",
            "Zip files (*.zip)": "ZIP 文件 (*.zip)",
            "Cancel": "取消",
            "Error": "错误",
            "Export": "导出",
            "Invalid Team Archive": "无效的队伍压缩包",
            "Reset Character Code": "重置角色代码",
            "Save": "保存",
            "Success": "成功",
        },
        "zh_TW": {
            "Search by team, character, author or description...": "搜尋隊伍、角色、作者或說明...",
            "All Characters": "全部角色",
            "Character:": "角色:",
            "Scene": "場景",
            "All Scenes": "全部場景",
            "All Sources": "全部來源",
            "Source": "來源",
            "Refresh": "重新整理",
            "Loading...": "載入中…",
            "Downloading...": "下載中…",
            "Imported": "已匯入",
            "Team Loadout": "隊伍配置",
            "Any Slot": "位置不限",
            "Slot {slot}": "{slot}號位",
            "Signature": "專武",
            "Any Weapon": "武器不限",
            "ER {er}%": "共效 {er}%",
            "S{chain}": "{chain}鏈",
            "R{refine}": "精{refine}",
            "Already imported this version. Click to re-import.": "本機已匯入此版本，點擊可重新匯入。",
            "Local team has imported code ({info}). Importing will override it.": "本機已有該隊伍的匯入程式碼（{info}），匯入將覆寫。",
            "Combat Settings": "戰鬥設定",
            "Start combat on F key": "按 F 開始戰鬥",
            "Start immediately when pressing physical F in Tower, Matrix, Wastes or domains (Open World and Echo absorb are ignored).": "在深塔 / 矩陣 / 海墟 / 副本中按下實體 F 後，不等鎖怪或血條出現直接開打（自動忽略大世界與吸收聲骸）。",
            "Delay after F (s)": "F 之後等待 (秒)",
            "Wait before starting the rotation to align with enemy spawn (0 = immediate).": "按下 F 到開始跑軸之間的等待秒數，用於對齊刷怪（0 = 按下立即開打，建議 0.35）。",
            "No-target grace (s)": "沒鎖到目標最多撐 (秒)",
            "Keep running the rotation while waiting for initial lock-on (0 = hold indefinitely).": "按 F 開打後尚未鎖到怪時，此時間內不判脫戰、不停手找怪（0 = 一直撐到鎖到目標）。",
            "Auto stop & reset on restart": "重開 / 離場自動停手並重設啟動軸",
            "Stop immediately on pause menu or loading screen and reset character instances so the next fight restarts cleanly.": "偵測到暫停選單、重開載入黑畫面或戰鬥結束時自動清空隊伍狀態，下次按 F 始終從啟動軸重跑，無須手動開關自動戰鬥。",
            "Combat settings saved.": "戰鬥設定已儲存，立即生效。",
            "F-start: On ({delay:.2f}s, grace {grace:.0f}s)": "按 F 開打：開啟（等 {delay:.2f}s · 保護 {grace:.0f}s）",
            "F-start: Off": "按 F 開打：關閉",
            "Current team only ({count})": "只看目前隊伍({count})",
            "Current team: {team}": "目前隊伍：{team}",
            "Matrix": "矩陣",
            "Tower": "深塔",
            "Wastes": "海墟",
            "Farm 4C": "刷4C",
            "General": "通用",
            "Anna": "安娜",
            "Lily": "莉莉",
            "Qingxiao": "清宵",
            "Suoming": "鎖瞑",
            "{count} configurations": "{count} 個設定",
            "No shared code matches the search criteria.": "未找到符合搜尋條件的設定。",
            "Team Workshop": "隊伍工作坊",
            "{team_name} - Team Workshop": "{team_name} - 隊伍工作坊",
            "Configuration Details": "設定詳情",
            "Team": "隊伍",
            "Description": "說明",
            "Author": "作者",
            "Version": "版本",
            "Modified": "修改時間",
            "Action": "操作",
            "Import": "匯入",
            "Close": "關閉",
            "Switch to Built In Code": "切換為內建程式碼",
            "Switch to Imported Code": "切換為匯入程式碼",
            "Switch Character Code": "切換角色程式碼",
            "Switch the whole team to built in code?": "將整個隊伍切換為內建程式碼？",
            "Switch the whole team to imported code?": "將整個隊伍切換為匯入程式碼？",
            "Switch": "切換",
            "Switched to {target}.": "已切換為{target}。",
            "Switched to {target} and reloaded for the matching team.": "已切換為{target}，並已為相符的隊伍重新載入。",
            "built in code": "內建程式碼",
            "imported code": "匯入程式碼",
            "Save and Switch": "儲存並切換",
            "Discard and Switch": "不儲存並切換",
            "Save the current character code changes before switching?": "切換前是否儲存目前角色程式碼的變更？",
            "Switch All to Built In Code": "切換全部隊伍角色為內建程式碼",
            "Switch All to Imported Code": "切換全部隊伍角色為匯入程式碼",
            "Switch All Team Code": "切換所有隊伍程式碼",
            "Switch all teams to built in code?": "將所有隊伍切換為內建程式碼？",
            "Switch all teams to imported code?": "將所有隊伍切換為匯入程式碼？",
            "No team has imported code to switch.": "沒有已匯入程式碼的隊伍可切換。",
            "Switched {count} teams to {target}.": "已將 {count} 個隊伍切換為{target}。",
            "Skipped {count} teams that never imported code.": "已跳過 {count} 個未匯入程式碼的隊伍。",
            "Failed {count} teams.": "{count} 個隊伍切換失敗。",
            "Switch every team between imported and built in code": "在所有隊伍的匯入程式碼與內建程式碼之間一鍵切換",
            "Imported code is in effect": "生效程式碼：匯入程式碼",
            "Built in code is in effect": "生效程式碼：內建程式碼",
            "Never imported code, skipped by Switch All": "未匯入過程式碼，切換全部時會跳過",
            "Reset this character to built in code for this team?": "將此角色在此隊伍中重設為內建程式碼？",
            "The whole team's current code is now its imported code.": "整個隊伍的目前程式碼已成為匯入程式碼。",
            "Replace Imported Code": "取代匯入程式碼",
            "This team runs built in code. Saving makes the whole team's current code its imported code and replaces the imported code of: {names}": "該隊伍目前使用內建程式碼。儲存後，整個隊伍的目前程式碼將成為匯入程式碼，並取代以下角色的匯入程式碼：{names}",
            "The current code of {names} is neither the built in nor the imported code of this team and is lost when switching.": "{names} 的目前程式碼既不是該隊伍的內建程式碼，也不是匯入程式碼，切換後將遺失。",
            "Keep as Imported Code and Switch": "儲存為匯入程式碼並切換",
            "Skipped {count} teams whose current code is not kept as imported code, switch them one by one.": "已跳過 {count} 個目前程式碼未儲存為匯入程式碼的隊伍，請逐一切換。",
            "Partially Completed": "部分完成",
            "Workshop data source is unavailable. The original repository is offline and no mirror responded.": "工坊資料來源無法使用：原倉庫已下線，鏡像也沒有回應。",
            "All fields are required.": "所有欄位都必須填寫。",
            "Ask AI": "詢問 AI",
            "Ask AI template copied. Paste it into an AI chatbot.": "已複製 Ask AI 範本，貼到 AI 對話視窗即可。",
            "Character Code": "角色程式碼",
            "Choose Export Folder": "選擇匯出資料夾",
            "Confirm Import": "確認匯入",
            "Copied": "已複製",
            "Create Team": "新增隊伍",
            "Create or import a team to edit character code.": "新增或匯入隊伍後即可編輯角色程式碼。",
            "Delete Team": "刪除隊伍",
            "Discard unsaved character code changes?": "放棄未儲存的角色程式碼變更？",
            "Export Current": "匯出目前",
            "Export Selected": "匯出選取",
            "Export Team": "匯出隊伍",
            "Import Team": "匯入隊伍",
            "Importing will override the local code for this team.": "匯入會覆寫此隊伍的本機程式碼。",
            "Missing Information": "資訊不完整",
            "Name": "名稱",
            "No current team detected.": "未偵測到目前隊伍。",
            "Permanently delete the team {team}?": "永久刪除隊伍 {team}？",
            "Reset to Built In": "重設為內建程式碼",
            "Save changes before exporting.": "請先儲存變更再匯出。",
            "Saved and reloaded": "已儲存並重新載入",
            "Select 3 different characters": "選擇 3 個不同的角色",
            "Team Info": "隊伍資訊",
            "Team character code saved and reloaded for the matching team.": "隊伍角色程式碼已儲存，並已為相符的隊伍重新載入。",
            "Team character code saved.": "隊伍角色程式碼已儲存。",
            "Team created.": "隊伍已建立。",
            "Team deleted.": "隊伍已刪除。",
            "Team exported to {path}": "隊伍已匯出至 {path}",
            "Team imported and reloaded for the matching team.": "隊伍已匯入，並已為相符的隊伍重新載入。",
            "Team imported.": "隊伍已匯入。",
            "Teams": "隊伍",
            "The archive is for a different team.": "此壓縮檔屬於另一個隊伍。",
            "Unsaved Changes": "未儲存的變更",
            "Unsaved changes": "未儲存的變更",
            "Upload Team": "上傳隊伍",
            "Workshop": "工作坊",
            "Workshop Error": "工作坊錯誤",
            "Workshop archive is too large.": "工作坊壓縮檔過大。",
            "Workshop download URL is invalid.": "工作坊下載網址無效。",
            "Workshop response is invalid.": "工作坊回應無效。",
            "Workshop response is too large.": "工作坊回應過大。",
            "Workshop returned a different team.": "工作坊回傳的是另一個隊伍。",
            "Zip files (*.zip)": "ZIP 檔案 (*.zip)",
            "Cancel": "取消",
            "Error": "錯誤",
            "Export": "匯出",
            "Invalid Team Archive": "無效的隊伍壓縮檔",
            "Reset Character Code": "重設角色程式碼",
            "Save": "儲存",
            "Success": "成功",
        },
        "ja_JP": {
            "Search by team, character, author or description...": "チーム、キャラクター、作者、説明を検索...",
            "All Characters": "すべてのキャラクター",
            "Character:": "キャラクター:",
            "Scene": "シーン",
            "All Scenes": "すべてのシーン",
            "All Sources": "すべてのソース",
            "Source": "ソース",
            "Refresh": "更新",
            "Loading...": "読み込み中…",
            "Downloading...": "取得中…",
            "Imported": "導入済",
            "Team Loadout": "チーム構成",
            "Any Slot": "編成順不問",
            "Slot {slot}": "{slot}番目",
            "Signature": "モチーフ",
            "Any Weapon": "武器不問",
            "ER {er}%": "共鳴効率 {er}%",
            "S{chain}": "{chain}凸",
            "R{refine}": "ランク{refine}",
            "Already imported this version. Click to re-import.": "このバージョンは導入済みです。クリックして再インポートできます。",
            "Local team has imported code ({info}). Importing will override it.": "ローカルにこのチームの導入済みコード（{info}）があります。インポートすると上書きされます。",
            "Combat Settings": "戦闘設定",
            "Start combat on F key": "F キーで戦闘開始",
            "Start immediately when pressing physical F in Tower, Matrix, Wastes or domains (Open World and Echo absorb are ignored).": "逆境深塔・マトリクス・廃墟・秘境で物理 F キーを押すと、ロックオンや HP バーを待たずに戦闘開始（オープンワールドや音骸吸収は自動除外）。",
            "Delay after F (s)": "F キー後の待機 (秒)",
            "Wait before starting the rotation to align with enemy spawn (0 = immediate).": "F を押してからローテーション開始までの待機秒数（0 = 即時開始、推奨 0.35）。",
            "No-target grace (s)": "未ロック維持上限 (秒)",
            "Keep running the rotation while waiting for initial lock-on (0 = hold indefinitely).": "F 開始後に未ロック状態でも戦闘継続する猶予時間（0 = ロックオンまで維持）。",
            "Auto stop & reset on restart": "リトライ・離脱時に自動停止＆開幕リセット",
            "Stop immediately on pause menu or loading screen and reset character instances so the next fight restarts cleanly.": "ポーズ画面・ロード画面・戦闘終了を検知すると即座に停止してキャラ状態を初期化し、次回も開幕ローテーションから開始します。",
            "Combat settings saved.": "戦闘設定を保存しました（即時反映）。",
            "F-start: On ({delay:.2f}s, grace {grace:.0f}s)": "F 開始：オン（待機 {delay:.2f}s・猶予 {grace:.0f}s）",
            "F-start: Off": "F 開始：オフ",
            "Current team only ({count})": "現在のチームのみ({count})",
            "Current team: {team}": "現在のチーム：{team}",
            "Matrix": "マトリクス",
            "Tower": "逆境深塔",
            "Wastes": "廃墟",
            "Farm 4C": "4C周回",
            "General": "汎用",
            "{count} configurations": "{count} 件の構成",
            "No shared code matches the search criteria.": "検索条件に一致する共有コードが見つかりません。",
            "Team Workshop": "チームワークショップ",
            "{team_name} - Team Workshop": "{team_name} - チームワークショップ",
            "Configuration Details": "構成の詳細",
            "Team": "チーム",
            "Description": "説明",
            "Author": "作者",
            "Version": "バージョン",
            "Modified": "更新日時",
            "Action": "操作",
            "Import": "インポート",
            "Close": "閉じる",
            "Switch to Built In Code": "組み込みコードに切り替え",
            "Switch to Imported Code": "インポートしたコードに切り替え",
            "Switch Character Code": "キャラクターコードの切り替え",
            "Switch the whole team to built in code?": "チーム全体を組み込みコードに切り替えますか？",
            "Switch the whole team to imported code?": "チーム全体をインポートしたコードに切り替えますか？",
            "Switch": "切り替え",
            "Switched to {target}.": "{target}に切り替えました。",
            "Switched to {target} and reloaded for the matching team.": "{target}に切り替え、該当チーム向けに再読み込みしました。",
            "built in code": "組み込みコード",
            "imported code": "インポートしたコード",
            "Save and Switch": "保存して切り替え",
            "Discard and Switch": "保存せずに切り替え",
            "Save the current character code changes before switching?": "切り替える前に現在のキャラクターコードの変更を保存しますか？",
            "Switch All to Built In Code": "すべてを組み込みコードに切り替え",
            "Switch All to Imported Code": "すべてをインポートしたコードに切り替え",
            "Switch All Team Code": "すべてのチームのコードを切り替え",
            "Switch all teams to built in code?": "すべてのチームを組み込みコードに切り替えますか？",
            "Switch all teams to imported code?": "すべてのチームをインポートしたコードに切り替えますか？",
            "No team has imported code to switch.": "インポートしたコードを持つチームがありません。",
            "Switched {count} teams to {target}.": "{count} 個のチームを{target}に切り替えました。",
            "Skipped {count} teams that never imported code.": "コードをインポートしていない {count} 個のチームをスキップしました。",
            "Failed {count} teams.": "{count} 個のチームの切り替えに失敗しました。",
            "Switch every team between imported and built in code": "すべてのチームのインポートコードと組み込みコードを一括で切り替えます",
            "Imported code is in effect": "有効なコード：インポートしたコード",
            "Built in code is in effect": "有効なコード：組み込みコード",
            "Never imported code, skipped by Switch All": "コードをインポートしていないため、一括切り替えではスキップされます",
            "Reset this character to built in code for this team?": "このキャラクターをこのチームの内蔵コードにリセットしますか？",
            "The whole team's current code is now its imported code.": "チーム全体の現在のコードがインポートしたコードになりました。",
            "Replace Imported Code": "インポートしたコードを置き換え",
            "This team runs built in code. Saving makes the whole team's current code its imported code and replaces the imported code of: {names}": "このチームは組み込みコードで動作しています。保存すると、チーム全体の現在のコードがインポートしたコードになり、次のキャラクターのインポートしたコードが置き換えられます：{names}",
            "The current code of {names} is neither the built in nor the imported code of this team and is lost when switching.": "{names} の現在のコードは、このチームの組み込みコードでもインポートしたコードでもないため、切り替えると失われます。",
            "Keep as Imported Code and Switch": "インポートしたコードとして保存して切り替え",
            "Skipped {count} teams whose current code is not kept as imported code, switch them one by one.": "現在のコードがインポートしたコードとして保存されていない {count} 個のチームをスキップしました。個別に切り替えてください。",
            "Partially Completed": "一部完了",
            "Workshop data source is unavailable. The original repository is offline and no mirror responded.": "ワークショップのデータソースを利用できません。元のリポジトリはオフラインで、ミラーも応答しませんでした。",
            "All fields are required.": "すべての項目を入力してください。",
            "Ask AI": "AIに相談",
            "Ask AI template copied. Paste it into an AI chatbot.": "Ask AI テンプレートをコピーしました。AI チャットに貼り付けてください。",
            "Character Code": "キャラクターコード",
            "Choose Export Folder": "エクスポート先フォルダーを選択",
            "Confirm Import": "インポートの確認",
            "Copied": "コピーしました",
            "Create Team": "チーム作成",
            "Create or import a team to edit character code.": "チームを作成またはインポートすると、キャラクターコードを編集できます。",
            "Delete Team": "チーム削除",
            "Discard unsaved character code changes?": "未保存のキャラクターコードの変更を破棄しますか？",
            "Export Current": "現在のチームをエクスポート",
            "Export Selected": "選択項目をエクスポート",
            "Export Team": "チームをエクスポート",
            "Import Team": "チームをインポート",
            "Importing will override the local code for this team.": "インポートすると、このチームのローカルコードが上書きされます。",
            "Missing Information": "入力不足",
            "Name": "名前",
            "No current team detected.": "現在のチームが見つかりません。",
            "Permanently delete the team {team}?": "チーム {team} を完全に削除しますか？",
            "Reset to Built In": "組み込みコードに戻す",
            "Save changes before exporting.": "エクスポートする前に変更を保存してください。",
            "Saved and reloaded": "保存して再読み込みしました",
            "Select 3 different characters": "異なる 3 体のキャラクターを選択",
            "Team Info": "チーム情報",
            "Team character code saved and reloaded for the matching team.": "チームのキャラクターコードを保存し、該当チーム向けに再読み込みしました。",
            "Team character code saved.": "チームのキャラクターコードを保存しました。",
            "Team created.": "チームを作成しました。",
            "Team deleted.": "チームを削除しました。",
            "Team exported to {path}": "チームを {path} にエクスポートしました",
            "Team imported and reloaded for the matching team.": "チームをインポートし、該当チーム向けに再読み込みしました。",
            "Team imported.": "チームをインポートしました。",
            "Teams": "チーム",
            "The archive is for a different team.": "このアーカイブは別のチームのものです。",
            "Unsaved Changes": "未保存の変更",
            "Unsaved changes": "未保存の変更",
            "Upload Team": "チームをアップロード",
            "Workshop": "ワークショップ",
            "Workshop Error": "ワークショップのエラー",
            "Workshop archive is too large.": "ワークショップのアーカイブが大きすぎます。",
            "Workshop download URL is invalid.": "ワークショップのダウンロード URL が無効です。",
            "Workshop response is invalid.": "ワークショップの応答が無効です。",
            "Workshop response is too large.": "ワークショップの応答が大きすぎます。",
            "Workshop returned a different team.": "ワークショップから別のチームが返されました。",
            "Zip files (*.zip)": "ZIP ファイル (*.zip)",
            "Cancel": "キャンセル",
            "Error": "エラー",
            "Export": "エクスポート",
            "Invalid Team Archive": "無効なチームアーカイブ",
            "Reset Character Code": "キャラクターコードをリセット",
            "Save": "保存",
            "Success": "成功",
        },
        "ko_KR": {
            "Search by team, character, author or description...": "파티, 캐릭터, 제작자 또는 설명 검색...",
            "All Characters": "모든 캐릭터",
            "Character:": "캐릭터:",
            "Scene": "콘텐츠",
            "All Scenes": "모든 콘텐츠",
            "All Sources": "모든 소스",
            "Source": "소스",
            "Refresh": "새로고침",
            "Loading...": "불러오는 중…",
            "Downloading...": "받는 중…",
            "Imported": "가져옴",
            "Team Loadout": "파티 구성",
            "Any Slot": "위치 무관",
            "Slot {slot}": "{slot}번",
            "Signature": "전용 무기",
            "Any Weapon": "무기 무관",
            "ER {er}%": "공명 효율 {er}%",
            "S{chain}": "{chain}돌",
            "R{refine}": "재련 {refine}",
            "Already imported this version. Click to re-import.": "이 버전을 이미 가져왔습니다. 클릭하여 다시 가져올 수 있습니다.",
            "Local team has imported code ({info}). Importing will override it.": "로컬에 이 파티의 가져온 코드({info})가 있습니다. 가져오면 덮어씁니다.",
            "Combat Settings": "전투 설정",
            "Start combat on F key": "F 키로 전투 시작",
            "Start immediately when pressing physical F in Tower, Matrix, Wastes or domains (Open World and Echo absorb are ignored).": "역경의 탑·매트릭스·폐허·던전에서 물리 F 키를 누르면 타겟 고정이나 체력바를 기다리지 않고 바로 전투 시작 (오픈월드 및 에코 흡수는 자동 제외).",
            "Delay after F (s)": "F 키 후 대기 (초)",
            "Wait before starting the rotation to align with enemy spawn (0 = immediate).": "F 입력 후 사이클 시작 전 대기 시간 (0 = 즉시 시작, 권장 0.35).",
            "No-target grace (s)": "미고정 유지 시간 (초)",
            "Keep running the rotation while waiting for initial lock-on (0 = hold indefinitely).": "F 시작 후 타겟이 고정되지 않아도 전투를 유지하는 보호 시간 (0 = 고정될 때까지 유지).",
            "Auto stop & reset on restart": "재도전 / 이탈 시 자동 중지 및 오프닝 초기화",
            "Stop immediately on pause menu or loading screen and reset character instances so the next fight restarts cleanly.": "일시정지 메뉴·로딩 화면·전투 종료 시 즉시 중지하고 파티 상태를 초기화해 다음 전투도 오프닝부터 시작합니다.",
            "Combat settings saved.": "전투 설정을 저장했습니다 (즉시 적용).",
            "F-start: On ({delay:.2f}s, grace {grace:.0f}s)": "F 시작: 켜짐 (대기 {delay:.2f}s · 보호 {grace:.0f}s)",
            "F-start: Off": "F 시작: 꺼짐",
            "Current team only ({count})": "현재 파티만({count})",
            "Current team: {team}": "현재 파티: {team}",
            "Matrix": "매트릭스",
            "Tower": "역경의 탑",
            "Wastes": "폐허",
            "Farm 4C": "4C 파밍",
            "General": "범용",
            "{count} configurations": "{count}개 구성",
            "No shared code matches the search criteria.": "검색 조건과 일치하는 공유 코드가 없습니다.",
            "Team Workshop": "파티 창작마당",
            "{team_name} - Team Workshop": "{team_name} - 파티 창작마당",
            "Configuration Details": "구성 상세 정보",
            "Team": "파티",
            "Description": "설명",
            "Author": "제작자",
            "Version": "버전",
            "Modified": "수정일",
            "Action": "동작",
            "Import": "가져오기",
            "Close": "닫기",
            "Switch to Built In Code": "내장 코드로 전환",
            "Switch to Imported Code": "가져온 코드로 전환",
            "Switch Character Code": "캐릭터 코드 전환",
            "Switch the whole team to built in code?": "파티 전체를 내장 코드로 전환하시겠습니까?",
            "Switch the whole team to imported code?": "파티 전체를 가져온 코드로 전환하시겠습니까?",
            "Switch": "전환",
            "Switched to {target}.": "{target}(으)로 전환했습니다.",
            "Switched to {target} and reloaded for the matching team.": "{target}(으)로 전환하고 해당 파티에 다시 불러왔습니다.",
            "built in code": "내장 코드",
            "imported code": "가져온 코드",
            "Save and Switch": "저장 후 전환",
            "Discard and Switch": "저장하지 않고 전환",
            "Save the current character code changes before switching?": "전환하기 전에 현재 캐릭터 코드 변경 사항을 저장하시겠습니까?",
            "Switch All to Built In Code": "모두 내장 코드로 전환",
            "Switch All to Imported Code": "모두 가져온 코드로 전환",
            "Switch All Team Code": "모든 팀 코드 전환",
            "Switch all teams to built in code?": "모든 팀을 내장 코드로 전환하시겠습니까?",
            "Switch all teams to imported code?": "모든 팀을 가져온 코드로 전환하시겠습니까?",
            "No team has imported code to switch.": "가져온 코드가 있는 팀이 없습니다.",
            "Switched {count} teams to {target}.": "{count}개 팀을 {target}(으)로 전환했습니다.",
            "Skipped {count} teams that never imported code.": "코드를 가져오지 않은 {count}개 팀을 건너뛰었습니다.",
            "Failed {count} teams.": "{count}개 팀 전환에 실패했습니다.",
            "Switch every team between imported and built in code": "모든 팀의 가져온 코드와 내장 코드를 한 번에 전환합니다",
            "Imported code is in effect": "적용 중인 코드: 가져온 코드",
            "Built in code is in effect": "적용 중인 코드: 내장 코드",
            "Never imported code, skipped by Switch All": "코드를 가져온 적이 없어 전체 전환에서 건너뜁니다",
            "Reset this character to built in code for this team?": "이 캐릭터를 이 파티의 내장 코드로 초기화할까요?",
            "The whole team's current code is now its imported code.": "팀 전체의 현재 코드가 가져온 코드가 되었습니다.",
            "Replace Imported Code": "가져온 코드 교체",
            "This team runs built in code. Saving makes the whole team's current code its imported code and replaces the imported code of: {names}": "이 팀은 내장 코드를 사용 중입니다. 저장하면 팀 전체의 현재 코드가 가져온 코드가 되며, 다음 캐릭터의 가져온 코드를 교체합니다: {names}",
            "The current code of {names} is neither the built in nor the imported code of this team and is lost when switching.": "{names}의 현재 코드는 이 팀의 내장 코드도 가져온 코드도 아니므로 전환하면 사라집니다.",
            "Keep as Imported Code and Switch": "가져온 코드로 저장 후 전환",
            "Skipped {count} teams whose current code is not kept as imported code, switch them one by one.": "현재 코드가 가져온 코드로 저장되지 않은 {count}개 팀을 건너뛰었습니다. 하나씩 전환하세요.",
            "Partially Completed": "일부 완료",
            "Workshop data source is unavailable. The original repository is offline and no mirror responded.": "창작마당 데이터 소스를 사용할 수 없습니다. 원본 저장소가 오프라인이어서 미러도 응답하지 않았습니다.",
            "All fields are required.": "모든 항목을 입력해야 합니다.",
            "Ask AI": "AI에게 묻기",
            "Ask AI template copied. Paste it into an AI chatbot.": "Ask AI 템플릿을 복사했습니다. AI 채팅에 붙여넣으세요.",
            "Character Code": "캐릭터 코드",
            "Choose Export Folder": "내보낼 폴더 선택",
            "Confirm Import": "가져오기 확인",
            "Copied": "복사됨",
            "Create Team": "팀 만들기",
            "Create or import a team to edit character code.": "팀을 만들거나 가져오면 캐릭터 코드를 편집할 수 있습니다.",
            "Delete Team": "팀 삭제",
            "Discard unsaved character code changes?": "저장하지 않은 캐릭터 코드 변경 사항을 버릴까요?",
            "Export Current": "현재 팀 내보내기",
            "Export Selected": "선택 항목 내보내기",
            "Export Team": "팀 내보내기",
            "Import Team": "팀 가져오기",
            "Importing will override the local code for this team.": "가져오면 이 팀의 로컬 코드를 덮어씁니다.",
            "Missing Information": "정보 부족",
            "Name": "이름",
            "No current team detected.": "현재 팀을 찾을 수 없습니다.",
            "Permanently delete the team {team}?": "팀 {team}을(를) 완전히 삭제할까요?",
            "Reset to Built In": "내장 코드로 초기화",
            "Save changes before exporting.": "내보내기 전에 변경 사항을 저장하세요.",
            "Saved and reloaded": "저장하고 다시 불러왔습니다",
            "Select 3 different characters": "서로 다른 캐릭터 3명 선택",
            "Team Info": "팀 정보",
            "Team character code saved and reloaded for the matching team.": "팀 캐릭터 코드를 저장하고 해당 팀에 다시 불러왔습니다.",
            "Team character code saved.": "팀 캐릭터 코드를 저장했습니다.",
            "Team created.": "팀을 만들었습니다.",
            "Team deleted.": "팀을 삭제했습니다.",
            "Team exported to {path}": "팀을 {path}에(으)로 내보냈습니다",
            "Team imported and reloaded for the matching team.": "팀을 가져오고 해당 팀에 다시 불러왔습니다.",
            "Team imported.": "팀을 가져왔습니다.",
            "Teams": "팀",
            "The archive is for a different team.": "이 압축 파일은 다른 팀의 것입니다.",
            "Unsaved Changes": "저장하지 않은 변경 사항",
            "Unsaved changes": "저장하지 않은 변경 사항",
            "Upload Team": "팀 업로드",
            "Workshop": "창작마당",
            "Workshop Error": "창작마당 오류",
            "Workshop archive is too large.": "창작마당 압축 파일이 너무 큽니다.",
            "Workshop download URL is invalid.": "창작마당 다운로드 URL이 올바르지 않습니다.",
            "Workshop response is invalid.": "창작마당 응답이 올바르지 않습니다.",
            "Workshop response is too large.": "창작마당 응답이 너무 큽니다.",
            "Workshop returned a different team.": "창작마당에서 다른 팀을 반환했습니다.",
            "Zip files (*.zip)": "ZIP 파일 (*.zip)",
            "Cancel": "취소",
            "Error": "오류",
            "Export": "내보내기",
            "Invalid Team Archive": "잘못된 팀 압축 파일",
            "Reset Character Code": "캐릭터 코드 초기화",
            "Save": "저장",
            "Success": "성공",
        },
        "es_ES": {
            "Search by team, character, author or description...": "Buscar por equipo, personaje, autor o descripción...",
            "All Characters": "Todos los personajes",
            "Character:": "Personaje:",
            "Scene": "Escenario",
            "All Scenes": "Todos los escenarios",
            "All Sources": "Todas las fuentes",
            "Source": "Fuente",
            "Refresh": "Actualizar",
            "Loading...": "Cargando...",
            "Downloading...": "Descargando...",
            "Imported": "Importado",
            "Team Loadout": "Configuración del equipo",
            "Any Slot": "Cualquier posición",
            "Slot {slot}": "Pos. {slot}",
            "Signature": "Arma firma",
            "Any Weapon": "Cualquier arma",
            "ER {er}%": "ER {er}%",
            "S{chain}": "S{chain}",
            "R{refine}": "R{refine}",
            "Already imported this version. Click to re-import.": "Ya importaste esta versión. Haz clic para volver a importar.",
            "Local team has imported code ({info}). Importing will override it.": "El equipo local ya tiene código importado ({info}). Al importar se sobrescribirá.",
            "Combat Settings": "Ajustes de combate",
            "Start combat on F key": "Iniciar combate con la tecla F",
            "Start immediately when pressing physical F in Tower, Matrix, Wastes or domains (Open World and Echo absorb are ignored).": "Inicia el combate al pulsar F en Torre, Matriz, Páramo o dominios sin esperar bloqueo ni barra de vida (ignora mundo abierto y absorción de ecos).",
            "Delay after F (s)": "Espera tras F (s)",
            "Wait before starting the rotation to align with enemy spawn (0 = immediate).": "Espera antes de iniciar la rotación para alinear la aparición de enemigos (0 = inmediato).",
            "No-target grace (s)": "Espera sin objetivo (s)",
            "Keep running the rotation while waiting for initial lock-on (0 = hold indefinitely).": "Mantiene la rotación activa antes de fijar objetivo (0 = esperar indefinidamente).",
            "Auto stop & reset on restart": "Detener y reiniciar rotación al reintentar",
            "Stop immediately on pause menu or loading screen and reset character instances so the next fight restarts cleanly.": "Detiene el combate en el menú de pausa o pantalla de carga y reinicia los personajes para empezar desde la apertura.",
            "Combat settings saved.": "Ajustes de combate guardados.",
            "F-start: On ({delay:.2f}s, grace {grace:.0f}s)": "Inicio con F: Activado ({delay:.2f}s, espera {grace:.0f}s)",
            "F-start: Off": "Inicio con F: Desactivado",
            "Current team only ({count})": "Solo equipo actual ({count})",
            "Current team: {team}": "Equipo actual: {team}",
            "Matrix": "Matriz",
            "Tower": "Torre",
            "Wastes": "Páramo",
            "Farm 4C": "Farm 4C",
            "General": "General",
            "{count} configurations": "{count} configuraciones",
            "No shared code matches the search criteria.": "No se encontraron códigos compartidos que coincidan.",
            "Team Workshop": "Taller de equipos",
            "{team_name} - Team Workshop": "{team_name} - Taller de equipos",
            "Configuration Details": "Detalles de configuración",
            "Team": "Equipo",
            "Description": "Descripción",
            "Author": "Autor",
            "Version": "Versión",
            "Modified": "Modificado",
            "Action": "Acción",
            "Import": "Importar",
            "Close": "Cerrar",
            "Switch to Built In Code": "Cambiar a código integrado",
            "Switch to Imported Code": "Cambiar a código importado",
            "Switch Character Code": "Cambiar código del personaje",
            "Switch the whole team to built in code?": "¿Cambiar todo el equipo al código integrado?",
            "Switch the whole team to imported code?": "¿Cambiar todo el equipo al código importado?",
            "Switch": "Cambiar",
            "Switched to {target}.": "Cambiado a {target}.",
            "Switched to {target} and reloaded for the matching team.": "Cambiado a {target} y recargado para el equipo correspondiente.",
            "built in code": "código integrado",
            "imported code": "código importado",
            "Save and Switch": "Guardar y cambiar",
            "Discard and Switch": "Descartar y cambiar",
            "Save the current character code changes before switching?": "¿Guardar los cambios del código del personaje actual antes de cambiar?",
            "Switch All to Built In Code": "Cambiar todo a código integrado",
            "Switch All to Imported Code": "Cambiar todo a código importado",
            "Switch All Team Code": "Cambiar el código de todos los equipos",
            "Switch all teams to built in code?": "¿Cambiar todos los equipos a código integrado?",
            "Switch all teams to imported code?": "¿Cambiar todos los equipos a código importado?",
            "No team has imported code to switch.": "No hay equipos con código importado para cambiar.",
            "Switched {count} teams to {target}.": "Se cambiaron {count} equipos a {target}.",
            "Skipped {count} teams that never imported code.": "Se omitieron {count} equipos que nunca importaron código.",
            "Failed {count} teams.": "{count} equipos no se pudieron cambiar.",
            "Switch every team between imported and built in code": "Cambia todos los equipos entre código importado y código integrado",
            "Imported code is in effect": "Código en vigor: importado",
            "Built in code is in effect": "Código en vigor: integrado",
            "Never imported code, skipped by Switch All": "Nunca importó código; el cambio global lo omitirá",
            "Reset this character to built in code for this team?": "¿Restablecer este personaje al código integrado en este equipo?",
            "The whole team's current code is now its imported code.": "El código actual de todo el equipo es ahora su código importado.",
            "Replace Imported Code": "Reemplazar código importado",
            "This team runs built in code. Saving makes the whole team's current code its imported code and replaces the imported code of: {names}": "Este equipo usa el código integrado. Al guardar, el código actual de todo el equipo pasa a ser su código importado y reemplaza el código importado de: {names}",
            "The current code of {names} is neither the built in nor the imported code of this team and is lost when switching.": "El código actual de {names} no es ni el código integrado ni el importado de este equipo y se perderá al cambiar.",
            "Keep as Imported Code and Switch": "Guardar como código importado y cambiar",
            "Skipped {count} teams whose current code is not kept as imported code, switch them one by one.": "Se omitieron {count} equipos cuyo código actual no está guardado como código importado; cámbialos uno por uno.",
            "Partially Completed": "Completado parcialmente",
            "Workshop data source is unavailable. The original repository is offline and no mirror responded.": "La fuente de datos del taller no está disponible. El repositorio original está fuera de línea y ningún espejo respondió.",
            "All fields are required.": "Todos los campos son obligatorios.",
            "Ask AI": "Preguntar a la IA",
            "Ask AI template copied. Paste it into an AI chatbot.": "Plantilla de Ask AI copiada. Pégala en un chat de IA.",
            "Character Code": "Código del personaje",
            "Choose Export Folder": "Elegir carpeta de exportación",
            "Confirm Import": "Confirmar importación",
            "Copied": "Copiado",
            "Create Team": "Crear equipo",
            "Create or import a team to edit character code.": "Crea o importa un equipo para editar el código del personaje.",
            "Delete Team": "Eliminar equipo",
            "Discard unsaved character code changes?": "¿Descartar los cambios no guardados del código del personaje?",
            "Export Current": "Exportar actual",
            "Export Selected": "Exportar seleccionados",
            "Export Team": "Exportar equipo",
            "Import Team": "Importar equipo",
            "Importing will override the local code for this team.": "Al importar se sobrescribirá el código local de este equipo.",
            "Missing Information": "Información incompleta",
            "Name": "Nombre",
            "No current team detected.": "No se detectó ningún equipo actual.",
            "Permanently delete the team {team}?": "¿Eliminar permanentemente el equipo {team}?",
            "Reset to Built In": "Restablecer al código integrado",
            "Save changes before exporting.": "Guarda los cambios antes de exportar.",
            "Saved and reloaded": "Guardado y recargado",
            "Select 3 different characters": "Selecciona 3 personajes diferentes",
            "Team Info": "Información del equipo",
            "Team character code saved and reloaded for the matching team.": "Código del personaje del equipo guardado y recargado para el equipo correspondiente.",
            "Team character code saved.": "Código del personaje del equipo guardado.",
            "Team created.": "Equipo creado.",
            "Team deleted.": "Equipo eliminado.",
            "Team exported to {path}": "Equipo exportado a {path}",
            "Team imported and reloaded for the matching team.": "Equipo importado y recargado para el equipo correspondiente.",
            "Team imported.": "Equipo importado.",
            "Teams": "Equipos",
            "The archive is for a different team.": "El archivo corresponde a otro equipo.",
            "Unsaved Changes": "Cambios sin guardar",
            "Unsaved changes": "Cambios sin guardar",
            "Upload Team": "Subir equipo",
            "Workshop": "Taller",
            "Workshop Error": "Error del taller",
            "Workshop archive is too large.": "El archivo del taller es demasiado grande.",
            "Workshop download URL is invalid.": "La URL de descarga del taller no es válida.",
            "Workshop response is invalid.": "La respuesta del taller no es válida.",
            "Workshop response is too large.": "La respuesta del taller es demasiado grande.",
            "Workshop returned a different team.": "El taller devolvió otro equipo.",
            "Zip files (*.zip)": "Archivos ZIP (*.zip)",
            "Cancel": "Cancelar",
            "Error": "Error",
            "Export": "Exportar",
            "Invalid Team Archive": "Archivo de equipo no válido",
            "Reset Character Code": "Restablecer código del personaje",
            "Save": "Guardar",
            "Success": "Éxito",
        },
    }

    table = _locale_table(_locale_fallbacks, locale_str)
    if table is not None:
        # Some source strings are assembled from several adjacent literals and
        # picked up a stray space, so look the stripped text up as well.
        for candidate in (message, message.strip()):
            if candidate in table:
                return table[candidate]

    # Default to English (source text)
    return message


def confirmation_dialog(title, content, parent):
    return Dialog(parent, title, content)


def show_info_bar(parent, message, title=None, error=False):
    show_toast(parent, message, title=title, tone="danger" if error else "success")


class TranslatedDialog(Dialog):
    def __init__(self, parent, width=440):
        super().__init__(parent, "", width=width)

    def tr(self, message):
        return translate_ui(message)

    def set_dialog_title(self, title):
        self.setWindowTitle(title)
        self.title_label.setText(title)

    def add_field(self, label, value):
        label_widget = QLabel(label, self.panel)
        value_widget = QLabel(str(value), self.panel)
        value_widget.setWordWrap(True)
        self.body.addWidget(label_widget)
        self.body.addWidget(value_widget)
        return value_widget


def workshop_team_slug(team):
    names = sorted((
        re.sub(r"[^A-Za-z0-9-]+", "_", get_english_char_name(name)).strip("_")
        for name in normalize_team(team)
    ), key=str.casefold)
    return "_".join(names)


def workshop_team_urls(team):
    slug = quote(workshop_team_slug(team), safe="_-")
    return tuple(url.format(slug=slug) for url in WORKSHOP_TEAM_URLS)


def workshop_team_url(team):
    return workshop_team_urls(team)[0]


def _workshop_proxy_prefix():
    """Read optional GitHub proxy prefix saved by ok_plugin_workshop if installed."""
    try:
        cfg_path = Path.cwd() / "configs" / "ok_plugin_workshop_settings.json"
        if cfg_path.is_file():
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            prefix = str(data.get("github_proxy") or "").strip()
            if prefix:
                if not prefix.startswith(("http://", "https://")):
                    prefix = "https://" + prefix
                if not prefix.endswith("/"):
                    prefix += "/"
                return prefix
    except Exception:
        pass
    return ""


def _raw_github_to_jsdelivr(url):
    """Map raw.githubusercontent.com URLs to cdn.jsdelivr.net fallback mirrors."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() != "raw.githubusercontent.com":
        return ""
    match = re.match(r"^/([^/]+)/([^/]+)/(?:refs/heads/)?([^/]+)/(.+)$", parsed.path)
    if not match:
        return ""
    owner, repo, branch, path = match.groups()
    return f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}"


def _workshop_request_urls(url):
    prefix = _workshop_proxy_prefix()
    parsed = urlparse(url)
    candidates = []
    if prefix and parsed.scheme == "https" and parsed.netloc.lower() in {"github.com", "raw.githubusercontent.com"}:
        candidates.append(prefix + url)
    candidates.append(url)
    jsdelivr = _raw_github_to_jsdelivr(url)
    if jsdelivr:
        candidates.append(jsdelivr)
    return tuple(dict.fromkeys(candidates))


def fetch_workshop_json(urls, limit, timeout=8):
    """Return ``(payload, matched_url)`` from the first responsive URL."""
    failures = []
    tried = set()
    for base_url in urls:
        for req_url in _workshop_request_urls(base_url):
            if req_url in tried:
                continue
            tried.add(req_url)
            logger.info(f"char code workshop request: {req_url}")
            try:
                with urlopen(Request(req_url, headers={"User-Agent": WORKSHOP_USER_AGENT}), timeout=timeout) as response:
                    content = response.read(limit + 1)
            except HTTPError as error:
                failures.append(f"{req_url}: HTTP {error.code}")
                continue
            except OSError as error:
                failures.append(f"{req_url}: {error}")
                continue
            if len(content) > limit:
                raise ValueError(translate_ui("Workshop response is too large."))
            try:
                return json.loads(content.decode("utf-8")), base_url
            except (UnicodeDecodeError, json.JSONDecodeError):
                failures.append(f"{req_url}: invalid JSON")
                continue
    logger.warning(f"char code workshop sources failed: {failures}")
    raise ValueError(translate_ui(
        "Workshop data source is unavailable. The original repository is offline and no mirror responded."))


def _extract_codes_from_payload(payload, source_name, base_url):
    if not isinstance(payload, dict) or not isinstance(payload.get("teams"), list):
        raise ValueError(translate_ui("Workshop response is invalid."))
    extracted = []
    for team_entry in payload["teams"]:
        if not isinstance(team_entry, dict):
            continue
        team_str = team_entry.get("team", "")
        members = team_entry.get("members", [])
        codes = team_entry.get("codes", [])
        for code in codes:
            if not isinstance(code, dict):
                continue
            item = dict(code)
            if "team" not in item or not item["team"]:
                item["team"] = team_str
            if "members" not in item or not item["members"]:
                item["members"] = members
            item["_source"] = source_name
            item["_base_url"] = base_url
            extracted.append(item)
    return extracted


def get_cached_workshop_teams():
    cached = _WORKSHOP_CACHE.get("codes")
    if cached is not None and (time.monotonic() - float(_WORKSHOP_CACHE.get("fetched_at") or 0.0)) < WORKSHOP_CACHE_TTL:
        return list(cached)
    return None


def fetch_all_workshop_teams(force_refresh=False):
    """Fetch coco-ww and ok-ww snapshot sources in parallel with 5-minute memory cache."""
    if not force_refresh:
        cached = get_cached_workshop_teams()
        if cached is not None:
            return cached

    def _fetch_one(source_name, urls):
        payload, matched_url = fetch_workshop_json(urls, 5_000_000, timeout=8)
        return _extract_codes_from_payload(payload, source_name, matched_url)

    ordered_results = {}
    errors = []
    with ThreadPoolExecutor(max_workers=len(WORKSHOP_SOURCES)) as pool:
        futures = {
            source_name: pool.submit(_fetch_one, source_name, urls)
            for source_name, urls in WORKSHOP_SOURCES
        }
        for source_name, _urls in WORKSHOP_SOURCES:
            try:
                ordered_results[source_name] = futures[source_name].result()
            except Exception as error:
                errors.append(f"{source_name}: {error}")

    all_codes = []
    seen = set()
    for source_name, _urls in WORKSHOP_SOURCES:
        for item in ordered_results.get(source_name, ()):
            filename = str(item.get("filename") or "").casefold()
            version = str(item.get("version") or "").casefold()
            author = str(item.get("author") or "").casefold()
            # Forks/mirrors assign different Git commit timestamps to identical zips,
            # so deduplicate by (filename, version, author) and prefer earlier sources (coco-ww).
            if filename:
                dedup_key = (filename, version, author)
            else:
                dedup_key = (
                    str(item.get("team") or "").casefold(),
                    str(item.get("name") or "").casefold(),
                    version,
                    author,
                )
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            all_codes.append(item)

    if not all_codes and errors:
        raise ValueError(errors[0])

    result = sorted(all_codes, key=lambda code: int(code.get("timestamp") or 0), reverse=True)
    _WORKSHOP_CACHE["codes"] = result
    _WORKSHOP_CACHE["fetched_at"] = time.monotonic()
    return list(result)


def fetch_workshop_codes(team):
    expected_members = sorted((get_english_char_name(name) for name in normalize_team(team)), key=str.casefold)
    payload, _matched_url = fetch_workshop_json(workshop_team_urls(team), 2_000_000)
    if not isinstance(payload, dict) or not isinstance(payload.get("codes"), list):
        raise ValueError(translate_ui("Workshop response is invalid."))
    members = payload.get("members")
    if members is not None and sorted(members, key=str.casefold) != expected_members:
        raise ValueError(translate_ui("Workshop returned a different team."))
    codes = [code for code in payload["codes"] if isinstance(code, dict)]
    return sorted(codes, key=lambda code: int(code.get("timestamp") or 0), reverse=True)


def format_workshop_local_time(code, date_only=False):
    modified_at = code.get("modifiedAt")
    try:
        if modified_at:
            value = datetime.fromisoformat(str(modified_at).replace("Z", "+00:00")).astimezone()
        else:
            value = datetime.fromtimestamp(float(code.get("timestamp") or 0)).astimezone()
        return value.strftime("%Y-%m-%d") if date_only else value.strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""


def _label_name(label):
    if isinstance(label, tuple):
        label = label[0]
    return getattr(label, "value", label)


class CharAvatarCatalog:
    """Resolve character tokens (class names or display names) to cached local portrait avatars."""

    def __init__(self, assets_dir=None):
        self._assets_dir = Path(assets_dir) if assets_dir is not None else Path("assets")
        self._index_loaded = False
        self._feature_index = {}
        self._template_index = {}
        self._source_pixmaps = {}
        self._avatar_cache = {}
        self._feature_cache = {}
        self._cls_by_token = {}
        self._labels_by_cls = {}
        self._char_type_by_cls = {}
        self._build_char_lookup()

    def _build_char_lookup(self):
        for label, info in char_dict.items():
            cls = info["cls"]
            lbl = _label_name(label)
            labels = self._labels_by_cls.setdefault(cls.__name__, [])
            if lbl and lbl not in labels:
                labels.append(lbl)
            self._char_type_by_cls.setdefault(cls.__name__, info.get("char_type"))
            for token in (cls.__name__, get_english_char_name(cls)):
                if token:
                    self._cls_by_token[str(token).strip().casefold()] = cls.__name__

    def canonical_name(self, token):
        text = str(token or "").strip()
        if not text:
            return ""
        return self._cls_by_token.get(text.casefold(), text)

    def role_sort_key(self, token):
        canonical = self.canonical_name(token)
        char_type = self._char_type_by_cls.get(canonical)
        if canonical == "Rover":
            priority = 2
        elif char_type == CharType.MAIN_DPS:
            priority = 0
        elif char_type == CharType.SUB_DPS:
            priority = 1
        elif char_type == CharType.HEALER:
            priority = 3
        else:
            priority = 4
        return (priority, get_english_char_name(canonical).casefold())

    def _ensure_index(self):
        if self._index_loaded:
            return
        self._index_loaded = True
        coco_path = self._assets_dir / "coco_annotations.json"
        if coco_path.is_file():
            try:
                data = json.loads(coco_path.read_text(encoding="utf-8"))
                image_by_id = {image["id"]: image["file_name"] for image in data.get("images", [])}
                category_by_id = {category["id"]: category["name"] for category in data.get("categories", [])}
                for annotation in data.get("annotations", []):
                    name = category_by_id.get(annotation.get("category_id"))
                    image_name = image_by_id.get(annotation.get("image_id"))
                    bbox = annotation.get("bbox", [])
                    if name and image_name and len(bbox) == 4:
                        self._feature_index[name] = (
                            coco_path.parent / image_name,
                            tuple(round(value) for value in bbox),
                        )
            except Exception as e:
                logger.error(f"load char avatar index failed: {e}")

        templates_dir = self._assets_dir / "templates"
        if templates_dir.is_dir():
            try:
                for png in templates_dir.glob("*.png"):
                    stem = png.stem
                    # Match "<label>_<W>x<H>_<X>_<Y>.png" used by ok-ww templates
                    match = re.match(r"^(.+?)_\d+x\d+_\d+_\d+$", stem)
                    if match:
                        self._template_index.setdefault(match.group(1), png)
            except OSError as e:
                logger.error(f"scan char templates failed: {e}")

    def _raw_label_pixmap(self, label_name):
        if not label_name:
            return None
        self._ensure_index()
        image_info = self._feature_index.get(label_name)
        if image_info:
            image_path, (x, y, width, height) = image_info
            pixmap = self._source_pixmaps.get(image_path)
            if pixmap is None:
                pixmap = QPixmap(str(image_path))
                self._source_pixmaps[image_path] = pixmap
            if not pixmap.isNull():
                return pixmap.copy(x, y, width, height)
        template_path = self._template_index.get(label_name)
        if template_path is not None:
            pixmap = self._source_pixmaps.get(template_path)
            if pixmap is None:
                pixmap = QPixmap(str(template_path))
                self._source_pixmaps[template_path] = pixmap
            if not pixmap.isNull():
                return pixmap
        return None

    def get_feature_pixmap(self, label_name, size=38):
        if not label_name:
            return None
        key = (label_name, size)
        if key in self._feature_cache:
            return self._feature_cache[key]
        raw = self._raw_label_pixmap(label_name)
        if raw is None or raw.isNull():
            self._feature_cache[key] = None
            return None
        scaled = raw.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._feature_cache[key] = scaled
        return scaled

    def get_avatar(self, token, size=TEAM_AVATAR_SIZE, form=None):
        canonical = self.canonical_name(token)
        if not canonical:
            return None
        norm_form = str(form or "").strip().lower() if canonical == "Rover" else ""
        if norm_form not in ROVER_FORM_BADGES:
            norm_form = ""
        cache_key = (canonical, size, norm_form)
        if cache_key in self._avatar_cache:
            return self._avatar_cache[cache_key]

        raw = None
        for lbl in self._labels_by_cls.get(canonical, ()):
            raw = self._raw_label_pixmap(lbl)
            if raw is not None and not raw.isNull():
                break
        if raw is None or raw.isNull():
            self._avatar_cache[cache_key] = None
            return None

        w, h = raw.width(), raw.height()
        side = min(w, h)
        if side > 0 and (w != side or h != side):
            cx = (w - side) // 2
            cy = (h - side) // 3
            raw = raw.copy(cx, cy, side, side)

        dpr = 2
        px = size * dpr
        scaled = raw.scaled(px, px, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        out = QPixmap(px, px)
        out.fill(Qt.transparent)

        painter = QPainter(out)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        radius = max(3, round(size * 0.2)) * dpr
        clip_path = QPainterPath()
        clip_path.addRoundedRect(QRectF(0, 0, px, px), radius, radius)
        painter.setClipPath(clip_path)
        painter.drawPixmap(0, 0, scaled)
        painter.setClipping(False)

        painter.setPen(QColor(128, 128, 128, 85))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(0.5, 0.5, px - 1, px - 1), radius, radius)

        if norm_form in ROVER_FORM_BADGES and size >= 20:
            badge_char, badge_color = ROVER_FORM_BADGES[norm_form]
            badge_d = max(11, round(size * 0.46)) * dpr
            badge_rect = QRectF(px - badge_d, px - badge_d, badge_d, badge_d)
            painter.setPen(QColor(255, 255, 255, 220))
            painter.setBrush(QColor(badge_color))
            painter.drawEllipse(badge_rect.adjusted(0.5, 0.5, -0.5, -0.5))
            font = QFont()
            font.setPixelSize(max(8, round(badge_d * 0.66)))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(badge_rect, Qt.AlignCenter, badge_char)

        painter.end()
        out.setDevicePixelRatio(dpr)
        self._avatar_cache[cache_key] = out
        return out


_CHAR_AVATAR_CATALOG = None


def get_char_avatar_catalog():
    global _CHAR_AVATAR_CATALOG
    if _CHAR_AVATAR_CATALOG is None:
        _CHAR_AVATAR_CATALOG = CharAvatarCatalog()
    return _CHAR_AVATAR_CATALOG


def _infer_rover_form(code):
    haystack = f"{code.get('name') or ''} {code.get('description') or ''}".lower()
    for form, keywords in _ROVER_FORM_HINTS:
        if any(keyword in haystack for keyword in keywords):
            return form
    return None


def workshop_code_scenes(code):
    details = code.get("details")
    if not isinstance(details, dict):
        return []
    raw_scenes = details.get("scenes")
    if not isinstance(raw_scenes, list):
        return []
    result = []
    for scene in raw_scenes:
        key = str(scene or "").strip().lower()
        if key and key not in result:
            result.append(key)
    return result


def workshop_scene_label(scene_key):
    key = str(scene_key or "").strip().lower()
    tr_key = WORKSHOP_SCENE_KEYS.get(key)
    return translate_ui(tr_key) if tr_key else str(scene_key)


def workshop_code_scene_text(code):
    scenes = workshop_code_scenes(code)
    if not scenes:
        return "—"
    return "/".join(workshop_scene_label(scene) for scene in scenes)


def workshop_code_display_members(code, catalog=None):
    """Return ``[(member_token, rover_form_or_None), ...]`` in display order."""
    catalog = catalog or get_char_avatar_catalog()
    details = code.get("details")
    if isinstance(details, dict) and isinstance(details.get("members"), list):
        ordered = []
        for entry in details["members"]:
            if not isinstance(entry, dict):
                continue
            char_name = str(entry.get("char") or "").strip()
            if not char_name:
                continue
            form = str(entry.get("form") or "").strip().lower() or None
            if not form and catalog.canonical_name(char_name) == "Rover":
                form = _infer_rover_form(code)
            ordered.append((char_name, form))
        if ordered:
            return ordered

    members = code.get("members")
    if isinstance(members, list) and members:
        raw_members = [str(m).strip() for m in members if str(m or "").strip()]
    else:
        raw_team = str(code.get("team") or "")
        raw_members = [m.strip() for m in raw_team.split(",") if m.strip()]

    sorted_members = sorted(raw_members, key=catalog.role_sort_key)
    rover_form = _infer_rover_form(code)
    return [
        (member, rover_form if catalog.canonical_name(member) == "Rover" else None)
        for member in sorted_members
    ]


def workshop_code_team_key(code, catalog=None):
    catalog = catalog or get_char_avatar_catalog()
    members = code.get("members")
    if isinstance(members, list) and members:
        tokens = [str(m).strip() for m in members if str(m or "").strip()]
    else:
        tokens = [m.strip() for m in str(code.get("team") or "").split(",") if m.strip()]
    return frozenset(catalog.canonical_name(token).casefold() for token in tokens if token)


class TeamCellDelegate(QStyledItemDelegate):
    """Paint character portrait avatars next to the team member names in column 0."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)

        avatars = index.data(TEAM_AVATARS_ROLE) or ()
        rect = opt.rect
        x = rect.left() + 6
        painted_any = False
        for pixmap in avatars:
            if pixmap is not None and not pixmap.isNull():
                y = rect.y() + (rect.height() - TEAM_AVATAR_SIZE) // 2
                painter.drawPixmap(x, y, TEAM_AVATAR_SIZE, TEAM_AVATAR_SIZE, pixmap)
                x += TEAM_AVATAR_SIZE + TEAM_AVATAR_GAP
                painted_any = True
        if painted_any:
            x += 5

        text_rect = QRect(x, rect.y(), max(0, rect.right() - x - 6), rect.height())
        if text_rect.width() > 0 and text:
            painter.save()
            painter.setFont(opt.font)
            color_role = (
                QPalette.HighlightedText
                if (opt.state & QStyle.State_Selected)
                else QPalette.Text
            )
            painter.setPen(opt.palette.color(color_role))
            elided = opt.fontMetrics.elidedText(text, Qt.ElideRight, text_rect.width())
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, elided)
            painter.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        avatars = index.data(TEAM_AVATARS_ROLE) or ()
        count = sum(1 for p in avatars if p is not None and not p.isNull())
        extra = count * (TEAM_AVATAR_SIZE + TEAM_AVATAR_GAP) + (5 if count else 0) + 12
        return QSize(size.width() + extra, max(size.height(), TEAM_AVATAR_SIZE + 14))


class TeamSelectionDialog(TranslatedDialog):
    def __init__(self, characters, defaults, parent=None):
        super().__init__(parent)
        self.panel.setFixedWidth(440)
        self.set_dialog_title(self.tr("Create Team"))
        self.body.addWidget(QLabel(self.tr("Select 3 different characters"), self.panel))
        self.combos = []
        for index in range(3):
            combo = ComboBox(parent=self.panel)
            for char_cls in characters:
                combo.addItem(self.tr(get_english_char_name(char_cls)), userData=char_cls.__name__)
            default_name = defaults[index].__name__ if index < len(defaults) else None
            default_index = combo.findData(default_name)
            combo.setCurrentIndex(default_index if default_index >= 0 else index)
            combo.currentIndexChanged.connect(self._update_create_enabled)
            self.combos.append(combo)
            self.body.addWidget(combo)
        self.ok_button.setText(self.tr("Create Team"))
        self.cancel_button.setText(self.tr("Cancel"))
        self._update_create_enabled()

    def _update_create_enabled(self):
        names = [combo.currentData() for combo in self.combos]
        self.ok_button.setEnabled(len(set(names)) == 3)

    def selected_names(self):
        return [combo.currentData() for combo in self.combos]


class ExportTeamDialog(TranslatedDialog):
    def __init__(self, default_name, parent=None):
        super().__init__(parent, width=520)
        self.set_dialog_title(self.tr("Export Team"))
        self.name_edit = QLineEdit(self.panel)
        self.name_edit.setText(default_name)
        self.description_edit = QTextEdit(self.panel)
        self.description_edit.setFixedHeight(90)
        self.author_edit = QLineEdit(self.panel)
        self.version_edit = QLineEdit(self.panel)
        self.version_edit.setText("1.0.0")
        for label, field in (
            (self.tr("Name"), self.name_edit), (self.tr("Description"), self.description_edit),
            (self.tr("Author"), self.author_edit), (self.tr("Version"), self.version_edit),
        ):
            self.body.addWidget(QLabel(label, self.panel))
            self.body.addWidget(field)
        self.ok_button.setText(self.tr("Export"))
        self.cancel_button.setText(self.tr("Cancel"))

    def validate(self):
        values = (self.name_edit.text(), self.description_edit.toPlainText(),
                  self.author_edit.text(), self.version_edit.text())
        if not all(value.strip() for value in values):
            show_info_bar(self.window(), self.tr("All fields are required."),
                          title=self.tr("Missing Information"), error=True)
            return False
        return True

    def values(self):
        return {
            "name": self.name_edit.text().strip(),
            "description": self.description_edit.toPlainText().strip(),
            "author": self.author_edit.text().strip(),
            "version": self.version_edit.text().strip(),
        }


class ImportTeamDialog(TranslatedDialog):
    def __init__(self, manifest, translated_team, parent=None):
        super().__init__(parent, width=560)
        self.set_dialog_title(self.tr("Import Team"))
        self.add_field(self.tr("Name"), manifest["name"])
        # Description: 固定高度的只读滚动区域，避免长说明撑开导入对话框。
        self.body.addWidget(QLabel(self.tr("Description"), self.panel))
        self.description_text = QTextEdit(self.panel)
        self.description_text.setPlainText(str(manifest["description"]))
        self.description_text.setReadOnly(True)
        self.description_text.setLineWrapMode(QTextEdit.WidgetWidth)
        self.description_text.setFixedHeight(220)
        self.description_text.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.description_text.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body.addWidget(self.description_text)
        self.add_field(self.tr("Team"), translated_team)
        self.add_field(self.tr("Version"), manifest["version"])
        warning = QLabel(self.tr("Importing will override the local code for this team."), self.panel)
        warning.setWordWrap(True)
        warning.setStyleSheet("color: #d13438;")
        self.body.addWidget(warning)
        self.ok_button.setText(self.tr("Confirm Import"))
        self.cancel_button.setText(self.tr("Cancel"))


class TeamInfoDialog(TranslatedDialog):
    """The team.json an import keeps, so the author's notes stay readable after importing."""

    def __init__(self, manifest, translated_team, parent=None):
        super().__init__(parent, width=560)
        self.set_dialog_title(self.tr("Team Info"))
        self.add_field(self.tr("Name"), manifest.get("name", ""))
        self.add_field(self.tr("Author"), manifest.get("author", ""))
        self.add_field(self.tr("Version"), manifest.get("version", ""))
        self.add_field(self.tr("Team"), translated_team)
        self.body.addWidget(QLabel(self.tr("Description"), self.panel))
        self.description_text = QTextEdit(self.panel)
        self.description_text.setPlainText(str(manifest.get("description", "")))
        self.description_text.setReadOnly(True)
        self.description_text.setLineWrapMode(QTextEdit.WidgetWidth)
        self.description_text.setFixedHeight(260)
        self.description_text.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.description_text.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body.addWidget(self.description_text)
        self.ok_button.setText(self.tr("Close"))
        self.set_cancel_visible(False)


class CombatSettingsDialog(TranslatedDialog):
    """Compact settings dialog for physical F-key combat start & restart auto-reset."""

    def __init__(self, settings, parent=None):
        super().__init__(parent, width=500)
        self.set_dialog_title(self.tr("Combat Settings"))

        self.f_start_checkbox = QCheckBox(self.tr("Start combat on F key"), self.panel)
        self.f_start_checkbox.setChecked(bool(settings.get("f_start_enabled", True)))
        self.body.addWidget(self.f_start_checkbox)

        f_hint = QLabel(
            self.tr(
                "Start immediately when pressing physical F in Tower, Matrix, Wastes or domains "
                "(Open World and Echo absorb are ignored)."
            ),
            self.panel,
        )
        f_hint.setWordWrap(True)
        f_hint.setStyleSheet("color: gray; font-size: 12px;")
        self.body.addWidget(f_hint)

        delay_row = QHBoxLayout()
        delay_row.setContentsMargins(0, 6, 0, 0)
        delay_label = QLabel(self.tr("Delay after F (s)"), self.panel)
        self.delay_box = NumberBox(
            value=float(settings.get("f_start_delay", 0.35)),
            minimum=0.0,
            maximum=10.0,
            step=0.05,
            decimals=2,
            parent=self.panel,
        )
        self.delay_box.setFixedWidth(160)
        delay_row.addWidget(delay_label, 1)
        delay_row.addWidget(self.delay_box)
        self.body.addLayout(delay_row)

        delay_hint = QLabel(
            self.tr("Wait before starting the rotation to align with enemy spawn (0 = immediate)."),
            self.panel,
        )
        delay_hint.setWordWrap(True)
        delay_hint.setStyleSheet("color: gray; font-size: 12px;")
        self.body.addWidget(delay_hint)

        grace_row = QHBoxLayout()
        grace_row.setContentsMargins(0, 6, 0, 0)
        grace_label = QLabel(self.tr("No-target grace (s)"), self.panel)
        self.grace_box = NumberBox(
            value=float(settings.get("f_grace_limit", 10.0)),
            minimum=0.0,
            maximum=600.0,
            step=1.0,
            decimals=1,
            parent=self.panel,
        )
        self.grace_box.setFixedWidth(160)
        grace_row.addWidget(grace_label, 1)
        grace_row.addWidget(self.grace_box)
        self.body.addLayout(grace_row)

        grace_hint = QLabel(
            self.tr("Keep running the rotation while waiting for initial lock-on (0 = hold indefinitely)."),
            self.panel,
        )
        grace_hint.setWordWrap(True)
        grace_hint.setStyleSheet("color: gray; font-size: 12px;")
        self.body.addWidget(grace_hint)

        self.auto_reset_checkbox = QCheckBox(self.tr("Auto stop & reset on restart"), self.panel)
        self.auto_reset_checkbox.setChecked(bool(settings.get("auto_reset_on_restart", True)))
        self.body.addWidget(self.auto_reset_checkbox)

        reset_hint = QLabel(
            self.tr(
                "Stop immediately on pause menu or loading screen and reset character instances "
                "so the next fight restarts cleanly."
            ),
            self.panel,
        )
        reset_hint.setWordWrap(True)
        reset_hint.setStyleSheet("color: gray; font-size: 12px;")
        self.body.addWidget(reset_hint)

        self.ok_button.setText(self.tr("Save"))
        self.cancel_button.setText(self.tr("Cancel"))

        self.f_start_checkbox.toggled.connect(self._sync_enabled)
        self._sync_enabled(self.f_start_checkbox.isChecked())

    def _sync_enabled(self, enabled):
        self.delay_box.setEnabled(bool(enabled))
        self.grace_box.setEnabled(bool(enabled))

    def values(self):
        return {
            "f_start_enabled": self.f_start_checkbox.isChecked(),
            "f_start_delay": float(self.delay_box.value()),
            "f_grace_limit": float(self.grace_box.value()),
            "auto_reset_on_restart": self.auto_reset_checkbox.isChecked(),
        }


class WorkshopDialog(TranslatedDialog):
    import_requested = Signal(object)
    _codes_loaded = Signal(object)
    _load_failed = Signal(str)

    def __init__(self, codes=None, team_name=None, parent=None, *, auto_load=False,
                 current_team=None, avatar_catalog=None):
        super().__init__(parent, width=1180)
        self.all_codes = list(codes or [])
        self.filtered_codes = list(self.all_codes)
        self._loading = False
        self._importing = False
        self._importing_code = None
        self._row_buttons = []
        self._avatar_catalog = avatar_catalog or get_char_avatar_catalog()
        self._local_teams = {}
        self._refresh_local_teams_cache()
        self._current_team = tuple(current_team) if current_team else None
        self._current_team_key = (
            frozenset(self._avatar_catalog.canonical_name(m).casefold() for m in self._current_team)
            if self._current_team
            else None
        )
        self.panel.setMinimumHeight(520)
        if team_name:
            title = self.tr("{team_name} - Team Workshop").format(team_name=team_name)
        else:
            title = self.tr("Team Workshop")
        self.set_dialog_title(title)

        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(8)
        self.search_edit = QLineEdit(self.panel)
        self.search_edit.setMinimumWidth(160)
        self.search_edit.setPlaceholderText(
            self.tr("Search by team, character, author or description...")
        )
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)

        self.current_team_checkbox = QCheckBox(self.panel)
        self.current_team_checkbox.setChecked(False)
        self.current_team_checkbox.toggled.connect(self._apply_filter)
        if self._current_team:
            team_display = ", ".join(
                self.tr(get_english_char_name(m))
                for m in sorted(self._current_team, key=self._avatar_catalog.role_sort_key)
            )
            self.current_team_checkbox.setToolTip(
                self.tr("Current team: {team}").format(team=team_display)
            )
        else:
            self.current_team_checkbox.hide()

        self.source_filter_combo = ComboBox(parent=self.panel)
        self.source_filter_combo.setMinimumWidth(104)
        self.source_filter_combo.currentIndexChanged.connect(self._apply_filter)

        self.char_label = QLabel(self.tr("Character:"), self.panel)
        self.char_filter_combo = ComboBox(parent=self.panel)
        self.char_filter_combo.setMinimumWidth(132)
        self.char_filter_combo.setIconSize(QSize(18, 18))
        self.char_filter_combo.currentIndexChanged.connect(self._apply_filter)

        self.scene_filter_combo = ComboBox(parent=self.panel)
        self.scene_filter_combo.setMinimumWidth(104)
        self.scene_filter_combo.currentIndexChanged.connect(self._apply_filter)

        self.refresh_button = Button(self.tr("Refresh"), icon="refresh", size="small", parent=self.panel)
        self.refresh_button.clicked.connect(lambda: self.reload_codes(force_refresh=True))

        self.count_label = QLabel("", self.panel)

        filter_layout.addWidget(self.search_edit, 1)
        filter_layout.addWidget(self.current_team_checkbox)
        filter_layout.addWidget(self.source_filter_combo)
        filter_layout.addWidget(self.char_label)
        filter_layout.addWidget(self.char_filter_combo)
        filter_layout.addWidget(self.scene_filter_combo)
        filter_layout.addWidget(self.refresh_button)
        filter_layout.addWidget(self.count_label)
        self.body.addLayout(filter_layout)

        self.table = QTableWidget(self.panel)
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([
            self.tr("Team"), self.tr("Scene"), self.tr("Description"), self.tr("Author"),
            self.tr("Version"), self.tr("Modified"), self.tr("Action"),
        ])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 275)
        self.table.setColumnWidth(1, 118)
        self.table.setColumnWidth(3, 152)
        self.table.setColumnWidth(4, 70)
        self.table.setColumnWidth(5, 102)
        self.table.setColumnWidth(6, 82)
        self.table.setItemDelegateForColumn(0, TeamCellDelegate(self.table))
        self.table.setStyleSheet("QTableView::item { padding-left: 5px; padding-right: 5px; }")
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)

        self.body.addWidget(self.table, 1)

        self.empty_label = QLabel(self.tr("No shared code matches the search criteria."), self.panel)
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.body.addWidget(self.empty_label)
        self.empty_label.hide()

        self.ok_button.setText(self.tr("Close"))
        self.set_cancel_visible(False)

        self._codes_loaded.connect(self._on_codes_loaded)
        self._load_failed.connect(self._on_load_failed)
        self._rebuild_filter_combos()
        self._apply_filter()

        if auto_load and not self.all_codes:
            self.reload_codes(force_refresh=False)

    def _rebuild_filter_combos(self):
        prev_src = self.source_filter_combo.currentData() or ""
        sources_present = []
        for code in self.all_codes:
            src = str(code.get("_source") or "")
            if src and src not in sources_present:
                sources_present.append(src)
        self.source_filter_combo.blockSignals(True)
        self.source_filter_combo.clear()
        self.source_filter_combo.addItem(self.tr("All Sources"), userData="")
        for src in sources_present:
            self.source_filter_combo.addItem(src, userData=src)
        idx = self.source_filter_combo.findData(prev_src)
        self.source_filter_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.source_filter_combo.blockSignals(False)
        self.source_filter_combo.setVisible(len(sources_present) > 1)

        prev_char = self.char_filter_combo.currentData() or ""
        all_chars = {}
        for code in self.all_codes:
            for member in code.get("members", []):
                if member:
                    canonical = self._avatar_catalog.canonical_name(member)
                    all_chars.setdefault(canonical.casefold(), canonical)
        sorted_chars = sorted(
            all_chars.values(),
            key=lambda c: self.tr(get_english_char_name(c)).casefold(),
        )
        self.char_filter_combo.blockSignals(True)
        self.char_filter_combo.clear()
        self.char_filter_combo.addItem(self.tr("All Characters"), userData="")
        for canonical in sorted_chars:
            display_name = self.tr(get_english_char_name(canonical))
            avatar = self._avatar_catalog.get_avatar(canonical, size=18)
            if avatar is not None and not avatar.isNull():
                self.char_filter_combo.addItem(QIcon(avatar), display_name, userData=canonical)
            else:
                self.char_filter_combo.addItem(display_name, userData=canonical)
        c_idx = self.char_filter_combo.findData(prev_char)
        self.char_filter_combo.setCurrentIndex(c_idx if c_idx >= 0 else 0)
        self.char_filter_combo.blockSignals(False)

        prev_scene = self.scene_filter_combo.currentData() or ""
        extra_scenes = []
        for code in self.all_codes:
            for scene in workshop_code_scenes(code):
                if scene not in WORKSHOP_SCENE_ORDER and scene not in extra_scenes:
                    extra_scenes.append(scene)
        scene_choices = list(WORKSHOP_SCENE_ORDER) + extra_scenes
        self.scene_filter_combo.blockSignals(True)
        self.scene_filter_combo.clear()
        self.scene_filter_combo.addItem(self.tr("All Scenes"), userData="")
        for scene in scene_choices:
            self.scene_filter_combo.addItem(workshop_scene_label(scene), userData=scene)
        s_idx = self.scene_filter_combo.findData(prev_scene)
        self.scene_filter_combo.setCurrentIndex(s_idx if s_idx >= 0 else 0)
        self.scene_filter_combo.blockSignals(False)

    def reload_codes(self, force_refresh=False):
        if self._loading:
            return
        self._loading = True
        self.refresh_button.setEnabled(False)
        self.refresh_button.setText(self.tr("Loading..."))
        if not self.all_codes:
            self.table.hide()
            self.empty_label.setText("正在并行拉取 coco-ww 与镜像工坊数据…")
            self.empty_label.show()
            self.count_label.setText(self.tr("Loading..."))

        def _worker():
            try:
                codes = fetch_all_workshop_teams(force_refresh=force_refresh)
                try:
                    self._codes_loaded.emit(codes)
                except RuntimeError:
                    pass
            except Exception as err:
                try:
                    self._load_failed.emit(str(err))
                except RuntimeError:
                    pass

        threading.Thread(target=_worker, name="team_workshop_fetch", daemon=True).start()

    def _on_codes_loaded(self, codes):
        self._loading = False
        self.refresh_button.setEnabled(True)
        self.refresh_button.setText(self.tr("Refresh"))
        self.all_codes = list(codes or [])
        self.empty_label.setText(self.tr("No shared code matches the search criteria."))
        self._rebuild_filter_combos()
        self._apply_filter()

    def _on_load_failed(self, error_msg):
        self._loading = False
        self.refresh_button.setEnabled(True)
        self.refresh_button.setText(self.tr("Refresh"))
        if not self.all_codes:
            self.empty_label.setText(f"加载失败：{error_msg}")
            self.empty_label.show()
            self.count_label.setText("")
        else:
            show_info_bar(self, error_msg, title=self.tr("Workshop Error"), error=True)

    def _fit(self):
        self.setGeometry(self.parentWidget().rect())
        margin = 24
        max_width = min(self._width, max(640, self.width() - 2 * margin))
        target_height = min(680, max(440, self.height() - 2 * margin))
        self.panel.setFixedWidth(max_width)
        self.panel.setFixedHeight(target_height)
        self.panel.move(
            max(margin, (self.width() - self.panel.width()) // 2),
            max(margin, (self.height() - self.panel.height()) // 2),
        )

    def _team_display_members(self, code):
        return workshop_code_display_members(code, self._avatar_catalog)

    def _team_display_text(self, code):
        ordered = self._team_display_members(code)
        names = [self.tr(get_english_char_name(self._avatar_catalog.canonical_name(m))) for m, _form in ordered]
        return ", ".join(names)

    def _team_avatars(self, code):
        ordered = self._team_display_members(code)
        return [
            self._avatar_catalog.get_avatar(member, size=TEAM_AVATAR_SIZE, form=form)
            for member, form in ordered
        ]

    def _update_current_team_checkbox_label(self, selected_source):
        if not self._current_team_key:
            return
        match_count = 0
        for code in self.all_codes:
            if selected_source and code.get("_source") != selected_source:
                continue
            if workshop_code_team_key(code, self._avatar_catalog) == self._current_team_key:
                match_count += 1
        self.current_team_checkbox.setText(
            self.tr("Current team only ({count})").format(count=match_count)
        )

    def _apply_filter(self):
        query = self.search_edit.text().strip().lower()
        selected_char = self.char_filter_combo.currentData()
        selected_source = self.source_filter_combo.currentData()
        selected_scene = self.scene_filter_combo.currentData()
        only_current_team = bool(self._current_team_key and self.current_team_checkbox.isChecked())
        selected_char_key = (
            self._avatar_catalog.canonical_name(selected_char).casefold()
            if selected_char
            else ""
        )

        self._update_current_team_checkbox_label(selected_source)

        matched = []
        for code in self.all_codes:
            if selected_source and code.get("_source") != selected_source:
                continue
            team_key = workshop_code_team_key(code, self._avatar_catalog)
            if only_current_team and team_key != self._current_team_key:
                continue
            if selected_char_key and selected_char_key not in team_key:
                continue
            if selected_scene and selected_scene not in workshop_code_scenes(code):
                continue

            if query:
                name = str(code.get("name", "")).lower()
                author = str(code.get("author", "")).lower()
                description = str(code.get("description", "")).lower()
                raw_team = str(code.get("team", "")).lower()
                display_team = self._team_display_text(code).lower()
                member_names = " ".join(str(m).lower() for m in code.get("members", []))
                scene_text = workshop_code_scene_text(code).lower()

                search_target = (
                    f"{name} {author} {description} {raw_team} {display_team} {member_names} {scene_text}"
                )
                if query not in search_target:
                    continue

            matched.append(code)

        self.filtered_codes = matched
        self._update_table()

    def _refresh_local_teams_cache(self):
        local = {}
        for team in list_custom_teams():
            try:
                state = team_code_state(team)
                if state == TEAM_CODE_STATE_NONE:
                    continue
                manifest = read_team_manifest(team)
                key = frozenset(self._avatar_catalog.canonical_name(m).casefold() for m in team)
                local[key] = (state, manifest)
            except Exception:
                continue
        self._local_teams = local

    def refresh_local_teams(self):
        self._refresh_local_teams_cache()
        self._update_table()

    def set_importing(self, active, target_code=None):
        self._importing = bool(active)
        self._importing_code = target_code if active else None
        for button, code, default_text in self._row_buttons:
            try:
                if active:
                    button.setEnabled(False)
                    if code is target_code:
                        button.setText(self.tr("Downloading..."))
                else:
                    button.setEnabled(True)
                    button.setText(default_text)
            except RuntimeError:
                pass

    def _local_import_status(self, code):
        """Return ``(exact_match, info_str_or_None)`` against locally imported teams."""
        team_key = workshop_code_team_key(code, self._avatar_catalog)
        entry = self._local_teams.get(team_key)
        if not entry:
            return False, None
        _state, manifest = entry
        local_author = str(manifest.get("author") or "").strip()
        local_version = str(manifest.get("version") or "").strip()
        code_author = str(code.get("author") or "").strip()
        code_version = str(code.get("version") or "").strip()
        exact = bool(
            local_version and code_version
            and local_version.casefold() == code_version.casefold()
            and (not local_author or not code_author or local_author.casefold() == code_author.casefold())
        )
        parts = [p for p in (f"v{local_version}" if local_version else "", local_author) if p]
        return exact, " ".join(parts) if parts else None

    def _update_table(self):
        codes = self.filtered_codes
        count_text = self.tr("{count} configurations").format(count=len(codes))
        self.count_label.setText(count_text)
        self._row_buttons = []

        if not codes:
            self.table.setRowCount(0)
            self.table.hide()
            self.empty_label.show()
            return

        self.empty_label.hide()
        self.table.show()
        self.table.setRowCount(len(codes))
        show_source_tag = (
            self.source_filter_combo.isVisible()
            and not (self.source_filter_combo.currentData() or "")
        )
        for row, code in enumerate(codes):
            display_team = self._team_display_text(code)
            avatars = self._team_avatars(code)
            scene_text = workshop_code_scene_text(code)
            raw_desc = str(code.get("description", "") or "")
            # Take only the first non-empty line for a crisp single-line preview in table
            lines = [line.strip() for line in raw_desc.splitlines() if line.strip()]
            desc = lines[0] if lines else ""
            src_tag = str(code.get("_source") or "")
            raw_author = str(code.get("author", "") or "")
            author_full = f"{raw_author} [{src_tag}]" if (raw_author and src_tag) else (raw_author or (f"[{src_tag}]" if src_tag else ""))
            author_text = author_full if show_source_tag else raw_author
            values = (
                display_team,
                scene_text,
                desc,
                author_text,
                code.get("version", ""),
                format_workshop_local_time(code, date_only=True),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                if column == 0:
                    item.setData(TEAM_AVATARS_ROLE, avatars)
                    item.setToolTip(display_team)
                elif column == 1:
                    item.setToolTip(scene_text)
                elif column == 2:
                    # Hovering shows the original full multi-line description without loss
                    item.setToolTip(raw_desc)
                elif column == 3:
                    item.setToolTip(author_full)
                self.table.setItem(row, column, item)

            # Cell widget with container and layout to ensure button is neatly centered
            exact_imported, local_info = self._local_import_status(code)
            btn_text = self.tr("Imported") if exact_imported else self.tr("Import")
            btn_variant = "secondary" if exact_imported else "primary"
            container = QWidget(self.table)
            container_layout = QHBoxLayout(container)
            container_layout.setContentsMargins(0, 2, 0, 2)
            container_layout.setAlignment(Qt.AlignCenter)
            button = Button(btn_text, variant=btn_variant, parent=container)
            button.setFixedSize(66, 28)
            if exact_imported:
                button.setToolTip(self.tr("Already imported this version. Click to re-import."))
            elif local_info:
                button.setToolTip(
                    self.tr("Local team has imported code ({info}). Importing will override it.").format(info=local_info)
                )
            if self._importing:
                button.setEnabled(False)
                if code is self._importing_code:
                    button.setText(self.tr("Downloading..."))
            button.clicked.connect(lambda _checked=False, item=code: self.import_requested.emit(item))
            container_layout.addWidget(button)
            self.table.setCellWidget(row, 6, container)
            self._row_buttons.append((button, code, btn_text))

    def _build_details_loadout_widget(self, code, parent):
        details = code.get("details")
        if not isinstance(details, dict):
            return None
        members = details.get("members")
        if not isinstance(members, list) or not members:
            return None

        frame = QFrame(parent)
        frame.setFrameShape(QFrame.StyledPanel)
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(10, 8, 10, 8)
        frame_layout.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        title_lbl = QLabel(self.tr("Team Loadout"), frame)
        title_font = title_lbl.font()
        title_font.setBold(True)
        title_lbl.setFont(title_font)
        header.addWidget(title_lbl)
        if details.get("any_slot"):
            any_lbl = QLabel(f"· {self.tr('Any Slot')}", frame)
            header.addWidget(any_lbl)
        header.addStretch(1)
        frame_layout.addLayout(header)

        for idx, entry in enumerate(members, start=1):
            if not isinstance(entry, dict):
                continue
            char_token = str(entry.get("char") or "").strip()
            if not char_token:
                continue
            canonical = self._avatar_catalog.canonical_name(char_token)
            form = str(entry.get("form") or "").strip().lower() or None
            if not form and canonical == "Rover":
                form = _infer_rover_form(code)

            row_layout = QHBoxLayout()
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)

            slot_lbl = QLabel(self.tr("Slot {slot}").format(slot=idx), frame)
            slot_lbl.setFixedWidth(44)
            row_layout.addWidget(slot_lbl)

            avatar_lbl = QLabel(frame)
            avatar_lbl.setFixedSize(26, 26)
            av = self._avatar_catalog.get_avatar(char_token, size=26, form=form)
            if av is not None and not av.isNull():
                avatar_lbl.setPixmap(av)
            row_layout.addWidget(avatar_lbl)

            name_text = self.tr(get_english_char_name(canonical))
            parts = [name_text]
            chain = entry.get("chain")
            if isinstance(chain, int):
                parts.append(self.tr("S{chain}").format(chain=chain))

            weapon = str(entry.get("weapon") or "").strip().lower()
            weapon_name = str(entry.get("weapon_name") or "").strip()
            refine = entry.get("refine")
            if weapon == "signature":
                w_text = self.tr("Signature")
            elif weapon == "other" and weapon_name:
                w_text = weapon_name
            elif weapon == "any":
                w_text = self.tr("Any Weapon")
            else:
                w_text = weapon_name
            if w_text:
                if isinstance(refine, int):
                    w_text = f"{w_text} {self.tr('R{refine}').format(refine=refine)}"
                parts.append(w_text)

            er = entry.get("er")
            if isinstance(er, (int, float)) and er > 0:
                parts.append(self.tr("ER {er}%").format(er=int(er)))

            info_lbl = QLabel(" · ".join(parts), frame)
            info_lbl.setWordWrap(True)
            row_layout.addWidget(info_lbl, 1)
            frame_layout.addLayout(row_layout)

        return frame

    def _on_row_double_clicked(self, row, _col):
        if 0 <= row < len(self.filtered_codes):
            code = self.filtered_codes[row]
            dialog = TranslatedDialog(self.window(), width=580)
            dialog.set_dialog_title(self.tr("Configuration Details"))
            dialog.add_field(self.tr("Team"), self._team_display_text(code))
            dialog.add_field(self.tr("Scene"), workshop_code_scene_text(code))
            loadout = self._build_details_loadout_widget(code, dialog.panel)
            if loadout is not None:
                dialog.body.addWidget(loadout)
            dialog.add_field(self.tr("Name"), code.get("name", ""))
            author = str(code.get("author", "") or "")
            source = str(code.get("_source", "") or "")
            dialog.add_field(
                self.tr("Author"),
                f"{author} [{source}]" if (author and source) else (author or source),
            )
            dialog.add_field(self.tr("Version"), code.get("version", ""))
            dialog.add_field(self.tr("Modified"), format_workshop_local_time(code))

            desc_label = QLabel(self.tr("Description"), dialog.panel)
            desc_edit = QTextEdit(dialog.panel)
            desc_edit.setPlainText(code.get("description", ""))
            desc_edit.setReadOnly(True)
            desc_edit.setFixedHeight(170)
            dialog.body.addWidget(desc_label)
            dialog.body.addWidget(desc_edit)

            dialog.ok_button.setText(self.tr("Import"))
            dialog.cancel_button.setText(self.tr("Close"))
            if dialog.exec():
                self.import_requested.emit(code)


class CharacterCodeTab(CustomTab):
    current_team_loaded = Signal(object)
    _workshop_download_finished = Signal(object, object, object)
    _workshop_download_failed = Signal(str, object)

    def tr(self, message):
        # CustomTab.tr() only asks the host catalogue, which knows nothing about
        # this plugin's strings; translate_ui() adds the fallback tables.
        return translate_ui(message)

    def __init__(self):
        super().__init__()
        self.current_team_loaded.connect(self._on_current_team_loaded)
        self._workshop_download_finished.connect(self._on_workshop_download_finished)
        self._workshop_download_failed.connect(self._on_workshop_download_failed)
        self.characters = self._unique_characters()
        self.char_by_name = {char_cls.__name__: char_cls for char_cls in self.characters}
        self.current_team = None
        self.current_char_cls = None
        self.current_team_row = -1
        self.current_member_index = -1
        self.clean_code = ""
        self.loading_editor = False
        self.suppress_selection_guard = False
        self.current_code_state = TEAM_CODE_STATE_NONE
        self.char_label_by_cls = self._char_labels()
        self.show_char_feature_image = False
        self._workshop_importing = False
        self._diff_highlight_timer = QTimer(self)
        self._diff_highlight_timer.setSingleShot(True)
        self._diff_highlight_timer.setInterval(150)
        self._diff_highlight_timer.timeout.connect(self._highlight_changed_lines)

        splitter = QSplitter(Qt.Horizontal, self.view)
        splitter.setChildrenCollapsible(False)
        left = QWidget(splitter)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(6)
        left_layout.addWidget(QLabel(self.tr("Teams")))
        self.team_list = QListWidget(left)
        self.team_list.setMinimumWidth(185)
        self.team_list.setMaximumWidth(300)
        self.team_list.setItemDelegate(TeamListDelegate(self.team_list))
        self.team_list.currentRowChanged.connect(self._team_selected)
        left_layout.addWidget(self.team_list, 1)

        self.switch_all_button = Button(translate_ui("Switch All to Built In Code"))
        self.switch_all_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.switch_all_button.setToolTip(
            translate_ui("Switch every team between imported and built in code"))
        self.switch_all_button.clicked.connect(self._switch_all_code_mode)
        left_layout.addWidget(self.switch_all_button)

        team_buttons = QGridLayout()
        team_buttons.setContentsMargins(0, 0, 0, 0)
        team_buttons.setSpacing(6)
        team_buttons.setColumnStretch(0, 1)
        team_buttons.setColumnStretch(1, 1)

        self.create_team_button = Button(self.tr("Create Team"), icon="plus", variant="primary")
        self.create_team_button.clicked.connect(self._create_team)
        self.delete_team_button = Button(self.tr("Delete Team"), icon="trash")
        self.delete_team_button.clicked.connect(self._delete_team)
        self.workshop_button = Button(self.tr("Workshop"), icon="layers")
        self.workshop_button.clicked.connect(self._open_workshop)
        self.import_team_button = Button(self.tr("Import Team"), icon="download")
        self.import_team_button.clicked.connect(self._import_team)
        self.export_team_button = Button(self.tr("Export Selected"), icon="export")
        self.export_team_button.clicked.connect(self._export_team)
        self.upload_team_button = Button(self.tr("Upload Team"), icon="github")
        self.upload_team_button.clicked.connect(self._open_upload_team)

        grid_buttons = (
            (self.create_team_button, self.delete_team_button),
            (self.workshop_button, self.import_team_button),
            (self.export_team_button, self.upload_team_button),
        )
        grid_row = 0
        self.export_current_button = None
        if (getattr(og, "app", None) and getattr(og.app, "config", {}).get("debug", False)
                and (Path.cwd() / ".git").is_dir()):
            self.export_current_button = Button(self.tr("Export Current"), icon="export")
            self.export_current_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.export_current_button.clicked.connect(self._export_current_team)
            team_buttons.addWidget(self.export_current_button, grid_row, 0, 1, 2)
            grid_row += 1
        for left_btn, right_btn in grid_buttons:
            left_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            right_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            team_buttons.addWidget(left_btn, grid_row, 0)
            team_buttons.addWidget(right_btn, grid_row, 1)
            grid_row += 1
        left_layout.addLayout(team_buttons)

        right = QWidget(splitter)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(6, 0, 0, 0)
        right_layout.setSpacing(6)

        # Responsive top bar: stays 1 row on normal screens, wraps cleanly on minimum window width
        top = FlowLayout(spacing=8)
        char_selector = QWidget(right)
        char_selector_layout = QHBoxLayout(char_selector)
        char_selector_layout.setContentsMargins(0, 0, 0, 0)
        char_selector_layout.setSpacing(6)
        self.char_image_label = QLabel(char_selector)
        self.char_image_label.setFixedSize(40, 40)
        self.char_image_label.setAlignment(Qt.AlignCenter)
        self.member_combo = ComboBox(parent=char_selector)
        self.member_combo.setMinimumWidth(135)
        self.member_combo.setMaximumWidth(210)
        self.member_combo.currentIndexChanged.connect(self._member_selected)
        char_selector_layout.addWidget(self.char_image_label)
        char_selector_layout.addWidget(self.member_combo)

        self.team_info_button = Button(self.tr("Team Info"), icon="info", size="small", parent=right)
        self.team_info_button.clicked.connect(self._show_team_info)
        self.team_info_button.hide()
        self.ask_ai_button = Button(self.tr("Ask AI"), icon="chat", size="small", parent=right)
        self.ask_ai_button.clicked.connect(self._copy_ask_ai_template)
        self.combat_settings_button = Button(
            self.tr("Combat Settings"), icon="gear", size="small", parent=right
        )
        self.combat_settings_button.clicked.connect(self._open_combat_settings)
        top.addWidget(char_selector)
        top.addWidget(self.team_info_button)
        top.addWidget(self.ask_ai_button)
        top.addWidget(self.combat_settings_button)
        right_layout.addLayout(top)
        self._update_combat_settings_tooltip()

        self.editor = CodeEditor(right)
        self.editor.setMinimumHeight(520)
        self.editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        font = self.editor.font()
        font.setFamily("Consolas")
        font.setPointSize(10)
        self.editor.setFont(font)
        self.highlighter = PythonHighlighter(self.editor.document())
        self.editor.textChanged.connect(self._editor_text_changed)
        right_layout.addWidget(self.editor, 1)

        self.status_label = QLabel("", right)
        self.status_label.setWordWrap(True)
        right_layout.addWidget(self.status_label)

        bottom = FlowLayout(spacing=8)
        self.reset_button = Button(self.tr("Reset to Built In"), icon="refresh", size="small", parent=right)
        self.reset_button.clicked.connect(self._switch_code_mode)
        self.save_button = Button(self.tr("Save"), icon="check", variant="primary", size="small", parent=right)
        self.save_button.clicked.connect(self._save_current)
        bottom.addWidget(self.reset_button)
        bottom.addWidget(self.save_button)
        right_layout.addLayout(bottom)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        self.add_widget(splitter, stretch=1)
        self._set_editor_enabled(False)
        normalize_custom_teams()
        self._refresh_team_list()
        self._ensure_fstart_compat_task()
        theme.changed.connect(self._refresh_theme)

    def _refresh_theme(self):
        self.team_list.viewport().update()
        self._update_switch_all_button()
        self._update_code_mode_button()

    @property
    def name(self):
        return "队伍工坊"

    @property
    def icon(self):
        return icon("code")

    def _unique_characters(self):
        return sorted({info["cls"] for info in char_dict.values()},
                      key=lambda cls: get_english_char_name(cls).casefold())

    def _char_labels(self):
        result = {}
        for label, info in char_dict.items():
            result.setdefault(info["cls"], _label_name(label))
        return result

    def _refresh_team_list(self, selected_team=None):
        selected_team = normalize_team(selected_team) if selected_team else self.current_team
        teams = list_custom_teams()
        states = {team: team_code_state(team) for team in teams}
        self.team_list.blockSignals(True)
        self.team_list.clear()
        selected_row = -1
        for row, team in enumerate(teams):
            display_team = sorted(team, key=lambda name: get_english_char_name(name).casefold())
            label = ", ".join(self.tr(get_english_char_name(name)) for name in display_team)
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, list(team))
            self._mark_team_state(item, states[team])
            self.team_list.addItem(item)
            if team == selected_team:
                selected_row = row
        self.team_list.blockSignals(False)
        if selected_row < 0 and teams:
            selected_row = 0
        if selected_row >= 0:
            self.team_list.setCurrentRow(selected_row)
        else:
            self.current_team = None
            self.current_char_cls = None
            self.member_combo.clear()
            self._set_editor_enabled(False)
            self._update_team_info_button()
        self._update_switch_all_button(states)
        self._update_code_mode_button()

    @staticmethod
    def _mark_team_state(item, state):
        """TeamListDelegate paints the dot of the state in front of the team name."""
        item.setData(TEAM_CODE_STATE_ROLE, state)
        item.setToolTip(team_state_tooltip(state))

    def _refresh_team_state_marker(self):
        """Patch the marker of the current row after a single team switch.

        Rebuilding the whole list would drop the scroll position and re-run
        every team on disk, while this only re-reads the states once."""
        teams = list_custom_teams()
        states = {team: team_code_state(team) for team in teams}
        team = self.current_team
        row = teams.index(team) if team in teams else -1
        if row >= 0:
            item = self.team_list.item(row)
            if item is not None:
                self._mark_team_state(item, states[team])
        self._update_switch_all_button(states)

    def _team_selected(self, row):
        if self.suppress_selection_guard:
            return
        if not self._guard_unsaved_changes():
            self.suppress_selection_guard = True
            self.team_list.setCurrentRow(self.current_team_row)
            self.suppress_selection_guard = False
            return
        item = self.team_list.item(row)
        if item is None:
            return
        team = normalize_team(item.data(Qt.UserRole))
        # A list rebuild re-selects the same team, which must not jump back to the first member.
        member_index = max(self.current_member_index, 0) if team == self.current_team else 0
        self.current_team = team
        self.current_team_row = row
        self.member_combo.blockSignals(True)
        self.member_combo.clear()
        for class_name in self.current_team:
            self.member_combo.addItem(self.tr(get_english_char_name(class_name)), userData=class_name)
        self.member_combo.setCurrentIndex(member_index)
        self.member_combo.blockSignals(False)
        self._set_editor_enabled(True)
        self._member_selected(member_index)

    def _update_team_info_button(self):
        """The author's description belongs to the imported code, so it hides while built in code
        is in effect; a team created here has none. Teams imported before code modes existed
        never got imported copies and still show it."""
        visible = self.current_team is not None and self.current_code_state != TEAM_CODE_MODE_BUILTIN
        if visible:
            visible = bool(str(read_team_manifest(self.current_team).get("description") or "").strip())
        self.team_info_button.setVisible(visible)

    def _show_team_info(self):
        item = self.team_list.currentItem()
        if self.current_team is None or item is None:
            return
        TeamInfoDialog(read_team_manifest(self.current_team), item.text(), self.window()).exec()

    def _fstart_module(self):
        if TEAM_CODE_COMPAT is None:
            return None
        try:
            return TEAM_CODE_COMPAT.load_sibling("FStartCompat")
        except Exception as err:
            self.logger.error(f"load FStartCompat failed: {err}")
            return None

    def _ensure_fstart_compat_task(self):
        mod = self._fstart_module()
        if mod is not None and self.executor is not None:
            mod.ensure_compat_task(self.executor)

    def _update_combat_settings_tooltip(self):
        mod = self._fstart_module()
        if mod is None:
            self.combat_settings_button.hide()
            return
        cfg = mod.load_settings()
        if cfg.get("f_start_enabled"):
            tip = self.tr("F-start: On ({delay:.2f}s, grace {grace:.0f}s)").format(
                delay=float(cfg.get("f_start_delay", 0.35)),
                grace=float(cfg.get("f_grace_limit", 10.0)),
            )
        else:
            tip = self.tr("F-start: Off")
        self.combat_settings_button.setToolTip(tip)

    def _open_combat_settings(self):
        mod = self._fstart_module()
        if mod is None:
            return
        dialog = CombatSettingsDialog(mod.load_settings(), self.window())
        if dialog.exec():
            try:
                mod.save_settings(dialog.values())
                self._ensure_fstart_compat_task()
                self._update_combat_settings_tooltip()
                show_info_bar(self.window(), self.tr("Combat settings saved."), title=self.tr("Success"))
            except Exception as err:
                show_info_bar(self.window(), str(err), title=self.tr("Error"), error=True)
        dialog.deleteLater()

    def _member_selected(self, index):
        if index < 0 or self.current_team is None or self.suppress_selection_guard:
            return
        if not self._guard_unsaved_changes():
            self.suppress_selection_guard = True
            self.member_combo.setCurrentIndex(self.current_member_index)
            self.suppress_selection_guard = False
            return
        self.current_char_cls = self.char_by_name.get(self.member_combo.itemData(index))
        self.current_member_index = index
        self._load_editor_code()
        self._update_char_image()
        self._update_code_mode_button()

    def _set_editor_enabled(self, enabled):
        self.editor.setReadOnly(not enabled)
        for widget in (self.member_combo, self.delete_team_button,
                       self.export_team_button, self.ask_ai_button, self.reset_button, self.save_button):
            widget.setEnabled(enabled)
        # Workshop button should always remain enabled to allow browsing & importing any team
        self.workshop_button.setEnabled(True)
        if not enabled:
            self.loading_editor = True
            self.editor.clear()
            self.loading_editor = False
            self.status_label.setText(self.tr("Create or import a team to edit character code."))
            self.reset_button.setText(self.tr("Reset to Built In"))
            self._set_switch_icon(self.reset_button, TEAM_CODE_MODE_BUILTIN)

    def _load_editor_code(self):
        if self.current_team is None or self.current_char_cls is None:
            return
        code = read_team_char_code(self.current_team, self.current_char_cls)
        self.loading_editor = True
        self.editor.setPlainText(code)
        self.clean_code = code
        self.loading_editor = False
        self.status_label.setText("")
        self._diff_highlight_timer.stop()
        self._highlight_changed_lines()

    def _editor_text_changed(self):
        if self.loading_editor:
            return
        self._diff_highlight_timer.start()
        self.status_label.setText(self.tr("Unsaved changes") if self._has_unsaved_changes() else "")
        self._update_reset_enabled()

    def _has_unsaved_changes(self):
        return self.current_team is not None and self.editor.toPlainText() != self.clean_code

    def _confirm_discard_changes(self):
        box = confirmation_dialog(self.tr("Unsaved Changes"), self.tr("Discard unsaved character code changes?"), self.window())
        return bool(box.exec())

    def _guard_unsaved_changes(self):
        """Ask before unsaved code gets dropped and return whether to go on.

        Discarding puts the saved code back into the editor right away, so the
        reloads that follow do not ask a second time."""
        if not self._has_unsaved_changes():
            return True
        if not self._confirm_discard_changes():
            return False
        self._load_editor_code()
        return True

    def _create_team(self):
        defaults = self._detected_team()
        if len(defaults) != 3:
            defaults = self.characters[:3]
        dialog = TeamSelectionDialog(self.characters, defaults, self.window())
        if not dialog.exec():
            return
        team = normalize_team(dialog.selected_names())
        try:
            create_custom_team(team)
            self._refresh_team_list(team)
            show_info_bar(self.window(), self.tr("Team created."), title=self.tr("Success"))
        except Exception as e:
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)

    def _delete_team(self):
        if self.current_team is None:
            return
        team = self.current_team
        display_team = sorted(team, key=lambda name: get_english_char_name(name).casefold())
        team_name = ", ".join(self.tr(get_english_char_name(name)) for name in display_team)
        box = confirmation_dialog(
            self.tr("Delete Team"),
            self.tr("Permanently delete the team {team}?").format(team=team_name),
            self.window(),
        )
        if not box.exec():
            return
        try:
            delete_custom_team(team)
            self._reload_live_team_code(team)
            self.current_team = None
            self.current_char_cls = None
            self._refresh_team_list()
            show_info_bar(self.window(), self.tr("Team deleted."), title=self.tr("Success"))
        except Exception as e:
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)

    def _detected_team(self):
        if self.executor is None:
            return []
        tasks = list(getattr(self.executor, "onetime_tasks", [])) + list(getattr(self.executor, "trigger_tasks", []))
        for task in tasks:
            chars = getattr(task, "chars", None)
            if not chars or len(chars) != 3 or any(char is None for char in chars):
                continue
            classes = []
            for char in chars:
                info = char_dict.get(getattr(char, "char_name", None))
                if info is None:
                    break
                classes.append(info["cls"])
            if len(classes) == 3 and len(set(classes)) == 3:
                return classes
        return []

    def _save_current(self):
        """Save the editor and return whether it was written.

        Saving always makes the whole team's current code its imported code: a
        never imported team gets its first imported code, and a team running
        built in code first confirms replacing the imported code it keeps."""
        if self.current_team is None or self.current_char_cls is None:
            return False
        team = self.current_team
        code = self.editor.toPlainText()
        codes = {self.current_char_cls.__name__: code}
        try:
            state = team_code_state(team)
            if state == TEAM_CODE_MODE_BUILTIN and not self._confirm_replace_import(team, codes):
                return False
            save_team_code_as_import(team, codes)
            reloaded = self._reload_live_team_code(team)
            self.clean_code = code
            self.status_label.setText(self.tr("Saved and reloaded"))
            message = self.tr("Team character code saved.")
            if reloaded:
                message = self.tr("Team character code saved and reloaded for the matching team.")
            if state == TEAM_CODE_STATE_NONE:
                message += " " + translate_ui("The whole team's current code is now its imported code.")
            show_info_bar(self.window(), message, title=self.tr("Success"))
            self.logger.info(f"saved team char code {self.current_char_cls.__name__} as imported code: {team}")
        except Exception as e:
            self.logger.error(f"save team char code failed: {e}")
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)
            return False
        self._update_code_mode_button()
        self._refresh_team_state_marker()
        return True

    def _confirm_replace_import(self, team, codes):
        changed = changed_import_members(team, codes)
        if not changed:
            return True
        names = ", ".join(self.tr(get_english_char_name(name)) for name in changed)
        box = confirmation_dialog(
            translate_ui("Replace Imported Code"),
            translate_ui("This team runs built in code. Saving makes the whole team's current code "
                         "its imported code and replaces the imported code of: {names}").format(names=names),
            self.window(),
        )
        box.ok_button.setText(self.tr("Save"))
        box.cancel_button.setText(translate_ui("Cancel"))
        return bool(box.exec())

    @staticmethod
    def _switch_all_target(states):
        """Return (target, switchable teams). Only teams owning imported code can
        switch, and they decide which way the global button points."""
        switchable = [team for team, state in states.items() if state != TEAM_CODE_STATE_NONE]
        if switchable and all(states[team] == TEAM_CODE_MODE_IMPORT for team in switchable):
            return TEAM_CODE_MODE_BUILTIN, switchable
        return TEAM_CODE_MODE_IMPORT, switchable

    @staticmethod
    def _set_switch_icon(button, target_mode):
        """Color a switch button like the dot of the state it switches to, which
        turns the two buttons into the legend for the team list dots."""
        light, dark = _state_colors(target_mode)
        button.setIcon(icon("refresh", QColor(dark if theme.is_dark() else light)))

    def _update_switch_all_button(self, states=None):
        if states is None:
            states = {team: team_code_state(team) for team in list_custom_teams()}
        target, switchable = self._switch_all_target(states)
        self._set_switch_icon(self.switch_all_button, target)
        self.switch_all_button.setText(
            translate_ui("Switch All to Built In Code") if target == TEAM_CODE_MODE_BUILTIN
            else translate_ui("Switch All to Imported Code"))
        self.switch_all_button.setEnabled(bool(switchable))

    def _update_code_mode_button(self):
        if self.current_team is None or self.current_char_cls is None:
            return
        state = team_code_state(self.current_team)
        self.current_code_state = state
        if state == TEAM_CODE_MODE_IMPORT:
            target = TEAM_CODE_MODE_BUILTIN
            self.reset_button.setText(translate_ui("Switch to Built In Code"))
        elif state == TEAM_CODE_MODE_BUILTIN:
            target = TEAM_CODE_MODE_IMPORT
            self.reset_button.setText(translate_ui("Switch to Imported Code"))
        else:
            target = TEAM_CODE_MODE_BUILTIN
            self.reset_button.setText(translate_ui("Reset to Built In"))
        self._set_switch_icon(self.reset_button, target)
        self._update_reset_enabled()
        self._update_team_info_button()

    def _update_reset_enabled(self):
        """A never imported team has nothing to switch; its button only resets the
        editor, which is pointless while the editor already holds the built in code."""
        if self.current_team is None or self.current_char_cls is None:
            return
        enabled = True
        if self.current_code_state == TEAM_CODE_STATE_NONE:
            enabled = self.editor.toPlainText() != read_builtin_char_code(self.current_char_cls)
        self.reset_button.setEnabled(enabled)

    def _settle_unsaved_changes(self):
        """Let the user save or drop unsaved editor code before a switch rewrites it.
        Returns whether the switch may go on."""
        if not self._has_unsaved_changes():
            return True
        action = self._confirm_switch_changes()
        if action == "save":
            return self._save_current()
        if action == "discard":
            self._load_editor_code()
            return True
        return False

    def _switch_all_code_mode(self):
        if not self._settle_unsaved_changes():
            return
        states = {team: team_code_state(team) for team in list_custom_teams()}
        target, switchable = self._switch_all_target(states)
        if not switchable:
            show_info_bar(self.window(), translate_ui("No team has imported code to switch."),
                          title=self.tr("Team"))
            return
        content = (translate_ui("Switch all teams to built in code?")
                   if target == TEAM_CODE_MODE_BUILTIN
                   else translate_ui("Switch all teams to imported code?"))
        box = confirmation_dialog(translate_ui("Switch All Team Code"), content, self.window())
        box.ok_button.setText(translate_ui("Switch"))
        box.cancel_button.setText(translate_ui("Cancel"))
        if not box.exec():
            return
        try:
            summary = switch_all_teams_code_mode(target)
        except Exception as e:
            self.logger.error(f"switch all teams code mode failed: {e}")
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)
            return
        target_text = translate_ui("built in code") if target == TEAM_CODE_MODE_BUILTIN else translate_ui("imported code")
        for team in summary["switched"]:
            self._reload_live_team_code(team)
        self._refresh_team_list()
        if self.current_team is not None and self.current_char_cls is not None:
            self._load_editor_code()
        self.logger.info(f"switched all teams char code to {target}: {len(summary['switched'])} switched, "
                         f"{len(summary['drifted'])} drifted, {len(summary['failed'])} failed")
        parts = [translate_ui("Switched {count} teams to {target}.").format(
            count=len(summary["switched"]), target=target_text)]
        skipped = len(states) - len(switchable)
        if skipped:
            parts.append(translate_ui("Skipped {count} teams that never imported code.").format(count=skipped))
        if summary["drifted"]:
            parts.append(translate_ui(
                "Skipped {count} teams whose current code is not kept as imported code, switch them one by one."
            ).format(count=len(summary["drifted"])))
        if summary["failed"]:
            parts.append(translate_ui("Failed {count} teams.").format(count=len(summary["failed"])))
            title = translate_ui("Partially Completed") if summary["switched"] else self.tr("Error")
        else:
            title = self.tr("Success")
        show_info_bar(self.window(), " ".join(parts), title=title, error=bool(summary["failed"]))

    def _switch_code_mode(self):
        if self.current_team is None or self.current_char_cls is None:
            return
        team = self.current_team
        state = team_code_state(team)
        if state == TEAM_CODE_STATE_NONE:
            self._reset_to_builtin_code()
            return
        target = TEAM_CODE_MODE_BUILTIN if state == TEAM_CODE_MODE_IMPORT else TEAM_CODE_MODE_IMPORT
        if not self._settle_unsaved_changes():
            return
        # saving from built in code lands the team on imported code already
        if team_code_state(team) == target:
            return
        target_text = translate_ui("built in code") if target == TEAM_CODE_MODE_BUILTIN else translate_ui("imported code")
        drifted = drifted_team_members(team)
        keep_drifted = False
        if drifted:
            names = ", ".join(self.tr(get_english_char_name(name)) for name in drifted)
            action = self._confirm_switch_changes(
                translate_ui("Switch Character Code"),
                translate_ui("The current code of {names} is neither the built in nor the imported code "
                             "of this team and is lost when switching.").format(names=names),
                translate_ui("Keep as Imported Code and Switch"),
            )
            if action == "cancel":
                return
            keep_drifted = action == "save"
        else:
            content = (translate_ui("Switch the whole team to built in code?")
                       if target == TEAM_CODE_MODE_BUILTIN
                       else translate_ui("Switch the whole team to imported code?"))
            box = confirmation_dialog(translate_ui("Switch Character Code"), content, self.window())
            box.ok_button.setText(translate_ui("Switch"))
            box.cancel_button.setText(translate_ui("Cancel"))
            if not box.exec():
                return
        try:
            if keep_drifted:
                save_team_code_as_import(team, {})
            if team_code_state(team) != target:
                switch_team_code_mode(team, target)
            reloaded = self._reload_live_team_code(team)
            message = translate_ui("Switched to {target}.").format(target=target_text)
            if reloaded:
                message = translate_ui("Switched to {target} and reloaded for the matching team.").format(target=target_text)
            show_info_bar(self.window(), message, title=self.tr("Success"))
            self.logger.info(f"switched team char code to {target}: {team}")
        except Exception as e:
            self.logger.error(f"switch team char code failed: {e}")
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)
        self._load_editor_code()
        self._update_code_mode_button()
        self._refresh_team_state_marker()

    def _confirm_switch_changes(self, title=None, content=None, save_text=None):
        box = confirmation_dialog(
            title or translate_ui("Unsaved Changes"),
            content or translate_ui("Save the current character code changes before switching?"),
            self.window(),
        )
        box.ok_button.setText(save_text or translate_ui("Save and Switch"))
        box.cancel_button.setText(translate_ui("Cancel"))
        discard_button = box.add_button("discard", translate_ui("Discard and Switch"))
        buttons = [box.ok_button, discard_button, box.cancel_button]
        # Size the panel for all three translated action labels.
        text_width = max(box.title_label.sizeHint().width(), box.message_label.sizeHint().width()) + 48
        button_width = max(button.sizeHint().width() for button in buttons) * len(buttons) + 96
        box.panel.setFixedWidth(max(text_width, button_width))
        try:
            if box.exec():
                return "save"
            return "discard" if box.choice == "discard" else "cancel"
        finally:
            box.deleteLater()

    def _reset_to_builtin_code(self):
        """Put the built in code of the current character into the editor. Nothing
        is written; saving it afterwards works like saving any other edit."""
        if self.current_char_cls is None:
            return
        box = confirmation_dialog(
            translate_ui("Reset Character Code"),
            translate_ui("Reset this character to built in code for this team?"),
            self.window())
        if not box.exec():
            return
        self.editor.setPlainText(read_builtin_char_code(self.current_char_cls))

    def _export_team(self):
        if self.current_team is None:
            return
        self._export_team_codes(self.current_team)

    def _export_current_team(self):
        if self.executor is None:
            self._on_current_team_loaded(None)
            return
        tasks = list(getattr(self.executor, "onetime_tasks", [])) + list(getattr(self.executor, "trigger_tasks", []))
        task = next((item for item in tasks if callable(getattr(item, "load_chars", None))), None)
        if task is None:
            self._on_current_team_loaded(None)
            return
        self.export_current_button.setEnabled(False)
        try:
            job = self.executor.submit(lambda: self._load_current_team(task), name="detect current team")
            job.future.add_done_callback(self.current_team_loaded.emit)
        except Exception as e:
            self.export_current_button.setEnabled(True)
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)

    @staticmethod
    def _load_current_team(task):
        if task.next_frame() is None or not task.load_chars():
            return None
        chars = getattr(task, "chars", ())
        if len(chars) != 3 or any(char is None for char in chars):
            return None
        classes = [char_dict.get(getattr(char, "char_name", None), {}).get("cls") for char in chars]
        if None in classes or len(set(classes)) != 3:
            return None
        return normalize_team(classes)

    def _on_current_team_loaded(self, future):
        if self.export_current_button is not None:
            self.export_current_button.setEnabled(True)
        try:
            team = future.result() if future is not None else None
        except Exception as e:
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)
            return
        if not team:
            show_info_bar(self.window(), self.tr("No current team detected."), title=self.tr("Error"), error=True)
            return
        self._export_team_codes(team, allow_builtin=True)

    def _export_team_codes(self, team, allow_builtin=False):
        if team == self.current_team and self._has_unsaved_changes():
            show_info_bar(self.window(), self.tr("Save changes before exporting."), title=self.tr("Error"), error=True)
            return
        default_name = "_".join(get_english_char_name(name).replace(" ", "_") for name in team)
        dialog = ExportTeamDialog(default_name, self.window())
        if not dialog.exec():
            return
        destination = QFileDialog.getExistingDirectory(self.window(), self.tr("Choose Export Folder"))
        if not destination:
            return
        try:
            path = export_custom_team(team, destination, **dialog.values(), allow_builtin=allow_builtin)
            show_info_bar(self.window(), self.tr("Team exported to {path}").format(path=path), title=self.tr("Success"))
        except Exception as e:
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)

    def _import_team(self):
        if not self._guard_unsaved_changes():
            return
        archive_path, _filter = QFileDialog.getOpenFileName(
            self.window(), self.tr("Import Team"), "", self.tr("Zip files (*.zip)"))
        if not archive_path:
            return
        self._preview_and_import_archive(archive_path)

    def _open_workshop(self):
        # An import selects the imported team, so ask before anything is downloaded.
        if not self._guard_unsaved_changes():
            return
        active_team = self.current_team
        if active_team is None:
            detected = self._detected_team()
            if len(detected) == 3:
                try:
                    active_team = normalize_team(detected)
                except ValueError:
                    active_team = None
        cached = get_cached_workshop_teams()
        dialog = WorkshopDialog(
            cached,
            parent=self.window(),
            auto_load=(cached is None),
            current_team=active_team,
            avatar_catalog=get_char_avatar_catalog(),
        )
        dialog.import_requested.connect(lambda code: self._import_workshop_code(code, dialog))
        dialog.exec()
        dialog.deleteLater()

    def _import_workshop_code(self, code, parent):
        if self._workshop_importing:
            return
        base_url = str(code.get("_base_url") or WORKSHOP_TEAMS_ALL_URL)
        raw_url = str(code.get("rawUrl") or code.get("downloadUrl") or "").strip()
        if not raw_url and code.get("filename"):
            raw_url = urljoin(base_url, "codes/" + quote(str(code["filename"]), safe="/-_."))
        elif raw_url and "://" not in raw_url:
            raw_url = urljoin(base_url, raw_url.lstrip("/"))
        parsed = urlparse(raw_url)
        # Published workshop indexes can still contain the previous server's URLs.
        if parsed.hostname == "okwwcharcode.ok-script.com":
            parsed = parsed._replace(netloc=urlparse(base_url).netloc)
            raw_url = parsed.geturl()
        if parsed.scheme != "https" or parsed.hostname not in WORKSHOP_ARCHIVE_HOSTS:
            show_info_bar(parent, self.tr("Workshop download URL is invalid."), title=self.tr("Error"), error=True)
            return

        self._workshop_importing = True
        if hasattr(parent, "set_importing"):
            parent.set_importing(True, target_code=code)

        def _worker():
            try:
                content = None
                last_error = None
                for req_url in _workshop_request_urls(raw_url):
                    try:
                        with urlopen(Request(req_url, headers={"User-Agent": WORKSHOP_USER_AGENT}), timeout=30) as response:
                            content = response.read(20_000_001)
                        break
                    except Exception as err:
                        last_error = err
                        continue
                if content is None:
                    raise last_error or ValueError("Download failed")
                if len(content) > 20_000_000:
                    raise ValueError(self.tr("Workshop archive is too large."))
                try:
                    self._workshop_download_finished.emit(code, content, parent)
                except RuntimeError:
                    pass
            except Exception as err:
                try:
                    self._workshop_download_failed.emit(str(err), parent)
                except RuntimeError:
                    pass

        threading.Thread(target=_worker, name="team_workshop_download", daemon=True).start()

    def _on_workshop_download_finished(self, code, content, parent):
        self._workshop_importing = False
        try:
            if hasattr(parent, "set_importing"):
                parent.set_importing(False)
        except RuntimeError:
            parent = None
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                archive_path = Path(temp_dir) / Path(str(code.get("filename") or "team.zip")).name
                archive_path.write_bytes(content)
                imported = self._preview_and_import_archive(archive_path, expected_team=None)
            if imported and parent is not None:
                try:
                    if hasattr(parent, "refresh_local_teams"):
                        parent.refresh_local_teams()
                except RuntimeError:
                    pass
        except Exception as e:
            target = parent if parent is not None else self.window()
            try:
                show_info_bar(target, str(e), title=self.tr("Workshop Error"), error=True)
            except RuntimeError:
                show_info_bar(self.window(), str(e), title=self.tr("Workshop Error"), error=True)

    def _on_workshop_download_failed(self, error_msg, parent):
        self._workshop_importing = False
        try:
            if hasattr(parent, "set_importing"):
                parent.set_importing(False)
            show_info_bar(parent, error_msg, title=self.tr("Workshop Error"), error=True)
        except RuntimeError:
            show_info_bar(self.window(), error_msg, title=self.tr("Workshop Error"), error=True)

    def _preview_and_import_archive(self, archive_path, expected_team=None):
        try:
            info = inspect_team_archive(archive_path)
            if expected_team is not None and normalize_team(info["team"]) != normalize_team(expected_team):
                raise ValueError(self.tr("The archive is for a different team."))
        except Exception as e:
            box = confirmation_dialog(translate_ui("Invalid Team Archive"), str(e), self.window())
            box.ok_button.setText(translate_ui("Close"))
            box.cancel_button.hide()
            box.exec()
            return False
        translated_team = ", ".join(
            self.tr(name.strip()) for name in info["manifest"]["team"].split(",")
        )
        dialog = ImportTeamDialog(info["manifest"], translated_team, self.window())
        if not dialog.exec():
            return False
        try:
            import_custom_team(info)
            self._refresh_team_list(info["team"])
            reloaded = self._reload_live_team_code(info["team"])
            message = self.tr("Team imported.")
            if reloaded:
                message = self.tr("Team imported and reloaded for the matching team.")
            show_info_bar(self.window(), message, title=self.tr("Success"))
            return True
        except Exception as e:
            show_info_bar(self.window(), str(e), title=self.tr("Error"), error=True)
            return False

    def _reload_live_team_code(self, team):
        if self.executor is None:
            return 0
        reloaded = 0
        expected_team = normalize_team(team)
        tasks = list(getattr(self.executor, "onetime_tasks", [])) + list(getattr(self.executor, "trigger_tasks", []))
        for task in tasks:
            chars = getattr(task, "chars", None)
            if not chars or len(chars) != 3 or any(char is None for char in chars):
                continue
            infos = [char_dict.get(char.char_name) for char in chars]
            if any(info is None for info in infos):
                continue
            if normalize_team(info["cls"] for info in infos) != expected_team:
                continue
            old_types = tuple(type(char) for char in chars)
            apply_team_char_classes(task, chars)
            reloaded += sum(old is not type(char) for old, char in zip(old_types, chars))
        return reloaded

    def _highlight_changed_lines(self):
        if self.current_char_cls is None:
            self.editor.setExtraSelections([])
            return
        builtin_lines = read_builtin_char_code(self.current_char_cls).splitlines()
        current_lines = self.editor.toPlainText().splitlines()
        changed_lines = set()
        for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, builtin_lines, current_lines).get_opcodes():
            if tag != "equal":
                changed_lines.update(range(j1, max(j2, j1 + 1)))
        selections = []
        highlight = QColor(255, 230, 130, 80)
        for line in sorted(changed_lines):
            block = self.editor.document().findBlockByNumber(line)
            if block.isValid():
                selection = QTextEdit.ExtraSelection()
                selection.cursor = QTextCursor(block)
                selection.format.setBackground(highlight)
                selection.format.setProperty(QTextFormat.FullWidthSelection, True)
                selections.append(selection)
        self.editor.setExtraSelections(selections)

    def _copy_ask_ai_template(self):
        if self.current_char_cls is None:
            return
        class_name = self.current_char_cls.__name__
        # This text is a prompt for an external AI, so it stays in English on
        # purpose: translated instructions make the model answer in translation.
        template = (
            f'```python\n{self.editor.toPlainText()}\n```\n\n'
            'I want to implement:\n\n'
            f'Please modify the full {class_name} character automation code above.\n\n'
            'Return only the complete modified Python code for the whole file, '
            'not a patch and not an explanation.\n'
            f'Keep the class name as {class_name}. Preserve imports that are still needed.\n\n'
            'Use this BaseChar reference while reasoning about helper methods, task APIs, '
            f'state, switching, cooldowns, and combat flow:\n{BASE_CHAR_URL}\n'
        )
        QApplication.clipboard().setText(template)
        show_info_bar(self.window(), self.tr("Ask AI template copied. Paste it into an AI chatbot."), title=self.tr("Copied"))

    def _open_upload_team(self):
        QDesktopServices.openUrl(QUrl(UPLOAD_TEAM_URL))

    def _update_char_image(self):
        self.char_image_label.clear()
        if not self.show_char_feature_image:
            return
        pixmap = self._get_char_feature_image(self.char_label_by_cls.get(self.current_char_cls))
        if pixmap is not None and not pixmap.isNull():
            self.char_image_label.setPixmap(pixmap)

    def _get_char_feature_image(self, label_name):
        if not label_name:
            return None
        return get_char_avatar_catalog().get_feature_pixmap(label_name, size=38)

    def showEvent(self, event):
        super().showEvent(event)
        self._ensure_fstart_compat_task()
        if not self.show_char_feature_image:
            self.show_char_feature_image = True
        self._update_char_image()

    def hideEvent(self, event):
        # Ignore spontaneous hides (window minimize / desktop switch); only act on tab switches,
        # and actually discard the buffer when the user confirms.
        if not event.spontaneous() and self._has_unsaved_changes():
            if self._confirm_discard_changes():
                self._load_editor_code()
        super().hideEvent(event)

# >>> ok-workshop extras (kept by the self-update merge)
def _install_workshop_extras():
    if TEAM_CODE_COMPAT is None:
        return
    tab_class = TEAM_CODE_COMPAT.find_tab_class(globals())
    if tab_class is not None:
        TEAM_CODE_COMPAT.load_sibling('WorkshopExtras').install(tab_class)


try:
    _install_workshop_extras()
except Exception as extras_error:  # the page still works without the update button
    Logger.get_logger(__name__).error('workshop extras install failed', extras_error)
# <<< ok-workshop extras