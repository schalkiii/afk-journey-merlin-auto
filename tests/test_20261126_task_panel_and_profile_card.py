"""2026-11-26 实机两处修复的回归用例。

1. 翻翻乐：菜单项刚出现 0.1 秒就点「任务」，点击落到遮罩上把菜单一起关掉，随后
   补点「任务」永远找不到（失败现场停在主界面），整项 15 秒判失败。改为每轮从
   「菜单」重新开始。
2. 迷梦之域：误点玩家头像弹出资料卡后，「点击空白处关闭」只到 0.819，某帧低于 0.8
   时 `_ensure_mimeng_main` 三条分支全不命中、只剩 sleep，12 秒空转后判失败。
   改为兜底点一次左下空白。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fanfanle as ff
import hongbaolingqu
import mimengzhiyu as mm

# ===== 1. 任务面板入口：翻翻乐改用共享实现（带「目标」直达兜底） =====

def test_task_panel_falls_back_to_hud_entry_when_menu_path_fails(monkeypatch):
    """菜单路径失败时必须改走主界面左下角「目标」直达入口。

    2026-11-30 实机：菜单按钮暂时不可见时，翻翻乐自带的重试直接判失败，
    而同一时刻红点领取用「目标」入口进得好好的。
    """
    monkeypatch.setattr(hongbaolingqu, "_open_task_panel_via_menu", lambda: False)
    called = {"hud": 0}
    monkeypatch.setattr(
        hongbaolingqu, "_open_task_panel_via_hud",
        lambda: called.__setitem__("hud", called["hud"] + 1) or True,
    )

    assert hongbaolingqu._open_task_panel() is True
    assert called["hud"] == 1


def test_task_panel_prefers_menu_path(monkeypatch):
    """菜单路径成功时不要多走一次「目标」入口。"""
    called = {"hud": 0}
    monkeypatch.setattr(hongbaolingqu, "_open_task_panel_via_menu", lambda: True)
    monkeypatch.setattr(
        hongbaolingqu, "_open_task_panel_via_hud",
        lambda: called.__setitem__("hud", called["hud"] + 1) or True,
    )

    assert hongbaolingqu._open_task_panel() is True
    assert called["hud"] == 0


def test_fanfanle_delegates_to_shared_task_panel_opener(monkeypatch):
    """翻翻乐不再自维护一套「菜单 → 任务」：用共享入口才有「目标」兜底。"""
    calls = {"open": 0}
    recovered = {"count": 0}
    monkeypatch.setattr(
        hongbaolingqu, "_open_task_panel",
        lambda: calls.__setitem__("open", calls["open"] + 1) or False,
    )
    monkeypatch.setattr(ff, "log", lambda message: None)
    monkeypatch.setattr(ff, "recover_to_main_interface",
                        lambda: recovered.__setitem__("count", recovered["count"] + 1))

    assert ff._enter_fanfanle() is False
    assert calls["open"] == 1
    assert recovered["count"] == 1


# ===== 2. 迷梦之域：认不出关闭提示时兜底点空白 =====

def test_ensure_mimeng_main_clicks_blank_when_popup_unmatched(monkeypatch):
    """资料卡上的关闭提示只到 0.79 也要能关掉：兜底空白点击后应重新看到「挑战」。"""
    blank_clicks = {"n": 0}
    state = {"challenge": False}
    monkeypatch.setattr(mm.time, "sleep", lambda _seconds: None)

    def fake_find(template_path, threshold=0.8, timeout=None, **kwargs):
        if template_path == mm.tpl_tiaozhan:
            return (800, 800) if state["challenge"] else None
        return None   # 「点击空白处关闭」/exitck/exit 全认不出

    monkeypatch.setattr(mm, "find_center_silent", fake_find)
    monkeypatch.setattr(mm, "wait_and_click", lambda *args, **kwargs: False)
    monkeypatch.setattr(mm, "dismiss_popup_away_from", lambda: False)

    def fake_blank_click():
        blank_clicks["n"] += 1
        state["challenge"] = True   # 空白点击关掉了资料卡

    monkeypatch.setattr(mm, "click_blank_to_exit", fake_blank_click)

    assert mm._ensure_mimeng_main(timeout=5.0) is True
    assert blank_clicks["n"] == 1
