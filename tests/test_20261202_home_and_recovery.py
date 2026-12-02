"""2026-12-02 实机修复：家园判据阈值、玩法目录点击特效、后台截图异常、巅峰阵容补点。

现场（08:04 登录 ✘ / 08:04 邮件 ✘ / 08:05 普竞 ✘）：
- 冷启动后游戏停在家园视图，`at_home_view()` 的「世界」按钮阈值 0.90 太严：真实
  家园现场只有 0.815，被漏判成主界面；恢复流程点「世界」后立刻被判成功并返回，
  实际仍在家园，后续邮件 / 普竞在错界面里连败。
- 点完「玩法目录」后游戏点击特效压在文字上，`wanfamulu` 从 0.885 掉到 0.679，
  补点时重新匹配永远找不到按钮。

现场（09:15 家园愿望单 ✘）：windows-capture 抛普通 Exception
（"Failed to convert item to GraphicsCaptureItem"），旧实现只捕获固定几种异常，
异常冒到任务层，整项失败。

现场（08:56 巅峰竞技场 ✘ 0 场）：三次「编辑下一场」后仍没出现「战斗」——首次
点击被窗口激活吞掉，旧上限 3 只差一次补点。且失败现场在收尾恢复后才保存，看不见
阵容页。
"""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import common
import dianfengjingjichang as df
import start


class _Clock:
    """假时钟：time() 只读，sleep() 推进，避免用例真等。"""

    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _by_score(scores):
    """按「模板名 → 现场分数」模拟 find_center_silent 的阈值判断。"""

    def fake_find(template_path, threshold=0.8, timeout=None, **kwargs):
        name = os.path.basename(template_path)
        score = scores.get(name)
        if score is not None and threshold <= score:
            return (100, 100)
        return None

    return fake_find


# ===== 1. 家园判据：真实家园的「世界」按钮只有 0.815 =====

def test_at_home_view_accepts_real_home_score(monkeypatch):
    """2026-12-02 家园现场：世界 0.815 / 玩法目录 0.887 / 家园入口 0.663。"""
    monkeypatch.setattr(common, "find_center_silent", _by_score({
        "shijie.png": 0.815,
        "wanfamulu.png": 0.887,
        "jiayuanrukou.png": 0.663,
    }))
    assert common.at_home_view() is True
    assert common.at_main_interface() is False


def test_at_main_interface_accepts_home_entry_when_catalog_obscured(monkeypatch):
    """主界面被点击特效压住玩法目录（0.679）时，仍能靠「家园」入口认出来。"""
    monkeypatch.setattr(common, "find_center_silent", _by_score({
        "shijie.png": 0.616,
        "wanfamulu.png": 0.679,
        "jiayuanrukou.png": 0.871,
    }))
    assert common.at_main_interface() is True


def test_at_main_interface_false_when_neither_anchor(monkeypatch):
    """既没有玩法目录也没有家园入口（子页/黑屏）→ 不是主界面。"""
    monkeypatch.setattr(common, "find_center_silent", _by_score({
        "shijie.png": 0.616,
        "wanfamulu.png": 0.679,
        "jiayuanrukou.png": 0.663,
    }))
    assert common.at_main_interface() is False


# ===== 2. 登录收尾：落在家园时切回世界地图，而不是白等 120 秒 =====

def test_login_final_confirm_recovers_from_home_view(monkeypatch):
    clock = _Clock()
    state = {"main": False}
    logs = []
    monkeypatch.setattr(start, "time", clock)
    monkeypatch.setattr(start, "wait_for_game_ready", lambda timeout=None: ("ok", "就绪"))
    monkeypatch.setattr(start, "_wait_for_start", lambda *args, **kwargs: True)
    monkeypatch.setattr(start, "_dismiss_popups", lambda *args, **kwargs: None)
    monkeypatch.setattr(start, "at_main_interface", lambda: state["main"])
    monkeypatch.setattr(start, "at_home_view", lambda: not state["main"])
    monkeypatch.setattr(
        start, "recover_to_main_interface",
        lambda: state.__setitem__("main", True) or True,
    )
    monkeypatch.setattr(start, "_find", lambda *args, **kwargs: None)
    monkeypatch.setattr(start, "log", logs.append)

    assert start.main() is True
    assert any("家园视图" in message for message in logs)


# ===== 3. 玩法目录：点击特效压住文字时用首次坐标补点 =====

def test_open_wanfamulu_reclicks_saved_position(monkeypatch):
    clicks = []
    titles = [None, (963, 97)]
    monkeypatch.setattr(
        common, "find_center_silent",
        lambda path, threshold=0.8, **kwargs: (
            (765, 886) if os.path.basename(path) == "wanfamulu.png"
            else titles.pop(0) if os.path.basename(path) == "wanfamulubiaoti.png"
            else None
        ),
    )
    monkeypatch.setattr(common, "at_main_interface", lambda: True)
    monkeypatch.setattr(common, "click_position",
                        lambda pos, **kwargs: clicks.append(pos))
    monkeypatch.setattr(common, "log", lambda message: None)

    assert common.open_wanfamulu() is True
    assert clicks == [(765, 886), (765, 886)]


