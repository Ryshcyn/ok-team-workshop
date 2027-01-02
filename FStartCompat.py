"""Physical F-key combat start & zero-overhead restart auto-reset layer.

Inspired by wk321425/coco-ww (AGPL-3.0) and adapted as a zero-host-edit plugin
hook for OK-WW:
- Watches physical F (0x46) and ESC (0x1B) rising edges on a background 50ms
  thread while the game window is foreground, ignoring script-sent F / ESC.
- In non-open-world combat instances (Tower, Matrix, Wastes, Boss/4C domains),
  starts AutoCombatTask after a configurable delay (default 0.35s) without
  waiting for target lock-on or health bars; ignores Open World F presses and
  Echo absorb prompts.
- Zero-overhead restart & pause interruption:
  - Normal combat ticks inside ``sleep()`` / ``next_frame()`` ONLY check two
    boolean flags (~50ns, zero OpenCV, zero ``reset_scene()``, zero impact on
    tight rotation timings).
  - Background thread monitors ``executor._last_frame`` via a 32x-strided slice
    for sustained pure-black loading screens (>=0.35s) and sets the abort flag
    off-thread.
  - Physical ESC sets a pending check flag so the next tick verifies
    ``in_team()[0]`` once after the pause menu appears (>=0.15s) and aborts
    immediately if the party HUD disappeared (never false-triggers on 3-5s
    ultimate cutscenes).
- Registers an invisible ``FStartCombatTask`` compatibility shim so coco-ww
  community team scripts that inspect ``FStartCombatTask`` work natively.
"""
import ctypes
import functools
import importlib
import json
import sys
import threading
import time
from pathlib import Path

from ok import Logger, TriggerTask, og
from ok.util.config import Config

logger = Logger.get_logger(__name__)

F_VK = 0x46
ESC_VK = 0x1B
KEY_POLL_INTERVAL = 0.05
SELF_KEY_GRACE = 0.25
F_EXTRA_LIFETIME = 10.0
ABSORB_PROMPT_WINDOW = 1.0
F_PROMPT_REREAD_INTERVAL = 0.5
GRACE_TARGET_INTERVAL = 0.3
GRACE_LOG_INTERVAL = 10.0
ESC_SETTLE_SECONDS = 0.15
ESC_CHECK_WINDOW = 2.0
BLACK_POLL_INTERVAL = 0.20
BLACK_SCREEN_STOP_SECONDS = 0.35
BLACK_PIXEL_MAX = 12
RESTART_HUD_LOST_SECONDS = 8.0

SETTINGS_FILE = "ok_team_workshop_settings.json"
DEFAULT_SETTINGS = {
    "f_start_enabled": True,
    "f_start_delay": 0.35,
    "f_grace_limit": 10.0,
    "auto_reset_on_restart": True,
}

_HOOK_MARKER = "_ok_workshop_fstart_hook"
_SELF_F_FILTER_MARKER = "_ok_workshop_self_f_filter"
_settings_lock = threading.Lock()
_cached_settings = None


def _clamp_float(value, low, high, default):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN
        return default
    return max(low, min(high, num))


def _normalize_settings(raw):
    data = dict(DEFAULT_SETTINGS)
    if isinstance(raw, dict):
        if "f_start_enabled" in raw:
            data["f_start_enabled"] = bool(raw["f_start_enabled"])
        if "f_start_delay" in raw:
            data["f_start_delay"] = round(_clamp_float(raw["f_start_delay"], 0.0, 10.0, 0.35), 2)
        if "f_grace_limit" in raw:
            data["f_grace_limit"] = round(_clamp_float(raw["f_grace_limit"], 0.0, 600.0, 10.0), 1)
        if "auto_reset_on_restart" in raw:
            data["auto_reset_on_restart"] = bool(raw["auto_reset_on_restart"])
    return data


def settings_path():
    folder = Path(getattr(Config, "config_folder", "configs") or "configs")
    return folder / SETTINGS_FILE


def load_settings(force_reload=False):
    global _cached_settings
    with _settings_lock:
        if _cached_settings is not None and not force_reload:
            return dict(_cached_settings)
        raw = None
        path = settings_path()
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception as err:
                logger.warning(f"ok-workshop: failed to read {path}: {err}")
        _cached_settings = _normalize_settings(raw)
        return dict(_cached_settings)


def save_settings(new_settings):
    global _cached_settings
    normalized = _normalize_settings(new_settings)
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    with _settings_lock:
        _cached_settings = normalized
    return dict(normalized)


