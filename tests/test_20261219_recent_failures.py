"""2026-12-19 近期失败复盘（12-07 ~ 12-18）里四处可复现缺陷的回归测试。

负验证留痕（把对应修复改回去，下列用例必须变红）：
- `yuanwangdan._ensure_panel` 在主界面分支恢复 `continue` 不重新找入口 →
  `test_ensure_panel_uses_last_round_homestead_entry` 失败；
- `nvshenta._back_to_tower_page` 去掉「战斗失败」弹窗关闭 →
  `test_tower_back_dismisses_fail_popup_first` 失败；
- `nvshenta.do_saodang_and_exit` 去掉层页先退一层 →
  `test_saodang_backs_out_of_floor_page_first` 失败；
- `mimengzhiyu._wait_battle_or_hint` 去掉补点 →
  `test_mimeng_reclicks_challenge_when_battle_not_shown` 失败；
- `pujing._find_choice_page_battle_btn` 兜底与补点去掉 →
  `test_pujing_reclicks_choice_btn_when_icon_template_lost` 失败。
"""
import types

import mimengzhiyu as mimeng
import nvshenta
import pujing
import yuanwangdan


class _Clock:
    """只看时间就让它过期：把 5 秒的搜索循环压成一次循环。"""

    def __init__(self):
        self.t = 0.0

    def time(self):
        self.t += 100.0
        return self.t

    def sleep(self, _seconds):
        pass


# ---------- 家园愿望单：最后一轮点「家园」入口成功不能再被丢掉 ----------

def test_ensure_panel_uses_last_round_homestead_entry(monkeypatch):
    """2026-12-18 实机：点「家园」入口已确认进入家园视图，却直接 continue，
    最后一轮就这样被带出循环 → 日志里成功行与「任务终止」打在同一秒。"""
    state = {"entered": False}
    enter_calls = {"n": 0}
    logs = []

    monkeypatch.setattr(yuanwangdan, "time", _Clock())
    monkeypatch.setattr(yuanwangdan, "log", lambda msg, *_a, **_k: logs.append(msg))
    monkeypatch.setattr(yuanwangdan, "at_main_interface", lambda: True)
    monkeypatch.setattr(yuanwangdan, "_click_once", lambda *_a, **_k: None)
    monkeypatch.setattr(yuanwangdan, "_close_by_blank_hint", lambda: None)

    def fake_find(template_path, *_a, **_k):
        if template_path == yuanwangdan.tpl_entry:
            return (38, 566) if state["entered"] else None
        if template_path == yuanwangdan.tpl_one_key:
            return (100, 200) if state["entered"] else None
        return None

    def fake_enter():
        enter_calls["n"] += 1
        if enter_calls["n"] >= 3:      # 开局直连失败 + 第 1 轮主界面重试也失败，第 2 轮才进
            state["entered"] = True
            return True
        return False

    monkeypatch.setattr(yuanwangdan, "_find", fake_find)
    monkeypatch.setattr(yuanwangdan, "_enter_homestead", fake_enter)

    assert yuanwangdan._ensure_panel() is True, logs
    assert state["entered"] is True
    assert any("主界面" in msg for msg in logs), logs


# ---------- 女神塔：战斗失败弹窗挡住回退 ----------

def test_tower_back_dismisses_fail_popup_first(monkeypatch):
    """2026-12-11 实机：本层挑战失败后停在「战斗失败」页（只有点击空白处关闭，
    没有 exit / exitck），旧实现连点 3 轮 exit/exitck 全落空。"""
    events = []
    state = {"dismissed": False, "tower_polls": 0}

    def fake_find(tpl, *_a, **_k):
        if tpl == nvshenta.tpl_fail:
            return None if state["dismissed"] else (792, 143)
        return None

    def fake_wait_tower(timeout=0):
        state["tower_polls"] += 1
        return state["tower_polls"] >= 2          # 进函数时超时，关弹窗后判定为塔页面

    monkeypatch.setattr(nvshenta, "find_center_silent", fake_find)
    monkeypatch.setattr(nvshenta, "dismiss_popup",
                        lambda: state.update(dismissed=True) or events.append("dismiss"))
    monkeypatch.setattr(nvshenta, "random_sleep", lambda: None)
    monkeypatch.setattr(nvshenta, "_wait_tower_page", fake_wait_tower)
    monkeypatch.setattr(nvshenta, "wait_and_click",
                        lambda *_a, **_k: events.append("wait_and_click") or False)

    assert nvshenta._back_to_tower_page() is True
    assert events == ["dismiss"], "失败弹窗必须先关掉，不能先去找不存在的 exit/exitck"


# ---------- 女神塔：扫荡前停在层页 ----------

