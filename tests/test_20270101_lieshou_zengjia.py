"""2027-01-01 实机：狩猎悬赏按钮改版 + 「增加精怪」角标入口。

现场：08:23 定时运行进面板后「搜寻精怪」旧模板与「加入」都匹配不到，搜寻 0 次、
加入 0 次草草收场。用户 08:40 截图确认改版：底部按钮变为宽横条（中央白字
「搜寻精怪」+ 下方「×7/18（01:32:34后恢复 ×1)」次数行），横条右上角有橙色「!」
角标 =「增加精怪」独立入口，点它同样弹「发现悬赏目标」结算（点空白关闭）。

本文件覆盖：横条消失后回退点角标、连续两轮无结算判次数用尽、两个模板文件存在。
负验证：删掉角标回退分支 → test_badge_used_when_bar_gone 转红；删掉 stale 判定
→ test_stops_after_two_settlementless_rounds 转红（会一直点到 MAX_SEARCHES）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lieshouxunshang


class _FakeTime:
    def __init__(self):
        self.elapsed = 0.0

    def sleep(self, seconds):
        self.elapsed += seconds

    def time(self):
        return self.elapsed


def _make_fake_find(results_by_name, default=None):
    def fake_find(template, *args, **kwargs):
        name = os.path.basename(str(template))
        if name in results_by_name:
            seq = results_by_name[name]
            return seq.pop(0) if isinstance(seq, list) else seq
        return default

    return fake_find


def _stub_common(monkeypatch, fake_find, clicks):
    monkeypatch.setattr(lieshouxunshang, "time", _FakeTime())
    monkeypatch.setattr(lieshouxunshang, "check_stop", lambda: None)
    monkeypatch.setattr(lieshouxunshang, "log", lambda *_a, **_k: None)
    monkeypatch.setattr(lieshouxunshang, "_dismiss_blocking_popup", lambda: None)
    monkeypatch.setattr(lieshouxunshang, "_find", fake_find)
    monkeypatch.setattr(lieshouxunshang, "click_position",
                        lambda pos, *a, **k: clicks.append(pos))


def test_badge_used_when_bar_gone(monkeypatch):
    """横条变灰/消失但「增加精怪」角标还在时，应点角标继续抽。"""
    clicks = []
    # 横条两次都找不到（变灰）；角标第一轮在、第二轮不在（用尽）；
    # 弹窗检测命中（抽中弹结算）→ _close_settlements True
    fake_find = _make_fake_find({
        "lieshoujingguai.png": [None, None],
        "lieshouzengjiajingguai.png": [(1, 1), None],
        "dianjikongbaichuguanbi.png": (5, 5),
    })
    _stub_common(monkeypatch, fake_find, clicks)
    monkeypatch.setattr(lieshouxunshang, "_close_settlements", lambda: True)

    assert lieshouxunshang._use_own_searches() == 1
    assert clicks == [(1, 1)]   # 唯一一次点击落在角标上


def test_stops_after_two_settlementless_rounds(monkeypatch):
    """点击后连续两轮没有任何结算弹窗 → 判定次数用尽，不再空转到上限。"""
    clicks = []
    # 横条一直"还在"（灰态残留也能匹配到的异常情形），但点击后无任何结算弹窗
    fake_find = _make_fake_find({
        "lieshoujingguai.png": (1, 1),
        "dianjikongbaichuguanbi.png": None,
        "huodejiangli.png": None,
    })
    _stub_common(monkeypatch, fake_find, clicks)

    assert lieshouxunshang._use_own_searches() == 0
    assert len(clicks) == 2   # 点了两轮确认无结算就停，不是 20 轮


def test_battle_entry_rounds_settle_normally(monkeypatch):
    """正常情形回归：横条在、每轮都弹结算，应按轮计数直到横条消失。"""
    clicks = []
    # 横条命中 3 次后消失；角标也消失 → break；弹窗检测每轮命中
    fake_find = _make_fake_find({
        "lieshoujingguai.png": [(1, 1), (1, 1), (1, 1), None],
        "lieshouzengjiajingguai.png": None,
        "dianjikongbaichuguanbi.png": (5, 5),
    })
    _stub_common(monkeypatch, fake_find, clicks)
    monkeypatch.setattr(lieshouxunshang, "_close_settlements", lambda: True)

    assert lieshouxunshang._use_own_searches() == 3
    assert clicks == [(1, 1), (1, 1), (1, 1)]


def test_hunting_templates_exist():
    """两个入口模板必须真实存在：改版后的「搜寻精怪」横条与「增加精怪」角标。"""
    for name in ("lieshoujingguai.png", "lieshouzengjiajingguai.png"):
        path = lieshouxunshang.get_template_path(name)
        assert os.path.exists(path), f"缺少模板 {name}"
