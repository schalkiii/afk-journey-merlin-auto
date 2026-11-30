"""2026-11-30 实机修复：家园视图被主界面判据误判成主界面。

现场（08:16:41 翻翻乐 ✘ 19.9s）：红点领取收尾后游戏停在家园——底部栏是「玩点目录」，
与「玩法目录」模板相似度 0.887（≥0.8）且没有返回箭头，`at_main_interface()` 返回
True，收尾恢复直接静默返回；翻翻乐随后在家园里点「菜单 → 任务」，任务面板永远
打不开，19.9 秒判失败。

修复：家园右下角有「世界」切换按钮（主界面没有，现场实测 1.000 / 其它现场 ≤0.654），
主界面真「玩法目录」按钮匹配 ≥0.95。两者一起用区分家园与主界面；恢复流程遇到
家园视图先点「世界」切回世界地图。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import common

SHIJIE = common.get_template_path("shijie.png")
WANFAMULU = common.get_template_path("wanfamulu.png")


def _stub_find(monkeypatch, *, home_view, main_view):
    """按模板与阈值模拟匹配结果：home_view=家园（wanfamulu 0.887 + 世界按钮）。"""

    def fake_find(template_path, threshold=0.8, timeout=None, **kwargs):
        if template_path == WANFAMULU:
            if main_view:
                return (765, 886)          # 真按钮：任何阈值都命中（≈1.0）
            if home_view and threshold <= 0.887:
                return (765, 886)          # 家园「玩点目录」：过 0.8，过不了 0.95
            return None
        if template_path == SHIJIE:
            # 世界按钮现场实测 1.000，这里按「分数是否过阈值」模拟，改坏阈值会转红
            return (1568, 743) if home_view and threshold <= 1.0 else None
        return None

    monkeypatch.setattr(common, "find_center_silent", fake_find)


def test_at_main_interface_false_in_home_view(monkeypatch):
    """家园视图：wanfamulu 0.887 + 世界按钮可见 → 不能判成主界面。"""
    _stub_find(monkeypatch, home_view=True, main_view=False)
    assert common.at_main_interface() is False


def test_at_main_interface_true_on_real_main(monkeypatch):
    """主界面：wanfamulu ≈1.0、无世界按钮 → 判成主界面。"""
    _stub_find(monkeypatch, home_view=False, main_view=True)
    assert common.at_main_interface() is True


def test_at_main_interface_world_icon_does_not_beat_real_button(monkeypatch):
    """主界面真按钮 ≈1.0 时，即使世界按钮模板误命中也不能否定主界面。"""
    _stub_find(monkeypatch, home_view=True, main_view=True)
    assert common.at_main_interface() is True


def test_recover_clicks_world_to_leave_home_view(monkeypatch):
    """恢复流程在家园视图里必须点「世界」切回世界地图。"""
    state = {"main": False}
    clicks = []
    logs = []

    monkeypatch.setattr(common, "check_stop", lambda: None)
    monkeypatch.setattr(common, "log", logs.append)
    monkeypatch.setattr(common, "game_client_region", lambda: (0, 0, 1600, 900))
    monkeypatch.setattr(common, "click_blank_to_exit", lambda: None)
    monkeypatch.setattr(common, "send_coord", lambda x, y: None)

    def fake_click(pos, **kwargs):
        clicks.append(pos)
        state["main"] = True      # 点「世界」后已回世界地图

    monkeypatch.setattr(common, "click_position", fake_click)
    monkeypatch.setattr(common, "at_main_interface", lambda: state["main"])

    def fake_find(template_path, threshold=0.8, timeout=None, **kwargs):
        if template_path == SHIJIE:
            return (1568, 743) if threshold <= 1.0 else None
        return None

    monkeypatch.setattr(common, "find_center_silent", fake_find)

    assert common.recover_to_main_interface() is True
    assert (1568, 743) in clicks
    assert any("家园视图" in message for message in logs)


def test_recover_does_not_click_world_on_main(monkeypatch):
    """已处于主界面时恢复流程直接返回，不点任何东西。"""
    clicks = []
    monkeypatch.setattr(common, "check_stop", lambda: None)
    monkeypatch.setattr(common, "at_main_interface", lambda: True)
    monkeypatch.setattr(common, "click_position",
                        lambda pos, **kwargs: clicks.append(pos))
    monkeypatch.setattr(common, "find_center_silent",
                        lambda *args, **kwargs: (1568, 743))

    assert common.recover_to_main_interface() is True
    assert clicks == []