def test_saodang_backs_out_of_floor_page_first(monkeypatch):
    """2026-12-10/11 实机：层页上直接找扫荡 15 秒落空——层页只有挑战按钮，
    必须先返回上一层（塔主页）再扫。"""
    state = {"floor_page": True}
    clicks = []

    def fake_find(tpl, *_a, **_k):
        if tpl == nvshenta.tpl_nvshentasaodang:
            return None if state["floor_page"] else (1119, 883)
        if tpl == nvshenta.tpl_nvshentiaozhan:
            return (1128, 895) if state["floor_page"] else None
        return None

    def fake_wait_and_click(_tpl, name, *_a, **_k):
        clicks.append(name)
        if name == "exit(层页)":
            state["floor_page"] = False
        return True

    monkeypatch.setattr(nvshenta, "find_center_silent", fake_find)
    monkeypatch.setattr(nvshenta, "wait_and_click", fake_wait_and_click)
    monkeypatch.setattr(nvshenta, "random_sleep", lambda: None)
    monkeypatch.setattr(nvshenta, "check_and_handle_libao", lambda *_a, **_k: None)

    assert nvshenta.do_saodang_and_exit() is True
    assert clicks[:2] == ["exit(层页)", "nvshentasaodang"], clicks


# ---------- 迷梦：点「挑战」被吞 ----------

def test_mimeng_reclicks_challenge_when_battle_not_shown(monkeypatch):
    """2026-12-17 实机：点挑战后 30 秒没出现战斗界面，现场挑战按钮还在原位。"""
    calls = {"wait": 0}
    clicks = []

    def fake_wait_for_any(templates, *_a, **_k):
        calls["wait"] += 1
        if calls["wait"] == 1:
            return None
        return mimeng.tpl_zhandou, "zhandou", (1122, 973)

    def fake_find(tpl, *_a, **_k):
        return (1122, 966) if tpl == mimeng.tpl_tiaozhan else None

    monkeypatch.setattr(mimeng, "wait_for_any", fake_wait_for_any)
    monkeypatch.setattr(mimeng, "find_center_silent", fake_find)
    monkeypatch.setattr(mimeng, "wait_and_click",
                        lambda tpl, name, *_a, **_k: clicks.append(name) or True)
    monkeypatch.setattr(mimeng, "random_sleep", lambda *_a, **_k: None)

    hit = mimeng._wait_battle_or_hint()
    assert hit is not None and hit[1] == "zhandou"
    assert clicks == ["tiaozhan(补点)"]


def test_mimeng_no_reclick_when_challenge_button_gone(monkeypatch):
    """挑战按钮不在（已离开主界面）就不要补点，避免乱点别的界面。"""
    clicks = []
    monkeypatch.setattr(mimeng, "wait_for_any", lambda *_a, **_k: None)
    monkeypatch.setattr(mimeng, "find_center_silent", lambda *_a, **_k: None)
    monkeypatch.setattr(mimeng, "wait_and_click",
                        lambda *_a, **_k: clicks.append("click") or True)
    monkeypatch.setattr(mimeng, "random_sleep", lambda *_a, **_k: None)

    assert mimeng._wait_battle_or_hint() is None
    assert clicks == []


# ---------- 普竞：挑战点过之后战斗按钮图标定位失效 ----------

def test_pujing_reclicks_choice_btn_when_icon_template_lost(monkeypatch):
    """2026-12-17 实机：点「挑战他」后 15 秒没出现「战斗」，现场仍停在选择对手页——
    按钮里的 ⚔ 图标模板匹配不到，但 tiaozhan 0.832 还在，应按文字模板重新定位补点。"""
    sent = []
    calls = {"zhandou": 0}

    def fake_wait_and_click(_tpl, name, *_a, **_k):
        if name.startswith("zhandou"):
            calls["zhandou"] += 1
            return calls["zhandou"] >= 2
        return True

    def fake_find(tpl, *_a, **_k):
        if tpl == pujing.tpl_choice_tiaozhan:
            return (868, 842)
        if tpl == pujing.tpl_kaishitiaozhan:
            return (900, 500)
        return None

    monkeypatch.setattr(pujing, "wait_and_click", fake_wait_and_click)
    monkeypatch.setattr(pujing, "find_center_silent", fake_find)
    monkeypatch.setattr(pujing, "wait_for_any",
                        lambda templates, **_k: (pujing.tpl_pujingjieshu, "pujingjieshu", (900, 500)))
    monkeypatch.setattr(pujing, "send_coord", lambda x, y: sent.append((x, y)))
    monkeypatch.setattr(pujing, "random_sleep", lambda: None)
    monkeypatch.setattr(pujing, "time", types.SimpleNamespace(time=lambda: 0.0,
                                                              sleep=lambda _s: None))

    assert pujing.execute_battle_flow(pujing.tpl_pujingzhandou, "pujingzhandou",
                                      (914, 809)) is True
    assert sent[:2] == [(914, 809), (868, 842)], "补点要按「挑战他」重新定位，不能原地重放"
