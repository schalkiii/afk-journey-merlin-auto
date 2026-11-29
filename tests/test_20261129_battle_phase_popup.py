"""2026-11-29 实机修复：公会争霸「战斗阶段」通报弹窗盖住主界面。

现场：08:29 起整屏被压暗，只有一个「查看战斗结果」按钮，没有 exit / exitck /
「点击空白处关闭」。翻翻乐 / 推图 / 家园愿望单 / 幻灵推图 / 循环推图 5 项全部
「未能回到主界面」连败。`recover_to_main_interface` 必须先点掉这个弹窗。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import common


def _stub_recover(monkeypatch, popup_visible):
    """两轮回合：首轮可能有点击，第二轮 at_main_interface 为真。"""
    clicks = []
    state = {"main": False, "rounds": 0}
    popup_tpl = common.get_template_path("chakanzhandoujieguo.png")
    exitck_tpl = common.get_template_path("exitck.png")
    monkeypatch.setattr(common, "check_stop", lambda: None)
    monkeypatch.setattr(common, "log", lambda message: clicks.append(("log", message)))
    monkeypatch.setattr(common, "time", common.time)   # 保持原引用，避免 sleep 被误替换
    monkeypatch.setattr(common.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(common, "game_client_region", lambda: (0, 0, 1600, 900))
    monkeypatch.setattr(common, "click_position",
                        lambda pos, **kwargs: clicks.append(("click", pos)))
    monkeypatch.setattr(common, "send_coord",
                        lambda x, y: clicks.append(("send", (x, y))))
    monkeypatch.setattr(common, "click_blank_to_exit", lambda: clicks.append(("blank", None)))

    def fake_at_main():
        state["rounds"] += 1
        return state["rounds"] > 2   # 第三轮起算回到主界面

    monkeypatch.setattr(common, "at_main_interface", fake_at_main)

    def fake_find(template_path, threshold=0.8, timeout=None, **kwargs):
        if template_path == popup_tpl:
            return (900, 600) if popup_visible else None
        if template_path == exitck_tpl:
            return (698, 994) if not popup_visible else None
        return None

    monkeypatch.setattr(common, "find_center_silent", fake_find)
    return clicks


def test_recover_clicks_view_result_when_battle_phase_popup(monkeypatch):
    clicks = _stub_recover(monkeypatch, popup_visible=True)

    assert common.recover_to_main_interface() is True
    assert ("click", (900, 600)) in clicks
    assert any("战斗阶段" in message for kind, message in clicks if kind == "log")


def test_recover_uses_exit_when_popup_absent(monkeypatch):
    """没有该弹窗时保持原行为：走 exitck，不去点「查看战斗结果」。"""
    clicks = _stub_recover(monkeypatch, popup_visible=False)

    assert common.recover_to_main_interface() is True
    assert ("send", (698, 994)) in clicks
    assert ("click", (900, 600)) not in clicks
