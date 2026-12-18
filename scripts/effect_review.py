"""对照扣除共用收益的原始子分，为每个实际结果登记唯一计分位置。"""
import copy
import math
import unicodedata

VERSION = 'single-credit-v1'
FOCUS = ('counter', 'mid_late', 'objectives')
SIDES = ('blue', 'red')
PHASES = ('opening', 'first_fight', 'mid_late', 'adaptation')

def require(ok, message):
    if not ok:
        raise ValueError('共用收益核对：'+message)

def number(x):
    return type(x) in (int, float) and math.isfinite(x)

def words(x):
    return isinstance(x,str) and bool(x.strip())

def normalized(text):
    return ''.join(unicodedata.normalize('NFKC',text).casefold().split())

def credited_parts(review, weights):
    """原始分加有符号增量，返回有记账维度最后使用的子分。无第三种权重。"""
    require(isinstance(review,dict) and set(review)=={'version','bases','effects'} and review['version']==VERSION,'版本或字段无效')
    bases=review['bases']; effects=review['effects']
    require(isinstance(bases,dict) and set(bases)==set(SIDES) and isinstance(effects,list),'需提供双边基准和收益列表')
    parts={}
    for side in SIDES:
        require(isinstance(bases[side],dict),'每队基准按维度登记')
        for dim,row in bases[side].items():
            require(dim!='strength' and dim in weights and isinstance(row,dict) and set(row)=={'parts','basis'} and words(row['basis']),'缺少独立评分依据或维度无效')
            raw=row['parts']
            require(isinstance(raw,dict) and raw.keys()==weights[dim].keys() and all(number(v) and 0<=v<=10 for v in raw.values()),'基准子项需齐全且在0至10之间')
            parts[side+'/'+dim]=raw.copy()
    seen_ids=set(); outcomes=set()
    for e in effects:
        required={'id','phase','subject','outcome','owner','delta','context','basis'}
        require(isinstance(e,dict) and set(e)==required and all(words(e[k]) for k in ('id','subject','outcome','owner','basis')),'需写清一次受影响的对象、结果、计分处和依据')
        require(isinstance(e['phase'],str) and e['phase'] in PHASES,'收益须标明发生阶段')
        eid=normalized(e['id']); signature=(e['phase'], normalized(e['subject']), normalized(e['outcome']))
        require(eid not in seen_ids and signature not in outcomes,'同一时段、同一对象的同一结果只登记一次')
        seen_ids.add(eid);outcomes.add(signature)
        path=e['owner'].split('/')
        require(len(path)==3,'计分位置应为 阵营/维度/子项')
        loc='/'.join(path[:2]); part=path[2]
        require(loc in parts and part in parts[loc],'计分位置须有对应基准子项')
        require(number(e['delta']) and -10<=e['delta']<=10 and e['delta']!=0,'增量须为有方向的有限子分')
        context=e['context']
        require(isinstance(context,list) and context and all(isinstance(x,str) and x in parts and x!=loc for x in context)
                and len(set(context))==len(context),'背景引用须指向其他已解释的维度')
        parts[loc][part]+=e['delta']
    for row in parts.values():
        for key,value in row.items():
            require(-1e-10<=value<=10+1e-10,'增量合成后的子分超界，请复核估值')
            row[key]=min(10,max(0,value))
    return parts

def validate_review(matchup, result):
    if 'effect_review' not in matchup:
        return None
    require(matchup.get('prediction_model')=='outcome-gap-v1' and 'rating_frame' not in matchup,'新输入沿用旧版自由共同起点及70/30总分')
    review=matchup['effect_review']; final=credited_parts(review,result['dimension_part_weights'])
    for side in SIDES:
        for dim in FOCUS:
            if result[side]['points'].get(dim) is not None:
                require(side+'/'+dim in final,'已评分的克制、中后期及资源推进均须说明独立依据')
    for loc,expected in final.items():
        side,dim=loc.split('/')
        actual=(result[side]['dimensions'].get(dim) or {}).get('parts',{})
        require(actual.keys()==expected.keys() and all(math.isclose(actual[p],v,rel_tol=0,abs_tol=1e-9) for p,v in expected.items()),
                loc+' 的最后子分与基准及唯一增量不符')
    return copy.deepcopy(review)
