---
name: kpl-bp-analyst
description: "分析王者荣耀 KPL 年总 BP、截图、英雄分路强度和五路排名。按同等职业执行估计整局及三个均势时点的最终胜率，解释五人克制、联动、个人发挥率，交付白金 HTML 和 PNG。支持赛前回放与稳定性复测。"
---

# KPL BP 分析师

单英雄查同届同路原数。十人看双方赢法和反转条件。假设双方职业执行与熟练度相当，计入阵容配合难度。选手名只供辨认。

改强度或恢复 UI 时沿用该局，重算十人和基础轴。只问算法就直接回答。命令在 Skill 根目录运行。

## 截图与赛前边界

- 直接读已可见附件，仅有本地路径才打开原图一次。目标 60 秒内先报两侧十人和疑点，再查 Ban、统计、制图。按看图者从左到右，左侧通常是对抗、打野、中路、发育、游走，右侧逆序。职责异常时集中核一次[头像和模糊图处理](references/fast-recognition.md)。名册与别名可离线查，缺真实图时的姓名字徽不能用于认图。排布不能证明 Pick 顺序，临时选手名不能证明分路。
- 按 [manifest](references/data/manifest.json) 选档。问最新先对官方赛程和最后完赛小局，列截止日、系列、普通局和另列的巅峰局。核实后才更新 `latest_verification`，仅同范围显示复核标记。[已有证据与缺口](references/current-evidence.md)
- 赛前有小局编号用 `--before-game`，计更早日期和当日同系列前局。只知日期用 `--before-date YYYY-MM-DD`，排除整天。查分、榜单、查组合与制图共用边界。输入用 `before_game` 或 `before_date`，两者互斥。固定 `statistics_snapshot` 或 `--snapshot`，记录实际截止，区分后补分路和当时已知信息。库外比赛用真实日期，不猜小局号。
- 新预测带 `game_id` 时自动切到本局之前，只有比赛日则切到当天之前。检查小局别名、模式、日期、双方选人和已知分路。错局、冲突先纠正，不能借赛后快照补分。历史无新模型标记且未给边界的报告按原快照复刻，注明赛后口径。明确限制不添加素材时保持统计、清单和图片原样。

## 英雄与五路榜

`python -B -X utf8 scripts/annual_coach_strength.py --hero 敖隐 --role 发育路 --stability`

主分仅计当届年总普通局实际分路选用、有效禁用和达标后小幅胜率修正。技能、搭档、对手、夏季赛、选手不入分。查个人并列主分和[机会校正分](references/annual-coach-strength.md)（10 分制，保留两位），报本路选胜负、全路选禁及 BP 分母、禁用贡献和可选局数。重视度不等于赢面。榜单和阵容仍用主分。

2026 季后赛用 `scripts/playoffs.py --individual`，可加 `--hero`、`--role`、`--before-game`，不混整届及千强。缺本路记录留原数，强度待核。整届不足 5 场或未知按[口径](references/data-protocol.md)另列不晚于边界的千强日期和来源，要求省略加 `--no-peak1000`。波动报逐系列留一范围、缺分及门槛切换次数。

[白金五路榜](references/role-strength-rankings.html)与 [JSON](references/role-strength-rankings.json) 由 [role_rankings.py](scripts/role_rankings.py) 生成。各路按主分降序，同显示分并列，筛选不重排。`role_rank` 是选用次数名次，仅作修正门槛。BP 率为全路选禁之和除以普通局数，本路出场率为本路选数除以普通局数减实际禁数。跨路共享禁数，不共享出场次数。[榜单维护](references/role-rankings.md)

## 完整 BP

1. 按[分析规范](references/bp-analysis.md)核分路、可用池和轮次。`scripts/query_lineups.py --game 2026102201-G1` 查四阶段成员及来源。双选内部次序须有时序证据。巅峰只列双方盲选。查组合用 `--heroes`、`--versus` 和同一赛前边界。选人相符仍须看 `role_status`。
2. 新输入使用 `team_counter` 的 `team-counter-v2`、`prediction_model: outcome-gap-v1`。从双方共享的兵线、经济、视野、位置和技能状态出发，分别评直接限制、体系限制、合理反制后的净效果。克制图、雷达和发挥率用同一组场景与效果。允许无明确克制，不数箭头。[五人克制](references/team-counter.md) · [共同场景](references/assessment-v6.md)
3. 逐项给出双方动作与代价。同一技能在同一分支只用一次，分别分配保护与先手、带线与到场。开团能接触，后排能否跟上、能多拿多少兵线、输出时间、龙塔要分别核实。同一次停火只记一次。拒团、消耗、分推也要写回应、接续和退路。[实际收益](references/payoff-review.md)
4. 十人分别给[发挥率](references/lineup-realization.md)。以自身理想适配为 100%，说明职责、队友支撑、对手限制、约数和条件区间。它独立于胜率和队内份额，不乘入总分。证据不足可待评。
5. [阵容评分](references/scoring.md)沿用十四项。指标 70 分含六维 55 和补充 15，其中五位年总分均值贡献 15，其余含人工机制评级。主观 30 分评开局、首团、中后期、调整。按作用范围、频度、代价连续给分，正式克制三子项按半分。复刻含 `effect_review` 或 `rating_frame` 的输入才保留[实验标记](references/effect-review.md)。
6. 运营用 `operations-v1`，兵线、转线、视野、牵制、交换逐项给依据。开局线野只看首轮，推进看双方已到位后的转化。带线旧三项保留旧名旧分。联动写动作次序、资源窗口与失败退路。
7. 完成整局和[三段均势最终胜率](references/phase-outlook.md)，使用 `phase_outlook.version: even-state-v1`。从 6、12、18 分钟均势推到终局，按赛前同版本同路常见出装评控制、伤害和反转条件。四份原分一起封存，分别按 70/30 换算。关键条件齐备就把其余评级做完，真缺资料说明影响。

## 结论与交付

首屏、总分、结论共用未舍入预测。列双方分差和胜率相差的百分点，指出主导分项与能推翻它的情形。检查把一项优势抹平是否改变方向。若会，写清所依赖的具体动作和失败后果。文字与计算冲突先复查证据，不能按预期胜负改分。正式参数须早于本场，放大试算与正式结果分开。

用 `presentation.conclusion` 写总体倾向和条件、2–4 条含反制的理由、一个观察点。用 [render_report.py](scripts/render_report.py) 生成[白金弧面报告](assets/templates/annual-report.html)，左右各五张英雄卡，中央总分和六维，下方克制链。整局与三段条同面板，蓝左红右，各自可点开计算依据。依次检查总览、结论、BP 过程、克制、联动、评分、推演。命令行缺图时按清单从官方图源补齐，离线用 `--offline`。浏览器导出并目视核验首屏 PNG，和 HTML 一起交付。`--preview` 可复查旧样例。[验收](references/visual-output.md)

## 复测

按[隔离规则](references/validation-protocol.md)验证。复刻用封存输入，重评只看匿名赛前事实，封存原分和预测后才看旧判断与赛果。按整系列隔离，报告首评命中、全体覆盖、待评、翻向和概率平方误差，旧例算回放。试占比用 [compare_weights.py](scripts/compare_weights.py) 固定原分并列 60/70/80%，正式仍为 70/30。[2026 季后赛](references/playoffs.md)用 `scripts/playoffs.py --track`，只按淘汰赛全 79 局判定，持平不记对。说明同批选型与前推差异，实战方向不改阵容分。

查[赛事规则](references/tournament-rules.md)和[专家原作](references/expert-source-audit-v6.md)时核版本。v3、v4、v5、pure 仅复刻指定历史输入。