def test_open_wanfamulu_accepts_slow_panel(monkeypatch):
    """标题没认出来但界面已离开主界面：按已打开继续，不再盲目补点。"""
    clicks = []
    logs = []
    monkeypatch.setattr(
        common, "find_center_silent",
        lambda path, threshold=0.8, **kwargs: (
            (765, 886) if os.path.basename(path) == "wanfamulu.png" else None
        ),
    )
    monkeypatch.setattr(common, "at_main_interface", lambda: False)
    monkeypatch.setattr(common, "click_position",
                        lambda pos, **kwargs: clicks.append(pos))
    monkeypatch.setattr(common, "log", logs.append)

    assert common.open_wanfamulu() is True
    assert clicks == [(765, 886)]
    assert any("已打开" in message for message in logs)


# ===== 4. 后台截图：任何初始化异常都降级为普通截图 =====

class _CaptureError(Exception):
    """模拟 windows-capture 抛出的非固定类型异常（不是标准库里的某一种）。"""


def test_background_capture_swallows_unexpected_exception(monkeypatch):
    class _FailingCapture:
        def __init__(self, **kwargs):
            raise _CaptureError("Failed to convert item to GraphicsCaptureItem")

    fake_module = types.SimpleNamespace(WindowsCapture=_FailingCapture)
    monkeypatch.setitem(sys.modules, "windows_capture", fake_module)
    session = {
        "hwnd": None, "session": None, "control": None,
        "frame": None, "frame_ts": 0.0, "error": None,
        "last_start": 0.0, "warned": False,
    }
    monkeypatch.setattr(common, "_bg_session", session)
    monkeypatch.setattr(common, "log", lambda message: None)

    assert common._start_background_capture(123) is False
    assert "GraphicsCaptureItem" in session["error"]


# ===== 5. 恢复流程：全黑画面不盲点，日志点名锁屏 =====

def test_recover_waits_on_blank_screen(monkeypatch):
    clock = _Clock()
    logs = []
    clicks = []
    monkeypatch.setattr(common, "time", clock)
    monkeypatch.setattr(common, "check_stop", lambda: None)
    monkeypatch.setattr(common, "at_main_interface", lambda: False)
    monkeypatch.setattr(common, "is_loading_screen", lambda **kwargs: True)
    monkeypatch.setattr(common, "find_center_silent", lambda *args, **kwargs: None)
    monkeypatch.setattr(common, "click_blank_to_exit", lambda: clicks.append("blank"))
    monkeypatch.setattr(common, "send_coord", lambda x, y: clicks.append((x, y)))
    monkeypatch.setattr(common, "click_position",
                        lambda pos, **kwargs: clicks.append(pos))
    monkeypatch.setattr(common, "log", logs.append)

    assert common.recover_to_main_interface(max_tries=2) is False
    assert clicks == []
    assert sum("等待画面恢复" in message for message in logs) == 2
    assert "疑似锁屏" in logs[-1]


# ===== 6. 巅峰竞技场：吞一次点击后仍能补到「战斗」 =====

def test_dianfeng_lineup_keeps_clicking_until_battle(monkeypatch):
    clicks = []
    logs = []
    hits = [
        (df.tpl_bianji, (100, 100)),
        (df.tpl_bianji, (100, 100)),
        (df.tpl_bianji, (100, 100)),
        (df.tpl_bianji, (100, 100)),
        (df.tpl_zhandou, (100, 100)),
    ]
    monkeypatch.setattr(df, "_wait_for_any", lambda *args, **kwargs: hits.pop(0))
    monkeypatch.setattr(df, "find_center_silent", lambda *args, **kwargs: (100, 100))
    monkeypatch.setattr(df, "game_client_region", lambda: (0, 0, 1600, 900))
    monkeypatch.setattr(df, "click_position",
                        lambda pos, **kwargs: clicks.append(pos))
    monkeypatch.setattr(df, "wait_and_click", lambda *args, **kwargs: True)
    monkeypatch.setattr(df, "time", _Clock())
    monkeypatch.setattr(df, "_confirm_partial_team_dialog", lambda *args, **kwargs: True)
    monkeypatch.setattr(df, "capture_failure_context",
                        lambda *args, **kwargs: logs.append("capture"))
    monkeypatch.setattr(df, "log", logs.append)

    assert df._select_opponent_and_lineup() is True
    # 第一次点击是选择对手；之后 4 次「编辑下一场」+ 最后 1 次「战斗」
    assert clicks[0] != (100, 100)
    assert clicks.count((100, 100)) == 5
    assert "capture" not in logs


# ===== 7. 运行期间保持唤醒 =====

def test_display_awake_acquire_and_release(monkeypatch):
    calls = []
    monkeypatch.setattr(common, "_set_thread_execution_state",
                        lambda flags: calls.append(flags) or 1)
    monkeypatch.setattr(common, "_display_awake", {"active": False})

    assert common.acquire_display_awake() is True
    common.release_display_awake()
    assert calls == [0x80000003, 0x80000000]
