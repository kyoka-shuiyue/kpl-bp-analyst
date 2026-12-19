# KPL BP 分析师

给一张《王者荣耀》选禁截图，或直接列出双方五路英雄。看谁能先手、谁能跟上，以及对方怎样打断这套配合。

[![广州 TTG 对上海 EDG.M 的白金战报演示，点开关羽的选禁数据，悬停六维图，再查看双向克制与反制](assets/readme/bp-demo.gif)](assets/readme/report.webp)

[查看完整战报首屏](assets/readme/report.webp) · [静态六维图](assets/readme/hero.svg) · [五路强度榜](references/role-strength-rankings.html) · [淘汰赛复测](references/playoffs.md)

## 先看一局

广州 TTG 对上海 EDG.M，第 2 局。蓝方有关羽绕后，红方有宫本武藏锁定后排。**如果宫本先交大招，谁还留着技能拦住关羽？** 打开报告看克制链，再点顶部胜率条，逐项核对双方为开团和保护各付出了什么代价。

内置复盘的阵容分为 **70.6 对 76.1**，换算后蓝方 48%、红方 52%。这是双方执行水平相当时的模型估计。示例采用赛后归档的统计，不能当作当时的赛前预测。

## 在本机打开

[下载 ZIP](https://github.com/kyoka-shuiyue/kpl-bp-analyst/archive/refs/heads/main.zip) 并解压，或用 Git 克隆。脚本只依赖 Python 标准库，建议使用 Python 3.11 或更高版本。在仓库根目录运行下方命令。

```sh
python -B -X utf8 scripts/render_report.py --preview --output kpl-preview.html
```

用浏览器打开 `kpl-preview.html`。点英雄查分，点胜率看计算过程，点「导出首屏」保存 PNG。五路榜也要在下载后打开，GitHub 文件页只展示源码。

**头像与离线使用**　命令行默认按需从腾讯官方图源获取图片，校验后保存在本机。首次使用可运行 `python -B -X utf8 scripts/cache_portraits.py --all` 预存全部图片。生成战报时加 `--offline` 可禁止联网，尚未缓存的英雄显示姓名字徽。[图源和使用说明](NOTICE.md)

## 用自己的阵容

在支持本地 Skill 的助手里，将仓库目录命名为 `kpl-bp-analyst`，放到该助手的技能目录，保留根目录的 [SKILL.md](SKILL.md)。附上截图，或按对抗路、打野、中路、发育路、游走的顺序给出双方英雄。

> 用 $kpl-bp-analyst 分析这局 BP。双方执行水平相当。先核对十人分路，再解释第一波团谁先手、谁负责反打。给出整局和第 6、12、18 分钟均势时的最终胜率，导出 HTML 和首屏 PNG。

截图需要支持读图的助手。独立脚本可以读取[完整评分输入](references/data/example-matchup-annual-platinum.json)，把上面的 `--preview` 换成 JSON 文件路径即可。战术分项包含人工判断，[评分说明](references/scoring.md)列出了每一项的依据。

## 分数从哪里来

| 要查的问题 | 使用的证据 |
| --- | --- |
| 关羽为什么是 8.95 分？ | 截至 11 月 8 日，232 个普通局中对抗路选用 61 次，有效禁用 111 次。[英雄分公式](references/annual-coach-strength.md) |
| 画面里的 52% 怎么读？ | 阵容六维 55 分、战术补充 15 分、主观推演 30 分，合计后比较双方占比。[分时推演](references/phase-outlook.md) |
| 赛前能用哪些数据？ | 按小局截断，只用更早日期和本系列已结束的小局。仅有日期则排除当天。[数据清单](references/data/manifest.json) |

单英雄查询加 `--stability`，可并看主分、机会校正分，以及逐个移除系列后的波动范围。

```sh
python -B -X utf8 scripts/annual_coach_strength.py --hero 关羽 --role 对抗路 --stability
python -B -X utf8 scripts/query_lineups.py --heroes 敖隐 张飞 --before-game 2026110801-G6
```

## 只查季后赛英雄分

2026 年总淘汰赛中，鲁班大师游走位只上场 4 次，却被有效禁用 74 次。主分 **9.40**，机会校正分 **9.36**。这说明教练很少放出他。仅凭 4 次出场，还很难判断他能给队伍带来多少胜率提升。

```sh
python -B -X utf8 scripts/playoffs.py --individual --hero 鲁班大师 --role 游走
python -B -X utf8 scripts/playoffs.py --individual --hero 沈梦溪 --role 中路 --before-game 2026111401-G6
```

第一条查整段 79 局，第二条只用总决赛第 6 局之前的季后赛记录。`sensitivity.opportunity.score` 排除双方都已用尽该英雄的局，再估算多放出一次且无人选禁时的分数。校正分仅供个人查分参考，五路榜和阵容评分沿用主分。[查看个人分复测](references/playoffs.md#个人分复测)

## 复算 2026 年总淘汰赛

```sh
python -B -X utf8 scripts/playoffs.py --track
```

淘汰赛含总决赛共 14 个系列。排除 6 局巅峰盲选，全部 79 个普通局都计入分母。专项方向判断独立于上面的阵容评分，使用选人轮次、此前已用英雄和同系列上局信息。

| 历史回放 | 命中 | 命中率 |
| --- | ---: | ---: |
| 查看同批赛果后确定五项规则 | 56 / 79 | 70.89% |
| 每个系列开始前仅按此前表现选择五项子集 | 48 / 79 | 60.76% |

第一行有 21 次误判和 2 次持平，持平不记对。两种方法的候选范围都受已知结果影响。**这批数据不能证明新比赛能达到 70%。** 分路采用战报登记值，赛前未必能看清所有摇摆位。[逐局依据和限制](references/playoffs.md)

<details>
<summary>单局复查、旧版对照和回归测试</summary>

```sh
python -B -X utf8 scripts/playoffs.py --game 2026110101-G3 --stability
python -B -X utf8 scripts/playoffs.py --track --paired
python -B -X utf8 -m unittest discover -s tests
```

`all_games` 是全体结果，`selection_control` 记录各系列开始前的选型。年总英雄主库截至 2026 年 11 月 8 日，独立淘汰赛档包含 11 月 14 日的总决赛。

</details>

## 许可

非官方分析工具。原创代码与文档按 [MIT](LICENSE) 开源。游戏图像、标志及第三方资料的来源与范围见 [NOTICE](NOTICE.md)。
