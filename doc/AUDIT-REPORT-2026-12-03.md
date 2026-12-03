# 项目审计报告（2026-12-03）

> 审计对象：`afk-journey-merlin-auto`（HEAD `5e96b78`）
> 审计方式：代码/文档通读 + 自动化检查（compileall、pytest 530 条、ruff 基线、markdownlint、AST 死代码扫描）+ 实机现场复核。
> 结论：**6 项可执行问题已在本次修复，2 项结构性重构明确列为「接受风险」不做，8 条审计代理误报已核实排除。** 本轮结束后无未处理的已知缺陷。

## 1. 现状

- **规模**：根目录 38 个 Python 模块、约 16,400 行；测试 75 个 `test_*.py`、530 条用例；模板 482 张（5.4MB）；文档 7 篇（含本报告）。
- **结构**：扁平模块布局——`common.py` 基础设施（截图/模板匹配/SendInput/恢复）、`Goldenhandmaidens.py` GUI 与调度、每个玩法一个模块（`push.py`、`flow_tower.py`、`mimengzhiyu.py` 等）。`goldenhandmaidens.spec` 用 `glob("*.py")` 自动收集，新增模块无需手改 spec。
- **质量门禁**：`build.ps1 check` = compileall + pytest + ruff 逐文件基线比对；提交前钩子做密钥扫描 + flake8 + ruff + markdownlint；推送前跑全量 pytest。
- **运行态**：2026-12-03 早间定时任务全部成功；12-02 的锁屏、家园阈值、点击特效、截图异常修复已实跑验证。

## 2. 问题清单（已核实）

| # | 严重度 | 位置 | 问题 | 影响 | 状态 |
| --- | --- | --- | --- | --- | --- |
| 1 | 高（环境） | `%APPDATA%\Roaming\orphan-audit\hooks\oa_import_hook.py` + `site-packages\oa_import_hook.pth` | 08:33 安装的导入审计钩子在 site 初始化早期加载 `importlib.machinery`，父包 `importlib` 未回挂该属性；之后 `import pytest` 在 `_pytest/assertion/rewrite.py` 直接 `AttributeError: module 'importlib' has no attribute 'machinery'` | 整个 pytest 门禁失效，`build.ps1 check` 无法运行 | **已修复**：钩子加载子模块后立即 `importlib.machinery = sys.modules["importlib.machinery"]`；验证 `pytest 9.1.1`、smoke 4 passed |
| 2 | 中（工程） | `requirements-dev.txt` | 声明了 pytest/ruff/pyinstaller，但提交前钩子还会调用 `flake8`；新机器按文档安装后 flake8 缺失，钩子会静默降级为只跑 ruff | lint 门禁在不同机器上不一致，问题可能漏过 | **已修复**：补 `flake8==7.4.1` |
| 3 | 中（工程） | 仓库根目录 / `.git/hooks/` | `pre-commit` / `pre-push` 只存在于本地 `.git/hooks`，仓库内没有 `hooks/` 模板 | 新克隆或换机后提交/推送门禁全部丢失，且无法复现 | **已修复**：新增 `hooks/pre-commit`、`hooks/pre-push` 模板 + CLAUDE 安装说明 |
| 4 | 低（代码） | `flow_migong.py:76-95`、`nvshenta.py:216`、`warehouse.py:351/462` | 死代码/未接线常量：`find_any_mg`、`find_all_mg`、`_wait_saodang` 无任何调用；`HERO_MATCH_THRESHOLD` 标注「可按需要再调」但匹配实际用字面量 0.6，调它无效 | 误导维护者，增加阅读成本 | **已修复**：删两个函数与 `_wait_saodang`；`HERO_MATCH_THRESHOLD` 接回默认阈值（值仍为 0.6，行为不变），ruff/compileall 通过 |
| 5 | 低（文档） | `README.md` §14 定时运行 | 未写「运行期间保持系统/显示器唤醒」这一 12-02 新增行为 | 用户不知道锁屏防护机制，遇到锁屏仍会误判为程序问题 | **已修复**：补运行期唤醒说明 |
| 6 | 高（工程） | `build.ps1:55-61` | `--basetemp` 只创建最后一级目录，而 `clean` 会删掉 `.pytest_tmp`；新克隆或刚 clean 完直接 `check`，530 条用例全部 `FileNotFoundError` | 「干净环境跑门禁」必失败，且报错看起来像测试代码坏了 | **已修复**：pytest 前显式 `New-Item` 建 `.pytest_tmp` 父目录；按「clean → check」顺序验证 |

### 已核实为非问题（审计代理误报，勿重复排查）

