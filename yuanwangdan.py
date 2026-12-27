# D:\workspace\afk-journey-merlin-auto\yuanwangdan.py
"""家园愿望单（Homestead 订单）自动交付流程模块。

流程（在家园主界面执行）：
1. 点击左侧「愿望单」入口(yuanwangdan)进入愿望单界面；
2. 循环「一键选择」(yijianxuanze) → 「交付」(xinyuandanjiaofu) → 关闭「完成愿望单」结算
   (xinyuandanwancheng)，逐单交付，直到资源不足；
3. 资源不足时游戏弹出「当前资源不足，可从以下途径获取」(xinyuandanbuzu)，
   点击首条途径的箭头(tujingjiantou)即自动寻路到对应生产建筑（厨房 / 锻造工坊 / 炼金工坊）；
4. 自动寻路只把角色送到建筑旁：再点角色脚下的交互提示（F）打开生产界面，
   检测到「愿望单需求」标签后直接等制作按钮，不再点产品卡片（该点击会误开制作配方）；
5. 把数量档点到「x10」（x1 → x5 → x10，进建筑固定是 x1，故固定点两下，QTY_CLICK_TIMES=2）
   后点「开始烹饪/开始锻造」
   制作 10 份，完成后逐层返回家园、重新进入愿望单继续交付；
6. 交付批数达到上限、制作次数达到上限、连续多轮界面无变化或界面无法识别时结束，并回主界面。

入口 main() 由 GUI「家园愿望单」脚本调用（每天一次，是否执行由用户在列表勾选）。

设计要点：
- 状态判定全部基于模板匹配（项目无 OCR 依赖），判定顺序为 领奖 > 不足弹框 > 已选待交付 >
  待选择 > 结算。前四态都靠「认得出具体控件」的强判据；结算放最后，因为它还依赖
  「有『点击空白处关闭』提示且其余四态都已排除」的兜底分支——结算标题带流光动画，
  实测同一模板连续帧匹配分在 0.82–0.95 抖动，单靠标题会在 0.8 阈值上随机漏判。
  弹窗压住面板时面板按钮只会匹配到 0.43–0.50（实测），不会与结算抢判。
- 「一键选择」只填入需求槽并把按钮变为橙色「交付」，必须再点一次才真正提交——这是本流程
  与「一次点击即完成」的差异点，只点一次会停在已选择状态空转。
- 进度奖励只在「进度可能刚变」时试领（开局 + 每次交付后），不是每轮都试：礼盒常亮但无
  可领档位时，每轮白点一次既拖慢流程、又会把额度提前耗光导致后面真解锁的档位领不到。
- 所有点击坐标均由模板匹配得到（find_center_silent 返回全屏坐标），不用硬编码屏幕坐标：
  结算 / 领奖弹窗直接用「点击空白处关闭」提示定位关闭点，返回箭头用 fanhui 模板定位。
- 数量档位为 x1 → x5 → x10 循环，且进建筑时固定回到 x1，故直接点两下取 x10，不再用
  「最大档」模板反查——反查失败时会继续点，可能从 x10 又循环回 x1，越确认越偏。
  数量档是状态切换，必须单击；`click_position` 默认连点两次会多点一轮。
- 「开始」按钮随建筑不同：厨房 `kaishipengren`、锻造 `kaishiduanzao`，炼金模板
  `kaishilianjin` 为可选（未采集时跳过）。三种建筑共用同一套制作界面布局，
  数量按钮相对按钮中心的偏移一致。
- 制作原料不足时游戏同样弹「当前资源不足」提示，它会遮住「开始」按钮；必须先识别该弹窗
  并关闭退出，不能把「按钮消失」误判成制作已开始（否则会白等 10 分钟）。
- 多级原料（例如制作装备所需的元素精华）目前不递归自动制作：只处理愿望单缺料 → 对应建筑
  这一层，遇到二级缺料会记录日志并结束，避免在错误界面反复点击。
- 制作中「开始」按钮会被替换为进度指示，故以该按钮「消失→重新出现」作为完成信号；
  「消失」这一步是必须的判据，否则点击未生效时会因按钮一直在而被误判成制作完成。
- 模板与偏移量按 1600×900 客户区采集：本任务首批模板曾在 1302×1080 窗口下采集，而游戏 UI
  不随窗口等比缩放，换分辨率后整套模板与像素偏移全部失效（表现为「已点击愿望单入口 →
  未进入愿望单界面」）。改分辨率时这批模板需整体重采。
"""

