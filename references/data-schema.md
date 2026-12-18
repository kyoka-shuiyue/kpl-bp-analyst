# 逐局数据契约

新完整年总输入在 `phase_outlook` 给出三个均势时点的独立评分，使用 `even-state-v1`。[时段、字段与估计目标](phase-outlook.md)给出 6、12、18 分钟开始的评法。计算结果与 `score_prediction` 并列。历史三段资料缺失时保留原整局结果。

日常完整分析显式使用 `prediction_model: outcome-gap-v1`、`team-counter-v2` 与原十四项直接评分。按指标70%＋主观30%汇总，省略实验字段 `effect_review` 和 `rating_frame`。年总评分输出的 `prediction_scope` 随报告说明同等执行前提。复刻逐笔计分或固定四阶段的历史输入时，分别沿用[原收益字段](effect-review.md)或[原起点字段](linear-review.md)。

## 当前快照

从 manifest.latest_snapshot 选取本届年总普通征召文件；分路与原数用同一截止日。每局保留系列、局号、实际队名、两侧选禁、胜方、真实分路或 null，以及逐局原始 URL。[当前数据](current-evidence.md)

## 2026-10-30 历史快照

这份历史快照包含179局全模式（截至10-29），draft_bp与lineups是177局普通BP，ultimate_bp为2局巅峰。Pr/O/K、职业分路指数与主BP率仅用177局。角色字段未知12次保持null，hypothesis只作分析假设不计分路P/W。新A/B导出明确a=blue、b=red，旧A/B文件不能套用此关系。输入结构与下文真实红蓝格式相同，v4评分样例见[data/example-matchup-20261030.json](data/example-matchup-20261030.json)。


## 历史v3完整BP集合

`annual-2026-full-bp-v3.json`兼容下述有真实红蓝的聚合器：159局、40系列，每局实际边色、胜方、5Pick+5Ban/侧及比赛时长。`blue/red.roles`来自跨源同局匹配；两处冲突保留null。`pick_order`、`ban_order`为null；`source_display_order`只保留图标展示，禁止当作实际选取顺序。

`coverage_complete=true`仅覆盖文件声明的阵容/胜方/边色/Ban集合/时长；不表示赛服补丁、资格全集或MVP完整。`coverage_evidence_url`提供赛程核对；统计聚合器会继续提示patch未知。Ban总集合重算与聚合一致，左右归属没有逐局官方录像独立复核。

英雄历史指标使用[hero_metrics.py](../scripts/hero_metrics.py)；当时的量表为formula_version=kpl-bp-v4-20261030，使用[score_bp.py](../scripts/score_bp.py)。历史六维、补充、推演及十英雄档案见[当时契约](scoring-v4.md)和[data/example-matchup-v4.json](data/example-matchup-v4.json)。历史v2/v3输入均不可直接套入。v4样例配套量表见[历史v4评分](scoring-v4.md)。

## 历史A/B库（2026-10-25新增）

`annual-2026-lineups-20261025.json`包含159局，位置已映射为中文，源位置另存`source_role`。`team_a_heroes`/`team_b_heroes`各有hero、hero_id、role；A/B是源队伍标签，实际红蓝未知，不能直接送入下述要求真实边色的旧聚合器。重复位置的两个role置null，保留原值。胜方以winner_team_id匹配，禁止默认a胜。

查询单英雄分路、同队双/三/五英雄或对立组合：

```text
python scripts/query_lineups.py references/data/annual-2026-lineups-20261025.json --heroes 哪吒 老夫子
python scripts/query_lineups.py references/data/annual-2026-lineups-20261025.json --heroes 鲁班大师 --versus 蒙犽
```

返回队伍侧出场数 `n`、去重小局数 `distinct_games`、W/L、分路、涉及队伍与逐局来源，含模式的输入另有 `by_mode`。0结果表示样本未观察，不填0%胜率。省略输入文件时，`--heroes` 使用最新普通局阵容库。最新快照的 `draft_phases` 另收四阶段的双方成员，使用 `--game` 可按库内小局 ID、官方系列号加 G 局号或腾讯 battle_id 查阅。旧版 A/B 阵容文件没有阶段表。

## 有真实红蓝的逐局BP格式

统计脚本仅接受已经核验/抽取的 JSON，不搜索网络，不将资料空缺填成事实。

```json
{
  "event": "明确赛事名",
  "retrieved_at": "YYYY-MM-DD",
  "coverage_complete": false,
  "expected_games": null,
  "heroes": ["英雄名"],
  "games": [
    {
      "game_id": "源唯一小局ID",
      "series_id": "源系列ID",
      "game_number": 1,
      "date": "YYYY-MM-DD",
      "stage": "擂台赛",
      "patch": null,
      "mode": "draft",
      "winner": "blue",
      "source_url": "https://公开小局来源",
      "blue": {
        "team": "队伍A",
        "picks": ["英雄1", "英雄2", "英雄3", "英雄4", "英雄5"],
        "bans": null
      },
      "red": {
        "team": "队伍B",
        "picks": ["英雄6", "英雄7", "英雄8", "英雄9", "英雄10"],
        "bans": null
      }
    }
  ]
}
```

