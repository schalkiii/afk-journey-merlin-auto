"""2026-12-01 实机修复：迷梦点「战斗」被吞后白等 120 秒、狩猎「加入」误入子页被判失败。

现场（08:21–08:24 迷梦 ✘ 193.3s）：08:21:48 点「战斗」后 145 秒无任何结束信号，
失败现场停在战斗准备页（战斗 0.963 / 阵容推荐 0.994 / 挑战 0.490）——点击被吞或
战斗结束后直接回准备页，旧判据只认「挑战可见且战斗不可见」，两种情况都认不出。

现场（08:30 狩猎悬赏 ✘ 129.3s）：第二次点「加入」后面板标题消失、补点在旧坐标无效，
旧实现直接标「本次加入未生效」并让整条任务判未完成；实际多半是点进了别的子页。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lieshouxunshang as hunt
import mimengzhiyu as mm


class _Clock:
    """假时钟：time() 只读、sleep() 推进，保证等待循环不会因真实时间不走而死循环。"""

    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _stub_battle_env(monkeypatch, zhandou_visible):
    """handle_battle 的环境桩：跳过随机等待与结算清理，记录点击。"""
    clicks = []
    monkeypatch.setattr(mm, "random_sleep", lambda: None)
    monkeypatch.setattr(mm, "send_coord", lambda x, y: clicks.append((x, y)))
    monkeypatch.setattr(mm, "click_position", lambda pos, **kwargs: clicks.append(pos))
    monkeypatch.setattr(mm, "close_result_popups", lambda *args, **kwargs: True)
    monkeypatch.setattr(mm, "time", _Clock())
    return clicks, {"zhandou_calls": 0, "zhandou_visible": zhandou_visible}


def test_battle_reclicks_and_ends_when_returned_to_prepare_page(monkeypatch):
    """点战斗后离开准备页（确认进战斗），随后回到准备页 → 判本场结束，不白等。"""
    clicks, state = _stub_battle_env(monkeypatch, zhandou_visible=True)

    def fake_find(template_path, threshold=0.8, timeout=None, **kwargs):
        if template_path == mm.tpl_zhandou:
            state["zhandou_calls"] += 1
            call = state["zhandou_calls"]
            if call == 1:
                return (887, 842)     # 初始点击
            if call == 2:
                return None           # 已离开准备页 → 确认进战斗
            return (887, 842)         # 回到准备页 → 判定 3 命中
        return None

    monkeypatch.setattr(mm, "find_center_silent", fake_find)

    assert mm.handle_battle() is True
    assert clicks[0] == (887, 842)


def test_battle_gives_up_when_two_clicks_stay_on_prepare_page(monkeypatch):
    """两次点「战斗」都没离开准备页：判本场失败，不能谎报打完一场。"""
    clicks, _state = _stub_battle_env(monkeypatch, zhandou_visible=True)
    monkeypatch.setattr(mm, "find_center_silent",
                        lambda template_path, threshold=0.8, timeout=None, **kwargs:
                        (887, 842) if template_path == mm.tpl_zhandou else None)

    assert mm.handle_battle() is False
    assert len(clicks) == 2, "首次点击被吞后必须补点一次"


def test_hunt_join_leaves_subpage_and_keeps_going(monkeypatch):
    """加入后误入子页：退出子页回到面板就继续，而不是把整条任务标成未完成。"""
    hunt._incomplete["flag"] = False
    hunt._incomplete["active"] = True
    state = {"join_calls": 0, "still_calls": 0, "subpage_exits": 0}
    clicks = []

    def fake_still():
        state["still_calls"] += 1
        return state["still_calls"] > 2   # 点击后、补点后都判「面板不在」，退出后恢复

    def fake_find(template_path, threshold=0.8, timeout=None, region=None, **kwargs):
        if template_path == hunt.tpl_title:
            return (800, 500)
        if template_path == hunt.tpl_join:
            state["join_calls"] += 1
            return (600, 600) if state["join_calls"] == 1 else None
        if template_path == hunt.tpl_back:
            state["subpage_exits"] += 1
            return (700, 970)
        return None

    monkeypatch.setattr(hunt, "_panel_still_here", fake_still)
    monkeypatch.setattr(hunt, "find_center_silent", fake_find)
    monkeypatch.setattr(hunt, "click_position", lambda pos, *args, **kwargs: clicks.append(pos))
    monkeypatch.setattr(hunt, "_dismiss_blocking_popup", lambda: None)
    monkeypatch.setattr(hunt, "dismiss_popup_away_from", lambda *args, **kwargs: None)
    monkeypatch.setattr(hunt, "check_stop", lambda: None)

    try:
        # 退出子页后标题恢复：这次加入未确认、不计数，但继续找下一张卡片，不标失败
        assert hunt._join_others() == 0
        assert (700, 970) in clicks, "补点无效后必须尝试退出子页"
        assert state["join_calls"] >= 2, "退出子页后应继续找「加入」按钮"
        assert hunt._incomplete["flag"] is False, "退出子页能回面板时不得标未完成"
    finally:
        hunt._incomplete["active"] = False


def test_hunt_join_marks_incomplete_when_subpage_never_closes(monkeypatch):
    """退出子页后仍回不到面板：保持原行为，标未完成。"""
    hunt._incomplete["flag"] = False
    hunt._incomplete["active"] = True
    state = {"join_calls": 0, "title_calls": 0}

    def fake_find(template_path, threshold=0.8, timeout=None, region=None, **kwargs):
        if template_path == hunt.tpl_title:
            state["title_calls"] += 1
            return (800, 500) if state["title_calls"] == 1 else None   # 退出子页后仍不在面板
        if template_path == hunt.tpl_join:
            state["join_calls"] += 1
            return (600, 600) if state["join_calls"] == 1 else None
        if template_path == hunt.tpl_back:
            return (700, 970)
        return None

    still_calls = {"n": 0}

    def fake_still_never():
        still_calls["n"] += 1
        return False   # 点击后、补点后、退出子页后都判不在面板

    monkeypatch.setattr(hunt, "_panel_still_here", fake_still_never)
    monkeypatch.setattr(hunt, "find_center_silent", fake_find)
    monkeypatch.setattr(hunt, "click_position", lambda pos, *args, **kwargs: None)
    monkeypatch.setattr(hunt, "_dismiss_blocking_popup", lambda: None)
    monkeypatch.setattr(hunt, "dismiss_popup_away_from", lambda *args, **kwargs: None)
    monkeypatch.setattr(hunt, "check_stop", lambda: None)

    try:
        assert hunt._join_others() == 0
        assert hunt._incomplete["flag"] is True
    finally:
        hunt._incomplete["active"] = False