import os
import time

from common import (
    at_main_interface,
    check_stop,
    click_and_confirm,
    click_position,
    find_center_silent,
    game_client_region,
    get_template_path,
    invalidate_screenshot_cache,
    log,
)
from flow_enter import flow_return_main

# 模板路径
tpl_entry = get_template_path("yuanwangdan.png")            # 家园左侧「愿望单」入口
tpl_one_key = get_template_path("yijianxuanze.png")         # 愿望单「一键选择」
tpl_deliver = get_template_path("xinyuandanjiaofu.png")     # 已选择后的橙色「交付」
tpl_result = get_template_path("xinyuandanwancheng.png")    # 「完成愿望单」结算
tpl_lack = get_template_path("xinyuandanbuzu.png")          # 「当前资源不足」弹框标题
tpl_path_arrow = get_template_path("tujingjiantou.png")     # 途径条目右侧箭头
tpl_cook = get_template_path("kaishipengren.png")           # 厨房「开始烹饪」
tpl_forge = get_template_path("kaishiduanzao.png")          # 锻造工坊「开始锻造」
tpl_alchemy = get_template_path("kaishilianjin.png")        # 炼金工坊「开始炼金」（可选，未采集时跳过）
tpl_wish_label = get_template_path("xinyuandanxuqiu.png")   # 生产选择页「愿望单需求」标签
tpl_back = get_template_path("fanhui.png")                  # 建筑内左下角返回箭头
tpl_exit = get_template_path("exit.png")                    # 通用返回箭头（公会大厅/玩法目录）
tpl_exitck = get_template_path("exitck.png")                # 通用退出按钮（部分界面）
tpl_label = get_template_path("xinyuandanbiaoti.png")       # 左上角「愿望单」标题标签（定位礼盒点击点）
tpl_gift = get_template_path("yuanwangdanjindu.png")        # 第一档礼盒（金色心形）本体
tpl_claim = get_template_path("huodejiangli.png")           # 领奖弹窗「获得奖励」标题
tpl_close_popup = get_template_path("dianjikongbaichuguanbi.png")

# 主界面右下角「家园」入口（2026-11-12 从实机截图裁取，同屏 0.99）。
# 之前没有这张模板，任务只能靠返回箭头「退回家园」，而主界面上根本没有回去的路。
tpl_jiayuan = get_template_path("jiayuanrukou.png")
# 星级进度条右端的「已完成」徽章：今日累计交付星星满 70/70 才会出现（2026-11-14 实机采集）
tpl_stars_full = get_template_path("xingjiyiman.png")

MATCH_THRESHOLD = 0.8
# 礼盒相对「愿望单」标题中心的偏移。2026-11-07 实机重新量得：
# 标题中心 (418,31)，进度礼盒中心 (486,56)，偏移为 (68,25)。
GIFT_CLICK_OFFSET = (68, 25)
GIFT_THRESHOLD = 0.85
# 单次任务最多交付 30 单：订单星数有波动（12-13 实跑 17 单即满 70 星；12-27 两次
# 跑满 20 单仍未满），20 单会在「星星未满」时提前收工、拿不到最高档；30 单留出余量。
MAX_ORDERS = 30           # 单次任务最多交付订单数，防止无限刷单
MAX_CRAFTS = 5            # 单次任务最多制作次数，防止资源误消耗失控
MAX_CLAIMS = 10           # 单次任务最多成功领奖次数（愿望单奖励档位逐级提升）
MAX_IDLE_ROUNDS = 8       # 同一状态连续无变化的最大轮数，超限即判定卡死

