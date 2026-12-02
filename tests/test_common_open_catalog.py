"""玩法目录入口自证：首次点击被窗口激活吞掉时补点一次（不接触真实游戏）。

实测依据（2026-11-07）：同一坐标第一次点击无效、第二次才打开目录；旧流程点完即返回
True，后续卡片模板连续 8~15 秒全部落空，整条任务白等到超时。
"""
import os

import common


def test_open_wanfamulu_retries_when_catalog_not_open(monkeypatch):
    """第一点击后目录标题未出现 → 在首次坐标补点；标题出现即返回 True。"""
    clicks = []
    titles = [None, (400, 30)]

    def fake_find(template_path, threshold=0.8, timeout=0, **kwargs):
        if os.path.basename(template_path) == "wanfamulu.png":
            return (765, 886)
        return titles.pop(0) if titles else (400, 30)

    monkeypatch.setattr(common, "find_center_silent", fake_find)
    monkeypatch.setattr(common, "click_position",
                        lambda pos, **kwargs: clicks.append(pos))
    monkeypatch.setattr(common, "at_main_interface", lambda: True)
    monkeypatch.setattr(common, "log", lambda *args, **kwargs: None)

    assert common.open_wanfamulu() is True
    assert clicks == [(765, 886), (765, 886)]


def test_open_wanfamulu_returns_false_when_entry_missing(monkeypatch):
    """主界面找不到玩法目录入口时不点击、直接失败。"""
    monkeypatch.setattr(common, "find_center_silent", lambda *args, **kwargs: None)
    monkeypatch.setattr(common, "log", lambda *args, **kwargs: None)

    assert common.open_wanfamulu() is False