- `draft` 普通征召/全局BP；`ultimate` 巅峰对决。未确定模式不能导入。
- `winner` 必须根据真实边色使用 `blue` 或 `red`；源只给A/B时先确认边色，不能猜。
- `patch`未知保留null。脚本按版本分层；未知层禁止声称当前比赛服趋势。
- `bans` null=未知，[]=明确空（普通征召的空值会触发提醒）。不填未见的Ban。
- `heroes` 可来自官方目录；未登场行只表示样本未观察。`coverage_complete` 必须有独立赛程对齐证据，且由脚本再检查 `expected_games`。
- `source_url` 是原始小局页面或数据集公开URL；如截图源须保留对应录像/公告定位，不能凭编造链接满足格式。
- 可附 `roles`、`pick_order`、`used_pool`、`eligible_heroes` 等；当前统计脚本不依据这些字段推断合法性，执行BP判断时另行使用。

完整 BP 报告可附独立的 `lineup_realization`；字段、待评与范围校验见[阵容发挥率](lineup-realization.md)。它是人工条件判断，不从逐局统计自动生成。

年总运营维度保留`blue/red.dimensions.sidelane`接口，以`model: "operations-v1"`启用五项综合运营。`parts`必须完整包含`wave_management/rotation_coordination/vision_control/map_pressure/resource_trade`五个0–10有限数；`evidence`恰有五条，每条的`part`分别对应一个子项，同时提供唯一`id`、`claim`、`status`及适用的场景/效果引用。权重与评价边界见[运营定义](scoring.md#运营能力operations-v1)。缺资料时省略整个维度，保留待评，不填半套子项。输出`dimension_models/dimension_labels/dimension_part_weights/dimension_notes`由计算器派生，统一雷达、表格及详情。旧三项输入按旧算法并标旧口径；两队一新一旧拒绝比较，需先重评，不能只换标题。

`presentation.conclusion`为HTML文字结论：`condition`为总体倾向的成立条件，`points`为理由列表（每项`title/text`，可选`sources:[{title,url}]`），`watch`为关键观察点。文本按纯文字转义，链接仅接受HTTP(S)。整体方向从已派生的`header_verdict`取得，不在此对象填写概率；该文案不参与任何评分计算。旧输入省略时保持原展示。

新完整年总报告另提供 [`team_counter`](team-counter.md)，复用 `assessment.common_scenarios/effect_ledger`，派生两边克制图和克制轴；同一来源不再另外填写 `counter_links/dimensions.counter`。其余维度依据与已评发挥率携带场景、效果引用。此模块不写入逐局统计库，不更改年总英雄公式；旧输入无此块时保持兼容。

新输入显式采用 `team-counter-v2`。分支分别登记 `effect_refs` 与可选 `context_effect_refs`，各条证据以同一场景内的资源和英雄为准。完整字段、默认状态与 v1 兼容方式见[五人实际克制](team-counter.md)。

年总 `compare()` 从完整分项输出 `score_prediction`。权重为指标 0.7、主观 0.3。新分析显式设置 `prediction_model: outcome-gap-v1`，在四阶段双方的 `scenario.delivery` 登记实际接续和收益，详见[阶段字段](payoff-review.md)。缺少整个分项可保持待评。新输出含实际方法、转换说明、日期适用状态、原比例与未舍入概率。旧输入沿用 `indicator70-judgment30-v1`。两方分项、总分、倾向、标题和概率都取同一结果对象。`calibrated=false` 表示没有足够证据证明长期概率准确性。[完整计算契约](scoring.md)

运行：`python scripts/aggregate_games.py games.json --output stats.json`。默认排除巅峰对决，`--include-ultimate`附入，仍单独显示镜像提醒；`--patch 版本`筛选；`--self-test`运行统计不变量与错误输入检查。

统计输出含英雄原始次数、明确分母、描述性Wilson区间、pair/trio/五人集合、队伍与来源记录、质量检查。它不会产生“哪边BP更好”的自动结论，也不会验证数据源是否真实或赛事官方可用英雄池。

## 五路强度榜输出

`annual-role-rankings-v1`包含`context`（沿用评分快照/范围）、`roles`（五路数组）、`unranked`（缺分路或分数）、`ranking_basis`和`scope_note`。每行保留年总原数与主分，新增强度`rank`及`low_sample`；原选用次数`role_rank`重命名为`pick_count_rank`以免混淆。只有HTML内嵌图片`assets`，可保存的JSON不重复图片。来源与重建见[分路排名](role-rankings.md)。
