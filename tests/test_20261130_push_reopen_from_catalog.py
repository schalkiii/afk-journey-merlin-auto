"""2026-11-30 实机修复：推图退回玩法目录后要能自己重进「挂机关卡」。

今天 end(k) 后重进模式，「已达成玩家」遮挡面板的返回键把界面一路退回玩法目录，
随后「挑战」再也找不到，推图 216 秒判失败（失败现场就是玩法目录卡片）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import push


def _flow(monkeypatch, reopen_result):
    flow = push.PushFlow(mode="normal")
    state = {"entries": [], "reopens": 0}

    def fake_wait_entry(timeout=10.0):
        state["entries"].append(timeout)
        return None if len(state["entries"]) == 1 else push.tpl_tiaozhan

    def fake_reopen():
        state["reopens"] += 1
        return reopen_result

    monkeypatch.setattr(flow, "_wait_for_entry", fake_wait_entry)
    monkeypatch.setattr(flow, "_reopen_push_page", fake_reopen)
    monkeypatch.setattr(flow, "_wait_after_action",
                        lambda *args, **kwargs: push.tpl_autocha)
    monkeypatch.setattr(push, "wait_and_click", lambda *args, **kwargs: True)
    return flow, state


def test_enter_mode_reopens_push_page_after_overshoot(monkeypatch):
    """第一次找不到入口 → 从玩法目录重进 → 第二次正常进入备战界面。"""
    flow, state = _flow(monkeypatch, reopen_result=True)

    assert flow._enter_mode_and_confirm() == push.tpl_autocha
    assert state["reopens"] == 1
    assert len(state["entries"]) == 2


def test_enter_mode_gives_up_when_reopen_fails(monkeypatch):
    """重进也失败时才判「无法进入模式」，不无限重试。"""
    flow, state = _flow(monkeypatch, reopen_result=False)

    assert flow._enter_mode_and_confirm() is None
    assert state["reopens"] == 1


def test_reopen_push_page_returns_false_when_still_not_on_push_page(monkeypatch):
    """重进后仍看不到「挑战 / 幻灵挑战」就不能报成功。"""
    flow = push.PushFlow(mode="normal")
    monkeypatch.setattr(push, "open_wanfamulu", lambda **kwargs: True)
    monkeypatch.setattr(flow, "_wait_after_action", lambda *a, **k: push.tpl_advance)
    monkeypatch.setattr(push, "wait_and_click", lambda *a, **k: True)
    monkeypatch.setattr(flow, "_wait_for_any_state", lambda *a, **k: None)

    assert flow._reopen_push_page() is False
