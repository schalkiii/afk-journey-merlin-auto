"""2026-11-29 实机修复：巅峰竞技场「上阵人数不满」确认框不点，战斗不会开始。

今天 08:11–08:20 空等 567 秒、完成 0 场。用户在实机现场确认：点「战斗」后弹了
「上阵人数不满，确认直接开始战斗吗？」，一直没点，战斗从未开始。
弹窗与迷梦之域同一个（`shangzhenbuman.png`，11-14 采集），按钮偏移也按那次的现场图。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dianfengjingjichang as df

# 文案中心 (803,441) + 实测偏移 (140,144) = 绿✓中心 (943,585)：写死绝对值，
# 避免用例跟着常量一起漂移（改错偏移时必须转红）
GREEN_CHECK_POS = (943, 585)


def _stub_confirm(monkeypatch, dialog_present):
    clicks = []
    state = {"visible": dialog_present}
    monkeypatch.setattr(df, "log", lambda message: None)
    monkeypatch.setattr(df.time, "sleep", lambda _seconds: None)

    def fake_find(template_path, threshold=0.8, timeout=None, **kwargs):
        if template_path == df.tpl_partial_team and state["visible"]:
            return (803, 441)
        return None

    monkeypatch.setattr(df, "find_center_silent", fake_find)

    def fake_click(pos, wait=0, twice=False):
        clicks.append(pos)
        if pos == GREEN_CHECK_POS:
            state["visible"] = False   # 点对了绿✓，弹窗关闭

    monkeypatch.setattr(df, "click_position", fake_click)
    return clicks


def test_confirm_partial_team_clicks_green_check(monkeypatch):
    clicks = _stub_confirm(monkeypatch, dialog_present=True)

    assert df._confirm_partial_team_dialog() is True
    assert GREEN_CHECK_POS in clicks


def test_confirm_partial_team_noop_when_absent(monkeypatch):
    clicks = _stub_confirm(monkeypatch, dialog_present=False)

    assert df._confirm_partial_team_dialog() is False
    assert clicks == []


def test_recover_during_battle_confirms_partial_team(monkeypatch):
    """等结算信号期间也要处理它：今天正是这条空等路径把 567 秒耗光的。"""
    clicks = _stub_confirm(monkeypatch, dialog_present=True)
    monkeypatch.setattr(df, "at_main_interface", lambda: False)
    monkeypatch.setattr(df, "is_loading_screen", lambda: False)
    monkeypatch.setattr(df, "dismiss_popup_away_from", lambda: False)

    assert df._recover_during_battle("「战斗」后", df.tpl_zhandou) is True
    assert GREEN_CHECK_POS in clicks
