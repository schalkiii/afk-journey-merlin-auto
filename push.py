"""主线推图流程。

覆盖模式入口与落地校验、阵容识别、连续失败上限、赛季首通奖励领取、
结果页 `repeat(e)` 补点；入口 `main()`。依赖 `common` / `warehouse` / `formation`，
`flow_push`（幻灵推图）通过薄封装分发到本模块。
"""

import os
import time

import cv2

from common import (
    click_position,
    dismiss_popup_away_from,
    find_center_silent,
    game_client_region,
    get_template_path,
    get_work_path,
    open_wanfamulu,
    screenshot_bgr,
    wait_and_click,
)
from common import (
    is_lineup_acceptable as _is_lineup_acceptable_impl,
)
from warehouse import (
    ALL_HERO_NAMES,
    WAREHOUSE_TXT_PATH,
    _match_best_hero,
    init_templates_from_dir,
)

# === 模板路径，对应你的文件名 ===
tpl_advance       = get_template_path("guajiguanqia.png")
tpl_wanfamulu     = get_template_path("wanfamulu.png")
tpl_tiaozhan      = get_template_path("tiaozhan.png")
tpl_huanlingcha   = get_template_path("huanlingcha.png")
tpl_autocha       = get_template_path("autocha.png")
tpl_fail          = get_template_path("fail.png")
tpl_repeat        = get_template_path("repeat.png")
tpl_lineup        = get_template_path("lineup.png")
tpl_artificial    = get_template_path("artificial.png")
tpl_right         = get_template_path("right.png")
tpl_oneclick      = get_template_path("oneclick.png")
tpl_exit          = get_template_path("exit.png")
tpl_end           = get_template_path("end.png")
tpl_not_owned     = get_template_path("not owned.png")
tpl_quxiao        = get_template_path("quxiao.png")

tpl_tiaozhanonly  = get_template_path("tiaozhanonly.png")

tpl_zidongtiaozhanzhong  = get_template_path("zidongtiaozhanzhong.png")

tpl_guajijixian   = get_template_path("guajijixian.png")
tpl_querengoumaimenpiao = get_template_path("querengoumaimenpiao.png")

tpl_huidaoguaji   = get_template_path("huidaoguaji.png")
tpl_tuichulibao   = get_template_path("tuichulibao.png")

# 推图入口界面右上角「赛季阶段排名 → 首通奖励」领取链路
tpl_rank_title    = get_template_path("saijijieduanpaiming.png")
tpl_first_clear   = get_template_path("shoutongjiangli.png")
tpl_claim_all     = get_template_path("yijianlingqu.png")
tpl_reward_popup  = get_template_path("huodejiangli.png")
tpl_exitck        = get_template_path("exitck.png")

# 推图模式配置：不同模式使用不同的入口模板
MODE_CONFIG = {
    "huanling": {
        "entry_templates": ["huanlingcha.png"],
    },
    "normal": {
        "entry_templates": ["tiaozhan.png", "tiaozhanonly.png"],
    },
}

# 推图页面（挂机关卡页）的锚点：挑战 / 仅挑战 / 幻灵挑战任一可见即视为已进入。
# 进模式、以及「退回玩法目录后重进」都用这一组判据，避免各写一份。
PUSH_PAGE_ANCHORS = [
    (tpl_tiaozhan, 0.8), (tpl_tiaozhanonly, 0.8), (tpl_huanlingcha, 0.8),
]

# 一场战斗最长等待多久（秒）
MAX_BATTLE_TIME = 180

# ===== 阵容练度匹配相关配置 =====

# 视为"低/高/未拥有"的数值，用于比较"仓库练度 >= 阵容要求练度"
LEVEL_SCORE = {
    "未拥有": 0,
    "低": 1,
    "高": 2,
}

# 特殊标注角色：这些角色只要"拥有即可"（高/低都行），但不能是"未拥有"
# 直接填 warehouse_heroes.txt 里的名字（例如 "nvyao"）
SPECIAL_HERO_SET = {
    # 示例：在这里填你想放宽要求的角色
    # "nvyao",
    "meimo",
    "kululu",
    "shizi",
}

# 阵容界面 5 个头像的大致布局（相对于"一键采用"按钮）
# 你后续可以根据调试截图微调这些参数
LINEUP_CARD_WIDTH = 47
LINEUP_CARD_HEIGHT = 63
LINEUP_COL_GAP = 0

# 以一键采用按钮中心为参考点：
#   - X 起点 = btn_x - LINEUP_FIRST_OFFSET_X
#   - Y 起点 = btn_y - LINEUP_FIRST_OFFSET_Y
# （也就是头像区域大概在按钮上方一块区域）
LINEUP_FIRST_OFFSET_X = 200
LINEUP_FIRST_OFFSET_Y = 200

# 调试用整体偏移（像素）：正数表示向右/向下移动
# 参考：如果你想"向下 1 个框高"，就填 LINEUP_CARD_HEIGHT；"向右 1.3 个框宽"，就填 round(1.3 * LINEUP_CARD_WIDTH)
LINEUP_SHIFT_X_PX = round(1.6 * LINEUP_CARD_WIDTH)
LINEUP_SHIFT_Y_PX = round(0.75 * LINEUP_CARD_HEIGHT)

# 第二套布局：整体在 X 方向再额外平移的比例/像素
# 默认向左平移半个头像宽度，你可以调下面这两个变量：
LINEUP_SECOND_LAYOUT_SHIFT_X_FACTOR = -0.5
LINEUP_SECOND_LAYOUT_SHIFT_X_PX = round(LINEUP_SECOND_LAYOUT_SHIFT_X_FACTOR * LINEUP_CARD_WIDTH)

# 阵容界面头像明显比仓库里小，为了匹配稳定，
# 这里专门为阵容识别准备一套"更偏向缩小"的多尺度列表。
# 注意：这些只是模板缩放比例，不会改动截图本身。
LINEUP_TEMPLATE_SCALES = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]

# 头像识别：多尺度模板匹配（解决不同分辨率/缩放导致头像大小不一致）
# - 你可以直接改这里的缩放范围与步进
LINEUP_HERO_TEMPLATE_SCALE_MIN = 0.40
LINEUP_HERO_TEMPLATE_SCALE_MAX = 0.80
LINEUP_HERO_TEMPLATE_SCALE_STEP = 0.05

# 英雄头像匹配阈值
LINEUP_HERO_MATCH_THRESHOLD = 0.6


# 调试截图输出目录
DEBUG_DIR = get_work_path("debug")

# Debug模式开关：True=开启调试功能（保存截图、打印调试信息），False=关闭调试功能
DEBUG_MODE = False

# 控制是否输出等待超时信息
PRINT_WAIT_TIMEOUT = False

# 阵容界面花边检测：只取头像框顶部多少比例作为检测条带
LINEUP_BORDER_TOP_RATIO = 0.08


