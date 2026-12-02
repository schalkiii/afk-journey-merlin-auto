"""巅峰竞技场：自动点「开始挑战 / 继续挑战」并观战到结算，直到次数用完或达到配置上限。

实测入口：主界面 → 玩法目录 → 第二行中间的「巅峰竞技场」卡片。
界面特征：底部绿色长条按钮（首次是「开始挑战」，打完后变「继续挑战」）；
右侧竖排只有 商店 / 排行榜 / 战斗记录 / 巅峰联赛 四个玩法标签。
右下角「每日结算奖励」点开是排名奖励明细表（201-500 档高亮），**没有领取按钮**，
奖励按排名自动发放，因此本模块不实现领奖，只负责挑战。
入场时可能压着「每日结算」大弹窗（遮罩下绿色长条仍能匹配到），需先关掉再操作。
战斗中有「跳过」按钮（实测坐标约客户区 (1090,712)），点了直接出结算；
失败页的关闭提示模板匹配不到，改点面板外左上空白关闭。
竞技场会记住上次浏览的右侧页签（商店/排行榜/战斗记录/巅峰联赛），重新进入可能落在子页：
看不到「继续挑战」时点左下返回箭头回到挑战主页（实测返回后按钮 0.92）。
"""

import time

from common import (
    at_main_interface,
    capture_failure_context,
    check_stop,
    click_position,
    dismiss_popup_away_from,
    find_center_silent,
    game_client_region,
    get_template_path,
    is_loading_screen,
    log,
    open_wanfamulu,
    random_sleep,
    recover_to_main_interface,
    wait_and_click,
    wait_until_loaded,
)
from jiance import check_and_handle_libao

tpl_dianfeng = get_template_path("dianfengjingjichang.png")
tpl_jixutiaozhan = get_template_path("dianfengjixutiaozhan.png")
tpl_xuanzeduishou = get_template_path("dianfengxuanzeduishou.png")
tpl_tiaozhan = get_template_path("dianfengtiaozhan.png")
tpl_bianji = get_template_path("dianfengbianji.png")
tpl_zhandou = get_template_path("dianfengzhandou.png")
tpl_tiaoguo = get_template_path("tiaoguo.png")
tpl_fail = get_template_path("fail.png")
# 胜利结算页：「战斗胜利」横幅（同屏 0.981，主界面 0.199）与底部「点击空白处关闭」
# （同屏 0.971，主界面 0.325）。2026-11-21 实机：跳过之后出现的是胜利页，旧实现
# 只等 fail / 继续挑战，认不出它，把一场 3:0 的胜利记成「完成 0 场」并判失败。
tpl_shengli = get_template_path("jieshengli.png")
tpl_jiesuan = get_template_path("pujingjieshu.png")
tpl_exitck = get_template_path("exitck.png")
tpl_meirijiesuan = get_template_path("dianfengmeirijiesuan.png")
tpl_catalog_title = get_template_path("wanfamulubiaoti.png")
# 「上阵人数不满，确认直接开始战斗吗？」确认框（迷梦之域用的是同一个弹窗）：
# 2026-11-14 实机采集 shangzhenbuman.png（弹窗上 1.000 / 其它界面最高 0.257）。
# 2026-11-29 用户在巅峰竞技场现场确认：不点绿✓战斗永远不开始，整场空等 567 秒后
# 被判「完成 0 场」。按钮偏移按 11-14 现场图实测：文案中心 → ✗(40,144) / ✓(140,144)。
tpl_partial_team = get_template_path("shangzhenbuman.png")
PARTIAL_TEAM_CANCEL_OFFSET = (40, 144)
PARTIAL_TEAM_CONFIRM_OFFSET = (140, 144)

# 「每日结算」大弹窗的关闭点：弹窗覆盖全屏且在左上方留有空白，实测点这里只关弹窗、
# 不会碰到任何按钮（遮罩下的绿色长条在 y≈846，距离足够远）。
SETTLEMENT_DISMISS_POS = (1300, 200)

# 选择对手界面里三张对手卡片的固定点位（客户区 1600×900，取最左侧/最弱的一张）
OPPONENT_CLIENT_POS = (672, 422)