| 误报 | 核实结论 |
| --- | --- |
| `updater.py` 指向上游、会覆盖本 fork | 错误。`updater.py:25` 明确默认 `schalkiii/afk-journey-merlin-auto`，注释写明绝不拉上游 |
| `doc/AUDIT-REPORT-2026-11-07.md` 已删除、README/CHANGELOG 死链 | 错误。文件仍在（44KB），README 模块清单与 `.py` 实际文件一一对应，无死引用 |
| `.gitignore` 未忽略 `config.json` | 错误。第 22 行就是有效的 `config.json` 忽略规则；注释在第 21 行 |
| README 说家园愿望单结束回主界面，与「必须排最后」矛盾 | 错误。README L401-403 已明确写「仍建议放最后一位」，并说明调度层会 `ensure_main_interface()` 校验 |
| `wait_and_click` 用 `print` 会绕过 GUI 日志 | 错误。GUI 运行时 `sys.stdout = _StdoutTee(...)`（`Goldenhandmaidens.py:2583`），print 与 log 都进入同一日志面板 |
| `common.py` / `GoldenHandmaidens.py` 是上帝模块，应拆分 | 见第 4 节「接受风险」；拆分收益低于回归风险 |
| 测试 `test_recover_clicks_wish_exit_button` 是弱断言 | 错误。该用例只在点击坐标等于 `(787,675)` 时才把状态置真，已间接校验点击目标 |
| `pytest --version` 崩溃是项目问题 | 错误。根因是外部 orphan-audit 钩子（见问题 1），项目代码无关 |

## 3. 改进建议（本轮执行）

| 优先级 | 建议 | affected_files | 验证方式 | 并行性 |
| --- | --- | --- | --- | --- |
| P0 | 修复 orphan-audit 钩子（已做） | 外部 `oa_import_hook.py` | `python -m pytest --version`、`pytest tests/test_smoke.py -q` | 已完成 |
| P0 | `build.ps1` 在 pytest 前创建 `.pytest_tmp` 父目录 | `build.ps1` | `build.ps1 clean` 后再 `build.ps1 check`，530 条全绿 | 与其它项串行（同一构建脚本） |
| P1 | `requirements-dev.txt` 补 `flake8==7.4.1`，注释说明与 ruff 的分工 | `requirements-dev.txt` | `python -m flake8 --version`；`build.ps1 check` 仍绿 | 可并行（文件不重叠） |
| P1 | 新增 `hooks/pre-commit`、`hooks/pre-push` 模板；CLAUDE.md 补安装命令 | `hooks/pre-commit`、`hooks/pre-push`、`CLAUDE.md` | 在临时克隆里 `cp hooks/* .git/hooks/` 后提交一次，钩子输出正常 | 与 P1 的 CLAUDE.md 修改串行 |
| P2 | 删除 `flow_migong.find_any_mg/find_all_mg`、`nvshenta._wait_saodang`；`warehouse.HERO_MATCH_THRESHOLD` 接回默认阈值 | `flow_migong.py`、`nvshenta.py`、`warehouse.py` | `python -m pytest tests/ -q`、`ruff check` | 可并行（文件不重叠） |
| P2 | README §14 补「运行期保持唤醒 / 全黑只等待」 | `README.md` | markdownlint 零 error | 可并行（文件不重叠） |

## 4. 接受的风险（明确不做）

| 项 | 理由 |
| --- | --- |
| `common.py`（2227 行）/ `Goldenhandmaidens.py`（2931 行）拆分 | 两者分别承载设备交互底层与 GUI/调度；拆分需要重排大量真实设备耦合代码，回归风险远高于可读性收益。已有 530 条行为用例、失败现场与恢复流程兜底。 |
| 根目录 38 个模块的扁平布局 | PyInstaller spec、`from common import ...`、文档模块地图都依赖当前布局；迁移收益低且会破坏构建。 |
| CHANGELOG 234KB 单文件 | 按时间线保留、可全文搜索；拆分/归档会打断历史引用，收益低。 |
| 未引入覆盖率门禁 | 项目以「行为用例 + 负验证 + 真实失败现场」为质量手段；覆盖率为 0 不等于无缺陷。若后续引入，先加 `coverage` 到 dev 依赖并做非阻断报告，不直接卡门禁。 |

## 5. 验证与收尾

1. `build.ps1 check`：compileall + pytest（530 条）+ ruff 基线逐文件比对。
2. `markdownlint README.md CHANGELOG.md CLAUDE.md doc/*.md`：零 error。
3. 代码改动后重打包 `dist/goldenhandmaidens.exe`，记录时间/大小/SHA256。
4. 提交并推送；`hooks/` 模板需在提交说明里写安装方式。