# 星级进度条（愿望单面板左上角，客户区相对坐标）与「已完成」徽章的判定参数。
# 实测：徽章在本面板 0.996~1.000，其它界面同一模板最高 0.75，故阈值取 0.85 并限定搜索范围，
# 避免在别的面板上误判成「今日已满」而提前收工。
STARS_CLIENT_REGION = (330, 10, 210, 90)
STARS_FULL_THRESHOLD = 0.85
SETTLE_DELAY = 2.0        # 界面切换后的稳定等待
DELIVER_DELAY = 3.0       # 交付后等待结算动画
CRAFT_ENTRY_TIMEOUT = 40  # 自动寻路到建筑并打开制作界面的等待上限
CRAFT_START_TIMEOUT = 10  # 点「开始烹饪」后等待按钮消失（确认这批真的开始）的上限
CRAFT_DONE_TIMEOUT = 600  # 一次批量制作的完成等待上限；x10 档一批 10 份实测已超过 180 秒
QTY_CLICK_TIMES = 2       # 数量档 x1 → x5 → x10 循环，进建筑固定是 x1，故点两下即 x10
QTY_BUTTON_OFFSET = (110, -10)   # 数量按钮相对「开始」按钮中心的偏移（1600×900 实测：烹饪 2896,859 / 数量 3006,849）
PATH_PROMPT_OFFSET_Y = 103       # 自动寻路后屏幕中心 → 建筑交互提示（F）的纵向偏移
# 三种生产建筑共用同一套制作界面布局，但「开始」按钮文字/图标不同；
# 炼金模板未采集时自动跳过，只匹配厨房/锻造。
START_TEMPLATES = tuple(
    path for path in (tpl_cook, tpl_forge, tpl_alchemy) if os.path.exists(path)
)

# 界面状态
STATE_CLAIM = "claim"        # 领奖弹窗「获得奖励」
STATE_RESULT = "result"      # 完成结算
STATE_LACK = "lack"          # 资源不足弹框
STATE_DELIVER = "deliver"    # 已填入需求，等待交付
STATE_ONE_KEY = "one_key"    # 待一键选择


def _find(template_path, timeout=0, threshold=MATCH_THRESHOLD):
    return find_center_silent(template_path, threshold, timeout=timeout)


def _click(pos, wait=SETTLE_DELAY):
    """点击并等待界面响应；连点两次的补偿见 common.click_position。

    仅用于幂等操作（按钮 / 弹窗空白 / 礼盒）；跳转类按钮（如愿望单入口）请用 _click_once。
    """
    return click_position(pos, wait, twice=True)


def _click_once(pos, wait=SETTLE_DELAY):
    """单次点击并等待界面响应；跳转类按钮专用，避免连点触发"进入后又退出"。"""
    return click_position(pos, wait, twice=False)


