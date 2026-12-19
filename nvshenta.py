"""女神塔流程：逐塔挑战、扫荡、自动配置阵容与礼包检测。

入口 `flow_nvshenta()`；阵容判定复用 `common.is_lineup_acceptable`，
英雄模板来自 `warehouse` / `hero_metadata`。
"""

import os
import time

from common import (
    at_main_interface,
    click_and_confirm,
    dismiss_popup,
    find_center_silent,
    get_template_path,
    is_loading_screen,
    open_wanfamulu,
    random_sleep,
    screenshot_bgr,
    send_coord,
    try_auto_configure_lineup,
    wait_and_click,
    wait_until_loaded,
)
from jiance import check_and_handle_libao

# === 模板路径 ===
tpl_wanfamulu = get_template_path("wanfamulu.png")
tpl_catalog_title = get_template_path("wanfamulubiaoti.png")
tpl_nvshenta = get_template_path("nvshenta.png")
tpl_nvshentiaozhan = get_template_path("nvshentiaozhan.png")
tpl_zhandou = get_template_path("zhandou.png")
tpl_nvshentaxiayiceng = get_template_path("nvshentaxiayiceng.png")
tpl_exitck = get_template_path("exitck.png")
tpl_exit = get_template_path("exit.png")
tpl_nvshentasaodang = get_template_path("nvshentasaodang.png")
tpl_nvshentasaodangmax = get_template_path("nvshentasaodangmax.png")
# 可选模板：扫荡完成弹窗（用户按实机界面补图后自动生效；未采集时跳过该候选，不阻断流程）
tpl_nvshentasaodangwancheng = (
    get_template_path("nvshentasaodangwancheng.png")
    if os.path.exists(get_template_path("nvshentasaodangwancheng.png"))
    else None
)
tpl_dianjikongbaichuguanbi = get_template_path("dianjikongbaichuguanbi.png")
tpl_nvshentahuiji = get_template_path("nvshentahuiji.png")
tpl_jingzhihuiji = get_template_path("jingzhihuiji.png")
# 部分层数会在「开始挑战」位置显示「一键碾压」，点击后直接结算本层
tpl_yijiannianya = get_template_path("yijiannianya.png")
# 战斗失败弹窗（2026-12-11 现场 fail 0.905）：只有「点击空白处关闭」，没有 exit / exitck
tpl_fail = get_template_path("fail.png")

# 一场战斗最长等待时间（秒）
MAX_BATTLE_TIME = 180

_nianya_template_warned = False


def wait_for_battle_start(timeout=15.0):
    """等待战斗入口：优先「战斗」，同时兼容替代出现的「一键碾压」。

    返回 (入口类型, 坐标)；入口类型为 "zhandou" / "yijiannianya"，超时返回 (None, None)。
    一键碾压模板是可选的：文件不存在时只等待「战斗」，并打印一次提示便于补模板。
    """
    global _nianya_template_warned
    has_nianya_template = os.path.exists(tpl_yijiannianya)
    if not has_nianya_template and not _nianya_template_warned:
        print("未找到 yijiannianya.png 模板，暂不识别「一键碾压」按钮")
        _nianya_template_warned = True
    deadline = time.time() + timeout
    while time.time() < deadline:
        pos = find_center_silent(tpl_zhandou, 0.8)
        if pos:
            return "zhandou", pos
        if has_nianya_template:
            pos = find_center_silent(tpl_yijiannianya, 0.8)
            if pos:
                return "yijiannianya", pos
        time.sleep(0.5)
    return None, None

# 等待某张图出现
def wait_for_appearance(template_path, name, threshold=0.8, timeout=MAX_BATTLE_TIME, interval=0.5):
    """循环等待某张图出现，出现返回坐标，超时返回 None。"""
    start = time.time()
    attempt = 0
    while True:
        attempt += 1
        pos = find_center_silent(template_path, threshold)
        if pos:
            print(f"{name} 出现，第 {attempt} 次检测，坐标: {pos}")
            return pos

        elapsed = time.time() - start
        if elapsed > timeout:
            print(f"{name} 在 {timeout} 秒内未出现，放弃等待。")
            return None

        time.sleep(interval)