def has_fancy_border_lineup(
    card_roi,
    top_ratio: float = LINEUP_BORDER_TOP_RATIO,
):
    """
    阵容界面专用的花边检测逻辑：
    - 只看卡片最上方 top_ratio（默认 10%）高度区域；
    - 对该条带做 Canny 边缘检测并统计边缘像素数；
    - 返回值 = 0: 没有花边；
    - 返回值 > 0: 有花边（边缘像素数）。

    返回 edge_count：
    - edge_count == 0: 没有花边
    - edge_count > 0: 有花边
    """
    if card_roi is None:
        return 0

    h, w = card_roi.shape[:2]
    if h <= 0 or w <= 0:
        return 0

    gray = cv2.cvtColor(card_roi, cv2.COLOR_BGR2GRAY)
    top_h = max(1, int(h * top_ratio))
    top_band = gray[0:top_h, :]

    edges = cv2.Canny(top_band, 50, 150)
    edge_count = int((edges > 0).sum())

    return edge_count


def _recognize_hero(card_roi):
    """
    识别卡片中的英雄 ID（阵容识别入口）。
    使用整卡区域匹配（与仓库扫描的上半 60% 裁切不同），并采用阵容专属的
    LINEUP_HERO_TEMPLATE_SCALE_* 尺度范围与 0.75 默认阈值（gubian/dashu/luka 0.8）。
    匹配循环统一委托 warehouse._match_best_hero，避免与仓库实现分叉。
    """
    if card_roi is None:
        return None

    h, w = card_roi.shape[:2]
    face_roi = card_roi[0:h, 0:w]

    best_hero, best_score = _match_best_hero(
        face_roi,
        LINEUP_HERO_TEMPLATE_SCALE_MIN,
        LINEUP_HERO_TEMPLATE_SCALE_MAX,
        LINEUP_HERO_TEMPLATE_SCALE_STEP,
    )

    # 不同英雄使用不同的匹配阈值
    if best_hero:
        if best_hero in ["gubian", "dashu", "luka"]:
            # gubian 和 dashu 要求准确率大于0.8
            if best_score > 0.8:
                print(f"识别到英雄 {best_hero}，相似度 {best_score:.3f}")
                return best_hero
        else:
            # 其他英雄使用0.75的阈值
            if best_score >= 0.75:
                print(f"识别到英雄 {best_hero}，相似度 {best_score:.3f}")
                return best_hero

    return None



def _load_warehouse_levels():
    """
    读取仓库扫描结果文本，生成 {hero_name: level_str} 字典。
    文本每行格式为：名字,高/低/未拥有

    快照里没有记录的英雄按「巅峰+」处理（2026-11-24 用户约定）：他的号几乎全英雄
    巅峰+，而新英雄（埃德加/塞涅）常因快照过期缺席，按「未拥有」会把每一套带新
    英雄的推荐阵容都拒掉。缺记录不等于没拥有，这是用户明确要求的口径。
    """
    hero_levels = {}
    if not os.path.exists(WAREHOUSE_TXT_PATH):
        print(f"未找到仓库练度文件：{WAREHOUSE_TXT_PATH}，按「全部巅峰+」处理。")
    else:
        with open(WAREHOUSE_TXT_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "," not in line:
                    continue
                name, lvl = line.split(",", 1)
                hero_levels[name.strip()] = lvl.strip()
        print(f"已读取仓库练度信息，共 {len(hero_levels)} 条。")

    missing = [name for name in ALL_HERO_NAMES if name not in hero_levels]
    for name in missing:
        hero_levels[name] = "高"
    if missing:
        print(f"快照缺少 {len(missing)} 个英雄，按「巅峰+」补全。")
    return hero_levels


def _all_levels_high(hero_levels):
    """快照里所有已知练度都是「高」→ 任何推荐阵容都必然通过练度判定。

    此时逐套识别 5 个英雄（168 张模板 × 9 个尺度 × 5 槽 × 2 套布局，约 1.5 万次
    模板匹配，实测每套 5~6 秒）纯属浪费，直接跳过。只要出现一个「低 / 未拥有」，
    就回到完整判定，安全性不变。
    """
    return bool(hero_levels) and all(level == "高" for level in hero_levels.values())


def _capture_lineup_slots(debug_label="lineup", extra_shift_x_px: int = 0):
    """
    在"通关阵容界面"下：
    - 通过 oneclick(i) 按钮位置估算 5 个头像的大致区域；
    - 返回 [(card_roi, (x, y, w, h)), ...]；
    - 如果 DEBUG_MODE 为 True，同时输出一张画有绿框的调试大图到 DEBUG_DIR。
    """
    img = screenshot_bgr()
    pos_btn = find_center_silent(tpl_oneclick, threshold=0.8, timeout=3.0)  # 原 push 内 find_center_silent 默认轮询 3s，显式保留
    if not pos_btn:
        print("未找到一键采用按钮，无法估算阵容 5 个头像位置。")
        return []

    btn_x, btn_y = pos_btn
    ih, iw = img.shape[:2]

    # 估算第一张头像左上角
    x0 = max(
        0,
        round(
                (btn_x - LINEUP_FIRST_OFFSET_X) + LINEUP_SHIFT_X_PX
            ),
    ) + extra_shift_x_px
    y0 = max(
        0,
        round(
                (btn_y - LINEUP_FIRST_OFFSET_Y) + LINEUP_SHIFT_Y_PX
            ),
    )

    slots = []
    vis = img.copy()

    for idx in range(5):
        x = x0 + idx * (LINEUP_CARD_WIDTH + LINEUP_COL_GAP)
        y = y0
        w = LINEUP_CARD_WIDTH
        h = LINEUP_CARD_HEIGHT

        if x < 0 or y < 0 or x + w > iw or y + h > ih:
            continue

        roi = img[y : y + h, x : x + w]
        slots.append((roi, (x, y, w, h)))
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 0), 2)

    if DEBUG_MODE:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        debug_path = os.path.join(
            DEBUG_DIR,
            f"{debug_label}_{int(time.time())}.png",
        )
        cv2.imwrite(debug_path, vis)
        print(f"阵容头像调试截图已保存：{debug_path}")

    return slots


