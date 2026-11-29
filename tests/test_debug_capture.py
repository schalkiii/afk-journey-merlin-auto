"""失败现场逐帧留存的回归测试。

用临时工作目录与小型 numpy 帧验证落盘内容、目录裁剪与开关语义，
不接触真实游戏窗口，也不写项目根目录。
"""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import common


@pytest.fixture
def capture_env(tmp_path, monkeypatch):
    """把工作目录与客户区都隔离到临时环境，并清空环形缓冲。"""
    monkeypatch.setattr(
        common, "get_work_path", lambda relative: str(tmp_path / relative))
    monkeypatch.setattr(
        common, "game_client_region", lambda refresh=False: (10, 10, 40, 40))
    monkeypatch.setattr(common, "DEBUG_CAPTURE_ENABLED", True)
    with common._frame_ring_lock:
        common._frame_ring.clear()
    yield tmp_path
    with common._frame_ring_lock:
        common._frame_ring.clear()


def _push_frames(count):
    """向环形缓冲塞入形状合法、内容可区分的小帧。"""
    for index in range(count):
        frame = np.full((30, 40, 3), index * 40, dtype=np.uint8)
        common._remember_frame(frame)


def test_capture_writes_frames_client_and_meta(capture_env):
    _push_frames(3)

    dest = common.capture_failure_context("测试任务", "任务失败或超时", extra="附加 A")

    assert dest is not None
    destination = os.path.join(capture_env, "debug", "failures")
    assert os.path.isdir(dest) and os.path.dirname(dest) == destination
    for index in range(3):
        assert os.path.exists(os.path.join(dest, f"frame_{index:02d}.jpg"))
    assert os.path.exists(os.path.join(dest, "client.jpg"))
    meta_path = os.path.join(dest, "meta.txt")
    assert os.path.exists(meta_path)
    with open(meta_path, encoding="utf-8") as stream:
        meta = stream.read()
    assert "测试任务" in meta, "meta 必须写明失败任务"
    assert "任务失败或超时" in meta
    assert "附加 A" in meta


def test_capture_keeps_latest_dir_per_task(capture_env):
    """每个任务只留最新一份现场：同一任务的多份旧现场要被清掉，别的任务互不影响。

    2026-11-29 早上连败 6 项，旧策略「只留最近 5 份」把巅峰竞技场那份挤掉了，
    想修都没证据。改成按任务各留一份后，20 项全失败也不会互相挤掉。
    """
    failures_dir = capture_env / "debug" / "failures"
    failures_dir.mkdir(parents=True)
    for index in range(3):
        (failures_dir / f"20200101-00000{index}_迷梦之域").mkdir()
    for index in range(2):
        (failures_dir / f"20200102-00000{index}_推图").mkdir()

    _push_frames(1)
    dest = common.capture_failure_context("迷梦之域", "任务失败或超时")

    remaining = sorted(path.name for path in failures_dir.iterdir() if path.is_dir())
    dream_dirs = [name for name in remaining if name.endswith("_迷梦之域")]
    assert dream_dirs == [os.path.basename(dest)], "同一任务只该留最新一份"
    assert "20200102-000001_推图" in remaining, "其它任务只清自己的旧份"
    assert "20200102-000000_推图" not in remaining


def test_capture_does_nothing_when_disabled(capture_env, monkeypatch):
    monkeypatch.setattr(common, "DEBUG_CAPTURE_ENABLED", False)
    _push_frames(2)

    dest = common.capture_failure_context("测试任务", "任务失败或超时")

    assert dest is None
    assert not (capture_env / "debug").exists(), "关闭时不得写任何现场文件"