def _crush_and_exit(pos):
    """新版女神塔：点「一键碾压」把当日层数一次碾掉，关结算后退出。

    与旧界面的「扫荡」不同，一键碾压不需要选次数，点完按钮会短暂消失（结算/连续战斗），
    回到页面即算完成。这里只等「消失后再出现」这一件事，最多 40 秒；期间出现的
    「点击空白处关闭」顺手关掉，超时也照常尝试退出，不把整项判失败。
    """
    print("检测到「一键碾压」，点击后等待本轮结束...")
    send_coord(pos[0], pos[1])
    random_sleep()
    seen = False          # 是否见过按钮消失
    gone_polls = 0        # 按钮持续不可见的轮数（0.5 秒一轮）
    deadline = time.time() + 40
    while time.time() < deadline:
        if _yijiannianya_visible() is None:
            if not seen:
                seen = True
            else:
                gone_polls += 1
                if gone_polls > 20:     # 连续 10 秒没回来：多半已切页/结算完成
                    break
        else:
            if seen:
                break                   # 消失后又出现 = 本轮碾压结束
            gone_polls = 0
        wait_and_click(tpl_dianjikongbaichuguanbi, "dianjikongbaichuguanbi(碾压)", 0.8,
                       timeout=0)
        time.sleep(0.5)
    if not seen:
        print("点击「一键碾压」后 40 秒内未确认本轮结束，直接尝试退出。")
    wait_and_click(tpl_exitck, "exitck(女神塔)", 0.8, timeout=5.0)
    print("开始检测礼包弹窗...")
    check_and_handle_libao()
    print("礼包弹窗检测完成")
    return True


def do_saodang_and_exit():
    """
    功能：执行扫荡并退出女神塔（复用函数）
    
    流程：
    1. 点击 nvshentasaodang 扫荡
    2. 点击 nvshentasaodangmax 选择最大扫荡次数
    3. 点击 nvshentasaodang 确认扫荡
    4. 点击 dianjikongbaichuguanbi 关闭扫荡结果
    5. 点击 exit 退出女神塔
    6. 调用 jiance.py 检测礼包弹窗
    """
    
    # 1. 点击 nvshentasaodang 扫荡
    # 2026-12-10/11 实机：本层挑战失败后会停在层页（有挑战 / 一键碾压、没有扫荡），
    # `_back_to_tower_page` 看到挑战按钮就认为「已是女神塔页面」，于是 15 秒找不到扫荡
    # 判失败。停在层页时先退回上一层（塔主页才有扫荡入口）。
    if (find_center_silent(tpl_nvshentasaodang, 0.8, timeout=0) is None
            and (find_center_silent(tpl_nvshentiaozhan, 0.8) is not None
                 or _yijiannianya_visible() is not None)):
        print("当前在层页（无扫荡按钮），先返回上一层再找扫荡。")
        wait_and_click(tpl_exit, "exit(层页)", 0.8, timeout=3.0)
        random_sleep()
    if not wait_and_click(tpl_nvshentasaodang, "nvshentasaodang", 0.8):
        print("点击 nvshentasaodang 失败")
        return False
    random_sleep()
    
    # 2. 点击 nvshentasaodangmax 选择最大扫荡次数
    # 先检测是否存在 nvshentasaodangmax
    pos_saodangmax = find_center_silent(tpl_nvshentasaodangmax, 0.8)
    if not pos_saodangmax:
        print("识别不到 nvshentasaodangmax，直接退出")
        # 直接点击 exitck 退出
        if not wait_and_click(tpl_exitck, "exit_final", 0.8):
            print("点击 exitck 退出女神塔失败")
            return False
        random_sleep()
        
        # 调用 jiance.py 检测礼包弹窗
        print("开始检测礼包弹窗...")
        check_and_handle_libao()
        print("礼包弹窗检测完成")
        
        return True
    
    if not wait_and_click(tpl_nvshentasaodangmax, "nvshentasaodangmax", 0.8):
        print("点击 nvshentasaodangmax 失败")
        return False
    random_sleep()
    
    # 3. 点击 nvshentasaodang 确认扫荡（按钮仍在 = 首次点击被吞，补点一次）
    for attempt in range(1, 3):
        if not wait_and_click(tpl_nvshentasaodang, f"nvshentasaodang_confirm{attempt}", 0.8):
            print("点击 nvshentasaodang 确认失败")
            return False
        random_sleep()
        if find_center_silent(tpl_nvshentasaodang, 0.8) is None:
            break   # 扫荡已开始/完成，按钮消失
        if (find_center_silent(tpl_dianjikongbaichuguanbi, 0.8) is not None
                or (tpl_nvshentasaodangwancheng is not None
                    and find_center_silent(tpl_nvshentasaodangwancheng, 0.8) is not None)):
            break   # 已出结果弹窗
        print("扫荡确认按钮仍在，补点一次")

    # 4. 关闭扫荡结果弹窗（可选）：2026-11-08 实测扫荡确认后可能无弹窗直接回面板，
    # 旧逻辑只认「点击空白处关闭」，等 15 秒超时就把整条任务判失败。
    # 现改为两种结果弹窗任选其一关闭；都没出现视为无弹窗，继续退出流程。
    for tpl, name in ((tpl_dianjikongbaichuguanbi, "dianjikongbaichuguanbi"),
                      (tpl_nvshentasaodangwancheng, "nvshentasaodangwancheng")):
        if tpl is None:
            continue   # 可选模板未采集，跳过该候选
        if find_center_silent(tpl, 0.8, timeout=5) is not None:
            wait_and_click(tpl, name, 0.8)
            break
    random_sleep()
    
    # 5. 点击 exit 退出女神塔
    if not wait_and_click(tpl_exitck, "exit_final", 0.8):
        print("点击 exitck 退出女神塔失败")
        return False
    random_sleep()
    
    # 6. 调用 jiance.py 检测礼包弹窗
    print("开始检测礼包弹窗...")
    check_and_handle_libao()
    print("礼包弹窗检测完成")
    
    return True