def _fast_is_black_frame(frame):
    """Sub-millisecond pure-black check using strided numpy sampling (no copy)."""
    if frame is None:
        return False
    try:
        shape = getattr(frame, "shape", None)
        if not shape or len(shape) < 2 or shape[0] < 32 or shape[1] < 32:
            return False
        sample = frame[::32, ::32]
        return int(sample.max()) < BLACK_PIXEL_MAX
    except Exception:
        return False


class FKeyWatcher:
    """Background 50ms watcher for physical F / ESC keys and black loading screens."""

    def __init__(self):
        self.last_press = -1.0
        self.last_esc_press = -1.0
        self.is_game_foreground = None
        self._active_task = None
        self._thread = None
        self._lock = threading.Lock()
        self._self_held = {"f": False, "esc": False}
        self._self_until = {"f": 0.0, "esc": 0.0}
        self._black_since = 0.0
        self._last_black_poll = 0.0

    @staticmethod
    def _norm_key(key):
        text = str(key or "").strip().lower()
        if text == "f":
            return "f"
        if text in ("esc", "escape"):
            return "esc"
        return ""

    def note_self_key(self, key, down_time=None):
        name = self._norm_key(key)
        if not name:
            return
        with self._lock:
            if down_time is None:
                self._self_held[name] = True
            else:
                self._self_until[name] = max(
                    self._self_until[name],
                    time.monotonic() + float(down_time) + SELF_KEY_GRACE,
                )

    def note_self_key_up(self, key):
        name = self._norm_key(key)
        if not name:
            return
        with self._lock:
            self._self_held[name] = False
            self._self_until[name] = max(self._self_until[name], time.monotonic() + SELF_KEY_GRACE)

    def _self_pressing(self, name="f"):
        with self._lock:
            return self._self_held.get(name, False) or time.monotonic() < self._self_until.get(name, 0.0)

    def start(self, is_game_foreground, task=None):
        with self._lock:
            self.is_game_foreground = is_game_foreground
            if task is not None:
                self._active_task = task
            if sys.platform != "win32":
                return
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._watch, name="ok_workshop_f_key_watch", daemon=True)
            self._thread.start()

    def _watch(self):
        try:
            get_key_state = ctypes.windll.user32.GetAsyncKeyState
            get_key_state.restype = ctypes.c_short
        except Exception as err:
            logger.error(f"ok-workshop: cannot access GetAsyncKeyState ({err})")
            return
        was_f_down = False
        was_esc_down = False
        while True:
            try:
                f_down = bool(get_key_state(F_VK) & 0x8000)
                esc_down = bool(get_key_state(ESC_VK) & 0x8000)
                was_f_down = self.on_sample(f_down, was_f_down)
                was_esc_down = self.on_esc_sample(esc_down, was_esc_down)
                self._poll_black_screen()
            except Exception as err:
                logger.error(f"ok-workshop: key watcher stopped ({err})")
                return
            time.sleep(KEY_POLL_INTERVAL)

    def on_sample(self, down, was_down):
        if down and not was_down and self._foreground():
            if self._self_pressing("f"):
                logger.debug("ok-workshop: script-sent F ignored")
            else:
                self.last_press = time.time()
                logger.debug("ok-workshop: physical F pressed")
        return down

    def on_esc_sample(self, down, was_down):
        if down and not was_down and self._foreground():
            if self._self_pressing("esc"):
                logger.debug("ok-workshop: script-sent ESC ignored")
            else:
                now = time.time()
                self.last_esc_press = now
                logger.debug("ok-workshop: physical ESC pressed")
                task = self._active_task
                if (
                    task is not None
                    and getattr(task, "_in_combat", False)
                    and load_settings()["auto_reset_on_restart"]
                ):
                    task._ok_esc_check_at = now
                    task._ok_esc_check_pending = True
        return down

    def _poll_black_screen(self):
        """Off-thread check on cached ``executor._last_frame`` for restart loading screens."""
        now_mono = time.monotonic()
        if now_mono - self._last_black_poll < BLACK_POLL_INTERVAL:
            return
        self._last_black_poll = now_mono
        task = self._active_task
        if (
            task is None
            or not getattr(task, "_in_combat", False)
            or not load_settings()["auto_reset_on_restart"]
        ):
            self._black_since = 0.0
            return
        executor = getattr(task, "executor", None) or getattr(task, "_executor", None)
        frame = getattr(executor, "_last_frame", None) if executor is not None else None
        if _fast_is_black_frame(frame):
            if self._black_since <= 0:
                self._black_since = now_mono
            elif now_mono - self._black_since >= BLACK_SCREEN_STOP_SECONDS:
                self._black_since = 0.0
                task._ok_abort_reason = "loading screen detected"
                task._ok_abort_combat = True
        else:
            self._black_since = 0.0

    def _foreground(self):
        try:
            return bool(self.is_game_foreground and self.is_game_foreground())
        except Exception:
            return False


