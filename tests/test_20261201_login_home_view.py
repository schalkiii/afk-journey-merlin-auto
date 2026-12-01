"""2026-12-01 实机修复：冷启动落在家园视图时登录白等 180 秒、愿望单从子页起步三连空。

现场（08:16–08:19 登录 ✘ 185.4s）：游戏冷启动后直接停在家园视图，`_wait_for_start`
只认「开始界面 / 主界面 / 月卡礼包 / 空白弹窗」，家园一个都不命中，白等到 180 秒超时。
家园说明已经越过开始界面，调恢复点「世界」切回世界地图即可。

现场（08:50 家园愿望单 ✘ 35.3s）：上一任务推图收尾把界面留在挂机关卡/玩法目录，
`_ensure_panel` 三轮回退找不到入口、返回箭头也认不出（日志三行「界面未知」），只睡不
退出，3 轮全空。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import common
import start
import yuanwangdan


class _Clock:
    """假时钟：time() 只读，sleep() 推进，避免用例真等 5 秒 × 3 轮。"""

    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


# ===== 1. 登录：家园视图视为已越过开始界面 =====

def test_wait_for_start_accepts_home_view(monkeypatch):
    """start 不可见但处于家园视图：应切回世界地图并返回 True，而不是白等。"""
    recovered = {"count": 0}
    monkeypatch.setattr(start, "_find", lambda *args, **kwargs: None)
    monkeypatch.setattr(start, "at_main_interface", lambda: False)
    monkeypatch.setattr(start, "at_home_view", lambda: True)
    monkeypatch.setattr(start, "recover_to_main_interface",
                        lambda: recovered.__setitem__("count", recovered["count"] + 1) or True)
    logs = []
    monkeypatch.setattr(start, "log", logs.append)

    assert start._wait_for_start("start.png", "yueka.png", "libao.png", timeout=5) is True
    assert recovered["count"] == 1
    assert any("家园视图" in message for message in logs)


def test_wait_for_start_still_waits_when_not_home_view(monkeypatch):
    """既不在主界面也不在家园：保持原行为（超时返回 False），不能误判成功。"""
    clock = _Clock()
    monkeypatch.setattr(start, "_find", lambda *args, **kwargs: None)
    monkeypatch.setattr(start, "at_main_interface", lambda: False)
    monkeypatch.setattr(start, "at_home_view", lambda: False)
    monkeypatch.setattr(start, "time", clock)
    monkeypatch.setattr(start, "log", lambda message: None)

    assert start._wait_for_start("start.png", "yueka.png", "libao.png", timeout=3) is False


# ===== 2. common.at_home_view 判据本体 =====

def test_at_home_view_requires_world_icon_and_weak_catalog(monkeypatch):
    """世界按钮命中 + 玩法目录达不到严格阈值 → 家园；主界面真按钮则不判家园。"""
    shijie = common.get_template_path("shijie.png")
    wanfamulu = common.get_template_path("wanfamulu.png")

    monkeypatch.setattr(
        common, "find_center_silent",
        lambda path, threshold=0.8, **kwargs: (
            (1568, 743) if path == shijie and threshold <= 1.0 else
            (765, 886) if path == wanfamulu and threshold <= 0.887 else None
        ),
    )
    assert common.at_home_view() is True

    # 主界面：同一帧里玩法目录匹配 ≈1.0，超过严格阈值 → 不是家园
    monkeypatch.setattr(
        common, "find_center_silent",
        lambda path, threshold=0.8, **kwargs: (
            (1568, 743) if path == shijie and threshold <= 1.0 else
            (765, 886) if path == wanfamulu else None
        ),
    )
    assert common.at_home_view() is False

    # 看不到世界按钮 → 不是家园
    monkeypatch.setattr(common, "find_center_silent", lambda *args, **kwargs: None)
    assert common.at_home_view() is False


# ===== 3. 家园愿望单：界面未知时交通用恢复 =====

def test_ensure_panel_recovers_when_interface_unknown(monkeypatch):
    """三轮回退全找不到入口且不在主界面时，每轮都要调恢复退出，而不是只睡 1 秒。"""
    recovered = {"count": 0}
    clock = _Clock()
    monkeypatch.setattr(yuanwangdan, "time", clock)
    monkeypatch.setattr(yuanwangdan, "_find", lambda *args, **kwargs: None)
    monkeypatch.setattr(yuanwangdan, "_enter_homestead", lambda *args, **kwargs: False)
    monkeypatch.setattr(yuanwangdan, "at_main_interface", lambda: False)
    monkeypatch.setattr(
        yuanwangdan, "flow_return_main",
        lambda *args, **kwargs: recovered.__setitem__("count", recovered["count"] + 1) or True,
    )
    logs = []
    monkeypatch.setattr(yuanwangdan, "log", logs.append)

    assert yuanwangdan._ensure_panel() is False
    assert recovered["count"] == 3
    assert sum("界面未知" in message for message in logs) == 3