def _recognize_lineup_with_levels():
    """
    识别当前通关阵容界面的 5 个角色及其"高/低/未拥有"：
    - 使用仓库里的头像识别逻辑 _recognize_hero；
    - 使用 has_fancy_border 判断是否有花边：有花边=高，无花边=低，空槽=未拥有。
    返回：
        lineup_heroes: List[(hero_name, need_level_str)]
        debug_path: 调试截图路径（可能为 None）
    """
    init_templates_from_dir()

    # 两套布局：第一套为默认位置，第二套整体再往左平移一段距离
    layouts = [
        ("layout1", 0),
        ("layout2", LINEUP_SECOND_LAYOUT_SHIFT_X_PX),
    ]

    best_lineup = []
    best_debug_path = None
    best_count = -1

    for layout_name, extra_shift in layouts:
        slots = _capture_lineup_slots(
            debug_label=f"lineup_debug_{layout_name}",
            extra_shift_x_px=extra_shift,
        )
        if not slots:
            continue

        lineup_heroes = []

        # 重新生成一张可视化图，包含识别结果文字
        img = screenshot_bgr()
        vis = img.copy()

        for _idx, (roi, (x, y, w, h)) in enumerate(slots):
            edge_cnt = has_fancy_border_lineup(roi)
            need_level = "高" if edge_cnt > 0 else "低"

            # 阵容头像比仓库小一圈，使用仓库中定义的多尺度匹配逻辑
            hero_id = _recognize_hero(roi)
            if hero_id:
                lineup_heroes.append((hero_id, need_level))
                label = f"{hero_id}:{need_level}"
            else:
                label = f"未知:{need_level}"

            cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 0), 2)
            cv2.putText(
                vis,
                label,
                (x, max(0, y - 5)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (0, 255, 0),
                1,
                cv2.LINE_AA,
            )

        recognized_count = len([h for h, lvl in lineup_heroes if h])

        debug_path = None
        if DEBUG_MODE:
            debug_path = os.path.join(
                DEBUG_DIR,
                f"lineup_recognized_{layout_name}_{int(time.time())}.png",
            )
            cv2.imwrite(debug_path, vis)
            print(f"[{layout_name}] 阵容识别结果截图已保存：{debug_path}")

        print(f"[{layout_name}] 当前阵容识别结果：")
        for hero_id, need_level in lineup_heroes:
            print(f"  - {hero_id}，需要练度：{need_level}")

        # 选择规则：
        # 1. 优先选择"识别到 5 个角色"的布局；
        # 2. 如果两套都不是 5 个，则保留识别数量更多的那套；
        # 3. 数量相同则保留先出现的（保持原有行为为主）。
        if recognized_count == 5:
            best_lineup = lineup_heroes
            best_debug_path = debug_path
            best_count = recognized_count
            # 已经满足"5 个角色全识别"，可以直接结束循环
            break

        if recognized_count > best_count:
            best_lineup = lineup_heroes
            best_debug_path = debug_path
            best_count = recognized_count

    return best_lineup, best_debug_path


def _is_lineup_acceptable(hero_levels, lineup_heroes):
    """阵容可采纳判定（判定逻辑见 common.is_lineup_acceptable，注入本模块练度常量以维持原有行为）。"""
    return _is_lineup_acceptable_impl(hero_levels, lineup_heroes, LEVEL_SCORE, SPECIAL_HERO_SET)



def debug_lineup_recognition():
    """
    调试函数（仅阵容识别，不参与推图流程）：
    - 请手动停留在"查看通关阵容界面"；
    - 直接运行本脚本，将：
        * 估算 5 个阵容头像框的位置并画绿框截一张调试大图；
        * 对每个槽位调用 has_fancy_border + _recognize_hero；
        * 在控制台打印「槽位索引 / 英雄 ID / 花边状态 / 边缘像素数」。
    """
    init_templates_from_dir()

    layouts = [
        ("layout1", 0),
        ("layout2", LINEUP_SECOND_LAYOUT_SHIFT_X_PX),
    ]

    for layout_name, extra_shift in layouts:
        slots = _capture_lineup_slots(
            debug_label=f"lineup_debug_{layout_name}",
            extra_shift_x_px=extra_shift,
        )
        if not slots:
            print(f"[{layout_name}] 未能获取到阵容头像槽位，确认是否已经在阵容界面。")
            continue

        print(f"--------- {layout_name} 阵容头像调试结果（索引 / 英雄ID / 花边状态 / 边缘像素数）---------")
        for idx, (roi, (_x, _y, _w, _h)) in enumerate(slots):
            edge_cnt = has_fancy_border_lineup(roi)
            border_str = "有花边" if edge_cnt > 0 else "无花边"

            # 使用仓库中定义的多尺度匹配逻辑
            hero_id = _recognize_hero(roi)
            hero_str = hero_id if hero_id else "未识别"
            print(f"[{idx}] 英雄={hero_str}，边框={border_str}，边缘像素数={edge_cnt}")

    print("如需查看框位置，请打开 debug 目录中的 lineup_debug_layout*_*.png 截图。")


# ===== 推图状态机 =====
# 把原来"一个大 while + 多个标志位"的推图流程改成显式状态机：
# - 每个状态只做一件事，结束后显式返回下一个状态；
# - 所有内部循环都有上限（阵容扫描套数、状态切换次数、战斗等待时间），不会死循环；
# - 每次切换都打印日志，出问题时能直接看出卡在哪个状态、哪一步。

STATE_ENTER = "enter"                    # 进入推图玩法
STATE_LIMIT = "limit"                    # 处理挂机极限/购买门票弹窗
STATE_NEED_ENTRY = "need_entry"          # 重新点模式入口（end(k) 后）
STATE_START_BATTLE = "start_battle"      # 点击自动挑战
STATE_MONITOR_BATTLE = "monitor_battle"  # 监控战斗结果
STATE_ON_END = "on_end"                  # 处理 end(k)
STATE_ON_FAIL = "on_fail"                # 处理 fail(d)
STATE_LINEUP_OPEN = "lineup_open"        # 打开通关阵容界面
STATE_LINEUP_SELECT = "lineup_select"    # 在阵容界面挑选
STATE_EXIT = "exit"                      # 退出推图
STATE_DONE = "done"                      # 流程结束

# 单次进入阵容界面最多检查的阵容套数（防止阵容列表无限循环滚动导致死循环）
MAX_LINEUP_SCAN = 30
RIGHT_RETRY_COUNT = 3
RIGHT_RETRY_TIMEOUT = 1.0

# repeat(e) 的首次点击同样可能被窗口激活/结算动画吞掉，与模式入口一致重试一次
REPEAT_CLICK_RETRY = 2

# 「一键采用」的总点击次数：首次之外最多再补 2 次。
# 2026-11-20 实机 08:48:15：面板上「数据统计中」还没算完，点「一键采用」被吞，
# 旧实现一次点击后等 10 秒没切页就把整轮 19 分钟的推图判成失败。
ADOPT_CLICK_ATTEMPTS = 3

# 整个推图流程最多允许的状态切换次数（安全阀）
MAX_TRANSITIONS = 500

# 最近一次 flow_push_mode1 的结束原因：""=未运行 / "lineup_exhausted"=阵容用尽 /
# "fail_limit"=连续失败达到配置上限。供「循环推图」判断是否应停止整个循环。
LAST_STOP_REASON = ""

# 最近一次运行是否真的推掉了关卡（end(k) 置位）。「循环推图」用它识别
# 「跑得动但一步没推进」的空转：2026-11-24 实机从 08:41 跑到 20:05、168 轮
# 没有一次 end(k)，每轮都是换阵容后「阵容用尽」正常结束，原有停止条件全部不触发。
LAST_STAGE_CLEARED = False


def _normal_entry_cleared():
    """普通推图入口不在、但挂机关卡页只剩「幻灵挑战」→ 本阶段普通关卡已清完。

    2026-11-19 实机：赛季普通关卡推完后，页面只保留「幻灵挑战」入口（模板 0.960），
    旧实现把「等不到 tiaozhan」一律判失败。进度走完属于正常结束，不应记 ✘。
    """
    if find_center_silent(tpl_tiaozhan, 0.8, timeout=0):
        return False
    if find_center_silent(tpl_tiaozhanonly, 0.8, timeout=0):
        return False
    return find_center_silent(tpl_huanlingcha, 0.8, timeout=0) is not None


def _on_push_page(timeout=1.0):
    """当前是否已经回到推图页面（「挑战 / 幻灵挑战」三个锚点任一可见）。

    返回阶段要用「目标状态」判断，而不是「某个面板标题消失」：排名面板的标题模板
    在关闭动画里会间歇命中/丢失。2026-11-28 实机：exit 之后 2 秒没认出标题就以为
    退完了，其实还停在「赛季阶段排名」面板上，随后 10 秒找不到「挑战」、15 秒找不到
    exit，推图整项 36 秒判失败（失败现场就是排名面板）。
    """
    for tpl_path in (tpl_tiaozhan, tpl_tiaozhanonly, tpl_huanlingcha):
        if find_center_silent(tpl_path, 0.8, timeout=timeout) is not None:
            return True
        timeout = 0
    return False


def claim_first_clear_reward():
    """在推图入口界面领取「赛季阶段排名 → 首通」奖励。

    实测入口：推图界面右上角奖杯打开「赛季阶段排名」，右侧「首通」图标带礼包角标；
    面板内「一键领取」是绿色可点按钮，弹出「获得奖励」才算领到。全部用固定点位，
    每一步都先用标题模板确认界面，确认不到就按原路返回，不盲点。
    """
    x0, y0, _w, _h = game_client_region()
    # 右上角奖杯；窗口刚激活时第一次点击可能被吞，确认不到排名面板就补点一次
    for attempt in range(1, 3):
        click_position((x0 + 1565, y0 + 45), wait=1.5, twice=False)
        if find_center_silent(tpl_rank_title, 0.8, timeout=3.0):
            break
        print(f"第 {attempt} 次点击奖杯未打开赛季阶段排名，重试。")
    else:
        print("未打开赛季阶段排名，跳过首通奖励。")
        return False

    click_position((x0 + 1200, y0 + 145), wait=1.2, twice=False)  # 右侧「首通」
    if not find_center_silent(tpl_first_clear, 0.8, timeout=3.0):
        print("未打开首通奖励面板，跳过。")
        wait_and_click(tpl_exitck, "exitck(rank)", 0.8, timeout=3.0)
        return False

    claimed = False
    if wait_and_click(tpl_claim_all, "shoutongyijianlingqu", 0.8, timeout=2.0):
        if find_center_silent(tpl_reward_popup, 0.8, timeout=2.0):
            dismiss_popup_away_from()
            print("已领取赛季首通奖励。")
            claimed = True
        else:
            print("已点一键领取，但未出现获得奖励弹窗。")
    else:
        print("首通奖励没有可领项。")

    # 原路返回：首通面板 → 赛季阶段排名 → 推图。
    # 排名面板那一层必须**确认还开着**再点返回：2026-11-18 实机，这一击被吞后
    # 面板留在屏上盖住入口，推图 24 秒就判「未检测到 tiaozhan」失败。
    wait_and_click(tpl_exit, "exit(shoutong)", 0.8, timeout=3.0)
    for attempt in range(1, 4):
        if _on_push_page():
            break
        wait_and_click(tpl_exitck, f"exitck(rank)({attempt})", 0.8, timeout=3.0)
    return claimed


class PushFlow:
    """推图流程状态机。run() 返回 True=正常跑完（阵容用尽退出），False=中途失败或触发安全阀。"""

    def __init__(self, mode="normal", skip_manual=True, retry_count=3,
                 max_consecutive_failures=10, claim_first_clear=True):
        self.mode = mode
        self.claim_first_clear = claim_first_clear
        self.entry_templates = MODE_CONFIG[mode]["entry_templates"]
        self.mode_label = "幻灵推图" if mode == "huanling" else "推图"
        self.skip_manual = skip_manual
        self.retry_count = retry_count
        self.max_consecutive_failures = max(1, int(max_consecutive_failures))

        self.state = STATE_ENTER
        self.transitions = 0
        self.finished_ok = False
        self.stop_reason = ""

        # 推图进度数据
        self.have_lineup = False
        self.lineup_index = -1
        self.lineup_fail = 0
        self.lineup_start = 0
        # 本轮是否已经推过关卡（end(k)）。用于「中途点击被吞」时区分正常收尾与真失败：
        # 已经推过关说明进度是有效的，不该因为一次没生效的点击被记成 ✘。
        self.stage_cleared = False
        # 连续失败计数跨阵容累计：换阵容后的失败同样计入，成功推图（end）时清零
        self.consecutive_failures = 0

        self._handlers = {
            STATE_ENTER: self._st_enter,
            STATE_LIMIT: self._st_limit,
            STATE_NEED_ENTRY: self._st_need_entry,
            STATE_START_BATTLE: self._st_start_battle,
            STATE_MONITOR_BATTLE: self._st_monitor_battle,
            STATE_ON_END: self._st_on_end,
            STATE_ON_FAIL: self._st_on_fail,
            STATE_LINEUP_OPEN: self._st_lineup_open,
            STATE_LINEUP_SELECT: self._st_lineup_select,
            STATE_EXIT: self._st_exit,
        }

    def _done(self, ok):
        """标记最终结果并进入结束状态。"""
        self.finished_ok = ok
        return STATE_DONE

    def run(self):
        print(f"===== {self.mode_label} 状态机开始 =====")
        while self.state != STATE_DONE:
            if self.transitions >= MAX_TRANSITIONS:
                print(f"状态切换超过 {MAX_TRANSITIONS} 次，触发安全阀，结束流程。")
                self.finished_ok = False
                break

            handler = self._handlers.get(self.state)
            if handler is None:
                print(f"未知状态 {self.state}，结束流程。")
                self.finished_ok = False
                break

            prev_state = self.state
            next_state = handler()
            if next_state is None:
                print(f"状态 {prev_state} 未返回下一状态，结束流程。")
                self.finished_ok = False
                break

            self.state = next_state
            self.transitions += 1
            print(f"[状态机] {prev_state} -> {next_state}")

        print(f"===== {self.mode_label} 状态机结束（正常退出={self.finished_ok}）=====")
        return self.finished_ok

    # ---------- 各状态处理 ----------

    def _clear_occluder(self):
        """清掉「已达成玩家」这类不带「点击空白处关闭」提示的遮挡面板。

        2026-11-10 实机失败现场：点「挑战」后弹出「已达成玩家」赛季进度榜单，整屏盖住
        备战界面，既没有关闭提示也没有自动挑战按钮，白等 10 秒后被误判「无法进入模式」。
        该面板左下角是个普通返回箭头（exit 模板实测 0.983），点它即可关闭。

        误点保护：只有「自动挑战不可见 且 极限弹窗不可见」时才动手——正常备战界面必有
        autocha，出现 guajijixian 属于购买门票分支，两者都不能点 exit 退出去。
        """
        if find_center_silent(tpl_autocha, 0.8, timeout=0):
            return False
        if find_center_silent(tpl_guajijixian, 0.7, timeout=0):
            return False
        # 失败页底部同样有返回箭头，不能当成「已达成玩家」面板：误点会把失败页关掉，
        # 调用方随即找不到任何目标状态而提前结束整轮推图（2026-11-18 实机 09:39:38）。
        if find_center_silent(tpl_fail, 0.8, timeout=0):
            return False
        if find_center_silent(tpl_exit, 0.8, timeout=0) is None:
            return False
        print("检测到无提示的遮挡面板（已达成玩家等），点返回关闭后继续")
        wait_and_click(tpl_exit, "exit(遮挡面板)", 0.8, timeout=2.0)
        return True

    def _wait_for_any_state(self, candidates, timeout=10.0, interval=0.25,
                            allow_gift_recovery=True, allow_occluder=True):
        """等待目标状态模板出现，返回命中的模板路径；超时返回 None。

        `allow_occluder=False` 用于「刚点过确认购买门票」这类**已知过渡态**：此时
        autocha 与 guajijixian 都暂时不可见是正常现象，不该被当成无提示遮挡面板。
        """
        start = time.time()
        deadline = start + timeout
        missed_rounds = 0
        occluder_clears = 0
        # 刚进新页面的前几秒不判「遮挡面板」：页面切换动画期间 autocha/入口按钮都还没
        # 渲染，此时唯一的 exit 箭头只是正常返回键。2026-11-18 实机：领完首通奖励回到
        # 推图主界面，入口还没渲染就被当成遮挡面板点了返回，直接退出推图（43 秒即失败）。
        occluder_delay = 3.0
        while time.time() < deadline:
            # 一轮必须完整检查所有候选模板；只有全部未命中才算一次未命中。
            for template_path, threshold in candidates:
                if find_center_silent(template_path, threshold=threshold, timeout=0.25):
                    return template_path

            missed_rounds += 1
            if allow_gift_recovery and missed_rounds >= 3:
                missed_rounds = 0
                if find_center_silent(tpl_tuichulibao, threshold=0.8, timeout=0.5):
                    print("连续 3 轮未识别到目标状态，检测到礼包界面，尝试点击 tuichulibao...")
                    if wait_and_click(tpl_tuichulibao, "tuichulibao", 0.8, timeout=3.0):
                        time.sleep(0.5)
                        continue
                # 一次动作最多清一次遮挡：2026-11-13 实机买完门票的过渡态被误判成
                # 「已达成玩家」，连点两次 exit 把界面一路退回玩法目录，推图判失败。
                if (allow_occluder and occluder_clears < 1
                        and time.time() - start >= occluder_delay
                        and self._clear_occluder()):
                    occluder_clears += 1
                    # 面板关掉后底下那屏才重新渲染：给它一个完整的新等待窗口。
                    # 2026-11-18 实机：repeat 后弹出「已达成玩家」面板，关掉时超时只剩
                    # 1~2 秒，没等到备战界面就返回 None，推图在连续失败 1 次后整体结束。
                    deadline = time.time() + timeout
                    continue

            time.sleep(interval)
        return None

    def _wait_for_entry(self, timeout=10.0):
        """等待当前模式入口出现；普通推图允许两个入口模板。

        这里**不允许**「清遮挡」：模式选择页本身就有底部返回箭头、也没有自动挑战按钮，
        完全符合遮挡面板的判据；误点返回会把整轮推图退出（2026-11-18 实机 43 秒失败）。
        入口等不到就交由调用方判失败，比误退整页安全。
        """
        return self._wait_for_any_state(
            [(get_template_path(name), 0.8) for name in self.entry_templates],
            timeout=timeout, allow_occluder=False,
        )

    def _wait_after_action(self, candidates, action_name, timeout=10.0,
                           allow_occluder=True):
        """动作发送后必须看到目标模板，确认界面真的切换。"""
        hit = self._wait_for_any_state(candidates, timeout=timeout,
                                      allow_occluder=allow_occluder)
        if hit:
            print(f"{action_name} 后确认目标状态: {os.path.basename(hit)}")
        else:
            print(f"{action_name} 后未确认目标状态。")
        return hit

    def _reopen_push_page(self):
        """退回玩法目录时重新进「挂机关卡」。

        2026-11-27 / 2026-11-30 两次实机：返回键连点会把界面一路退回玩法目录
        （一次是首通奖励的排名面板关闭动画，一次是「已达成玩家」遮挡面板），
        随后「挑战」再也找不到，推图整项判失败。这里从玩法目录重进一次再试。
        """
        if not open_wanfamulu(threshold=0.7, timeout=5):
            return False
        if not self._wait_after_action([(tpl_advance, 0.8)], "wanfamulu(重进)",
                                       timeout=6.0):
            return False
        if not wait_and_click(tpl_advance, "advance(a_重进)", 0.8, timeout=5.0):
            return False
        return bool(self._wait_for_any_state(PUSH_PAGE_ANCHORS, timeout=8.0,
                                             allow_occluder=False))

    def _enter_mode_and_confirm(self, retries=2):
        """点击模式入口并确认进入备战界面；首次点击可能被激活窗口/加载动画吞掉，重试一次。

        入口是跳转类按钮，重试时重新找位置并只单击，不能连点（会进入后又退出）。
        """
        for attempt in range(1, retries + 1):
            entry_path = self._wait_for_entry(timeout=10.0 if attempt == 1 else 5.0)
            if not entry_path:
                names = " / ".join(self.entry_templates)
                # 入口找不到时先确认是不是退过头停在了玩法目录（见 _reopen_push_page）
                if attempt == 1 and self._reopen_push_page():
                    print("已从玩法目录重新进入「挂机关卡」，重试模式入口。")
                    continue
                print(f"未检测到 {names}，无法进入模式")
                return None
            action_name = f"{os.path.basename(entry_path)}({attempt})"
            wait_and_click(entry_path, action_name, 0.8)
            next_path = self._wait_after_action(
                [(tpl_guajijixian, 0.7), (tpl_autocha, 0.8)],
                action_name,
                timeout=10.0,
            )
            if next_path:
                return next_path
            # 2026-11-10 实机：点入口后可能弹出「已达成玩家」等结算面板（现场截图），
            # 目标状态被遮挡 10 秒等不到 → 误判「无法进入模式」。重试前先清一次弹窗。
            hint_path = get_template_path("dianjikongbaichuguanbi.png")
            if find_center_silent(hint_path, 0.8, timeout=0):
                print(f"{action_name} 后检测到遮挡弹窗，先清弹窗再重试")
                dismiss_popup_away_from()
                time.sleep(0.8)
        return None

    def _click_repeat_and_confirm(self):
        """点击 repeat(e) 并确认回到推图/阵容界面。

        确认后仍看不到目标界面时，只有失败页还在才重试点击；界面已经变化时再点
        repeat 会点到不存在或错误的位置。
        """
        candidates = [
            (tpl_autocha, 0.8),
            (tpl_oneclick, 0.8),
            (tpl_right, 0.8),
            (tpl_artificial, 0.8),
            (tpl_lineup, 0.8),
        ]
        for attempt in range(1, REPEAT_CLICK_RETRY + 1):
            action_name = f"repeat(e)({attempt})"
            if not wait_and_click(tpl_repeat, action_name, 0.8):
                print(f"点击 {action_name} 失败，退出推图。")
                return None
            post_repeat = self._wait_for_any_state(candidates, timeout=10.0)
            if post_repeat:
                return post_repeat
            if not find_center_silent(tpl_fail, 0.8, timeout=1.0):
                print(f"点击 {action_name} 后未确认界面，且已经不在失败页，不再盲点。")
                return None
            print(f"点击 {action_name} 后失败页仍在，重试点击 repeat(e)。")
        print(f"连续 {REPEAT_CLICK_RETRY} 次点击 repeat(e) 后仍未确认界面。")
        return None

    def _st_enter(self):
        """进入推图玩法：wanfamulu -> advance -> 模式入口。"""
        # 单次推图也可能从战斗失败/结算页启动：连续未命中时兜底退出卡住处再重试
        if not open_wanfamulu(threshold=0.7, timeout=8):
            print("点击 wanfamulu 进入玩法目录失败。")
            return self._done(False)
        if not self._wait_after_action(
            [(tpl_advance, 0.8)], "wanfamulu", timeout=8.0
        ):
            return self._done(False)
        if not wait_and_click(tpl_advance, "advance(a)", 0.8):
            print("点击 advance(a) 进入推图失败。")
            return self._done(False)

        # 点完「挂机关卡」卡片必须确认真的切页了：首次点击可能被窗口激活吞掉。
        # 2026-11-19 实机：advance 命中却仍停在玩法目录，后面在错页面找入口白等 10 秒、
        # 点奖杯也落空，整项 39.7 秒被判失败（失败现场就是玩法目录卡片）。
        if not self._wait_for_any_state(PUSH_PAGE_ANCHORS, timeout=6.0,
                                        allow_occluder=False):
            print("advance(a) 后未确认进入挂机关卡页，补点一次。")
            if not wait_and_click(tpl_advance, "advance(a_retry)", 0.8, timeout=3.0):
                print("补点时已找不到挂机关卡卡片，推图结束。")
                return self._done(False)
            if not self._wait_for_any_state(PUSH_PAGE_ANCHORS, timeout=8.0,
                                            allow_occluder=False):
                print("仍未进入挂机关卡页，推图结束。")
                return self._done(False)

        # 首通奖励（赛季阶段排名 → 首通）只能从推图主界面右上角的奖杯进：进了备战界面
        # 就没有这个入口。2026-11-11 实机：旧实现放在「进入模式成功」之后，两次点奖杯都
        # 打不开排名面板（点到了备战页的别处），既没领到奖励，回来还把状态判据弄丢，
        # 直接判「无法确认界面」。改为在推图主界面上先领，再进模式。
        if self.claim_first_clear:
            claim_first_clear_reward()

        print(f"等待 {self.mode_label} 入口...")
        next_path = self._enter_mode_and_confirm()
        if not next_path:
            if self.mode == "normal" and _normal_entry_cleared():
                # 赛季普通关卡已全部推完：页面只剩「幻灵挑战」入口，这属于进度状态，
                # 不是任务失败（2026-11-19 用户反馈）。
                print("本阶段普通关卡已清完（页面只剩「幻灵挑战」入口），推图正常结束。")
                self.stop_reason = "season_cleared"
                return self._done(True)
            print("未能进入模式备战界面，点击 exit 退出")
            wait_and_click(tpl_exit, "exit(j)", 0.8)
            return self._done(False)

        print(f"进入 {self.mode_label} 成功")
        return STATE_LIMIT if next_path == tpl_guajijixian else STATE_START_BATTLE

    def _st_limit(self):
        """检查挂机极限弹窗，出现则点击购买门票确认。"""
        if find_center_silent(tpl_guajijixian, threshold=0.7, timeout=0.5):
            print("检测到 guajijixian，点击 querengoumaimenpiao...")
            if not wait_and_click(tpl_querengoumaimenpiao, "querengoumaimenpiao", 0.7):
                return self._done(False)
            # 买完门票后 autocha 要等界面切换才出现；这段过渡态里两个判据都不可见，
            # 绝不能让 _clear_occluder 点 exit（2026-11-13 现场：连点两次退回玩法目录）。
            # 给足 15 秒，只等目标状态，不做遮挡兜底。
            if not self._wait_after_action(
                [(tpl_autocha, 0.8)], "querengoumaimenpiao", timeout=15.0,
                allow_occluder=False,
            ):
                print("购买门票后未出现自动挑战按钮（过渡态或遮挡面板），退出推图")
                return self._done(False)
        elif not find_center_silent(tpl_autocha, threshold=0.8, timeout=0.5):
            print("limit 状态既没有弹窗也没有 autocha，无法确认界面。")
            return self._done(False)
        return STATE_START_BATTLE

    def _st_need_entry(self):
        """end(k) 后回到玩法界面，需要重新点击模式入口。"""
        next_path = self._enter_mode_and_confirm()
        if not next_path:
            if self.mode == "normal" and _normal_entry_cleared():
                print("本阶段普通关卡已清完（页面只剩「幻灵挑战」入口），推图正常结束。")
                self.stop_reason = "season_cleared"
                return self._done(True)
            print("end(k) 后未能进入模式备战界面，退出推图")
            return self._done(False)
        return STATE_LIMIT if next_path == tpl_guajijixian else STATE_START_BATTLE

    def _st_start_battle(self):
        # 「自动挑战」点击可能被窗口激活吞掉（2026-11-08 实跑：按钮仍在、状态未切换），
        # 未确认目标且按钮仍在时补点一次；按钮已消失说明界面已切换，不盲点。
        for attempt in range(1, 3):
            if not wait_and_click(tpl_autocha, f"autocha(c)-{attempt}", 0.8):
                print("未找到 autocha(c)，推图流程结束。")
                return self._done(False)
            next_path = self._wait_after_action(
                [(tpl_fail, 0.8), (tpl_end, 0.8), (tpl_zidongtiaozhanzhong, 0.8)],
                f"autocha(c)-{attempt}",
                timeout=12.0,
            )
            if next_path == tpl_fail:
                return STATE_ON_FAIL
            if next_path == tpl_end:
                return STATE_ON_END
            if next_path == tpl_zidongtiaozhanzhong:
                return STATE_MONITOR_BATTLE
            if find_center_silent(tpl_autocha, 0.8) is None:
                break
            print("自动挑战按钮仍在，补点一次")
        return self._done(False)

    def _st_monitor_battle(self):
        """
        监控战斗结果：
        - fail(d)：当前关卡失败；
        - end(k)：通过若干关卡后失败；
        - 只要定期看到 zidongtiaozhanzhong，就认为还在正常推图；
        - 超过 5 秒没看到时尝试处理误触弹窗（huidaoguaji）；
        - 3 分钟都没有任何标志时判定"无法判断"，结束流程。
        """
        last_seen_zidong = time.time()
        while True:
            # 结果模板优先于战斗中模板，避免结果页被误判为仍在战斗。
            if find_center_silent(tpl_fail, threshold=0.8, timeout=0.25):
                return STATE_ON_FAIL
            if find_center_silent(tpl_end, threshold=0.8, timeout=0.25):
                return STATE_ON_END
            if find_center_silent(tpl_zidongtiaozhanzhong, threshold=0.8, timeout=0.25):
                last_seen_zidong = time.time()
                time.sleep(0.25)
                continue

            now = time.time()
            if (now - last_seen_zidong) > 5:
                if find_center_silent(tpl_tuichulibao, threshold=0.8, timeout=0.5):
                    print("战斗状态丢失且检测到礼包界面，尝试点击 tuichulibao...")
                    if wait_and_click(tpl_tuichulibao, "tuichulibao", 0.8, timeout=3.0):
                        last_seen_zidong = time.time()
                        continue
                print("超过 5 秒未检测到 zidongtiaozhanzhong，尝试识别 huidaoguaji...")
                # 只等 1 秒识别 huidaoguaji，因为 5 秒未检测到 zidongtiaozhanzhong 本身就是在给 huidaoguaji 留加载时间
                if wait_and_click(tpl_huidaoguaji, "huidaoguaji", 0.8, timeout=1.0):
                    print("点击 huidaoguaji 成功，重新确认战斗状态...")
                    last_seen_zidong = time.time()
                    continue

            if (now - last_seen_zidong) > 180:
                print(
                    "超过 3 分钟未检测到自动挑战中、失败或结束模板，"
                    "无法确认战斗状态，按失败处理。"
                )
                return self._done(False)
            time.sleep(0.25)

    def _st_on_end(self):
        """end(k)：通过一段关卡后失败，重置阵容状态并重新进入模式。"""
        # end(k) 表示已经成功推进过，下一次应从第一套阵容重新开始。
        self.lineup_fail = 0
        self.consecutive_failures = 0
        self.lineup_index = -1
        self.have_lineup = False
        self.lineup_start = 0
        self.stage_cleared = True
        print("检测到 end(k)：推图成功，重置阵容编号和失败次数，重新进入模式1。")
        if not wait_and_click(tpl_end, "end(k)_click", 0.8):
            print("点击 end(k) 失败，退出推图。")
            return self._done(False)
        if not self._wait_for_entry(timeout=10.0):
            # 2026-12-17 实机：「自动战斗结束 / 通过1关」弹窗点了「结束」没生效（现场
            # 未动分毫），旧实现只拿左下角返回箭头兜底——这个弹窗上根本没有返回箭头，
            # 必落空后整项判失败（长跑 1010 秒的成果被一次吞点击吃掉）。先对同一个「结束」
            # 补点（补点两次），仍不行再退回原来的返回箭头兜底。
            for retry in range(1, 3):
                if not find_center_silent(tpl_end, 0.8, timeout=1.0):
                    break
                print(f"end(k) 后结果页仍在，补点「结束」（第 {retry} 次）。")
                wait_and_click(tpl_end, f"end(k)_retry{retry}", 0.8, timeout=2.0)
                if self._wait_for_entry(timeout=10.0):
                    return STATE_NEED_ENTRY
            if find_center_silent(tpl_end, 0.8, timeout=0.0):
                print("end(k) 后未确认入口且结果页仍在，尝试返回箭头兜底。")
                wait_and_click(tpl_exit, "exit(j)_end", 0.8, timeout=3.0)
                if self._wait_for_entry(timeout=10.0):
                    return STATE_NEED_ENTRY
            print("点击 end(k) 后未确认返回模式入口。")
            return self._done(False)
        return STATE_NEED_ENTRY

    def _st_on_fail(self):
        """fail(d)：点击 repeat 回到推图界面，然后决定阵容策略。"""
        self.consecutive_failures += 1
        print(f"连续失败次数: {self.consecutive_failures}/{self.max_consecutive_failures}")
        if self.consecutive_failures >= self.max_consecutive_failures:
            print(
                f"连续失败达到上限 {self.max_consecutive_failures} 次，结束推图（不再尝试后续阵容）。"
            )
            self.stop_reason = "fail_limit"
            # 先尽量点 repeat 回到推图界面，再由 exit 状态统一退出
            wait_and_click(tpl_repeat, "repeat(e)_limit", 0.8, timeout=3.0)
            if find_center_silent(tpl_fail, 0.8, timeout=1.0):
                # 仍在失败页说明这次点击被吞，再补一次，避免带着结算页进入退出流程
                wait_and_click(tpl_repeat, "repeat(e)_limit_retry", 0.8, timeout=2.0)
            return STATE_EXIT

        post_repeat = self._click_repeat_and_confirm()
        if not post_repeat:
            return self._done(False)
        if post_repeat == tpl_autocha:
            return STATE_START_BATTLE

        if not self.have_lineup:
            # 第一次失败：进入阵容界面，从 0 开始选
            self.lineup_start = 0
            return STATE_LINEUP_OPEN

        self.lineup_fail += 1
        print(f"当前阵容 {self.lineup_index} 连续失败次数: {self.lineup_fail}")
        if self.lineup_fail < self.retry_count:
            # 还没到重试上限，继续用当前阵容
            return STATE_START_BATTLE

        # 同一阵容失败达到上限：从下一套开始找
        self.lineup_start = self.lineup_index + 1
        return STATE_LINEUP_OPEN

    def _st_lineup_open(self):
        # repeat 后可能已经在阵容界面；只有仍看到 lineup 按钮时才点击。
        if find_center_silent(tpl_oneclick, threshold=0.8, timeout=0.5) or find_center_silent(tpl_right, threshold=0.8, timeout=0.5):
            return STATE_LINEUP_SELECT
        if not wait_and_click(tpl_lineup, "lineup(f)", 0.8):
            print("点击 lineup(f) 进入通关阵容界面失败。")
            return self._done(False)
        if not self._wait_after_action(
            [(tpl_oneclick, 0.8), (tpl_right, 0.8), (tpl_artificial, 0.8)],
            "lineup(f)",
            timeout=10.0,
        ):
            return self._done(False)
        return STATE_LINEUP_SELECT

    def _click_next_lineup(self, action_name):
        """连续三次短等待识别 right，全部失败才判定没有下一套阵容。"""
        for attempt in range(1, RIGHT_RETRY_COUNT + 1):
            if wait_and_click(
                tpl_right,
                f"{action_name}（第 {attempt}/{RIGHT_RETRY_COUNT} 次）",
                0.8,
                timeout=RIGHT_RETRY_TIMEOUT,
            ):
                return True
        print("连续 3 次未找到 right.png，判定阵容已经用完。")
        return False

    def _st_lineup_select(self):
        """在阵容界面从 self.lineup_start 开始往后找可用阵容。"""
        current = 0
        if self.lineup_start > 0:
            print(f"进入阵容界面，先向右点击 {self.lineup_start} 次，跳过已经用过的阵容。")
        else:
            print("进入阵容界面，先向右点击 0 次，跳过已经用过的阵容。")

        while current < self.lineup_start:
            if not self._click_next_lineup(f"right(h) 跳过阵容 {current}"):
                # 还没跳够 start_index 次就已经点不到 right，说明本来阵容数就没那么多
                print("阵容数量不足以跳到指定起点，采用当前可见阵容并视为无更多阵容。")
                wait_and_click(tpl_oneclick, "oneclick(i_at_end)", 0.8)
                return STATE_EXIT
            current += 1
            time.sleep(0.5)

        scans = 0
        # 快照在同一轮里不会变：只读一次；全「高」时练度判定恒真，跳过逐套头像识别。
        hero_levels = _load_warehouse_levels()
        skip_level_check = _all_levels_high(hero_levels)
        if skip_level_check:
            print("仓库练度全为巅峰+，本轮跳过阵容识别（只检查手动战斗标志）。")
        while scans < MAX_LINEUP_SCAN:
            scans += 1
            if self.skip_manual:
                print(f"检查阵容编号 {current} 是否含有手动战斗标志 g。")
                pos_g = find_center_silent(tpl_artificial, threshold=0.8, timeout=3.0)  # 原 push 内 find_center_silent 默认轮询 3s，显式保留
            else:
                pos_g = None

            if not pos_g:
                if skip_level_check:
                    lineup_ok = True
                else:
                    lineup_heroes, _debug_path = _recognize_lineup_with_levels()
                    lineup_ok = _is_lineup_acceptable(hero_levels, lineup_heroes)
                if lineup_ok:
                    # 点击一键采用后，必须确认进入推图界面或出现未拥有提示。
                    # 单次点击可能被吞（2026-11-20 实机：面板还在「数据统计中」时点
                    # 「一键采用」无效，界面纹丝不动），所以补点重试，而不是一次定生死。
                    post_adopt = None
                    for attempt in range(1, ADOPT_CLICK_ATTEMPTS + 1):
                        if attempt == 1:
                            action_name = f"oneclick(i) 采用阵容 {current}"
                        else:
                            action_name = f"oneclick(i) 采用阵容 {current}(补点{attempt - 1})"
                            print(f"「一键采用」未生效，补点一次（第 {attempt}/{ADOPT_CLICK_ATTEMPTS} 次）。")
                        if not wait_and_click(tpl_oneclick, action_name, 0.8):
                            # 找不到「一键采用」通常说明面板已经关掉、采用生效了，
                            # 这时再等一次页面切换，别把成功当失败。
                            post_adopt = self._wait_for_any_state(
                                [(tpl_not_owned, 0.8), (tpl_autocha, 0.8)],
                                timeout=10.0,
                            )
                            break
                        post_adopt = self._wait_for_any_state(
                            [(tpl_not_owned, 0.8), (tpl_autocha, 0.8)],
                            timeout=10.0,
                        )
                        if post_adopt:
                            break

                    if post_adopt == tpl_not_owned:
                        print(f"阵容 {current} 检测到未拥有标志，点击取消并跳过。")
                        if not wait_and_click(tpl_quxiao, "quxiao(m) 取消当前阵容", 0.8):
                            print("点击取消失败，跳过当前阵容。")
                        time.sleep(1.0)
                        print(f"阵容 {current} 不可用，尝试切到下一套。")
                        if not self._click_next_lineup(f"right(h) 从阵容 {current} 切到下一套"):
                            # 点不到 right 说明已经是最后一套
                            print("已经是最后一套阵容，且检测到未拥有标志，仍然采用当前阵容后结束。")
                            wait_and_click(tpl_oneclick, "oneclick(i_last)", 0.8)
                            return STATE_EXIT
                        current += 1
                        time.sleep(0.5)
                        continue

                    if post_adopt != tpl_autocha:
                        # 补点仍无效。本轮已经推过关卡时按正常收尾：进度是有效的，
                        # 一次没生效的点击不该把整轮推图记成失败（同迷梦「已打仍报失败」）。
                        if self.stage_cleared:
                            print("「一键采用」多次点击仍未生效，但本轮已推过关卡，推图正常结束。")
                            self.stop_reason = "adopt_unconfirmed"
                            return self._done(True)
                        print("点击 oneclick 后未确认进入推图界面。")
                        return self._done(False)

                    # 没有检测到 not owned.png，正常采用该阵容
                    print(f"采用当前阵容，编号为 {current}。")
                    self.have_lineup = True
                    self.lineup_index = current
                    self.lineup_fail = 0
                    return STATE_START_BATTLE

                print(f"阵容 {current} 练度不足，尝试切到下一套。")

            print(f"阵容 {current} 含 g 或练度不满足，尝试点击 right(h) 切到下一套。")
            if not self._click_next_lineup(f"right(h) 从阵容 {current} 切到下一套"):
                # 点不到 right 说明已经是最后一套
                print("已经是最后一套阵容，且含 g，仍然采用当前阵容后结束。")
                wait_and_click(tpl_oneclick, "oneclick(i_last)", 0.8)
                return STATE_EXIT

            current += 1
            time.sleep(0.5)

        print(f"已连续检查 {MAX_LINEUP_SCAN} 套阵容仍未找到可用阵容，安全退出。")
        return STATE_EXIT

    def _st_exit(self):
        """阵容用尽或流程结束：点击 exit 退出推图。"""
        print("没有更多可选阵容，退出推图。")
        wait_and_click(tpl_exit, "exit(j)", 0.8)
        time.sleep(1.0)
        wait_and_click(tpl_exit, "exit(j)", 0.8)
        # 唯一的正常完成出口：阵容用尽 = 本轮推图正常跑完。
        # 上游 v1.4.6 在此也返回 False（run() 恒为 False），会让「推图」永远显示失败、
        # 「循环推图」一轮即停，故本仓修正为 True；其余失败 / 安全阀路径仍为 False。
        if not self.stop_reason:
            self.stop_reason = "lineup_exhausted"
        return self._done(True)


def flow_push_mode1(mode="normal", skip_manual=True, retry_count=3,
                    max_consecutive_failures=10, claim_first_clear=True):
    """
    推图主流程（状态机实现）。

    mode: "normal"（普通推图）或 "huanling"（幻灵推图）
    skip_manual: 是否跳过含手动战斗标志的阵容
    retry_count: 同一阵容连续失败多少次后换阵容（1-3）
    max_consecutive_failures: 连续失败达到该次数后结束本轮推图（1-99）
    claim_first_clear: 进入推图界面后是否先领取赛季阶段排名的首通奖励
    """
    global LAST_STOP_REASON, LAST_STAGE_CLEARED
    # 先清空：若初始化/运行提前抛异常，调用方不会读到上一次运行的停止原因
    LAST_STOP_REASON = ""
    LAST_STAGE_CLEARED = False
    init_templates_from_dir()
    flow = PushFlow(
        mode=mode,
        skip_manual=skip_manual,
        retry_count=retry_count,
        max_consecutive_failures=max_consecutive_failures,
        claim_first_clear=claim_first_clear,
    )
    ok = flow.run()
    LAST_STOP_REASON = flow.stop_reason
    LAST_STAGE_CLEARED = flow.stage_cleared
    return ok


def main(skip_manual=True, retry_count=3, max_consecutive_failures=10,
         claim_first_clear=True):
    """主函数，供其他脚本调用"""
    global LAST_STOP_REASON
    if DEBUG_MODE:
        LAST_STOP_REASON = ""
        debug_lineup_recognition()
        return True
    else:
        return flow_push_mode1(
            mode="normal",
            skip_manual=skip_manual,
            retry_count=retry_count,
            max_consecutive_failures=max_consecutive_failures,
            claim_first_clear=claim_first_clear,
        )

if __name__ == "__main__":
    main()
