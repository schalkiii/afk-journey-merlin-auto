"""迷梦之域挑战流程。

覆盖自动配置通关阵容、战斗快进 / 结算等待、结算弹窗清理、排行榜礼包领取，
以及收尾返回主界面；入口 `flow_mimengzhiyu()`。依赖 `common` / `flow_enter` / `jiance`。
"""

import time

from common import (
    at_main_interface,
    check_stop,
    click_blank_to_exit,
    click_position,
    dismiss_popup_away_from,
    find_center_silent,
    game_client_region,
    get_template_path,
    log,
    open_wanfamulu,
    random_sleep,
    recover_to_main_interface,
    send_coord,
    wait_and_click,
)
from flow_enter import flow_return_main
from jiance import check_and_handle_libao

# === 模板路径，对应你的文件名 ===
tpl_mimengzhiyu       = get_template_path("mimengzhiyu.png")
tpl_tiaozhan          = get_template_path("tiaozhan.png")
tpl_zhandou           = get_template_path("zhandou.png")
tpl_tiaoguozhandou    = get_template_path("tiaoguozhandou.png")
tpl_pujingjieshu      = get_template_path("pujingjieshu.png")
tpl_goumaimimeng      = get_template_path("goumaimimeng.png")
tpl_querengoumaimenpiao = get_template_path("querengoumaimenpiao.png")
tpl_cishubugou        = get_template_path("cishubugou.png")
tpl_exit              = get_template_path("exit.png")
tpl_exitck            = get_template_path("exitck.png")
tpl_dianjikongbaichuguanbi = get_template_path("dianjikongbaichuguanbi.png")
tpl_baoxiang_full     = get_template_path("baoxiang_full.png")
tpl_shouhuojiangli    = get_template_path("shouhuojiangli.png")
tpl_lingqu            = get_template_path("lingqu.png")
tpl_yijianlingqu      = get_template_path("yijianlingqu.png")
tpl_mimeng_rank       = get_template_path("mimengpaiming.png")
tpl_huodejiangli      = get_template_path("huodejiangli.png")
# 推荐阵容（迷梦版）：入口只在「挑战」之后的战斗准备界面底部（返回箭头右侧的小按钮），
# 面板里每行右侧是绿色「使用」按钮。2026-11-14 实机截图采集，同屏 1.000。
tpl_rank_lineup       = get_template_path("zhenrongtuijian.png")
tpl_lineup_use        = get_template_path("shiyong.png")

# 推荐阵容最多轮换到第几套：每场换一套，避免连续几场死磕同一套
LINEUP_ROTATION_MAX = 3

# 阵容推荐面板里「使用」按钮的行距（1600×900 实测三行中心：370 / 550 / 730）
LINEUP_USE_ROW_STEP = 180

# 「上阵人数不满，确认直接开始战斗吗？」确认框：采用半成品推荐阵容后点「战斗」会弹它。
# 2026-11-14 实机采集，弹窗上 1.000、其它界面最高 0.257。
tpl_partial_team      = get_template_path("shangzhenbuman.png")
# 弹窗文字中心 → 左侧「取消（✗）」按钮中心的偏移（实测 (803,441) → (843,585)）
PARTIAL_TEAM_CANCEL_OFFSET = (40, 144)

# 「采用对方阵容会盖当前队伍中的英雄、旧日回响和站位，是否确认采用？」确认框：
# 2026-11-19 实机采集（标题同屏 1.000，玩法目录 0.268）。点「使用」后它盖住准备界面，
# 不点「确定」就永远等不到战斗按钮。
tpl_adopt_confirm     = get_template_path("caiyongqueren.png")
# 确认框标题中心 → 右侧「确定」按钮中心的偏移（实测标题中心 (840,355) → 确定 (895,595)）
ADOPT_CONFIRM_OK_OFFSET = (55, 240)

# handle_battle() 的第三种返回值：弹了「上阵人数不满」并被取消，本场没打
BATTLE_PARTIAL_TEAM = "partial_team"
# 推荐阵容三套都不可用（半成品 / 面板打不开），本场没有可打的阵容
BATTLE_LINEUP_EXHAUSTED = "lineup_exhausted"

# 最近一次 flow_mimengzhiyu 的结束原因：""=未运行 / "challenge_limit"=次数达到设定或
# 次数不足 / "lineup_exhausted"=推荐阵容全部不可用 / "completed"=已有战果但后续无法继续 /
# "failed"=一次都没完成。供调用方与日志区分「正常收尾」与「真失败」。
LAST_STOP_REASON = ""