# 一场战斗最长等待多久（秒）。
# 2026-11-18 实机：三队赛制整场打完会超过 180 秒——日志在 180 秒整放弃，18 秒后
# 失败现场却已经是主界面（战斗正常结束并被带回）。180 秒偏短，放宽到 300 秒；
# 同时下面把「已回到主界面」也当成结束信号，正常结束不必再等满。
# 2026-11-25 实机：08:13:55 点「战斗」→ 08:18:59 满 300 秒判超时，而失败现场
# （26 秒后截的图）已经是主界面（玩法目录 0.888），说明这一场打了 5 分钟以上；
# 300 秒上限只差一点点就等到正常结束。放宽到 600 秒——多等几分钟远好过把
# 已经打完的一场记成失败，且 also_main 命中就立刻返回，不会真的等满。
MAX_BATTLE_TIME = 600
# 单次运行最多挑战几场（每场消耗一次挑战次数）
DEFAULT_CHALLENGE_COUNT = 3
MAX_CHALLENGE_COUNT = 10

# 等结算信号的轮询节奏：每轮等多久、连续多少轮「完全没进展」就提前放弃。
# 点「战斗」之后与点「跳过」之后共用这套节奏（两者都曾出现 180 秒空转）。
OUTCOME_POLL = 5.0
# 「跳过之后」：结算应在 20 秒内出现，认不出的界面数到 4 轮就留现场退出。
OUTCOME_STALL_LIMIT = 4
# 「战斗之后」是**观战阶段**：2026-11-13 失败现场是倒计时 89 秒的正常战斗画面，
# 界面长时间不变是对的，绝不能套用 20 秒上限把正在打的战斗误杀。上限取满
# MAX_BATTLE_TIME，且每轮仍做补点 / 关弹窗 / 等加载，不是一次性盲等。
BATTLE_STALL_LIMIT = int(MAX_BATTLE_TIME / OUTCOME_POLL)

# 「已回到主界面」这一结束信号的占位模板名（主界面没有单一锚点模板，
# 用 at_main_interface() 判定；返回值沿用 (template, pos) 结构便于上层分支）。
MAIN_INTERFACE_SIGNAL = "__main_interface__"

# 进入阵容页后最多点几次「编辑下一场」。正常两下就够（第 1、2 队 → 战斗），但首次
# 点击偶尔被窗口激活吞掉：2026-12-02 08:56 实机三次都还是「编辑下一场」，只差一次
# 补点就能进战斗，旧上限 3 却直接判「完成 0 场」。放到 5，避免一次吞点击就整项失败。
MAX_LINEUP_SWITCHES = 5


def _wait_for_any(templates, timeout, interval=0.5, quiet=False):
    """等待多张图中任意一张出现；返回 (template_path, pos)，超时返回 None。

    `quiet=True` 时超时不打日志：轮询循环每轮都会超时一次，逐条打出来会把日志刷成
    「放弃 fail / jixutiaozhan」的连续墙（2026-11-12 实测 36 条），掩盖真正的原因。
    """
    start = time.time()
    while True:
        for template_path, name in templates:
            pos = find_center_silent(template_path, 0.8)
            if pos:
                log(f"{name} 出现，坐标: {pos}")
                return template_path, pos
        if time.time() - start > timeout:
            if not quiet:
                names = " / ".join(name for _, name in templates)
                log(f"{names} 在 {timeout} 秒内未出现，放弃等待。")
            return None
        time.sleep(interval)


def _close_daily_settlement():
    """关闭入场时压在界面上的「每日结算」大弹窗，返回是否关掉。

    该弹窗没有「点击空白处关闭」提示（通用模板匹配不到），实测点左上方空白即可关闭；
    先确认标题模板命中再点，避免无弹窗时盲点界面。
    """
    if not find_center_silent(tpl_meirijiesuan, 0.8, timeout=1.0):
        return False
    x0, y0, _w, _h = game_client_region()
    click_position((x0 + SETTLEMENT_DISMISS_POS[0], y0 + SETTLEMENT_DISMISS_POS[1]),
                   wait=1.2, twice=False)
    log("关闭「每日结算」弹窗。")
    return True


def _wait_panel(timeout=15.0):
    """等待回到巅峰竞技场挑战界面（「继续挑战」按钮可见）。"""
    return find_center_silent(tpl_jixutiaozhan, 0.8, timeout=timeout)


def _back_to_challenge_view():
    """从右侧子页（商店/排行榜/战斗记录/巅峰联赛）退回挑战主页。

    2026-11-07 实测：竞技场会记住上次浏览的右侧页签，重新进入时直接落在该子页，
    「继续挑战」不可见；此时点左下返回箭头一次即可回到挑战主页（实测返回后按钮 0.92）。
    """
    pos = find_center_silent(get_template_path("fanhui.png"), 0.8, timeout=2.0)
    if pos is None:
        return False
    click_position(pos, wait=1.5, twice=False)
    return _wait_panel(5.0)