def _yijiannianya_visible(threshold=0.8):
    """新版女神塔页面（本赛季「迅疾秘藏」样式）没有挑战 / 扫荡长条按钮，只有「一键碾压」。

    该模板是可选的（用户/实机补图），文件不存在时直接返回 None，不影响旧界面。
    """
    if not os.path.exists(tpl_yijiannianya):
        return None
    return find_center_silent(tpl_yijiannianya, threshold)


def _tower_page_open():
    """已在女神塔页面：扫荡按钮（已通关）或挑战按钮（未通关）任一可见。

    加载中两者都不在，直接判 False，等加载结束再确认。新版「迅疾秘藏」样式
    两个按钮都不存在（层卡片 + 「一键碾压」），必须把一键碾压也算作页面标志，
    否则点击明明已经进塔却一律判「未确认进入」。
    """
    if is_loading_screen():
        return False
    return (find_center_silent(tpl_nvshentasaodang, 0.8) is not None
            or find_center_silent(tpl_nvshentiaozhan, 0.8) is not None
            or _yijiannianya_visible() is not None)


def _tower_page_open_stable(settle=0.8):
    """重进女神塔的稳定判据：页面标志连续两次可见（间隔 settle 秒）。

    2026-11-17 实机：从玩法目录点「女神试炼」后，页面在切换瞬间会短暂露出
    挑战按钮，单击判据 `_tower_page_open` 当场返回 True 让 click_and_confirm
    误以为「已重进」，结果停在玩法目录（现场 nvshenta 卡片 0.99、扫荡/挑战均 <0.4）。
    要求隔 settle 秒后仍可见，滤掉切换中的单帧假阳性。
    """
    if not _tower_page_open():
        return False
    time.sleep(settle)
    return _tower_page_open()


def _wait_tower_page(timeout=6.0):
    """等回到女神塔页面：扫荡 / 挑战 / 一键碾压任一可见即可（新版只有一键碾压）。"""
    deadline = time.time() + timeout
    while True:
        if _tower_page_open():
            return True
        if time.time() >= deadline:
            return False
        time.sleep(0.5)


def _ensure_catalog(timeout=8):
    """确保玩法目录已打开：标题已在就不点底部入口。

    2026-11-24 实机：回退过头落到玩法目录时，`open_wanfamulu` 会在**目录已打开**的
    情况下再去点底部「玩法目录」图标（目录遮住底栏时直接找不到入口、静默返回 False），
    于是「重进女神塔」整段被跳过，任务以「未看到扫荡按钮」失败。
    """
    if find_center_silent(tpl_catalog_title, 0.8, timeout=1.0):
        return True
    return open_wanfamulu(threshold=0.7, timeout=timeout)


def _reenter_tower():
    """从玩法目录（或主界面）重新进入女神塔，并等到塔页面出现。"""
    if not _ensure_catalog():
        return False
    if not click_and_confirm(tpl_nvshenta, "nvshenta(重进)", _tower_page_open_stable,
                             attempts=2, find_timeout=6.0, confirm_timeout=10.0):
        print("重进女神塔未生效（仍停在玩法目录）")
        return False
    return _wait_tower_page(8.0)


