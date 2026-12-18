# 共同状态与技能分配

用于人工条件分析，不是游戏引擎，没有模拟次数或实测分支概率。

先写当前兵线与五人位置、已取得的前置状态、仍可用的技能，再顺着双方行动判断收益。清线速度、转线先后、先到能否占住入口分别需要依据。锁住一个人之后，看谁能在控制窗口内补伤害、谁承担失去的保护，以及对方是否能放弃接团。后期上限不能回填开局。时间或代价不清时保留几种走法，在相应维度独立估分。

每个主观阶段说明四件事：共同起点、己方可实行的行动、对方可负担的合理回应，以及这个阶段实际多拿到的兵线、位置、资源或退路。同一技能跨阶段可复用，须说明此轮重新具备的条件。若本轮唯一作用是迫使对手绕行或利用已交技能的空窗，就记录这部分结果。

每个场景只有一份shared_state，交代同阶段经济/装备预算、兵线、视野、位置、到场人数及目标；resources记录大招、怒气、能量/冲锋、闪现等。缺数值标未知或分支，不假装齐备。拒绝接团的代价也要说明。

双方给行动、合理回应与失败路径。一个分支中每个关键资源分配一个主要任务：宫本同一次大招不同时锁大司命和苍；项羽控制用于先手后不能仍当留存保护。下一轮继承技能/位置；不同合法分支可使用同名资源，但不能将最好结果相加。

effect_ledger保存id、actors、targets、target_mode、primary_dimension、mechanism、constraint、source_url。主归属明确，其他维度可引用但需解释新增结果和共同成本；不能换id重述同一收益。相同技能可以有多个真实结果，不凭英雄名相同就判重复。

新完整年总报告按[五人实际克制契约](team-counter.md)扩展这份 ledger，补类型、对方回应和净效果。各分支用 `effect_refs` 引用它，统一资源 token；`team_counter` 派生克制图与克制轴，其他维度和十人发挥率引用同一记录。旧 `assessment` 的仅结构审查仍保留，新契约由 `team_counter.py` 额外核验，不将通过标为战术已验证。

## 当前JSON接口

assessment含version、score_use=audit_only、verdict、short_verdict、basis、confidence_note、blockers；hero_notes覆盖十英雄，dimension_readout为六项方向描述。

common_scenarios每项含id/title/shared_state/resources/blue_action/red_action/increment/branches；branch含id/condition/outcome/conclusion/resource_claims(token/purpose)。outcome只用blue_edge、red_edge、close、unresolved；不填概率。effect_ledger记录机制范围与资源约束。

[assessment_review.py](../scripts/assessment_review.py)只核字段、英雄、重复id及同一分支重复token，不能识别改名重复、虚构状态或错误机制。structure_checked=true时，mechanisms_validated、weights_validated、prediction_validated仍为false。

当前无凭结构检查授予“已验证评分”的流程；score_use只能audit_only。新 BP 可给双方 roles、完整 assessment 和 presentation。程序按年总快照生成已知位置的英雄分；其他维度缺项时展示可用的基础轴和条件分析。

统计核对、网页技能文本、比赛服对应、分析者推断、外部验证分开。官网别名页无日期时不能锁历史服；视频读标题、简介、硬字幕或完整口述分别标明。搬运不冒称原作，自述不自动成为联盟身份核验。