def _enter_dianfeng():
    """主界面 → 玩法目录 → 巅峰竞技场，并用「继续挑战」按钮确认进入。"""
    if not open_wanfamulu(threshold=0.7, timeout=8):
        log("未找到主界面「玩法目录」入口。")
        return False
    time.sleep(1.2)
    entered = False
    for attempt in range(1, 3):
        if not wait_and_click(tpl_dianfeng, "dianfengjingjichang", 0.8, timeout=6):
            log("玩法目录里未找到「巅峰竞技场」卡片。")
            return False
        if _wait_panel(10.0):
            entered = True
            break
        if find_center_silent(tpl_catalog_title, 0.8, timeout=0):
            log(f"点击「巅峰竞技场」后目录仍在（第 {attempt} 次被吞），补点一次。")
            continue
        # 已离开目录但看不到挑战按钮：多半落在上次浏览的右侧子页，点返回回到挑战主页。
        if _back_to_challenge_view():
            entered = True
            break
        log("巅峰竞技场落在未知页面，无法回到挑战主页。")
        recover_to_main_interface()
        return False
    if not entered:
        log("多次点击后仍未进入巅峰竞技场挑战界面，结束。")
        recover_to_main_interface()
        return False
    # 入场时可能压着「每日结算」大弹窗：遮罩下绿色长条照样能匹配到，
    # 但后续选择对手的点位会被遮罩吞掉，所以先关弹窗再确认一次挑战界面。
    _close_daily_settlement()
    if not _wait_panel(5.0):
        log("关闭「每日结算」后仍未看到挑战按钮，判定没进入。")
        recover_to_main_interface()
        return False
    time.sleep(0.8)
    return True


def _confirm_partial_team_dialog(attempts=2, timeout=2.0):
    """「上阵人数不满，确认直接开始战斗吗？」→ 点绿✓直接开战。

    2026-11-29 用户在实机现场确认：这个弹窗不点就永远停在阵容页，战斗不会开始，
    整个巅峰竞技场空等到超时、记成「完成 0 场」。返回是否检测并处理了该弹窗。
    """
    pos = find_center_silent(tpl_partial_team, 0.8, timeout=timeout)
    if pos is None:
        return False
    confirm_pos = (pos[0] + PARTIAL_TEAM_CONFIRM_OFFSET[0],
                   pos[1] + PARTIAL_TEAM_CONFIRM_OFFSET[1])
    for attempt in range(1, attempts + 1):
        click_position(confirm_pos, wait=1.2, twice=False)
        if find_center_silent(tpl_partial_team, 0.8, timeout=1.5) is None:
            log("已确认「上阵人数不满」弹窗，直接开战。")
            return True
        log(f"「上阵人数不满」弹窗仍在，补点确认（第 {attempt}/{attempts} 次）。")
    log("「上阵人数不满」弹窗点不掉，本场放弃。")
    return False