def _back_to_tower_page(max_attempts=3):
    """登顶后回退到女神塔页面（该页面才有一键扫荡 / 一键碾压）。

    挑战到顶后没有下一层，只会出现「再次挑战」，直接找扫荡按钮必然失败。
    先确认当前是否已在女神塔页面；否则逐层点 exit / exitck 退出，每层退出后
    重新确认塔页面。全部尝试后仍看不到则返回 False。
    2026-11-09 实机：回退过程中会经过「加载中…」画面（现场截图近似全黑），
    旧实现等 1 秒就判「未看到扫荡按钮」而失败；改为等加载结束 + 带超时轮询。
    2026-11-24 实机：页面标志只看扫荡会漏掉新版「一键碾压」；退到玩法目录后又因
    `open_wanfamulu` 找不到底栏入口而无法重进——两处都已在下面修正。
    """
    if _wait_tower_page(6.0):
        return True

    for attempt in range(1, max_attempts + 1):
        # 2026-12-11 实机：本层挑战失败后会弹「战斗失败」页——它只有「点击空白处关闭」，
        # 没有任何 exit / exitck；旧实现照着 exit/exitck 连点 3 轮全落空，最后判
        # 「登顶后未能回到女神塔页面，无法执行扫荡」（12-07~12-12 同类失败 5 次）。
        # 先关掉它，再看回到哪一页。
        if find_center_silent(tpl_fail, 0.8, timeout=0) is not None:
            print("检测到「战斗失败」弹窗，点击空白处关闭。")
            dismiss_popup()
            random_sleep()
            if _wait_tower_page(4.0):
                return True
            continue

        # 已经在玩法目录 / 主界面：直接重进。此时再点 exit 会把界面退到更外层
        # （2026-11-24 实机就是在目录页连点 exit/exitck，越退越远）。
        if (find_center_silent(tpl_catalog_title, 0.8, timeout=0) is not None
                or at_main_interface()):
            if _reenter_tower():
                return True
            continue

        wait_and_click(tpl_exit, "exit", 0.8, timeout=2.0)
        wait_until_loaded(10.0)
        if _wait_tower_page(6.0):
            return True

        wait_and_click(tpl_exitck, "exitck", 0.8, timeout=2.0)
        wait_until_loaded(10.0)
        if _wait_tower_page(6.0):
            return True

        # 2026-11-09 实机：层内页面连续退两次会退过头到主界面（此时 caidan 可见），
        # 扫荡按钮在女神塔页面里，再退只会越走越远——下一轮开头会重新进入。
        # 2026-11-10 实机：重进的这一次点击同样被吞过，代码却当成已进去，随后在玩法目录
        # 里找扫荡按钮失败 → 整任务判失败。`_reenter_tower` 会校验塔页面已打开。

    print(f"回退 {max_attempts} 次后仍未确认女神塔页面")
    return False