# 迷梦之域界面右上角的奖励入口（客户区相对坐标，按 1600×900 给出；实机截图后可校准）
MIMENG_TOP_RIGHT_REGION = (1200, 0, 400, 300)

# 一场战斗最长等待多久（秒）
MAX_BATTLE_TIME = 180

# 等待多张图中的任意一张出现
def wait_for_any(templates, threshold=0.8, timeout=MAX_BATTLE_TIME, interval=0.5):
    """
    循环等待多张图中的任意一张出现。

    templates: List[Tuple[template_path, name]]
    返回：
        - (template_path, name, pos) 命中
        - None 超时
    """
    start = time.time()
    attempt = 0
    while True:
        attempt += 1
        for template_path, name in templates:
            pos = find_center_silent(template_path, threshold)
            if pos:
                print(f"{name} 出现，第 {attempt} 次检测，坐标: {pos}")
                return template_path, name, pos

        elapsed = time.time() - start
        if elapsed > timeout:
            names = " / ".join([n for _, n in templates])
            print(f"{names} 在 {timeout} 秒内未出现，放弃等待。")
            return None

        time.sleep(interval)

def ensure_back_to_challenge(timeout=12.0):
    """清理结算/战绩页，直到回到可再次挑战的迷梦主界面。

    结算后不一定弹「点击空白处关闭」：有时是带返回/退出按钮的战绩页。
    只处理前一种会把它留在界面上，导致下一个任务（女神塔）从错误页面开始。
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if find_center_silent(tpl_tiaozhan, 0.8):
            return True
        clicked = False
        for template_path, name in (
            (tpl_dianjikongbaichuguanbi, "点击空白处关闭"),
            (tpl_exitck, "exitck"),
            (tpl_exit, "exit"),
        ):
            pos = find_center_silent(template_path, 0.8)
            if pos:
                print(f"【迷梦之域】清理残留界面：点击 {name}")
                send_coord(pos[0], pos[1])
                clicked = True
                time.sleep(1.0)
                break
        if not clicked:
            click_blank_to_exit()
        time.sleep(0.5)
    print("【迷梦之域】未能确认回到挑战界面")
    return False


def close_result_popups(timeout=10.0):
    """战斗结束后的清理入口：确保回到可挑战界面，避免残留结算/战绩页。"""
    print("【迷梦之域】开始清理结算弹窗...")
    ok = ensure_back_to_challenge(timeout=timeout)
    if ok:
        print("【迷梦之域】结算弹窗清理完成")
    return ok


def _ensure_mimeng_main(timeout=12.0):
    """从排行榜 / 奖励面板 / 结算页回到可点「挑战」的迷梦主界面。

    实测领完排行榜礼包后，只点一次空白并不能回到主界面：要先关掉奖励弹窗，
    再点返回按钮，挑战按钮才会重新出现。这里循环「空白 → 返回」，直到挑战可见。

    2026-11-13 实机：玩家信息卡片遮挡时 exitck 根本不可见，旧循环每轮先花 1.5 秒
    等它、再试一次关弹窗，12 秒窗口里只够 3~4 次补救便判失败。改为弹窗优先、
    返回按钮只做 0.3 秒短探测，把时间留给「关掉遮挡」这个真正有用的动作。
    """
    start = time.time()
    while time.time() - start < timeout:
        if find_center_silent(tpl_tiaozhan, 0.8, timeout=0.5):
            return True
        if (find_center_silent(tpl_dianjikongbaichuguanbi, 0.8, timeout=0)
                and dismiss_popup_away_from()):
            continue
        if wait_and_click(tpl_exitck, "exitck(迷梦返回)", 0.8, timeout=0.3):
            time.sleep(0.3)
            continue
        # 2026-11-26 实机：误点玩家头像弹出的资料卡上，「点击空白处关闭」只到 0.819，
        # 某帧掉到 0.8 以下时三条分支全不命中，循环里只剩 sleep，12 秒空转后判失败
        # （失败现场卡片仍在）。兜底点一次左下空白：卡片外的遮罩点击即可关闭。
        if not dismiss_popup_away_from():
            click_blank_to_exit()
        time.sleep(0.3)
    return bool(find_center_silent(tpl_tiaozhan, 0.8, timeout=0.5))


def _claim_rank_gift():
    """领取迷梦排行榜右上角的礼包奖励。

    实测路径：点右侧「排行榜」→ 用标题确认面板 → 点右上角礼包图标。
    有可领时会直接弹「获得奖励」，或出现「一键领取 / 领取」按钮；领完用 exitck 返回。
    没有可领时只确认界面后原路返回，不盲点其它按钮。

    2026-11-13 实机：进玩法目录卡片后界面还没切到迷梦主界面，这里就用固定坐标点
    「排行榜」，结果点进了玩家信息区弹出个人卡片（失败现场标注「个人签名」），
    后续阵容入口 / 返回按钮全被遮挡，整项 40 秒判失败。固定点位之前必须先确认
    目标页独有元素；误点没打开排行榜时还要清一次「点击空白处关闭」弹窗。
    """
    x0, y0, _w, _h = game_client_region()
    if not find_center_silent(tpl_tiaozhan, 0.8, timeout=6.0):
        log("【迷梦之域】未确认进入迷梦主界面，跳过排行榜礼包。")
        return False
    click_position((x0 + 1216, y0 + 90), wait=1.5, twice=False)   # 右侧「排行榜」
    if not find_center_silent(tpl_mimeng_rank, 0.8, timeout=3.0):
        log("【迷梦之域】未打开排行榜，跳过排名礼包。")
        if find_center_silent(tpl_dianjikongbaichuguanbi, 0.8, timeout=0):
            dismiss_popup_away_from()
        return False

    click_position((x0 + 1163, y0 + 62), wait=1.2, twice=False)   # 排行榜右上角礼包
    claimed = False
    if find_center_silent(tpl_huodejiangli, 0.8, timeout=2.0):
        dismiss_popup_away_from()
        claimed = True
    else:
        for tpl, name in ((tpl_yijianlingqu, "一键领取"), (tpl_lingqu, "领取")):
            if wait_and_click(tpl, f"rankreward({name})", 0.8, timeout=1.5):
                if find_center_silent(tpl_huodejiangli, 0.8, timeout=2.0):
                    dismiss_popup_away_from()
                    claimed = True
                break
    _ensure_mimeng_main()
    log("【迷梦之域】已领取排行榜礼包。" if claimed else "【迷梦之域】排行榜里没有可领礼包。")
    return claimed


def _claim_top_right_reward():
    """点击迷梦之域界面上可领的奖励，返回是否领到。

    先走「排行榜 → 右上角礼包」（实测可领时礼包角标挂在排行榜图标上），
    没领到再按旧逻辑在右上角区域探测宝箱 / 领取 / 一键领取。
    找不到就静默跳过，不影响挑战流程。
    """
    if _claim_rank_gift():
        return True
    for template_path, name in (
        (tpl_baoxiang_full, "宝箱"),
        (tpl_lingqu, "领取"),
        (tpl_yijianlingqu, "一键领取"),
    ):
        pos = find_center_silent(
            template_path, 0.8, client_region=MIMENG_TOP_RIGHT_REGION, timeout=0
        )
        if not pos:
            continue
        click_position(pos, wait=1.5, twice=False)
        if wait_and_click(tpl_shouhuojiangli, "shouhuojiangli(右上角)", 0.8, timeout=2.0):
            log(f"【迷梦之域】右上角已点「{name}」并收获奖励。")
        else:
            log(f"【迷梦之域】右上角已点「{name}」。")
        # 只关闭确实存在的奖励弹窗，避免无弹窗时点到页面空白处误触返回
        dismiss_popup_away_from()
        return True
    log("【迷梦之域】右上角未发现可领奖励，跳过。")
    return False


def _recover_to_main():
    """确认已回到主界面；否则调用 recover_to_main_interface 兜底并记录日志。

    结算清理失败时 ensure_back_to_challenge 会打印「未能确认回到挑战界面」，
    之后界面状态不可信；这里只补兜底路径与日志，不改变调用方原有的成败语义。
    """
    if at_main_interface():
        return True
    recovered = recover_to_main_interface()
    if recovered:
        log("【迷梦之域】已兜底恢复到主界面。")
    else:
        log("【迷梦之域】兜底恢复主界面失败，请留意下一个任务的起始界面。")
    return recovered


def _exit_to_main():
    """flow_return_main 之后再确认一次主界面，未回到则兜底恢复。

    抽成小函数便于单测：先 flow_return_main、后 recover_to_main_interface，
    顺序本身就是被测契约。
    """
    flow_return_main()
    return _recover_to_main()


# 处理战斗界面逻辑
def handle_battle():
    """处理战斗界面：优先 tiaoguozhandou(跳过战斗)；否则点 zhandou 开战，
    开战后若中途出现 tiaoguozhandou 也点击以快进（首次无预跳过时可中途跳过）；
    战斗结束后清理结算弹窗，避免卡在「点击空白处关闭」界面。

    返回：True 打完一场 / False 失败 / BATTLE_PARTIAL_TEAM 弹了「上阵人数不满」并已取消
    （第三种不是失败，上层可以换一套阵容重打）。
    """
    # 先检查是否存在 tiaoguozhandou（预跳过）
    pos_tiaoguozhandou = find_center_silent(tpl_tiaoguozhandou, threshold=0.8)
    entered_battle = False
    if pos_tiaoguozhandou:
        print("【迷梦之域】检测到 tiaoguozhandou（跳过战斗），优先点击。")
        send_coord(pos_tiaoguozhandou[0], pos_tiaoguozhandou[1])
        random_sleep()
        entered_battle = True
    else:
        # 检查是否存在 zhandou
        pos_zhandou = find_center_silent(tpl_zhandou, threshold=0.8)
        if pos_zhandou:
            print("【迷梦之域】未检测到预跳过，点击 zhandou 开始战斗（首次通常需要观战）。")
            send_coord(pos_zhandou[0], pos_zhandou[1])
            random_sleep()
            # 开战后轮询：若出现 tiaoguozhandou 则点击快进跳过（解决首次无预跳过的问题）
            for _ in range(15):
                if find_center_silent(tpl_pujingjieshu, 0.8):
                    entered_battle = True
                    break
                pos_mid = find_center_silent(tpl_tiaoguozhandou, 0.8)
                if pos_mid:
                    print("【迷梦之域】战斗中检测到 tiaoguozhandou，点击快进跳过。")
                    send_coord(pos_mid[0], pos_mid[1])
                    random_sleep()
                    entered_battle = True
                    break
                if find_center_silent(tpl_zhandou, 0.8) is None:
                    entered_battle = True   # 准备页已离开：战斗已开始（或正在加载）
                    break
                time.sleep(1.0)
            if not entered_battle:
                # 2026-12-01 实机：点「战斗」后 145 秒仍停在准备页，白等 120 秒判失败。
                # 首次点击常被窗口激活吞掉，补点一次并再确认；两次都没离开准备页才认输。
                pos_retry = find_center_silent(tpl_zhandou, 0.8)
                if pos_retry:
                    print("【迷梦之域】点战斗后仍停在准备页，补点一次。")
                    send_coord(pos_retry[0], pos_retry[1])
                    random_sleep()
                    for _ in range(10):
                        if (find_center_silent(tpl_zhandou, 0.8) is None
                                or find_center_silent(tpl_tiaoguozhandou, 0.8) is not None):
                            entered_battle = True
                            break
                        time.sleep(1.0)
            if not entered_battle:
                print("【迷梦之域】两次点击「战斗」后仍未离开准备页，本场放弃。")
                return False
        else:
            print("【迷梦之域】未检测到 zhandou 或 tiaoguozhandou，处理战斗界面失败。")
            return False

    # 点完「跳过战斗 / 战斗」可能先弹「上阵人数不满，确认直接开始战斗吗？」——采用推荐阵容
    # 时最常遇到（推荐列表第一条常是「本轮分享」的半成品，实测只有 2 个上阵英雄）。
    # 点 ✓ 等于用 2 个人开打、白扔一次次数，所以点 ✗ 取消并让上层换下一套。
    pos_partial = find_center_silent(tpl_partial_team, 0.8, timeout=2.5)
    if pos_partial is not None:
        cancel_pos = (pos_partial[0] + PARTIAL_TEAM_CANCEL_OFFSET[0],
                      pos_partial[1] + PARTIAL_TEAM_CANCEL_OFFSET[1])
        print("【迷梦之域】弹出「上阵人数不满」确认框，点取消（✗）不浪费这次次数。")
        click_position(cancel_pos, wait=1.5, twice=False)
        return BATTLE_PARTIAL_TEAM

    # 等待战斗结束：优先点「竞技场结算」弹窗；2026-11-07 实测战斗结束会直接回到
    # 迷梦主界面（阵容页「挑战」按钮重新可见），不再弹该结算，故两种信号都算打完。
    # 只等结算会白等 120 秒后误判失败（失败现场停在本可继续挑战的主界面）。
    deadline = time.time() + 120
    ended = False
    while time.time() < deadline:
        result_pos = find_center_silent(tpl_pujingjieshu, 0.8)
        if result_pos is not None:
            click_position(result_pos, wait=1.5, twice=False)
            ended = True
            break
        if (find_center_silent(tpl_tiaozhan, 0.8)
                and find_center_silent(tpl_zhandou, 0.8) is None
                and find_center_silent(tpl_tiaoguozhandou, 0.8) is None):
            ended = True
            break
        # 已确认进过战斗、又回到准备页（战斗按钮可见而挑战不可见）= 本场已结束。
        # 2026-12-01 实机：打完或中途失败会直接回准备页，上面的「挑战可见」判据认不出，
        # 白等 120 秒判失败（失败现场就停在准备页）。只有确认进过战斗才启用，避免把
        # 「点击被吞、一直停在准备页」误当成打完。
        if entered_battle and (find_center_silent(tpl_zhandou, 0.8)
                               and find_center_silent(tpl_tiaozhan, 0.8) is None):
            ended = True
            break
        time.sleep(1.0)
    if not ended:
        print("【迷梦之域】战斗结束信号未出现，处理战斗界面失败。")
        return False
    random_sleep()

    # 清理结算弹窗并确认回到挑战界面；失败时上报，避免带着战绩页进入下一个任务
    ok = close_result_popups()
    if not ok:
        log("【迷梦之域】结算清理后未能确认回到挑战界面，尝试兜底恢复主界面。")
        _recover_to_main()
    return ok

def lineup_index_for_round(completed, rotate=True, span=LINEUP_ROTATION_MAX):
    """第 completed 场（从 0 起）该用第几套推荐阵容。

    关掉轮换时固定用第 1 套（index 0），与旧行为一致。
    """
    if not rotate or span <= 0:
        return 0
    return int(completed) % int(span)

def _wait_gone(template_path, timeout, threshold=0.8):
    """在 timeout 秒内等待模板从画面上消失；消失返回 True。"""
    deadline = time.time() + timeout
    while True:
        check_stop()
        if find_center_silent(template_path, threshold) is None:
            return True
        if time.time() >= deadline:
            return False
        time.sleep(0.4)

def _close_lineup_panel():
    """退出「阵容推荐」面板：点左下角返回箭头，避免面板盖住战斗按钮。

    正常采用阵容后面板会自己关；只有「没找到使用按钮 / 点了也不关」才走这里。
    """
    if _wait_gone(tpl_lineup_use, 0.5):
        return True
    return wait_and_click(tpl_exit, "exit(退出阵容推荐)", 0.8, timeout=3)


def _confirm_adopt_dialog():
    """处理「采用对方阵容会盖当前队伍…是否确认采用？」确认框，点「确定」继续。

    2026-11-19 实机：点「使用」后弹该框（标题同屏 1.000），旧实现以为面板已关闭，
    回到准备界面时战斗按钮被弹窗盖住，handle_battle 找不到按钮直接判整项失败。
    返回是否检测到并处理了确认框（点完仍可见时补点一次）。
    """
    pos = find_center_silent(tpl_adopt_confirm, 0.8, timeout=2.0)
    if pos is None:
        return False
    ok_pos = (pos[0] + ADOPT_CONFIRM_OK_OFFSET[0], pos[1] + ADOPT_CONFIRM_OK_OFFSET[1])
    for attempt in range(1, 3):
        click_position(ok_pos, wait=1.2, twice=False)
        if find_center_silent(tpl_adopt_confirm, 0.8, timeout=1.5) is None:
            print("【迷梦之域】已确认采用对方阵容。")
            return True
        print(f"【迷梦之域】「是否确认采用」确认框仍在，补点确定（第 {attempt} 次）。")
    return True


def _adopt_ranked_lineup(index=0):
    """在战斗准备界面采用第 index 套推荐阵容，成功后回到战斗准备界面。

    2026-11-14 实机确认的界面关系（此前按「挑战前就有通关阵容」实现，一直匹配不到）：
    - 推荐阵容入口**不在**迷梦主界面，只在点过「挑战」之后的战斗准备界面底部
      （返回箭头右边的小按钮，文案是「阵容推荐」，模板刚采的同屏 1.000）；
    - 面板里是一列玩家分享的阵容，每行右侧一个绿色「使用」按钮，三行中心 y 差 180px；
    - 点「使用」当场换阵容、面板自动关闭，回到战斗准备界面（实测战力从 755414万
      掉到 123500万，确认换阵容真的生效，而不是「点了没反应」）。

    失败一律不阻断挑战：找不到入口 / 没有条目 / 点了不关面板，都退回当前阵容继续打。
    """
    index = max(0, int(index))
    if not wait_and_click(tpl_rank_lineup, "zhenrongtuijian(阵容推荐)", 0.8, timeout=6):
        print("【迷梦之域】未检测到「阵容推荐」入口，按当前阵容挑战。")
        return False
    random_sleep()
    first = find_center_silent(tpl_lineup_use, 0.8, timeout=6)
    if first is None:
        print("【迷梦之域】阵容推荐面板里没有可用的「使用」按钮，退出面板。")
        _close_lineup_panel()
        return False

    # 目标行按行距推算；该行不存在时退回第一行（宁可少换一套，也不要卡在这里）
    candidates = [(first[0], first[1] + index * LINEUP_USE_ROW_STEP)]
    if index:
        candidates.append(first)
    for pos in candidates:
        # 跳转型按钮：单击 + 确认面板关闭；首次点击可能被窗口激活吞掉，故补点一次
        for _ in range(2):
            click_position(pos, 1.0, twice=False)
            # 「使用」后面板可能先弹「采用对方阵容…是否确认采用？」确认框，
            # 不点确定会一直盖在准备界面上（2026-11-19 实机：整项因此失败）。
            _confirm_adopt_dialog()
            if _wait_gone(tpl_lineup_use, 3.0):
                random_sleep()
                return True
        print(f"【迷梦之域】点「使用」后面板未关闭（y={pos[1]}），换下一候选")
    _close_lineup_panel()
    return False

def _fight_with_lineup_rotation(completed_count, rotate_lineup, auto_configure_lineup):
    """按轮次采用推荐阵容并开战；「上阵人数不满」时取消并换下一套。

    返回 True/False 语义与 handle_battle 一致（是否打完一场），BATTLE_PARTIAL_TEAM 只在
    内部流转，不会透出去；三套都满员不了时返回 BATTLE_LINEUP_EXHAUSTED——不能拿 2 个
    英雄去白烧次数，但这属于「没有可用阵容」的正常收尾，不应让整条任务记失败。
    """
    if not auto_configure_lineup:
        return handle_battle()
    start = lineup_index_for_round(completed_count, rotate_lineup)
    for step in range(LINEUP_ROTATION_MAX):
        index = (start + step) % LINEUP_ROTATION_MAX
        if not _adopt_ranked_lineup(index):
            print("【迷梦之域】未采用推荐阵容，按当前阵容挑战。")
            return handle_battle()
        print(f"【迷梦之域】已采用第 {index + 1} 套推荐阵容。")
        outcome = handle_battle()
        if outcome != BATTLE_PARTIAL_TEAM:
            return outcome
        print(f"【迷梦之域】第 {index + 1} 套推荐阵容上阵人数不满，换下一套。")
    print("【迷梦之域】三套推荐阵容都不满员，本次不挑战（避免用残缺阵容白烧次数）。")
    return BATTLE_LINEUP_EXHAUSTED


def _finish_without_fight(outcome, completed_count):
    """「没能再打一场」时判断是否按正常完成收尾，返回 True 表示已收尾。

    2026-11-19 用户反馈：迷梦已经用掉次数、打完 1 场，却因为后续阵容/界面问题整项报失败。
    这里把两类结果收成正常结束（退出迷梦但仍记为完成）：
    - 推荐阵容全部不可用（BATTLE_LINEUP_EXHAUSTED）；
    - 已经完成过挑战，后续战斗界面/入口不可用。
    一次都没完成时才返回 False，交由调用方按失败处理。
    """
    global LAST_STOP_REASON
    if outcome == BATTLE_LINEUP_EXHAUSTED:
        print("【迷梦之域】没有可用阵容，本次挑战结束。")
        LAST_STOP_REASON = "lineup_exhausted"
    elif completed_count > 0:
        print(f"【迷梦之域】已完成 {completed_count} 次挑战，后续无法继续，本次挑战结束。")
        LAST_STOP_REASON = "completed"
    else:
        return False
    close_result_popups()
    _exit_to_main()
    return True


def _wait_battle_or_hint(with_buy_hint=True, timeout=30.0, retry_after=12.0):
    """等战斗界面（必要时含购买提示）；挑战按钮还在屏上说明点击被吞，补点一次再等。

    2026-12-17 实机：08:04:24 点「挑战」后 30 秒里既没有战斗界面也没有购买提示，
    整项判失败；失败现场仍停在迷梦主界面、挑战按钮就在原处——与普竞 11-08「点战斗
    被窗口激活吞掉」同因。补点后继续等，总等待时长不变（retry_after + 剩余）。
    """
    templates = [(tpl_zhandou, "zhandou"), (tpl_tiaoguozhandou, "tiaoguozhandou")]
    if with_buy_hint:
        templates.append((tpl_goumaimimeng, "goumaimimeng"))
    hit = wait_for_any(templates, threshold=0.8, timeout=retry_after, interval=1.0)
    if hit is None and find_center_silent(tpl_tiaozhan, 0.8, timeout=0):
        print("【迷梦之域】点挑战后未出现战斗界面，挑战按钮仍在，补点一次。")
        wait_and_click(tpl_tiaozhan, "tiaozhan(补点)", 0.8)
        random_sleep()
        hit = wait_for_any(templates, threshold=0.8,
                           timeout=max(0.0, timeout - retry_after), interval=1.0)
    return hit


def flow_mimengzhiyu(challenge_count=None, auto_configure_lineup=False,
                     claim_reward=True, rotate_lineup=True):
    """
    功能：迷梦之域挑战

    入口：当前在游戏主界面。

    参数：
        challenge_count: 挑战次数，None表示无限循环直到次数不足
        auto_configure_lineup: 是否在每场战斗前采用推荐阵容（入口在战斗准备界面底部）
        claim_reward: 是否顺带领排行榜礼包
        rotate_lineup: 每场换一套推荐阵容（打不过时不会死磕同一套）

    - 先点 wanfamulu 进入玩法目录界面
    - 再点 mimengzhiyu 进入迷梦之域界面
    - 再点 tiaozhan 挑战
    - 挑战后进入战斗准备界面；若开启自动配置阵容，先按轮次点「阵容推荐」采用第 N 套
      （入口只在战斗准备界面底部，主界面没有），再点「跳过战斗 / 战斗」
    - 处理两个大分支：
        大分支1：
            - 小分支1：识别到 zhandou
            - 小分支2：同时识别到 zhandou 和 tiaoguozhandou，优先点击 tiaoguozhandou
            - 不管是哪个小分支，之后都点击 pujingjieshu
        大分支2：
            - 识别到 goumaimimeng
            - 点击 querengoumaimenpiao
            - 再次点击 tiaozhan
            - 此时和大分支1一样的逻辑：识别 zhandou 和 tiaoguozhandou，优先点击 tiaoguozhandou
            - 之后点击 pujingjieshu
    """
    # 1. 点击 wanfamulu 进入玩法目录界面（用面板标题自证，首次点击被吞时补点）
    global LAST_STOP_REASON
    LAST_STOP_REASON = ""
    if not open_wanfamulu(threshold=0.7, timeout=8):
        print("点击 wanfamulu 进入玩法目录界面失败。")
        LAST_STOP_REASON = "failed"
        return False
    random_sleep()

    # 2. 点击 mimengzhiyu 进入迷梦之域界面
    if not wait_and_click(tpl_mimengzhiyu, "mimengzhiyu", 0.8):
        print("点击 mimengzhiyu 进入迷梦之域界面失败。")
        return False
    random_sleep()

    # 进入迷梦之域界面后先领排行榜礼包；找不到不影响后面的挑战流程
    if claim_reward:
        _claim_top_right_reward()

    # 主循环：一直执行，直到无法继续
    completed_count = 0
    while True:
        # 检查挑战次数限制
        if challenge_count is not None and completed_count >= challenge_count:
            print(f"已完成 {completed_count} 次挑战，达到设定次数，开始退出。")
            LAST_STOP_REASON = "challenge_limit"
            if not wait_and_click(tpl_exit, "exit", 0.8):
                print("点击 exit 失败，迷梦之域流程结束。")
                return False
            random_sleep()
            # 调用 jiance.py 检测礼包弹窗
            check_and_handle_libao()
            print("礼包弹窗检测完成")
            # 清理结算弹窗并回到主界面，避免卡在结算/玩法界面
            close_result_popups()
            _exit_to_main()
            print("迷梦之域流程结束。")
            return True

        # 3. 点击 tiaozhan 挑战
        # 注意：推荐阵容入口只在点过「挑战」之后的战斗准备界面出现，故不放在这里，
        # 由 `_fight_with_lineup_rotation()` 在进入战斗界面后处理（见下方大分支 1 / 2）。
        if not _ensure_mimeng_main():
            if completed_count > 0:
                print(f"【迷梦之域】已完成 {completed_count} 次挑战，无法回到迷梦主界面，按完成收尾。")
                LAST_STOP_REASON = "completed"
                close_result_popups()
                _exit_to_main()
                return True
            print("无法回到迷梦主界面（挑战按钮未出现），流程结束。")
            LAST_STOP_REASON = "failed"
            return False
        if not wait_and_click(tpl_tiaozhan, "tiaozhan", 0.8):
            print("点击 tiaozhan 失败，迷梦之域流程结束。")
            LAST_STOP_REASON = "failed"
            return False

        # 立即检查是否识别到次数不足提示（不等待，因为cishubugou会很快消失）
        pos_cishubugou = find_center_silent(tpl_cishubugou, threshold=0.8)
        if pos_cishubugou:
            print("识别到次数不足提示，点击exit退出。")
            LAST_STOP_REASON = "challenge_limit"
            if not wait_and_click(tpl_exit, "exit", 0.8):
                print("点击 exit 失败，迷梦之域流程结束。")
                return False
            random_sleep()
            # 调用 jiance.py 检测礼包弹窗
            check_and_handle_libao()
            print("礼包弹窗检测完成")
            # 清理结算弹窗并回到主界面，避免卡在结算/玩法界面
            close_result_popups()
            _exit_to_main()
            print("次数用完，迷梦之域流程结束。")
            return True

        random_sleep()

        # 4. 等待出现战斗界面或购买提示
        hit = _wait_battle_or_hint()

        if hit is None:
            if completed_count > 0:
                print(f"【迷梦之域】已完成 {completed_count} 次挑战，未再出现战斗界面，按完成收尾。")
                LAST_STOP_REASON = "completed"
                close_result_popups()
                _exit_to_main()
                return True
            print("未检测到战斗界面或购买提示，迷梦之域流程结束。")
            LAST_STOP_REASON = "failed"
            return False

        hit_tpl, hit_name, _ = hit

        # 大分支1：检测到战斗相关按钮
        if hit_tpl in [tpl_zhandou, tpl_tiaoguozhandou]:
            print("进入大分支1：战斗界面。")
            # 战斗准备界面才有的推荐阵容入口：按轮次换一套再打
            outcome = _fight_with_lineup_rotation(completed_count, rotate_lineup,
                                                  auto_configure_lineup)
            if outcome is True:
                # 点击pujingjieshu后，增加完成计数
                completed_count += 1
                print(f"已完成第 {completed_count} 次挑战。")
            elif _finish_without_fight(outcome, completed_count):
                return True
            else:
                LAST_STOP_REASON = "failed"
                return False
            # 点击pujingjieshu后会回到可以点击tiaozhan的界面，继续循环
        
        # 大分支2：检测到购买提示
        elif hit_tpl == tpl_goumaimimeng:
            print("进入大分支2：购买迷梦提示。")
            # 点击 querengoumaimenpiao 确认购买
            if not wait_and_click(tpl_querengoumaimenpiao, "querengoumaimenpiao", 0.8):
                print("点击 querengoumaimenpiao 失败，迷梦之域流程结束。")
                return False
            random_sleep()

            # 再次点击 tiaozhan 挑战
            if not wait_and_click(tpl_tiaozhan, "tiaozhan_again", 0.8):
                print("再次点击 tiaozhan 失败，迷梦之域流程结束。")
                return False
            random_sleep()

            # 等待战斗界面
            if not _wait_battle_or_hint(with_buy_hint=False):
                if completed_count > 0:
                    print(f"【迷梦之域】已完成 {completed_count} 次挑战，购票后未出现战斗界面，按完成收尾。")
                    LAST_STOP_REASON = "completed"
                    close_result_popups()
                    _exit_to_main()
                    return True
                print("未检测到战斗界面，迷梦之域流程结束。")
                LAST_STOP_REASON = "failed"
                return False

            # 买票后重进也是战斗准备界面，同样按轮次采用推荐阵容
            outcome = _fight_with_lineup_rotation(completed_count, rotate_lineup,
                                                  auto_configure_lineup)
            if outcome is True:
                # 点击pujingjieshu后，增加完成计数
                completed_count += 1
                print(f"已完成第 {completed_count} 次挑战。")
            elif _finish_without_fight(outcome, completed_count):
                return True
            else:
                LAST_STOP_REASON = "failed"
                return False
            # 点击pujingjieshu后会回到可以点击tiaozhan的界面，继续循环
        
        # 其他情况
        else:
            print(f"未知情况：{hit_name}，迷梦之域流程结束。")
            return False

    print("迷梦之域流程结束。")
    return True


if __name__ == "__main__":
    # 执行迷梦之域功能
    flow_mimengzhiyu()