def _select_opponent_and_lineup():
    """选择对手 → 三队确认 → 战斗。返回是否成功开战。

    实测流程：继续挑战后进入「选择对手」三张卡片，点最左（最弱）一张 →
    「挑战他!」→ 阵容界面默认队长第 1 队，底部按钮是「编辑下一场」，
    连点两次切到第 3 队后按钮才变成「战斗」。
    阵容页加载较慢：实测「编辑下一场」在点完挑战他后要 2~3 秒才出现，
    偶发超过 3 秒，所以这里给 6 秒窗口。
    """
    if not find_center_silent(tpl_xuanzeduishou, 0.8, timeout=10.0):
        log("未进入选择对手界面，结束。")
        return False

    x0, y0, _w, _h = game_client_region()
    click_position((x0 + OPPONENT_CLIENT_POS[0], y0 + OPPONENT_CLIENT_POS[1]),
                   wait=1.5, twice=False)
    if not wait_and_click(tpl_tiaozhan, "挑战他", 0.8, timeout=5.0):
        log("选完对手后没有出现「挑战他」按钮，结束。")
        return False

    # 依次编辑第 2、3 队；按钮变成「战斗」即停止。切换动画期间两种按钮都可能短暂
    # 不可见，必须「等任一种出现」：2026-11-07 实机先查战斗、再等编辑下一场，结果
    # 战斗还没渲染出来就去等已消失的编辑按钮，白等 6 秒后误判失败（完成 0 场）。
    for _ in range(MAX_LINEUP_SWITCHES):
        hit = _wait_for_any(
            [(tpl_zhandou, "战斗"), (tpl_bianji, "编辑下一场")], timeout=6.0
        )
        if hit is None:
            # 2026-11-28 实机：点完「挑战他」6 秒内没等到阵容页，直接判「完成 0 场」。
            # 若「挑战他」还在屏上，说明那一下点击被吞（首次点击常被窗口激活吃掉），
            # 补点一次；若只是被弹窗压住，先关弹窗再等一轮。
            if find_center_silent(tpl_tiaozhan, 0.8, timeout=0) is not None:
                log("阵容页未出现，但「挑战他」仍在，补点一次。")
                wait_and_click(tpl_tiaozhan, "挑战他(补点)", 0.8, timeout=3.0)
                continue
            if dismiss_popup_away_from():
                log("阵容页被弹窗遮挡，关闭后重试。")
                continue
            log("阵容页既没有「战斗」也没有「编辑下一场」，结束。")
            return False
        hit_tpl, hit_pos = hit
        click_position(hit_pos, wait=1.5, twice=False)
        if hit_tpl == tpl_zhandou:
            # 上阵人数不满时点「战斗」会弹确认框：不点✓战斗不会开始
            _confirm_partial_team_dialog()
            return True
        time.sleep(0.8)
    log("三队确认后仍未出现「战斗」按钮，结束。")
    # 失败现场由调度层在收尾恢复之后才保存，那时阵容页已被退出，看不出卡在哪一步。
    # 这里先存一份（用独立任务名，避免被调度层同名的「最新一份」清理掉）。
    capture_failure_context("巅峰竞技场-阵容页", "连续点击「编辑下一场」后仍未出现「战斗」按钮")
    return False


def _recover_during_battle(phase, retry_template, retry_pos=None):
    """等结算信号期间做一次实质补救；返回是否做了动作。

    `retry_template` 是当前阶段「上一击被吞时仍会留在屏上」的操作按钮：
    跳过阶段是 tiaoguo，开战阶段是 zhandou。它还可见就说明战斗没按预期推进，
    补点一次比继续空等有用。`retry_pos` 给定时优先用原位置（跳过按钮实测固定）。
    """
    # 2026-11-29 实机：上阵人数不满的确认框会把整场卡在阵容页（战斗永远不会开始），
    # 每轮先花 0 秒代价看一眼，命中就点绿✓。
    if _confirm_partial_team_dialog(attempts=1, timeout=0):
        return True
    pos = find_center_silent(retry_template, 0.8, timeout=0)
    if pos:
        log(f"{phase}：操作按钮仍可见，补点一次")
        click_position(retry_pos or pos, wait=1.2, twice=False)
        return True
    if find_center_silent(get_template_path("dianjikongbaichuguanbi.png"), 0.8, timeout=0):
        dismiss_popup_away_from()
        log(f"{phase}：关闭结算弹窗后继续等待结束信号。")
        return True
    if find_center_silent(tpl_meirijiesuan, 0.8, timeout=0):
        _close_daily_settlement()
        return True
    if is_loading_screen():
        log(f"{phase}：进入加载画面，等待加载结束")
        wait_until_loaded(15.0)
        return True
    return False