f_key_watcher = FKeyWatcher()


def _install_self_f_filter():
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        current = user32.GetAsyncKeyState
    except Exception as err:
        logger.warning(f"ok-workshop: self-F filter unavailable: {err}")
        return False
    if getattr(current, _SELF_F_FILTER_MARKER, False) or getattr(current, "coco_self_f_filter", False):
        return True
    current.restype = ctypes.c_short
    current.argtypes = (ctypes.c_int,)

    def _filtered(vk):
        state = current(vk)
        if state and getattr(vk, "value", vk) == F_VK and f_key_watcher._self_pressing("f"):
            return 0
        return state

    setattr(_filtered, _SELF_F_FILTER_MARKER, True)
    user32.GetAsyncKeyState = _filtered
    return True


def _is_auto_combat(task):
    try:
        from src.task.AutoCombatTask import AutoCombatTask
        return isinstance(task, AutoCombatTask)
    except Exception:
        return False


def _ensure_watcher_started(task):
    def _is_fg():
        hwnd = getattr(task, "hwnd", None)
        return hwnd is not None and hwnd.is_foreground()

    f_key_watcher.start(_is_fg, task=task)


def _last_f_press(task):
    best = f_key_watcher.last_press
    try:
        best = max(best, float(task.__dict__.get("_f_pressed_at", -1.0)))
    except (TypeError, ValueError):
        pass
    return best


def _drop_pending_f(task):
    task._ok_f_consumed = time.time()


def _clear_abort_flags(task):
    task._ok_abort_combat = False
    task._ok_abort_reason = ""
    task._ok_esc_check_pending = False
    task._ok_esc_check_at = 0.0
    task._ok_not_in_team_since = 0.0


def _note_f_prompt(task):
    from src.Labels import Labels
    try:
        f_box = task.find_one(Labels.pick_up_f_hcenter_vcenter, box=task.f_search_box, threshold=0.8)
    except Exception:
        return
    if not f_box:
        task._ok_f_prompt_box = None
        return
    now = time.time()
    last = getattr(task, "_ok_f_prompt_box", None)
    moved = (
        last is None
        or abs(f_box.y - last.y) > f_box.height / 2
        or abs(f_box.x - last.x) > f_box.width / 2
    )
    read_at = getattr(task, "_ok_f_prompt_read_at", 0.0)
    if moved or now - read_at >= F_PROMPT_REREAD_INTERVAL:
        is_absorb = False
        try:
            if not task.is_open_world_auto_combat():
                absorb = task.absorb_echo_text()
                if absorb is not None:
                    text_box = f_box.copy(
                        x_offset=f_box.width * 5.2,
                        width_offset=f_box.width * 6,
                        height_offset=4.5 * f_box.height,
                        y_offset=-0.8 * f_box.height,
                        name="f_prompt_text",
                    )
                    is_absorb = bool(task.ocr(box=text_box, match=absorb))
        except Exception:
            is_absorb = False
        task._ok_f_prompt_is_absorb = is_absorb
        task._ok_f_prompt_read_at = now
    task._ok_f_prompt_box = f_box
    if getattr(task, "_ok_f_prompt_is_absorb", False):
        task._ok_absorb_prompt_at = now


def _should_start_combat_by_key(task):
    cfg = load_settings()
    enabled = cfg["f_start_enabled"]
    if enabled:
        _ensure_watcher_started(task)
        _note_f_prompt(task)
    pressed = _last_f_press(task)
    consumed = getattr(task, "_ok_f_consumed", -1.0)
    if pressed <= consumed:
        return False
    if not enabled:
        task._ok_f_consumed = pressed
        return False
    waited = time.time() - pressed
    delay = cfg["f_start_delay"]
    if waited < delay:
        return False
    if waited > delay + F_EXTRA_LIFETIME:
        task._ok_f_consumed = pressed
        return False
    if not task.load_chars():
        return False
    task._ok_f_consumed = pressed
    try:
        if task.is_open_world_auto_combat():
            task.log_info("F 开始战斗: 大世界里按的 F, 忽略")
            return False
    except Exception:
        pass
    absorb_at = getattr(task, "_ok_absorb_prompt_at", -1.0)
    if abs(pressed - absorb_at) <= ABSORB_PROMPT_WINDOW:
        task.log_info("F 开始战斗: 按的是吸收声骸, 忽略")
        return False
    return True


