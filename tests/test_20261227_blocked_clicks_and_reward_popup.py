"""2026-12-27 实机：活动奖励弹窗卡登录 + Windows 浮窗遮挡点击导致整轮失败。

现场：
- 12-27 10:19 自动登录后直接弹「魔潮退散」奖励页（按钮「收获奖励」），登录只认
  start/主界面/空白关闭，白等 270 秒；随后 3 项任务因回不到主界面被跳过并熔断。
- 12-26 底部栏点击点被 Windows 任务栏隐藏图标浮层 `TaskbarExtendedUIFlyout` 占用，
  机器人拒绝点击，普竞空等 215 秒；后续 10 项全部失败。
- 12-24 一个无标题顶层窗口占住点击点（日志「属于「」」），加之结算页没有退出模板，
  3 项跳过熔断。

本文件覆盖：奖励弹窗识别/领取、结算页返回、遮挡后点标题栏重试、光标归还避开任务栏。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import common
import start


class _Clock:
    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_game_ready_markers_include_reward_popup():
    """活动奖励弹窗必须算「游戏已就绪」，否则 wait_for_game_ready 白等 90 秒。"""
    names = {name for _label, name in common.GAME_READY_MARKERS}
    assert "shouhuojiangli.png" in names
    assert os.path.exists(common.get_template_path("shouhuojiangli.png"))


def test_wait_for_start_accepts_reward_popup(monkeypatch):
    """start 界面之后直接弹活动奖励页时，登录应转弹窗清理而不是白等 180 秒。"""
    logs = []
    monkeypatch.setattr(start, "at_main_interface", lambda: False)
    monkeypatch.setattr(start, "at_home_view", lambda: False)
    monkeypatch.setattr(
        start, "_find",
        lambda path, *args, **kwargs: (
            (798, 674) if "shouhuojiangli" in str(path) else None
        ),
    )
    monkeypatch.setattr(start, "log", logs.append)
    monkeypatch.setattr(start.time, "sleep", lambda _seconds: None)

    assert start._wait_for_start("start.png", "yueka.png", "libao.png", timeout=5) is True
    assert any("活动奖励" in message for message in logs)


def test_dismiss_popups_clicks_reward(monkeypatch):
    """活动奖励弹窗要被点掉，否则它会一直挡在主界面前面。"""
    clicked = []
    state = {"seen": 0}

    def fake_find(path, *args, **kwargs):
        if "shouhuojiangli" in str(path):
            state["seen"] += 1
            return (798, 674) if state["seen"] == 1 else None
        return None

    monkeypatch.setattr(start, "_find", fake_find)
    monkeypatch.setattr(
        start, "wait_and_click",
        lambda path, name, *args, **kwargs: clicked.append(name) or True,
    )
    monkeypatch.setattr(start.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(start, "POPUP_IDLE_TIMEOUT", 0.0)

    start._dismiss_popups("a", "b", "c")

    assert any("shouhuojiangli" in name for name in clicked)


def _stub_recover(monkeypatch, target_name, target_pos):
    logs, clicks = [], []

    def fake_find(path, threshold=0.8, **kwargs):
        return target_pos if os.path.basename(path) == target_name else None

    monkeypatch.setattr(common, "check_stop", lambda: None)
    monkeypatch.setattr(common, "at_main_interface", lambda: False)
    monkeypatch.setattr(common, "is_loading_screen", lambda **kwargs: False)
    monkeypatch.setattr(common, "find_center_silent", fake_find)
    monkeypatch.setattr(common, "click_position",
                        lambda pos, **kwargs: clicks.append(pos))
    monkeypatch.setattr(common, "click_blank_to_exit", lambda: None)
    monkeypatch.setattr(common, "send_coord", lambda x, y: None)
    monkeypatch.setattr(common, "log", logs.append)
    monkeypatch.setattr(common.time, "sleep", lambda _seconds: None)
    return logs, clicks


def test_recover_clicks_reward_button(monkeypatch):
    logs, clicks = _stub_recover(monkeypatch, "shouhuojiangli.png", (798, 674))

    assert common.recover_to_main_interface(max_tries=1) is False
    assert clicks == [(798, 674)]
    assert any("收获奖励" in message for message in logs)


def test_recover_clicks_settlement_back(monkeypatch):
    logs, clicks = _stub_recover(monkeypatch, "jiesuanfanhui.png", (402, 829))

    assert common.recover_to_main_interface(max_tries=1) is False
    assert clicks == [(402, 829)]
    assert any("结算页" in message for message in logs)


def test_send_coord_dismisses_cover_and_retries(monkeypatch):
    """被任务栏浮层盖住时，点一下标题栏让它失焦关闭，然后补点目标。"""
    state = {"cover": [False, False, True], "title": 0, "raw": []}
    monkeypatch.setattr(common, "check_stop", lambda: None)
    monkeypatch.setattr(common, "ensure_game_clickable", lambda: True)
    monkeypatch.setattr(common, "point_owned_by_game",
                        lambda x, y: state["cover"].pop(0))
    monkeypatch.setattr(common, "_window_root_at", lambda x, y: 123)
    monkeypatch.setattr(common, "_window_title", lambda hwnd: "TaskbarExtendedUIFlyout")
    monkeypatch.setattr(common, "_window_class_name",
                        lambda hwnd: "TopLevelWindowForOverflowXamlIsland")
    monkeypatch.setattr(common, "_window_pid", lambda hwnd: 999)
    monkeypatch.setattr(common, "find_game_window", lambda: 456)
    monkeypatch.setattr(common, "_activate_game_window", lambda hwnd: None)
    monkeypatch.setattr(
        common, "_click_title_bar",
        lambda: state.__setitem__("title", state["title"] + 1) or True,
    )
    monkeypatch.setattr(common, "_write_coord_raw",
                        lambda x, y, **kwargs: state["raw"].append((x, y)) or True)
    monkeypatch.setattr(common, "_read_cursor_pos", lambda: None)
    monkeypatch.setattr(common, "log", lambda message: None)
    monkeypatch.setattr(common.time, "sleep", lambda _seconds: None)

    common.send_coord(1122, 973)

    assert state["title"] == 1
    assert state["raw"] == [(1122, 973)]


def test_cursor_restore_avoids_taskbar(monkeypatch):
    """原光标停在任务栏上时，归还点要换到游戏标题栏/客户区，避免重新弹浮层。"""
    monkeypatch.setattr(common, "_work_area_rect", lambda: (0, 0, 1920, 1040))
    monkeypatch.setattr(common, "_safe_cursor_point", lambda: (960, 500))

    assert common._cursor_restore_target((100, 1070)) == (960, 500)
    assert common._cursor_restore_target((100, 500)) == (100, 500)
