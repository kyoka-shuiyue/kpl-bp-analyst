# v5评分契约（2026-10-31）

v5 总结构为六维55＋补充15＋推演30＝100。只修订英雄基础参考的性质与公式、补充双向英雄关系图；不通过改权重或贴榜保证预期英雄排名。[v4旧版](scoring-v4.md)保留原样。

## 1. 英雄基础机制分

按[机制量表](mechanism-strength-v5.md)，M＝35%职责完成＋25%稳定兑现＋20%通用工具＋20%位置经济适配。四因子均需依据，标准位置预算、中性伙伴/对手，相近职业熟练度；胜率、出场和Ban不直接参与M。该分是人工规则，不是统计拟合的独立实力。

每英雄保留role、strength=M、damage、tanking；后两项也明确为人工能力分。profile必须提供四因子mechanism_factors、逐项mechanism_evidence、scope_notes；strength_source为mechanism_baseline、rating_basis为analyst。职业同位置P/W/L、出场率与总体BP率另列，低样本千强补查只作独立旁证。

## 2. 六维与补充权重

各维标准分0–10，贡献分＝标准分×满分/10，不按雷达面积算总分。

| 项目 | 满分 | 子项及内部权重 |
|---|---:|---|
| strength 阵容强度 | 15 | 五位置M等权均值 |
| counter 克制 | 14 | core_denial45%、interactions35%、cost20% |
| synergy 联动 | 9 | sequence65%、economy35% |
| structure 攻防结构 | 8 | frontline30%、damage_coverage40%、core_safety30% |
| engage 开团 | 5 | access45%、reliability35%、options20% |
| sidelane 带线 | 4 | clear30%、duel_safety40%、rotation30% |
| objectives 目标与推进 | 6 | neutral40%、tower40%、siege20% |
| lane_jungle 线权野区 | 4 | lanes50%、jungle30%、first_rotation20% |
| timing 强势窗口 | 3 | coverage60%、cooldowns40% |
| recovery 失误恢复 | 2 | miss_open35%、missing_flash25%、late_ally20%、behind20% |

基础分只评中性个人职责；当前阵容对抗和伙伴产生的增量分别进克制/联动。承认维度相关，不声称统计去重；同一具体收益不跨项机械重复计分。

## 3. 对局推演30

opening8、first_fight10、mid_late8、adaptation4。前三项feasible60%＋response40%，最后branch60%＋fallback40%。每阶段写trigger、own_action、opponent_response、interaction、failure，incremental=true。双方都采取合理应对，不默认优势方全中技能、另一方被动挨打，不虚构游戏引擎或模拟次数。

## 4. 英雄克制与联动

每侧至少两条有实质作用的counter_links：id、actors（己方）、targets（对方）、score、level、mechanism、condition、response。图上用箭头连接发起方和目标英雄，同时展示机制、触发与对方应对。优先用真实英雄头像标示双方，缺图时才显示姓名字徽，详见[素材说明](../NOTICE.md)。单目标宫本锁定要标“择一”，不能画成一次封住全队。

synergy_links保留heroes、score、level、chain、counterplay；展示两人及有意义的三人链，动作链和反制直接可见。≥7强，4至不足7中，其余弱；关系分是人工解释，不重复作为额外加分项。共现胜率不证明协同因果。

## 5. 总分与展示

T＝六维贡献＋补充贡献＋推演贡献。相对比分占比p蓝=T蓝/(T蓝+T红)，红取补数；全零为50/50。显示“未校准评分占比”，不称真实预测胜率，不把高置信转换成概率。

完整5v5输出[白金HTML与PNG](visual-output.md)，包括十名英雄、M四因子依据、输出/承伤、职业P/W/L与争夺、六轴、三段总分、双向克制和联动卡、时间窗口和反转条件。PNG需实际查看，不能藏掉关键关系或只给HTML路径。

## 6. 示例与验证

[v5本局输入](data/example-matchup-v5-20261031.json)。保留旧v4样例用于兼容，不把旧分数挂v5公式。

运行score_bp.py自检及tests/test_v5_scoring.py（覆盖mechanism_strength公式）。report_provenance只核对当前manifest指针与原始计数，M核验只证明四因子算术；两者均不证明预测准确性。修改W/P/B而因子固定时M不变是必要不变量，但不是新模型更优的效果实验。