def _wait_gone(template_path, timeout):
    """在 timeout 秒内等待模板从画面上消失；消失返回 True，超时仍在返回 False。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        check_stop()
        if _find(template_path) is None:
            return True
        time.sleep(0.5)
    return _find(template_path) is None


def _close_by_blank_hint():
    """用「点击空白处关闭」提示本身定位并关闭结算 / 领奖弹窗。

    早先按「弹窗标题 + 固定偏移」推算关闭点，但结算标题带流光动画（实测匹配分在 0.82–0.95
    抖动）、偏移量又随窗口分辨率变化；改点提示文字更稳。该提示在屏幕底部居中，而愿望单面板的
    主按钮（一键选择 / 交付）在其上方 60 余像素，不会像结社战线「扫荡」那样与热区重合，
    所以这里可以直接点提示中心。
    """
    return _click(_find(tpl_close_popup), SETTLE_DELAY)


def _panel_state():
    """判定愿望单界面当前状态，返回 (状态, 锚点坐标)；无法识别返回 (None, None)。

    判定顺序：领奖 > 不足弹框 > 交付 > 一键选择 > 结算。前四者都是「认得出具体控件」的
    强判据；结算放最后，因为它除了标题还靠「点击空白处关闭」提示兜底——结算标题带流光
    动画，实测同一模板连续帧匹配分在 0.82–0.95 抖动，单靠标题会在 0.8 阈值上随机漏判。
    弹窗盖住面板时面板按钮会被压暗到 0.43–0.50（实测），不会与结算抢判。
    """
    pos = _find(tpl_claim)
    if pos is not None:
        return STATE_CLAIM, pos
    pos = _find(tpl_lack)
    if pos is not None:
        return STATE_LACK, pos
    pos = _find(tpl_deliver)
    if pos is not None:
        return STATE_DELIVER, pos
    pos = _find(tpl_one_key)
    if pos is not None:
        return STATE_ONE_KEY, pos
    if _find(tpl_result) is not None or _find(tpl_close_popup) is not None:
        # 结算 / 领奖之外的弹窗都会留下「点击空白处关闭」提示；上面几态都已排除，
        # 剩下的带提示弹窗按结算处理（关闭后重新判定），锚点无意义故返回 None
        return STATE_RESULT, None
    return None, None


def _daily_stars_done():
    """今日累计交付星星是否已满（面板显示 70/70、进度条右端出现完成徽章）。

    2026-11-14 实机：每日奖励是「交付订单累计星数」的阶梯（5 / 20 / 40 / 70 颗星），
    满 70 之后订单板仍会源源不断刷出新订单，但**不再推进任何每日进度**，继续交付只是
    拿每单的基础奖励却照旧消耗材料。所以「星级已满」才是这个任务真正的完成线。

    判据刻意做窄：模板 + 客户区固定小区域 + 0.85 阈值（实机 0.996~1.000，其它界面 ≤0.75）。
    检测不到一律当作「没满」，行为与加这条判据之前完全一致——漏判只会多打几单，
    不会提前收工。
    """
    return find_center_silent(
        tpl_stars_full, STARS_FULL_THRESHOLD, client_region=STARS_CLIENT_REGION) is not None


def _claim_reward(label_pos):
    """尝试点礼盒领取心愿单进度奖励：点礼盒 → 关闭「获得奖励」弹窗，返回是否实际领取。

    先按礼盒模板直接命中（第一档金色心形，实测可领 1.000 / 已领 0.693）；
    其它档位（如青色宝石）外观不同、模板跨不了档，退回「标题锚点 + 偏移」。
    已领取状态下点击无副作用（无弹窗），故可以安全重试，以弹出「获得奖励」为准。
    """
    gift_pos = _find(tpl_gift, threshold=GIFT_THRESHOLD)
    if gift_pos is None:
        gift_pos = (label_pos[0] + GIFT_CLICK_OFFSET[0], label_pos[1] + GIFT_CLICK_OFFSET[1])
    # 礼盒是弹窗类按钮，必须单击：click_position(twice=True) 会在弹窗刚出现时再点一次，
    # 把「获得奖励」当场关掉，导致永远检测不到领奖（2026-11-07 实机踩过：奖励已发但判未领）。
    # 2026-11-08 实跑：无可领奖励时 3 次尝试白等 15 秒，减为 2 次（首次可能被吞、第二次生效）。
    claim_pos = None
    for attempt in range(1, 3):
        _click_once(gift_pos, 0.6)
        claim_pos = _find(tpl_claim, timeout=4.0)
        if claim_pos is not None:
            break
        log(f"【家园愿望单】第 {attempt} 次点进度礼盒未弹奖励")
    if claim_pos is None:
        log("【家园愿望单】未检测到获得奖励弹窗，进度礼盒可能已领取或未达上限")
        return False
    log("【家园愿望单】愿望单进度奖励已领取")
    _close_by_blank_hint()
    return True


def _enter_homestead():
    """从主界面点右下角「家园」入口，把游戏带进家园视图。

    2026-11-12 实机定位到的根因：愿望单入口只存在于**家园视图左侧**，而任务排在列表
    末尾，上一步（循环推图 / 幻灵推图）收尾时会把游戏停回主界面。主界面既没有愿望单
    立牌、也没有通往家园的返回箭头——`_ensure_panel` 只会点返回箭头，于是每天都以
    「3 轮 15 秒找不到入口」收场（11-11、11-12 都是这个形态）。

    实测判据（同一秒钟、同一坐标）：愿望单模板 0.54 → 点「家园」后 0.99；家园入口
    模板本身 0.99 → 0.69。用 `click_and_confirm` 而不是裸点击：主界面这一次点击很容易
    被窗口激活吞掉，没进去就会一路错下去。
    """
    return click_and_confirm(
        tpl_jiayuan, "家园入口",
        lambda: _find(tpl_entry, timeout=1) is not None,
        # 2026-11-17 实机：上一任务切回主界面后，家园图标约需 3~5 秒才渲染稳定，
        # 原 find_timeout=2.0 首轮就判「没找到」，但失败现场 15 秒后图标分数 0.99。
        find_timeout=6.0,
        confirm_timeout=8.0,
    )


def _ensure_panel():
    """确保处于愿望单界面：已在则直接返回，否则点击家园左侧入口进入。

    上次运行中断可能停在「完成愿望单」结算界面，此时先关闭结算再判定，
    避免把结算界面误判成「不在愿望单界面」而重新点入口。
    """
    if _find(tpl_result) is not None or _find(tpl_close_popup) is not None:
        _close_by_blank_hint()

    if _find(tpl_one_key) or _find(tpl_deliver):
        log("【家园愿望单】已在愿望单界面")
        return True

    # 愿望单入口只在家园视图出现：公会大厅/玩法目录等界面底部同样有「玩法目录」按钮，
    # 上一步任务可能把游戏停在那里。先试一次「点家园入口进家园」——这是主界面唯一的
    # 正路（主界面没有返回箭头可点）；进去之后再走下面的多轮搜索兜底。
    # 2026-11-17 实机：上一任务（推图）刚把界面切回主界面，首轮 2 秒 find_timeout 太短，
    # 家园图标当时还没渲染出来（失败现场 15 秒后图标分数 0.99）。故延长首轮等待，
    # 并在多轮循环里每轮都重试家园入口，不再只在开头点一次就放弃。
    if _find(tpl_entry) is None and _enter_homestead():
        log("【家园愿望单】已从主界面点「家园」入口进入家园视图")

    # 找不到入口时先逐层返回家园再重试；停留主界面则重试点家园入口。
    # 2026-11-12 实机：入口是**场景内的立牌**，镜头位置变了就整块落在画面之外（实测
    # 模板最高分只有 0.57）；旧实现找不到返回箭头时只搜 5 秒就放弃，一次就记任务失败。
    # 现在无论有没有返回箭头都搜满 3 轮（≈15 秒），并且把「当时是不是在主界面」写进日志，
    # 便于区分「不在家园」和「在家园但镜头没带到入口」。
    entry_pos = None
    back_templates = (tpl_back, tpl_exit, tpl_exitck)
    for attempt in range(1, 4):
        deadline = time.time() + 5
        while time.time() < deadline:
            entry_pos = _find(tpl_entry)
            if entry_pos is not None:
                break
            time.sleep(0.5)
        if entry_pos is not None:
            break
        back_pos = None
        for template_path in back_templates:
            back_pos = _find(template_path)
            if back_pos is not None:
                break
        if back_pos is not None:
            log("【家园愿望单】当前不在家园视图，点击返回箭头后重试")
            _click_once(back_pos, SETTLE_DELAY)
            continue
        if at_main_interface() and _enter_homestead():
            log(f"【家园愿望单】第 {attempt}/3 轮在主界面，重试点「家园」入口")
            # 2026-12-18 实机：进了家园视图却直接 continue，等循环跑完（最后一轮时就是
            # 当场结束）仍然 entry_pos=None，落成「3 轮都没找到入口」判任务失败——
            # 日志里「重试点家园入口」与「任务终止」打在同一秒。这里立刻再找一次入口。
            entry_pos = _find(tpl_entry)
            if entry_pos is not None:
                break
            continue
        is_main = at_main_interface()
        log(f"【家园愿望单】第 {attempt}/3 轮未找到入口（"
            f"{'在主界面，镜头可能没带到愿望单立牌' if is_main else '界面未知'}）")
        if not is_main:
            # 2026-12-01 实机：上一任务（推图）把界面留在挂机关卡/玩法目录等子页，
            # 那里既没有愿望单入口，返回箭头也常常认不出（模板不匹配该页样式），
            # 旧实现只睡 1 秒再试，3 轮必然全空。交通用恢复退出，下一轮再从主界面
            # 点「家园」入口；愿望单面板开着时入口可见，不会走到这里。
            flow_return_main()
        time.sleep(1.0)
    if entry_pos is None:
        log("【家园愿望单】3 轮仍未找到愿望单入口，任务终止")
        return False
    _click_once(entry_pos, SETTLE_DELAY)
    log("【家园愿望单】已点击愿望单入口")
    # 首次点击可能被系统吞掉（窗口未激活），重试一次；不连点两次：入口是跳转类按钮，
    # 连点会"进入愿望单后再退出"。
    if _find(tpl_one_key, timeout=5) is None and _find(tpl_deliver, timeout=2) is None:
        _click_once(entry_pos, SETTLE_DELAY)
    if _find(tpl_one_key, timeout=10) or _find(tpl_deliver, timeout=3):
        return True
    log("【家园愿望单】未进入愿望单界面，任务终止")
    return False


def _back_to_homestead():
    """从生产建筑逐层返回家园主界面（愿望单入口重新可见）。

    生产界面分两层：产品制作界面 → 产品选择列表 → 家园，故最多连点 3 次返回箭头。
    """
    for _ in range(3):
        if _find(tpl_entry):
            return True
        back_pos = _find(tpl_back)
        if back_pos is None:
            break
        # 返回箭头是逐层跳转：连点会一次退两层，可能直接退出家园
        _click_once(back_pos, SETTLE_DELAY)
    if _find(tpl_entry, timeout=5):
        return True
    log("【家园愿望单】返回家园失败，尝试兜底回主界面")
    flow_return_main()
    return _find(tpl_entry, timeout=5) is not None


def _find_start_button(timeout=0):
    """等待并返回 (启动按钮模板, 坐标)，兼容厨房/锻造/炼金三种建筑。"""
    deadline = time.time() + timeout
    while True:
        for template_path in START_TEMPLATES:
            pos = _find(template_path)
            if pos is not None:
                return template_path, pos
        if time.time() >= deadline:
            return None, None
        time.sleep(0.5)


def _craft_from_lack():
    """资源不足弹框 → 自动寻路 → 批量制作 10 份 → 返回并重进愿望单。

    返回 True 表示制作与返回流程已走完（库存是否补足由主循环重新判定）。
    """
    arrow_pos = _find(tpl_path_arrow)
    if arrow_pos is None:
        log("【家园愿望单】未找到「制作获取」途径入口，无法自动制作")
        return False
    log("【家园愿望单】资源不足，点击途径入口自动寻路至生产建筑")
    _click_once(arrow_pos, 1.0)

    # 自动寻路只把角色送到建筑旁，不会自动打开制作界面：还需点击角色脚下的交互提示（F）。
    # 打开生产界面后直接选次数并开始制作，不再点「愿望单需求」产品卡片——那次点击会
    # 打开制作配方，而愿望单补货并不需要。
    region = game_client_region()
    prompt_pos = None
    if region:
        prompt_pos = (region[0] + region[2] // 2,
                      region[1] + region[3] // 2 + PATH_PROMPT_OFFSET_Y)
    start_template = None
    cook_pos = None
    prompt_clicks = 0
    wish_label_logged = False
    next_prompt_at = time.time() + 4.0   # 先给寻路留出时间，避免过早点击空地
    deadline = time.time() + CRAFT_ENTRY_TIMEOUT
    while time.time() < deadline:
        check_stop()
        start_template, cook_pos = _find_start_button()
        if cook_pos is not None:
            break
        # 0.85 是等待秒数（_find 的第二个位置参数是 timeout，写成裸值容易被误读成阈值）
        label_pos = _find(tpl_wish_label, timeout=0.85)
        if label_pos is not None:
            # 该标签只用来确认已进入生产界面；点产品卡片会打开制作配方，补货不需要
            if not wish_label_logged:
                log("【家园愿望单】已进入生产选择界面，直接等待制作按钮（不再点产品卡片）")
                wish_label_logged = True
            # 标签还在说明制作按钮尚未渲染出来；必须留出轮询间隔，
            # 否则会在这个分支里空转刷满 CPU。
            time.sleep(0.3)
            continue
        # 只有家园视图还可见时才点交互提示：进入生产界面后同一坐标会落在产品卡片上，
        # 实测会打开「制造工艺」配方页且无返回入口，把后续所有任务卡死。
        if (_find(tpl_entry) is not None and prompt_pos is not None
                and prompt_clicks < 3 and time.time() >= next_prompt_at):
            # 交互提示是打开界面的跳转入口，连点会落到刚打开的界面里误触
            _click_once(prompt_pos, 1.5)
            prompt_clicks += 1
            next_prompt_at = time.time() + 5.0
        time.sleep(0.3)
    if cook_pos is None:
        log("【家园愿望单】未进入生产界面（可能被弹窗遮挡、寻路中断或缺少该建筑模板）")
        return False
    log(f"【家园愿望单】已进入生产界面（{os.path.basename(start_template)}），切换批量档位")

    qty_pos = (cook_pos[0] + QTY_BUTTON_OFFSET[0], cook_pos[1] + QTY_BUTTON_OFFSET[1])
    # 数量档是 x1 → x5 → x10 循环，且进建筑时固定回到 x1，所以「点满两下」就确定是 x10。
    # 原先靠 zhizuox10 模板确认档位，但该模板只匹配得到 x1 之外的外观时会反复重点，
    # 反而可能从 x10 再循环回 x1；改成固定次数、不依赖档位识别。
    for _ in range(QTY_CLICK_TIMES):
        # 数量档是状态切换，必须单点：连点会多点一轮（x10 又循环回 x1/x5）
        click_position(qty_pos, 1.0, twice=False)
        invalidate_screenshot_cache()

    log("【家园愿望单】开始批量制作")
    # 开始制作是一次性动作，连点可能重复消耗资源
    _click_once(cook_pos, 1.0)
    # 制作原料不足时游戏会弹出「当前资源不足」提示；它同样会遮住「开始」按钮，
    # 不能把「按钮消失」误判成制作已开始（否则会白等 CRAFT_DONE_TIMEOUT 十分钟）。
    lack_pos = _find(tpl_lack, timeout=3)
    if lack_pos is not None:
        log("【家园愿望单】制作所需原料不足，无法自动补货（请先手动补充原料），关闭提示")
        # 「当前资源不足」标题中心 → 弹窗底部 X 关闭按钮（1600×900 实测偏移）
        _click_once((lack_pos[0], lack_pos[1] + 272), SETTLE_DELAY)
        return False
    # 制作中「开始」按钮会被进度指示替换。必须先确认它真的「消失」了——那才说明这批已开始；
    # 少了这一步，点击没生效时会因为按钮一直在而被下面的「重新出现」立刻判成制作完成，白跑一轮。
    if not _wait_gone(start_template, CRAFT_START_TIMEOUT):
        log("【家园愿望单】点「开始」按钮后按钮未消失，制作未开始，停止制作流程")
        return False
    if _find(start_template, timeout=CRAFT_DONE_TIMEOUT) is None:
        log("【家园愿望单】制作完成等待超时，停止制作流程")
        return False
    log("【家园愿望单】批量制作完成")

    if not _back_to_homestead():
        log("【家园愿望单】未能回到家园，停止制作流程")
        return False
    return _ensure_panel()


def main():
    """执行家园愿望单自动交付（含缺口自动制作）。

    返回 True 表示「今天的愿望单已完成」：交付过至少一单，或开局就发现今日星星已满
    （满 70 颗星后订单板还会刷单，但不再推进任何每日进度，继续交付只是白耗材料）。
    """
    log("【家园愿望单】开始执行...")

    if not _ensure_panel():
        flow_return_main()
        return False

    delivered = 0
    crafts = 0
    claims = 0
    claim_due = True          # 进度只在交付后才会涨，故只在开局与每次交付后试领一次
    idle_rounds = 0
    last_state = None
    stars_full = False

    while delivered < MAX_ORDERS:
        check_stop()

        # 试领进度奖励：点礼盒，弹出「获得奖励」才算领取（已领取状态下点击无副作用）。
        # 只在「进度可能刚变」时试，而不是每轮都试——礼盒常亮但无可领档位时，每轮白点一次
        # 既拖慢流程，也会把按「尝试次数」计的额度提前耗光，导致后面真解锁的档位领不到。
        if claim_due and claims < MAX_CLAIMS:
            label_pos = _find(tpl_label)
            if label_pos is not None:
                # 只有真正尝试过才消耗本次机会：交付后的下一轮，结算弹窗常把左上角标题
                # 压暗到 0.43~0.50（实测），此时若把 claim_due 置 False，这一单点亮的
                # 档位就再也领不到，直到下一单的弹窗时序恰好对得上（12-27 日志：20 单
                # 交付、0 次领取）。标题不可见时保留 claim_due，等结算关掉后再试。
                claim_due = False
                if _claim_reward(label_pos):
                    claims += 1
                    idle_rounds = 0
                    last_state = None
                    continue

        # 今日星星已满 70/70：这才是真·完成线，继续交付只烧材料不涨进度。
        # 放在试领之后，保证「最后一档奖励刚点亮」时至少先领一次再收工。
        if _daily_stars_done():
            log("【家园愿望单】今日累计交付星星已满（面板显示 70/70），愿望单已完成")
            stars_full = True
            break

        state, anchor = _panel_state()

        if state == last_state:
            idle_rounds += 1
            if idle_rounds >= MAX_IDLE_ROUNDS:
                log(f"【家园愿望单】界面连续 {MAX_IDLE_ROUNDS} 轮无变化（{state}），判定卡死并结束")
                break
        else:
            idle_rounds = 0
            last_state = state

        if state == STATE_CLAIM:
            _close_by_blank_hint()
            continue

        if state == STATE_RESULT:
            # 结算界面：点空白处关闭，回到愿望单或下一个订单
            _close_by_blank_hint()
            continue

        if state == STATE_ONE_KEY:
            # 必须用单击：缺料时点「一键选择」会弹出「当前资源不足」弹框，而 _click 的
            # 连点补偿第二下正好落在该弹框上把它关掉，于是状态机永远只看到 one_key，
            # 既进不了补货分支也判不出「这单做不了」，最后白耗 8 轮空转退出（实测踩过）。
            # 单击后重新判定状态：出现「交付」= 填入成功；出现「不足弹框」= 走补货；
            # 仍是 one_key 则说明首次点击被窗口激活吞掉，重试。
            for _ in range(3):
                _click_once(anchor, SETTLE_DELAY)
                next_state, next_anchor = _panel_state()
                if next_state == STATE_ONE_KEY:
                    anchor = next_anchor or anchor
                    continue
                break
            continue

        if state == STATE_DELIVER:
            _click(anchor, DELIVER_DELAY)
            delivered += 1
            claim_due = True   # 交付会让进度条前进，可能点亮下一档礼盒
            log(f"【家园愿望单】第 {delivered} 单已交付")
            continue

        if state == STATE_LACK:
            if crafts >= MAX_CRAFTS:
                log(f"【家园愿望单】已达单次制作上限 {MAX_CRAFTS} 次，本次停止补货")
                break
            crafts += 1
            log(f"【家园愿望单】库存不足，开始第 {crafts} 次自动制作")
            if not _craft_from_lack():
                break
            idle_rounds = 0
            last_state = None
            continue

        # 既非结算/不足，也无可操作按钮：可能是界面动画、加载中，或游戏窗口被其它窗口遮挡
        # （带「点击空白处关闭」提示的弹窗已在 _panel_state 里归入 STATE_RESULT，不会走到这里）
        if idle_rounds < MAX_IDLE_ROUNDS:
            # 游戏窗口被切走时会短暂取不到画面，等待后再试；连续多轮仍无画面才放弃
            log("【家园愿望单】暂未识别到界面，等待重试")
            time.sleep(1.0)
            continue
        log("【家园愿望单】未能识别当前界面，结束本次任务")
        break

    log(f"【家园愿望单】结束：本次交付 {delivered} 单，自动制作 {crafts} 次，"
        f"领取奖励 {claims} 次，今日星星{'已满' if stars_full else '未满'}")

    # 最后一单交付后循环条件即失效，此时结算界面仍然覆盖在愿望单上，需单独关闭，
    # 否则后续任务的「回主界面」流程会被结算界面挡住（退出模板均不匹配该界面）。
    for _ in range(3):
        if _find(tpl_result) is None and _find(tpl_close_popup) is None:
            break
        _close_by_blank_hint()

    # 最后一单点亮的档位可能正好赶上结算弹窗遮挡：claim_due 仍为 True 说明那次试领
    # 一次都没真正执行过，结算关掉后礼盒恢复可点，这里补领一次再收工。
    if claim_due and claims < MAX_CLAIMS:
        label_pos = _find(tpl_label, timeout=2)
        if label_pos is not None and _claim_reward(label_pos):
            claims += 1

    # 收尾：家园视图下「玩法目录」按钮可能认不出（2026-11-12 实测 0.5；2026-11-30
    # 的家园全景是 0.887——不同镜头差异很大），旧版 recover 在这里会空转十余秒。
    # 现在 recover 已能用右下角「世界」按钮识别家园并切回世界地图；愿望单入口仍可见
    # 说明就停在家园镜头里，不必在这里白点一轮，交给调度层在下一任务开始前统一回主界面。
    if _find(tpl_entry) is None:
        flow_return_main()
    # 开局就满星也记成功：今天的愿望单确实不需要再交付了，不是失败
    return delivered > 0 or stars_full


if __name__ == "__main__":
    main()