def _start_combat_by_key(task):
    task.has_lavitator = task.find_one("edge_levitator", threshold=0.65)
    task._in_combat = True
    now = time.time()
    task._ok_f_grace_since = now
    task._ok_f_grace_log = now
    _clear_abort_flags(task)
    _ensure_watcher_started(task)
    if task.config.get("Auto Target", True):
        task.middle_click()
    task.scene.set_in_combat()
    task.log_info(f"enter combat by physical F {task.has_lavitator}")
    return True


def _f_grace_hold(task):
    since = getattr(task, "_ok_f_grace_since", -1.0)
    if not getattr(task, "_in_combat", False) or since <= 0:
        return False
    held = time.time() - since
    limit = load_settings()["f_grace_limit"]
    if limit > 0 and held >= limit:
        task._ok_f_grace_since = -1.0
        task.log_info(f"F 开始战斗: {limit:.1f} 秒还没锁到目标, 按原规则找怪")
        return False
    task.middle_click(interval=GRACE_TARGET_INTERVAL)
    now = time.time()
    if now - getattr(task, "_ok_f_grace_log", 0.0) >= GRACE_LOG_INTERVAL:
        task._ok_f_grace_log = now
        task.log_info(f"F 开始战斗: 还没锁到目标, 不判脱战({held:.0f}s)")
    return True


def _abort_and_reset(task, reason, *, raise_exc=True):
    logger.info(f"ok-workshop: auto-reset combat on restart ({reason})")
    _clear_abort_flags(task)
    task._ok_f_grace_since = -1.0
    _drop_pending_f(task)
    if hasattr(task, "reset_auto_combat"):
        task.reset_auto_combat(f"restart detected: {reason}")
    else:
        task.reset_to_false(f"restart detected: {reason}")
    if raise_exc:
        from src.task.BaseCombatTask import NotInCombatException
        raise NotInCombatException(f"restart detected: {reason}")


def _fast_check_abort_flags(task, *, raise_exc=True):
    """50-nanosecond fast path on combat thread: only touches CV if ESC or black-screen fired."""
    if getattr(task, "_ok_abort_combat", False):
        reason = getattr(task, "_ok_abort_reason", "") or "loading screen detected"
        _abort_and_reset(task, reason, raise_exc=raise_exc)
        return True
    if not getattr(task, "_ok_esc_check_pending", False):
        return False
    if getattr(task, "_ok_in_esc_check", False):
        return False
    esc_at = getattr(task, "_ok_esc_check_at", 0.0)
    elapsed = time.time() - esc_at
    if elapsed < ESC_SETTLE_SECONDS:
        return False
    if elapsed > ESC_CHECK_WINDOW:
        task._ok_esc_check_pending = False
        return False
    task._ok_in_esc_check = True
    try:
        in_team_ok = bool(task.in_team()[0])
    except Exception:
        in_team_ok = True
    finally:
        task._ok_in_esc_check = False
    if not in_team_ok:
        _abort_and_reset(task, "physical ESC pause menu", raise_exc=raise_exc)
        return True
    return False


def _check_restart_in_combat_check(task):
    """Fallback HUD-loss check only when ``do_check_in_combat`` itself is called."""
    if not _is_auto_combat(task) or not getattr(task, "_in_combat", False):
        return False
    if not load_settings()["auto_reset_on_restart"]:
        return False
    if _fast_check_abort_flags(task, raise_exc=False):
        return True
    if getattr(task, "in_liberation", False):
        task._ok_not_in_team_since = 0.0
        return False
    try:
        in_team_ok = bool(task.in_team()[0])
    except Exception:
        return False
    if in_team_ok:
        task._ok_not_in_team_since = 0.0
        return False
    now = time.monotonic()
    lost_since = getattr(task, "_ok_not_in_team_since", 0.0)
    if lost_since <= 0:
        task._ok_not_in_team_since = now
        return False
    if now - lost_since >= RESTART_HUD_LOST_SECONDS:
        _abort_and_reset(task, f"left party HUD for {now - lost_since:.1f}s", raise_exc=False)
        return True
    return False


