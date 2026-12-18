#!/usr/bin/env python3
"""按同一环境、同一位置候选集生成可解释英雄参考指数；不合并职业和千强胜负。"""
import argparse
import json
import math
from pathlib import Path


def valid(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)


def percentile(value, values):
    if len(values)<2: raise ValueError('至少两条有效记录才能比较分位')
    return (sum(x<value for x in values)+.5*(sum(x==value for x in values)-1))/(len(values)-1)


def build(document):
    if document.get('pool') not in ['kpl','peak1000']: raise ValueError('环境须明确为kpl或peak1000')
    for k in ['data_date','source_url','role_scope','bp_scope']:
        if not isinstance(document.get(k),str) or not document[k]: raise ValueError('缺少数据口径:'+k)
    rows=document.get('rows',[])
    seen=set(); groups={}
    for row in rows:
        key=(row['hero'],row['role'])
        if key in seen: raise ValueError('英雄×位置重复')
        seen.add(key)
        for k in ['pick_rate','bp_rate','win_rate']:
            if not valid(row.get(k)) or not 0<=row[k]<=1: raise ValueError(k+'须为0–1有限比例')
        p=row.get('picks');w=row.get('wins')
        if p is not None:
            if type(p) is not int or p<=0 or type(w) is not int or not 0<=w<=p: raise ValueError('非零P/W需整数且W≤P')
            if abs(w/p-row['win_rate'])>.0001: raise ValueError('W/P与胜率不一致')
        elif w is not None: raise ValueError('未知P不能有虚构W')
        if document['pool']=='kpl' and (p is None or p<5):
            continue  # 不足5场留给千强补查，不生成稳定职业强度
        r=dict(row)
        r['win_input']=(w+5)/(p+10) if p is not None else row['win_rate']
        groups.setdefault(row['role'],[]).append(r)
    result=[]
    for role, cohort in groups.items():
        if len(cohort)<5: raise ValueError(role+'有效候选不足5，不能用小范围排名冒充完整分路榜')
        for r in cohort:
            q={k:percentile(r[k],[x[k] for x in cohort]) for k in ['bp_rate','pick_rate','win_input']}
            # 样本场数通过胜率收缩和阈值作用，不再次作为奖励项。
            score=2+8*(.35*q['bp_rate']+.20*q['pick_rate']+.45*q['win_input'])
            result.append({**r,'strength_index':round(score,4),'percentiles':q,
                           'cohort_n':len(cohort),'provisional':document['pool']=='peak1000' or document['role_scope']!='actual_position',
                           'unknown_sample_size':r.get('picks') is None})
    return {'formula_version':'role-index-v4-20261030',
            'formula':'2+8*(0.35*BP分位+0.20*出场分位+0.45*胜率输入分位)；已知P时胜率输入=(W+5)/(P+10)',
            'metadata':{k:v for k,v in document.items() if k!='rows'},'rows':result,
            'limits':'规则型参考指数，权重未拟合；BP可为英雄总体而非位置Ban；分路筛选不证明实际位置；缺场数时不能伪造平滑样本。指数不是独立实战强度或胜率。'}


def self_test():
    assert percentile(2,[1,2,3])==.5 and percentile(3,[1,2,3])==1
    assert percentile(2,[2,2,2])==.5
    d={'pool':'kpl','data_date':'test','source_url':'https://example.com','role_scope':'actual_position','bp_scope':'hero_global',
       'rows':[{'hero':str(i),'role':'游走','picks':10,'wins':i,'win_rate':i/10,'pick_rate':i/100,'bp_rate':i/50} for i in range(1,7)]}
    a=build(d); assert len(a['rows'])==6 and a['rows'][0]['strength_index']<a['rows'][-1]['strength_index']
    d['pool']='peak1000'
    for r in d['rows']:r.update(picks=None,wins=None)
    a=build(d); assert all(r['unknown_sample_size'] and r['provisional'] for r in a['rows'])
    import copy
    def reject(change):
        bad=copy.deepcopy(d);change(bad)
        try:build(bad)
        except ValueError:return
        raise AssertionError('未拒绝错误的统计输入')
    reject(lambda x:x['rows'][0].update(picks=5,wins=6))
    reject(lambda x:x['rows'][0].update(bp_rate=float('nan')))
    reject(lambda x:x['rows'][0].update(wins=1))
    reject(lambda x:x['rows'].append(dict(x['rows'][0])))
    reject(lambda x:x.update(rows=x['rows'][:4]))
    print('PASS：分位并列、同位置分组、计数一致、未知场数保留及规则指数边界')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path,nargs='?');p.add_argument('--output',type=Path);p.add_argument('--self-test',action='store_true');a=p.parse_args()
    if a.self_test:self_test();return
    if not a.input:p.error('需要同环境英雄×位置表')
    out=json.dumps(build(json.loads(a.input.read_text(encoding='utf8'))),ensure_ascii=False,indent=2)+'\n'
    if a.output:a.output.write_text(out,encoding='utf8')
    else:print(out)


if __name__=='__main__':main()