def flow_nvshenta(auto_configure_lineup=False):
    """
    功能：女神塔挑战
    
    入口：当前在游戏主界面。
    
    流程：
    1. 点击 wanfamulu 进入玩法目录
    2. 点击 nvshenta 进入女神塔界面
    3. 循环挑战：
       - 点击 nvshentiaozhan 挑战
       - 点击 zhandou 战斗
       - 如果识别到 nvshentaxiayiceng，点击进入下一层，继续挑战
       - 如果识别不到 nvshentaxiayiceng，挑战结束
    4. 回退到女神塔页面（登顶后无下一层，逐层点 exit/exitck 退出）
    5. 点击 nvshentasaodang 扫荡
    6. 点击 nvshentasaodangmax 选择最大扫荡次数
    7. 点击 nvshentasaodang 确认扫荡
    8. 点击 dianjikongbaichuguanbi 关闭扫荡结果
    9. 点击 exit 退出女神塔
    10. 调用 jiance.py 检测礼包弹窗
    """
    
    # 1. 点击 wanfamulu 进入玩法目录
    if not open_wanfamulu(threshold=0.7, timeout=8):
        print("点击 wanfamulu 失败")
        return False
    random_sleep()
    
    # 2. 点击 nvshenta 进入女神塔界面
    # 2026-11-13 实机：09:02:46 点完卡片仍停在玩法目录，旧实现却认定已进入，
    # 接着 6 秒盲等扫荡按钮 + 15 次轮询挑战按钮全部落空（合计约 19 秒），
    # 最后靠用户手动点进去才继续。_tower_page_open 早已存在，但此前只在
    # _back_to_tower_page 的「重进」分支使用，首次进入漏了这一层校验。
    if not click_and_confirm(tpl_nvshenta, "nvshenta", _tower_page_open,
                             attempts=2, find_timeout=6.0, confirm_timeout=10.0):
        print("点击 nvshenta 后未确认进入女神塔页面（可能仍停在玩法目录）")
        return False
    random_sleep()

    # 2.5 检测当前界面状态：判断是挑战界面还是扫荡界面
    # 如果直接识别到扫荡按钮，说明已经通关
    # 入口已由 click_and_confirm 确认页面打开，这里只留一小段渲染余量即可，
    # 不必再拿 6 秒去等一个「可能根本不在这个页面」的按钮。
    pos_saodang = find_center_silent(tpl_nvshentasaodang, 0.8, timeout=2.0)
    if pos_saodang:
        print("检测到扫荡按钮，已通关")
        # 计算扫荡按钮下方的区域
        # 从扫荡按钮下方0像素开始，宽度为整个屏幕，高度为300像素
        screen_width = screenshot_bgr().shape[1]
        _saodang_x, saodang_y = pos_saodang
        # 计算下方区域：从扫荡按钮下方0像素开始，宽度为整个屏幕，高度为300像素
        search_region = (0, saodang_y, screen_width, 300)
        print(f"在扫荡按钮下方区域 {search_region} 检测回祭标识...")
        
        # 优先检测 jingzhihuiji，识别到则直接退出
        pos_jingzhi = find_center_silent(tpl_jingzhihuiji, 0.8, region=search_region)
        if pos_jingzhi:
            print("检测到精致回祭标识，直接退出")
            if not wait_and_click(tpl_exitck, "exitck", 0.8):
                print("点击 exitck 失败")
                return False
            random_sleep()
            # 调用 jiance.py 检测礼包弹窗
            print("开始检测礼包弹窗...")
            check_and_handle_libao()
            print("礼包弹窗检测完成")
            return True
        # 检测 nvshentahuiji，识别到则执行扫荡
        pos_huiji = find_center_silent(tpl_nvshentahuiji, 0.8, region=search_region)
        if pos_huiji:
            print("检测到女神塔回祭标识，执行扫荡")
            return do_saodang_and_exit()
        else:
            print("未检测到任何回祭标识，直接退出")
            if not wait_and_click(tpl_exitck, "exitck", 0.55):
                print("点击 exitck 失败")
                return False
            random_sleep()
            # 调用 jiance.py 检测礼包弹窗
            print("开始检测礼包弹窗...")
            check_and_handle_libao()
            print("礼包弹窗检测完成")
            return True
    
    # 2.6 新版「迅疾秘藏」样式：层卡片 + 「一键碾压」，没有挑战/扫荡长条按钮
    pos_nianya = _yijiannianya_visible()
    if pos_nianya:
        return _crush_and_exit(pos_nianya)

    # 3. 循环挑战
    challenge_count = 0
    
    # 第一次挑战需要点击挑战按钮
    challenge_count += 1
    print(f"开始第 {challenge_count} 层挑战")
    
    # 点击 nvshentiaozhan 挑战
    if not wait_and_click(tpl_nvshentiaozhan, "nvshentiaozhan", 0.8):
        # 可能是已通关但扫荡按钮渲染慢：再试一次扫荡（2026-11-08 实机踩过）
        if find_center_silent(tpl_nvshentasaodang, 0.8):
            print("挑战按钮未出现但扫荡按钮可见，改走扫荡")
            return do_saodang_and_exit()
        print("点击 nvshentiaozhan 失败")
        return False
    random_sleep()
    # 可选：挑战前尝试自动采用通关阵容（检测并点击 tongguanzhenrong / yijiancaiyong）
    if auto_configure_lineup:
        if try_auto_configure_lineup():
            print("【女神塔】已自动采用通关阵容。")
        else:
            print("【女神塔】未检测到通关阵容入口，跳过自动配置。")

    # 点击战斗入口（普通「战斗」按钮，或替代出现的「一键碾压」）
    entry_name, entry_pos = wait_for_battle_start()
    if entry_pos is None:
        print("未找到战斗入口（zhandou/一键碾压），女神塔流程结束")
        return False
    if entry_name == "yijiannianya":
        print("检测到一键碾压按钮，点击后直接结算本层")
    send_coord(entry_pos[0], entry_pos[1])
    random_sleep()
    
    # 定义战斗标记模板
    tpl_nvshenta_zhandou_biaoji = get_template_path("nvshentazhandoubiaoji.png")
    
    # 等待战斗结束：检测战斗标记消失
    print("等待战斗结束...")
    battle_end = False
    start_time = time.time()
    no_battle_time = 0
    
    while time.time() - start_time < 30:  # 最大等待30秒
        # 检测战斗标记
        pos_battle = find_center_silent(tpl_nvshenta_zhandou_biaoji, 0.8)
        if not pos_battle:
            # 未检测到战斗标记，累计时间
            no_battle_time += 0.5
            if no_battle_time >= 5:
                # 5秒内检测不到战斗标记，认为战斗结束
                print("5秒内未检测到战斗标记，开始检测下一层按钮...")
                pos_next = wait_for_appearance(tpl_nvshentaxiayiceng, "nvshentaxiayiceng", 0.8, timeout=10.0)
                battle_end = True
                break
        else:
            # 检测到战斗标记，重置计时
            no_battle_time = 0
        time.sleep(0.5)
    
    if not battle_end:
        print("战斗超时，未检测到战斗结束")
        pos_next = None
    
    if not pos_next:
        print("未检测到下一层按钮，挑战结束")
    
    # 后续循环直接点击战斗按钮
    while pos_next:
        challenge_count += 1
        print(f"开始第 {challenge_count} 层挑战")
        
        # 点击下一层
        send_coord(pos_next[0], pos_next[1])
        random_sleep()
        # 可选：挑战前尝试自动采用通关阵容（检测并点击 tongguanzhenrong / yijiancaiyong）
        if auto_configure_lineup:
            if try_auto_configure_lineup():
                print("【女神塔】已自动采用通关阵容。")
            else:
                print("【女神塔】未检测到通关阵容入口，跳过自动配置。")

        # 点击战斗入口（普通「战斗」按钮，或替代出现的「一键碾压」）
        entry_name, entry_pos = wait_for_battle_start()
        if entry_pos is None:
            print("未找到战斗入口（zhandou/一键碾压），挑战结束")
            break
        if entry_name == "yijiannianya":
            print("检测到一键碾压按钮，点击后直接结算本层")
        send_coord(entry_pos[0], entry_pos[1])
        random_sleep()
        
        # 定义战斗标记模板
        tpl_nvshenta_zhandou_biaoji = get_template_path("nvshentazhandoubiaoji.png")
        
        # 等待战斗结束：检测战斗标记消失
        print("等待战斗结束...")
        battle_end = False
        start_time = time.time()
        no_battle_time = 0
        
        while time.time() - start_time < 30:  # 最大等待30秒
            # 检测战斗标记
            pos_battle = find_center_silent(tpl_nvshenta_zhandou_biaoji, 0.8)
            if not pos_battle:
                # 未检测到战斗标记，累计时间
                no_battle_time += 0.5
                if no_battle_time >= 5:
                    # 5秒内检测不到战斗标记，认为战斗结束
                    print("5秒内未检测到战斗标记，开始检测下一层按钮...")
                    pos_next = wait_for_appearance(tpl_nvshentaxiayiceng, "nvshentaxiayiceng", 0.8, timeout=10.0)
                    battle_end = True
                    break
            else:
                # 检测到战斗标记，重置计时
                no_battle_time = 0
            time.sleep(0.5)
        
        if not battle_end:
            print("战斗超时，未检测到战斗结束")
            pos_next = None
        
        if not pos_next:
            print("未检测到下一层按钮，挑战结束")
    
    print(f"总共挑战了 {challenge_count} 层")
    
    # 4. 回退到女神塔页面（登顶后只有「再次挑战」，需先回退再执行扫荡）
    if not _back_to_tower_page():
        print("登顶后未能回到女神塔页面，无法执行扫荡")
        return False
    random_sleep()

    # 4.5 新版界面只有「一键碾压」：直接碾压，不走旧扫荡流程
    pos_nianya = _yijiannianya_visible()
    if pos_nianya:
        return _crush_and_exit(pos_nianya)

    # 5-10. 执行扫荡并退出
    if not do_saodang_and_exit():
        return False
    
    print("女神塔流程结束")
    return True

if __name__ == "__main__":
    flow_nvshenta()