def _hook_send_keys():
    """Track script-sent F/ESC keys and run 2-bool abort check inside sleep()/next_frame()."""
    base_ww = importlib.import_module("src.task.BaseWWTask").BaseWWTask
    if _HOOK_MARKER in base_ww.__dict__:
        return "already-installed"

    orig_send_key = base_ww.send_key
    orig_send_key_down = base_ww.send_key_down
    orig_send_key_up = base_ww.send_key_up
    orig_sleep = base_ww.sleep
    orig_next_frame = base_ww.next_frame

    @functools.wraps(orig_send_key)
    def send_key_tracked(self, *args, **kwargs):
        key = args[0] if args else kwargs.get("key")
        down_time = kwargs.get("down_time", args[1] if len(args) > 1 else 0.02)
        f_key_watcher.note_self_key(key, down_time=down_time)
        return orig_send_key(self, *args, **kwargs)

    @functools.wraps(orig_send_key_down)
    def send_key_down_tracked(self, *args, **kwargs):
        key = args[0] if args else kwargs.get("key")
        f_key_watcher.note_self_key(key, down_time=None)
        return orig_send_key_down(self, *args, **kwargs)

    @functools.wraps(orig_send_key_up)
    def send_key_up_tracked(self, *args, **kwargs):
        key = args[0] if args else kwargs.get("key")
        try:
            return orig_send_key_up(self, *args, **kwargs)
        finally:
            f_key_watcher.note_self_key_up(key)

    @functools.wraps(orig_sleep)
    def sleep_with_abort_check(self, *args, **kwargs):
        res = orig_sleep(self, *args, **kwargs)
        if getattr(self, "_ok_abort_combat", False) or getattr(self, "_ok_esc_check_pending", False):
            _fast_check_abort_flags(self, raise_exc=True)
        return res

    @functools.wraps(orig_next_frame)
    def next_frame_with_abort_check(self, *args, **kwargs):
        frame = orig_next_frame(self, *args, **kwargs)
        if getattr(self, "_ok_abort_combat", False) or getattr(self, "_ok_esc_check_pending", False):
            _fast_check_abort_flags(self, raise_exc=True)
        return frame

    base_ww.send_key = send_key_tracked
    base_ww.send_key_down = send_key_down_tracked
    base_ww.send_key_up = send_key_up_tracked
    base_ww.sleep = sleep_with_abort_check
    base_ww.next_frame = next_frame_with_abort_check
    setattr(base_ww, _HOOK_MARKER, True)
    return "wrapped"


def _hook_combat_check():
    combat_check = importlib.import_module("src.combat.CombatCheck").CombatCheck
    if _HOOK_MARKER in combat_check.__dict__:
        return "already-installed"

    orig_has_target = combat_check.has_target
    orig_target_enemy = combat_check.target_enemy
    orig_do_reset = combat_check.do_reset_to_false

    @functools.wraps(orig_has_target)
    def has_target_with_f_grace(self, *args, **kwargs):
        got = orig_has_target(self, *args, **kwargs)
        if got:
            self._ok_f_grace_since = -1.0
        return got

    @functools.wraps(orig_target_enemy)
    def target_enemy_with_f_grace(self, wait=True, time_out=None, check_health=False):
        if wait and _is_auto_combat(self):
            if self.target_visible():
                self._ok_f_grace_since = -1.0
                return True
            if _f_grace_hold(self):
                return True
        return orig_target_enemy(self, wait=wait, time_out=time_out, check_health=check_health)

    @functools.wraps(orig_do_reset)
    def do_reset_with_f_grace(self):
        self._ok_f_grace_since = -1.0
        _clear_abort_flags(self)
        return orig_do_reset(self)

    combat_check.has_target = has_target_with_f_grace
    combat_check.target_enemy = target_enemy_with_f_grace
    combat_check.do_reset_to_false = do_reset_with_f_grace
    setattr(combat_check, _HOOK_MARKER, True)
    return "wrapped"