def _poll_until_outcome(signals, phase, retry_template, retry_pos=None,
                        stall_limit=OUTCOME_STALL_LIMIT, also_main=False):
    """短轮询等战斗结束信号；连续 stall_limit 轮毫无进展就存现场放弃。

    2026-11-12 的 180 秒空转发生在「跳过之后」，2026-11-13 又发生在「点战斗之后」
    （09:08:19 → 09:11:25 一次性长等 180 秒，日志只有一行「放弃」）。两处同源：
    一次性 `_wait_for_any(timeout=180)` 中间不补点、不关弹窗、不等加载。
    这里把「短轮询 + 每轮实质动作 + 无进展上限」收敛成一处，两个阶段共用，
    但 stall_limit 按阶段给：观战阶段界面长时间不变是正常的，见 BATTLE_STALL_LIMIT。
    """
    deadline = time.time() + MAX_BATTLE_TIME
    stall = 0
    while time.time() < deadline:
        check_stop()
        outcome = _wait_for_any(signals, timeout=OUTCOME_POLL, quiet=True)
        if outcome is not None:
            return outcome
        # 战斗正常结束有时会被游戏直接带回主界面（不经过失败页，也不回挑战面板）：
        # 2026-11-18 的 180 秒空转就是这样——放弃后 18 秒的失败现场已是主界面。
        # 主界面不是任何结算模板，必须单独认，否则整场白等。
        if also_main and at_main_interface():
            log(f"{phase}：已回到主界面，判定这一场已结束。")
            return MAIN_INTERFACE_SIGNAL, None
        if _recover_during_battle(phase, retry_template, retry_pos):
            stall = 0
            continue
        stall += 1
        # 观战阶段最多 36 轮，逐轮打会把日志刷成同质墙（11-12 教训）：降频输出。
        if stall == 1 or stall % 5 == 0 or stall >= stall_limit:
            log(f"{phase}：等待战斗结束信号（第 {stall}/{stall_limit} 轮）")
        if stall >= stall_limit:
            capture_failure_context("巅峰竞技场", f"{phase}无法识别结算界面")
            log(f"{phase}始终无法识别界面，保存现场后结束本场")
            return None
    log(f"{phase} {MAX_BATTLE_TIME} 秒内未出现结算信号，结束。")
    return None


def _settle_after_skip(skip_pos):
    """点过「跳过」之后等结算信号；返回 (template_path, pos) 或 None。"""
    return _poll_until_outcome(
        [(tpl_fail, "fail"), (tpl_jixutiaozhan, "jixutiaozhan"),
         (tpl_shengli, "shengli"), (tpl_jiesuan, "jiesuan")],
        phase="「跳过」后", retry_template=tpl_tiaoguo, retry_pos=skip_pos,
        also_main=True,
    )


def _wait_for_battle_outcome():
    """点过「战斗」之后等第一个信号（跳过 / 失败 / 继续挑战）。

    2026-11-13 实机：点完战斗界面既没出跳过也没出结算，旧实现在这一步一次性
    `_wait_for_any(timeout=180)`，干等 3 分钟且随后仍按「完成 0 场」打 ✔。
    同日复跑又证明：这里其实是观战阶段（失败现场倒计时 89 秒），
    所以 stall_limit 必须用 BATTLE_STALL_LIMIT，不能沿用跳过阶段的 20 秒。
    """
    return _poll_until_outcome(
        [(tpl_tiaoguo, "tiaoguo"), (tpl_fail, "fail"),
         (tpl_jixutiaozhan, "jixutiaozhan"),
         (tpl_shengli, "shengli"), (tpl_jiesuan, "jiesuan")],
        phase="「战斗」后", retry_template=tpl_zhandou,
        stall_limit=BATTLE_STALL_LIMIT, also_main=True,
    )


