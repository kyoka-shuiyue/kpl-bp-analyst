"""核验条件分析的结构；不验证机制真伪、不拟合分数或预测胜率。"""
import copy
from aggregate_games import hero_family

OUTCOMES={'blue_edge','red_edge','close','unresolved'}


def _text(value, label, minimum=1):
    if not isinstance(value,str) or len(value.strip())<minimum:
        raise ValueError(f'{label}:缺少具体文字')


def review_assessment(matchup):
    raw=matchup.get('assessment')
    if raw is None:
        return None
    if not isinstance(raw,dict):
        raise ValueError('assessment须为对象')
    # 本版没有建立足以授予“已验证评分”状态的证据协议，不能自填true放行。
    if raw.get('score_use')!='audit_only':
        raise ValueError('v6当前只支持audit_only；不得把结构通过升级成评分有效')
    for field in ('version','verdict','short_verdict','basis','confidence_note'):
        _text(raw.get(field),field)
    blockers=raw.get('blockers')
    if not isinstance(blockers,list) or not blockers:
        raise ValueError('需明确记录当前未解决的评分/证据限制')
    for item in blockers:_text(item,'blocker')
    heroes={h for side in ('blue','red') for h in matchup[side]['roles'].values()}
    if matchup.get('formula_version')=='kpl-bp-v6-20261031':
        all_picks=[]
        for side,enemy in (('blue','red'),('red','blue')):
            own=set(matchup[side]['roles'].values());opposing=set(matchup[enemy]['roles'].values())
            if set(matchup[side]['roles'])!={'对抗路','打野','中路','发育路','游走'} or len({hero_family(h) for h in own})!=5:
                raise ValueError(side+':需五位置和不重复英雄')
            all_picks.extend(own)
            for key in ('counter_links','synergy_links'):
                if not isinstance(matchup[side].get(key,[]),list):raise ValueError(key+':须为列表')
            for link in matchup[side].get('counter_links',[]):
                if not isinstance(link.get('actors'),list) or not link['actors'] or not set(link['actors'])<=own:
                    raise ValueError(side+':针对发起者须为己方英雄')
                if not isinstance(link.get('targets'),list) or not link['targets'] or not set(link['targets'])<=opposing:
                    raise ValueError(side+':针对目标须为对方英雄')
                for key in ('mechanism','condition','response'):_text(link.get(key),side+'/'+key)
            for link in matchup[side].get('synergy_links',[]):
                hs=link.get('heroes')
                if not isinstance(hs,list) or not 2<=len(hs)<=5 or len(set(hs))!=len(hs) or not set(hs)<=own:
                    raise ValueError(side+':联动英雄须为不重复己方英雄')
                for key in ('chain','condition','counterplay'):_text(link.get(key),side+'/'+key)
        if matchup.get('mode') not in ('draft','ultimate'):raise ValueError('需明确普通/巅峰模式')
        if matchup['mode']=='draft' and len({hero_family(h) for h in all_picks})!=10:raise ValueError('普通征召不可跨队镜像')
    notes=raw.get('hero_notes')
    if not isinstance(notes,dict) or set(notes)!=heroes:
        raise ValueError('hero_notes必须覆盖实际十英雄')
    for note in notes.values():_text(note,'hero_note')
    scenes=raw.get('common_scenarios')
    if not isinstance(scenes,list) or not scenes:
        raise ValueError('需至少一个双方共用状态场景')
    scene_ids=set();branch_ids=set()
    for scene in scenes:
        if not isinstance(scene,dict):raise ValueError('场景须为对象')
        sid=scene.get('id')
        if not isinstance(sid,str) or not sid or sid in scene_ids:
            raise ValueError('场景id缺失或重复')
        scene_ids.add(sid)
        for field in ('title','shared_state','resources','blue_action','red_action','increment'):
            _text(scene.get(field),sid+'/'+field)
        branches=scene.get('branches')
        if not isinstance(branches,list) or not branches:raise ValueError(sid+':缺失回应分支')
        for branch in branches:
            bid=branch.get('id')
            if not isinstance(bid,str) or not bid or bid in branch_ids:raise ValueError('分支id缺失或重复')
            branch_ids.add(bid)
            for field in ('condition','conclusion'):_text(branch.get(field),bid+'/'+field)
            if branch.get('outcome') not in OUTCOMES:raise ValueError(bid+':非法方向标签')
            claims=branch.get('resource_claims')
            if not isinstance(claims,list):raise ValueError(bid+':需明确关键资源分配，可为空列表')
            tokens=set()
            for claim in claims:
                token=claim.get('token')
                if not isinstance(token,str) or not token or token in tokens:
                    raise ValueError(bid+':同一分支资源token缺失或重复占用')
                tokens.add(token);_text(claim.get('purpose'),bid+'/purpose',1)
            if 'probability' in branch:raise ValueError(bid+':未校准分支不能填写概率')
    ledger=raw.get('effect_ledger')
    if not isinstance(ledger,list):raise ValueError('需提供effect_ledger，可为空但须说明限制')
    effect_ids=set()
    for effect in ledger:
        eid=effect.get('id')
        if not isinstance(eid,str) or not eid or eid in effect_ids:raise ValueError('effect_id缺失或重复')
        effect_ids.add(eid)
        for field in ('primary_dimension','mechanism','constraint','target_mode','source_url'):
            _text(effect.get(field),str(eid)+'/'+field)
        for key in ('actors','targets'):
            if not isinstance(effect.get(key),list) or not set(effect[key])<=heroes:
                raise ValueError(str(eid)+':效果英雄超出本局名单')
        if not effect['actors']:raise ValueError(str(eid)+':效果须有发起英雄')
    result=copy.deepcopy(raw)
    result['structure_checked']=True
    result['mechanisms_validated']=False
    result['weights_validated']=False
    result['prediction_validated']=False
    result['check_limits']='仅检查字段、英雄归属、id和显式资源重复；不能发现改名后的重复，也不证明双方经济、技能与因果已真实验证。'
    return result