def _hook_base_combat_task():
    base_combat = importlib.import_module("src.task.BaseCombatTask").BaseCombatTask
    if _HOOK_MARKER in base_combat.__dict__:
        return "already-installed"

    orig_do_check = base_combat.do_check_in_combat
    orig_check_abyss = getattr(base_combat, "check_abyss_start", None)

    @functools.wraps(orig_do_check)
    def do_check_with_f_start(self, target):
        if _is_auto_combat(self):
            _ensure_watcher_started(self)
            if getattr(self, "_in_combat", False):
                if _check_restart_in_combat_check(self):
                    return False
            else:
                if _should_start_combat_by_key(self):
                    return _start_combat_by_key(self)
        return orig_do_check(self, target)

    base_combat.do_check_in_combat = do_check_with_f_start

    if callable(orig_check_abyss):
        @functools.wraps(orig_check_abyss)
        def check_abyss_with_f_start(self, has_f):
            if _is_auto_combat(self) and load_settings()["f_start_enabled"]:
                return False
            return orig_check_abyss(self, has_f)

        base_combat.check_abyss_start = check_abyss_with_f_start

    setattr(base_combat, _HOOK_MARKER, True)
    return "wrapped"


def _hook_auto_combat_task():
    auto_combat = importlib.import_module("src.task.AutoCombatTask").AutoCombatTask
    if _HOOK_MARKER in auto_combat.__dict__:
        return "already-installed"

    orig_enable = auto_combat.enable
    orig_combat_end = auto_combat.combat_end
    orig_run_auto_combat = auto_combat.run_auto_combat

    @functools.wraps(orig_enable)
    def enable_with_f_start(self, *args, **kwargs):
        _drop_pending_f(self)
        _clear_abort_flags(self)
        _ensure_watcher_started(self)
        return orig_enable(self, *args, **kwargs)

    @functools.wraps(orig_combat_end)
    def combat_end_with_f_start(self, *args, **kwargs):
        _drop_pending_f(self)
        self._ok_f_grace_since = -1.0
        _clear_abort_flags(self)
        return orig_combat_end(self, *args, **kwargs)

    @functools.wraps(orig_run_auto_combat)
    def run_auto_combat_with_reset(self, *args, **kwargs):
        _ensure_watcher_started(self)
        ret = orig_run_auto_combat(self, *args, **kwargs)
        if ret and load_settings()["auto_reset_on_restart"]:
            self.chars = [None, None, None]
            self.freeze_durations = []
            _drop_pending_f(self)
            _clear_abort_flags(self)
        return ret

    auto_combat.enable = enable_with_f_start
    auto_combat.combat_end = combat_end_with_f_start
    auto_combat.run_auto_combat = run_auto_combat_with_reset
    setattr(auto_combat, _HOOK_MARKER, True)
    return "wrapped"


class FStartCombatTask(TriggerTask):
    """Invisible compatibility shim for coco-ww team scripts that inspect FStartCombatTask."""

    def __init__(self, executor, app=None):
        app = app if app is not None else getattr(executor, "_app", None) or getattr(og, "app", None)
        super().__init__(executor, app)
        self.name = "F 开始战斗 (队伍工坊兼容壳)"
        self.description = "Compatible shim for coco-ww team scripts; configure inside Team Workshop."
        self.default_config["_enabled"] = True
        self.trigger_interval = 60
        self.visible = False

    @property
    def enabled(self):
        return bool(load_settings()["f_start_enabled"])

    @property
    def f_start_delay(self):
        return float(load_settings()["f_start_delay"])

    @property
    def grace_limit(self):
        return float(load_settings()["f_grace_limit"])

    def run(self):
        return None


def ensure_compat_task(executor):
    """Register the hidden FStartCombatTask shim on ``executor`` once."""
    if executor is None:
        return False
    trigger_tasks = getattr(executor, "trigger_tasks", None)
    if not isinstance(trigger_tasks, list):
        return False
    for task in trigger_tasks:
        if type(task).__name__ == "FStartCombatTask":
            return True
    try:
        app = getattr(executor, "_app", None) or getattr(og, "app", None)
        shim = FStartCombatTask(executor, app)
        trigger_tasks.append(shim)
        logger.info("ok-workshop: registered hidden FStartCombatTask compatibility shim")
        return True
    except Exception as err:
        logger.warning(f"ok-workshop: failed to register FStartCombatTask shim: {err}")
        return False


def install():
    """Install all F-start & zero-overhead restart auto-reset hooks idempotently."""
    load_settings()
    status = {
        "self_f_filter": _install_self_f_filter(),
        "send_keys": _hook_send_keys(),
        "combat_check": _hook_combat_check(),
        "base_combat": _hook_base_combat_task(),
        "auto_combat": _hook_auto_combat_task(),
    }
    logger.info(f"ok-workshop f-start compat: {status}")
    return status
