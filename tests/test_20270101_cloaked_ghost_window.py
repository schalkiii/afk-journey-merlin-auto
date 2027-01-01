"""2027-01-01 实机：DWM cloaked 幽灵窗口挡住点击判定，登录四连败熔断。

现场：08:00 定时运行，explorer.exe 的 `XamlExplorerHostIslandWindow` 以 cloaked
状态停在屏幕中央整整 5.5 分钟。用户看到游戏在前台、画面正常（失败现场
frame_04.jpg 全屏截图里没有任何可见浮层），但 `WindowFromPoint` 持续命中这个
看不见的窗口，防误点保护拒掉所有点击：三次点「开始(start)」全部被跳过，游戏
停在开始界面，登录 182.2s 白等判失败；恢复流程与后续邮件/好友奖励/普竞全部
在同一个点上空转，35s 级四连败，熔断提前结束本轮。

为什么 12-26 的兜底没救回来：那个兜底靠点标题栏让浮窗失焦关闭，而 cloaked
窗口不渲染、不可见，本来就没有「失焦关闭」一说——点标题栏毫无作用。

修复：遮挡判定对 cloaked 窗口放行（DWMWA_CLOAKED 检测）。cloaked 窗口不渲染
任何像素，物理点击不可能落在任何看得见的东西上，不算遮挡。
"""
import common


class _FakeDwmapi:
    """dwmapi 替身：ctypes.windll.dwmapi 每次属性访问都重新加载真实 DLL，
    monkeypatch 打不到单个属性上，必须整体替换 windll。"""

    def __init__(self, state):
        self._state = state

    def DwmGetWindowAttribute(self, hwnd, attr, out, size):
        value = self._state.get("value", 0)
        if value is None:   # 模拟 dwmapi 不可用/调用失败
            return -1
        # out 由 common 以 byref(cloaked) 传入，写回其包装的原 DWORD
        out._obj.value = value
        return 0


class _FakeWindLL:
    def __init__(self, state):
        self.dwmapi = _FakeDwmapi(state)


def test_is_window_cloaked_reads_dwm_attribute(monkeypatch):
    """DWMWA_CLOAKED 非 0 视为幽灵窗口；查询失败（无 dwmapi 等）按正常窗口处理。"""
    state = {"value": 0}
    monkeypatch.setattr(common.ctypes, "windll", _FakeWindLL(state))

    state["value"] = 2   # DWM_CLOAKED_SHELL（开始菜单类）
    assert common._is_window_cloaked(123) is True

    state["value"] = 0   # 正常窗口
    assert common._is_window_cloaked(123) is False

    state["value"] = None
    assert common._is_window_cloaked(123) is False

    assert common._is_window_cloaked(0) is False


def test_point_owned_by_game_ignores_cloaked_cover(monkeypatch):
    """点击点只被 cloaked 幽灵窗口"挡住"时，应视为未遮挡放行点击。"""
    monkeypatch.setattr(common, "find_game_window", lambda: 456)
    monkeypatch.setattr(common, "_window_root_at", lambda x, y: 123)

    monkeypatch.setattr(common, "_is_window_cloaked", lambda hwnd: True)
    assert common.point_owned_by_game(100, 200) is True

    monkeypatch.setattr(common, "_is_window_cloaked", lambda hwnd: False)
    assert common.point_owned_by_game(100, 200) is False

    monkeypatch.setattr(common, "_window_root_at", lambda x, y: 456)
    monkeypatch.setattr(common, "_is_window_cloaked", lambda hwnd: False)
    assert common.point_owned_by_game(100, 200) is True   # 本来就是游戏窗口


def test_send_coord_clicks_through_cloaked_cover(monkeypatch):
    """复刻 01-01 现场：幽灵窗口占住点击点时，点击应照常发出而不是被跳过。"""
    raw_clicks, logs = [], []

    monkeypatch.setattr(common, "check_stop", lambda: None)
    monkeypatch.setattr(common, "ensure_game_clickable", lambda: True)
    monkeypatch.setattr(common, "find_game_window", lambda: 456)
    monkeypatch.setattr(common, "_window_root_at", lambda x, y: 123)
    # 真实 point_owned_by_game 走真实实现：root=123 != 游戏 456，
    # 123 是 cloaked（DWM 查询返回 DWM_CLOAKED_SHELL）→ 判定未遮挡。
    monkeypatch.setattr(common.ctypes, "windll", _FakeWindLL({"value": 2}))
    monkeypatch.setattr(common, "_write_coord_raw",
                        lambda x, y, **kwargs: raw_clicks.append((x, y)) or True)
    monkeypatch.setattr(common, "_read_cursor_pos", lambda: None)
    monkeypatch.setattr(common, "log", logs.append)
    monkeypatch.setattr(common.time, "sleep", lambda _seconds: None)

    common.send_coord(1080, 869)   # 01-01 现场被拒的「开始(start)」坐标

    assert raw_clicks == [(1080, 869)]
    assert not any("被其它窗口遮挡" in message for message in logs)
    assert not any("跳过本次点击" in message for message in logs)