def _fight_once(index):
    """挑战一场：继续挑战 → 选对手 → 三队确认 → 战斗 → 等结算，返回是否打完一场。"""
    # 「继续挑战」点击可能被窗口激活吞掉（2026-11-08 实机第 2 场）：没进选对手界面
    # 就补点一次，两次都不进才判定次数用尽。
    entered_select = False
    for attempt in range(1, 3):
        if not wait_and_click(tpl_jixutiaozhan, f"继续挑战({index})", 0.8, timeout=10):
            if attempt == 1:
                continue
            log(f"第 {index} 次没有找到「继续挑战」按钮，结束。")
            return False
        random_sleep()
        if find_center_silent(tpl_xuanzeduishou, 0.8, timeout=8.0) is not None:
            entered_select = True
            break
        # 防误补点：选择对手页的「挑战他」按钮已可见时，说明其实已进入（2026-11-08 实机：
        # 标题模板 3 秒内没等到就误判被吞、补点反而把界面点回去）
        if find_center_silent(tpl_tiaozhan, 0.8, timeout=0) is not None:
            entered_select = True
            break
        log(f"点击「继续挑战({index})」后未进入选择对手，补点一次。")
    if not entered_select:
        log(f"第 {index} 场未能进入选择对手界面，结束。")
        return False

    if not _select_opponent_and_lineup():
        return False
    random_sleep()

    # 战斗中有「跳过」按钮（实测点它直接出结算）；结束时可能停在失败页，
    # 也可能直接回到挑战界面。三种信号谁先出现就按谁走。
    outcome = _wait_for_battle_outcome()
    if outcome is None:
        log("战斗结束信号未出现，结束。")
        return False
    outcome_tpl, outcome_pos = outcome
    if outcome_tpl == MAIN_INTERFACE_SIGNAL:
        # 战斗结束被直接带回主界面：这一场已经打完，清掉可能的残留弹窗即可
        dismiss_popup_away_from()
        return True
    if outcome_tpl == tpl_tiaoguo:
        click_position(outcome_pos, wait=1.2, twice=False)
        outcome = _settle_after_skip(outcome_pos)
        if outcome is None:
            return False
        outcome_tpl, outcome_pos = outcome
        if outcome_tpl == MAIN_INTERFACE_SIGNAL:
            dismiss_popup_away_from()
            return True

    if outcome_tpl in (tpl_fail, tpl_shengli, tpl_jiesuan):
        # 失败页 / 胜利结算页都靠点空白关闭。失败页的「点击空白处关闭」提示模板在这里
        # 只有 0.41 分（实测），通用关弹窗无效；命中结算页底部提示时直接点它，
        # 否则点面板外的左上方空白——该点位在失败页与「每日结算」页都避开所有按钮。
        x0, y0, _w, _h = game_client_region()
        blank_pos = (x0 + SETTLEMENT_DISMISS_POS[0], y0 + SETTLEMENT_DISMISS_POS[1])
        dismiss_pos = outcome_pos if outcome_tpl == tpl_jiesuan else blank_pos
        click_position(dismiss_pos, wait=1.5, twice=False)
        if not _wait_panel(15.0):
            # 首次点击可能被吞（2026-11-08 实跑：失败页关不掉导致第 2 场后整轮提前结束、
            # 挑战次数有残留）：补点一次空白，仍不行再走「回到挑战主页」兜底。
            click_position(blank_pos, wait=1.5, twice=False)
            if not _wait_panel(10.0):
                if at_main_interface():
                    # 胜利结算关掉后直接被带回主界面：本场已经打完，下一场会重新进场。
                    log("关闭结算页后已回到主界面，本场按完成处理。")
                    return True
                if not _back_to_challenge_view():
                    log("关闭结算页后未回到挑战界面，结束。")
                    return False
    else:
        # 已经回到挑战界面（继续挑战可见）：清掉可能残留的奖励/段位变化弹窗
        dismiss_popup_away_from()
    return True


def flow_dianfeng(challenge_count=DEFAULT_CHALLENGE_COUNT):
    """巅峰竞技场主流程。返回 True=正常进入并执行（含休赛期跳过），False=没进入。"""
    log("开始执行巅峰竞技场...")
    recover_to_main_interface()
    if not _enter_dianfeng():
        # 2026-11-09 实机：巅峰竞技场进入休赛期后点卡片只回到家园、看不到「继续挑战」，
        # 旧实现记任务失败。拿不到挑战按钮说明当日无赛程（休赛期/未开赛），按跳过处理。
        log("巅峰竞技场入口不可用（休赛期或未开赛），本日跳过")
        recover_to_main_interface()
        return True

    times = max(1, min(int(challenge_count), MAX_CHALLENGE_COUNT))
    done = 0
    for index in range(1, times + 1):
        # 上一场若被游戏直接带回主界面，这里重新进竞技场再打下一场
        if index > 1 and at_main_interface() and not _enter_dianfeng():
            log("重新进入巅峰竞技场失败，结束。")
            break
        if not _fight_once(index):
            # 单场失败不等于次数用尽（2026-11-08：第 2 场失败页卡住导致第 3 场没打）：
            # 先回到挑战主页，「继续挑战」仍在就继续下一场；按钮消失才是真的打完。
            _back_to_challenge_view()
            if find_center_silent(tpl_jixutiaozhan, 0.8, timeout=3.0):
                log(f"第 {index} 场未完成，但「继续挑战」仍在，继续下一场。")
                continue
            break
        done += 1
    log(f"巅峰竞技场：完成 {done} 场（上限 {times} 次）。")

    wait_and_click(tpl_exitck, "exitck(巅峰竞技场)", 0.8, timeout=3.0)
    recover_to_main_interface()
    check_and_handle_libao()
    # 2026-11-13 实机：完成 0 场（战斗信号 180 秒没出现）旧实现照样 return True，
    # 日志打出「✔ 245.8s」，用户根本看不出这一项其实什么都没干。休赛期在上面已
    # 显式按跳过返回 True；走到这里却一场没打成，必须如实判失败。
    if done == 0:
        log("巅峰竞技场：本轮未完成任何一场，按失败返回。")
    return done > 0
