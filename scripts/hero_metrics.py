#!/usr/bin/env python3
"""从完整逐局集合分开计算耗池条件化优先级、描述性校正表现及公开权重合成分。"""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import random

VERSION='kpl-bp-v3-20261025'
PRIORITY_WEIGHT=.70


def family(hero):
    return '元流之子' if hero.startswith('元流之子') else hero


def sigmoid(x):
    return 1/(1+math.exp(-max(-35,min(35,x))))


def solve(matrix, vector):
    a=[row[:]+[value] for row,value in zip(matrix,vector)]
    n=len(vector)
    for i in range(n):
        pivot=max(range(i,n),key=lambda j:abs(a[j][i]))
        a[i],a[pivot]=a[pivot],a[i]
        if abs(a[i][i])<1e-12:raise ValueError('基线矩阵奇异')
        scale=a[i][i];a[i]=[v/scale for v in a[i]]
        for j in range(n):
            if i==j:continue
            scale=a[j][i]
            if scale:a[j]=[v-scale*w for v,w in zip(a[j],a[i])]
    return [row[-1] for row in a]


def fit_team_baseline(games, alpha=4.0):
    """固定L2=4的Bradley–Terry+边色截距；只使用调用者给的训练集合。"""
    teams=sorted({g[s]['team'] for g in games for s in ['blue','red']})
    ids={team:i+1 for i,team in enumerate(teams)};n=len(teams)+1
    weights=[0.0]*n
    rows=[({0:1.0,ids[g['blue']['team']]:1.0,ids[g['red']['team']]:-1.0},int(g['winner']=='blue')) for g in games]
    for _ in range(30):
        gradient=[alpha*w for w in weights]
        hessian=[[alpha if i==j else 0.0 for j in range(n)] for i in range(n)]
        for x,y in rows:
            p=sigmoid(sum(weights[i]*v for i,v in x.items()))
            for i,v in x.items():
                gradient[i]+=(p-y)*v
                for j,u in x.items():hessian[i][j]+=p*(1-p)*v*u
        step=solve(hessian,gradient)
        weights=[w-d for w,d in zip(weights,step)]
        if max(map(abs,step),default=0)<1e-8:break
    return {'intercept':weights[0],'teams':{team:weights[i] for team,i in ids.items()},'alpha':alpha}


def baseline_probability(model,game):
    return sigmoid(model['intercept']+model['teams'].get(game['blue']['team'],0)-model['teams'].get(game['red']['team'],0))


def validate(document):
    games=document.get('games');seen=set()
    if not isinstance(games,list) or not games:raise ValueError('需要逐局games')
    for g in games:
        gid=g.get('game_id')
        if not gid or gid in seen:raise ValueError('局号为空或重复')
        seen.add(gid)
        if g.get('mode')!='draft':raise ValueError('主指标须先拆开巅峰对决与普通征召')
        if g.get('winner') not in ['blue','red']:raise ValueError('需要实际胜方边色')
        ps=[];bs=[]
        for s in ['blue','red']:
            p=g[s].get('picks');b=g[s].get('bans')
            if not isinstance(p,list) or len(p)!=5 or len(set(map(family,p)))!=5:raise ValueError('英雄阵容错误')
            if not isinstance(b,list):raise ValueError('Ban未知不能当0')
            ps+=p;bs+=b
        if len(set(ps))!=10 or set(ps)&set(bs):raise ValueError('普通征召镜像或Ban/Pick冲突')
    return sorted(games,key=lambda g:(g.get('start_time_utc',g['date']),g['series_id'],g['game_number']))


def compute(document, priority_weight=PRIORITY_WEIGHT):
    if not 0<=priority_weight<=1:raise ValueError('合成权重须为0–1')
    games=validate(document);n=len(games)
    heroes=sorted({h for g in games for s in ['blue','red'] for h in g[s]['picks']+g[s]['bans']})
    group_ids=sorted({g['series_id'] for g in games})
    models={series:fit_team_baseline([g for g in games if g['series_id']!=series]) for series in group_ids}
    used=defaultdict(lambda:defaultdict(set));stats={h:{'picks':0,'wins':0,'losses':0,'bans':0,'eligible_union_games':0,
          'eligible_one_team_games':0,'eligible_two_team_games':0,'eligible_contests':0,'pool_inconsistent_contests':0,
          'blue_picks':0,'blue_wins':0,'red_picks':0,'red_wins':0,'residual_sum':0.0,
          'role_counts':Counter(),'teams':set(),'series_residuals':defaultdict(lambda:[0,0.0]),'teammates':Counter()} for h in heroes}
    repeats=[]
    for g in games:
        series=g['series_id'];pblue=baseline_probability(models[series],g)
        banned=set(g['blue']['bans']+g['red']['bans']);picked=set(g['blue']['picks']+g['red']['picks'])
        for h in heroes:
            avail=sum(family(h) not in used[series][g[s]['team']] for s in ['blue','red'])
            st=stats[h]
            if avail:
                st['eligible_union_games']+=1;st['eligible_one_team_games' if avail==1 else 'eligible_two_team_games']+=1
                st['eligible_contests']+=int(h in banned or h in picked)
            elif h in banned or h in picked:st['pool_inconsistent_contests']+=1
            st['bans']+=int(h in banned)
        for side in ['blue','red']:
            team=g[side]['team'];ps=g[side]['picks'];won=g['winner']==side;expect=pblue if side=='blue' else 1-pblue
            for h in ps:
                if family(h) in used[series][team]:repeats.append((g['game_id'],team,h))
                st=stats[h];st['picks']+=1;st['wins']+=won;st['losses']+=not won;st[side+'_picks']+=1;st[side+'_wins']+=won
                st['role_counts'][g[side].get('roles',{}).get(h) or '未知']+=1;st['teams'].add(team)
                st['residual_sum']+=int(won)-expect;st['series_residuals'][series][0]+=1;st['series_residuals'][series][1]+=int(won)-expect
                st['teammates'].update(x for x in ps if x!=h)
            used[series][team].update(map(family,ps))
    if repeats:raise ValueError('系列内己方英雄重复，不能自动沿用耗池假设：'+str(repeats[:3]))
    rng=random.Random(20261025);draws=[[rng.choice(group_ids) for _ in group_ids] for _ in range(400)]
    out=[]
    for h,st in stats.items():
        p=st['picks'];e=st['eligible_union_games'];c=st['eligible_contests']
        priority=100*(c+1)/(e+2)
        outcome=max(0,min(100,50+100*st['residual_sum']/(p+20)))
        composite=priority_weight*priority+(1-priority_weight)*outcome
        totals=sum(st['teammates'].values());entropy=0.0
        if totals:entropy=-sum((v/totals)*math.log(v/totals) for v in st['teammates'].values())
        rs=st['series_residuals'];bounds=[]
        for draw in draws:
            bp=sum(rs.get(s,[0,0])[0] for s in draw);br=sum(rs.get(s,[0,0])[1] for s in draw)
            bounds.append(max(0,min(100,50+100*br/(bp+20))))
        bounds.sort()
        row={k:v for k,v in st.items() if k not in ['teams','role_counts','series_residuals','teammates']}
        row.update(hero=h,pick_rate=p/n,win_rate=st['wins']/p if p else None,bp_rate=(p+st['bans'])/n,
                   conditional_contest_rate=c/e if e else None,priority_score=priority,
                   adjusted_performance_score=outcome,composite_score=composite,win_evidence_weight=p/(p+20),
                   role_counts=dict(st['role_counts']),teams_observed=sorted(st['teams']),series_observed=len(rs),
                   outcome_series_bootstrap_sensitivity=[bounds[19],bounds[379]],
                   primary_role=max(st['role_counts'],key=st['role_counts'].get) if st['role_counts'] else None,
                   teammate_entropy=entropy,teammate_diversity_shrunk=entropy*(p/(p+10)),
                   sample_status='不足5局，表现待定' if p<5 else '5–19局，表现不稳' if p<20 else '至少20局，仍有队伍混杂',
                   priority_tier='T0' if priority>=85 else 'T0.5' if priority>=65 else 'T1' if priority>=40 else 'T2' if priority>=20 else 'T3')
        out.append(row)
    out.sort(key=lambda h:(-h['composite_score'],h['hero']))
    for i,h in enumerate(out,1):h['rank']=i
    role_ranks=defaultdict(list)
    for h in out:role_ranks[h['primary_role']].append(h)
    for rows in role_ranks.values():
        for i,h in enumerate(rows,1):h['primary_role_rank']=i
    return {'formula_version':VERSION,'event':document.get('event'),'last_completed_date':document.get('last_completed_date'),
            'games':n,'series':len(group_ids),'priority_weight':priority_weight,
            'formulas':{'priority':'100*(局初已观察池条件下有效BP局数+1)/(至少一队仍未用该英雄的小局数+2)',
                        'performance':'clip(50+100*sum(实际结果-留整系列队伍/对手/边色基线)/(P+20),0,100)',
                        'composite':'priority_weight*priority+(1-priority_weight)*performance'},
            'limits':['优先级是描述性选取偏好，不是独立英雄强度','局初已用池条件化不等于真实BP节点可选率；未知完整英雄资格表',
                      '留整系列结果校正为描述性，使用其他日期资料，不可当过去时点预测','bootstrap为固定基线下分系列敏感范围，不是因果强度置信区间',
                      '合成70/30是公开约定而非专家榜拟合；不直接代替九维版本分路适配分','队友熵仅诊断，不加入合成，避免人为奖励多样性','MVP/真实Pick顺序未完整取得，不填补相应指标'],
            'blue_wins':sum(g['winner']=='blue' for g in games),'heroes':out}


def self_test():
    def game(i,winner='blue'):
        return {'game_id':str(i),'series_id':str(i),'game_number':1,'date':'2026-10-01','mode':'draft','winner':winner,
                'blue':{'team':'A','picks':['a'+str(k) for k in range(5)],'bans':[]},
                'red':{'team':'B','picks':['b'+str(k) for k in range(5)],'bans':[]}}
    docs={'games':[game(1),game(2,'red')]}
    result=compute(docs);assert len(result['heroes'])==10
    assert all(abs(h['adjusted_performance_score']-50)<2 for h in result['heroes'])
    m=fit_team_baseline(docs['games']);swapped=game(3);swapped['blue'],swapped['red']=swapped['red'],swapped['blue']
    assert abs(baseline_probability(m,docs['games'][0])-.5)<1e-6
    bad={'games':[game(1),game(1)]}
    try:compute(bad)
    except ValueError:pass
    else:raise AssertionError('重复局未拒绝')
    assert all(h['outcome_series_bootstrap_sensitivity'][0]<=h['outcome_series_bootstrap_sensitivity'][1] for h in result['heroes'])
    print('PASS：完整输入、重复局拒绝、中性表现收缩、分系列敏感范围')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',nargs='?',type=Path);p.add_argument('--output',type=Path);p.add_argument('--priority-weight',type=float,default=PRIORITY_WEIGHT);p.add_argument('--self-test',action='store_true');a=p.parse_args()
    if a.self_test:self_test();return
    if not a.input:p.error('需要完整逐局JSON')
    result=compute(json.loads(a.input.read_text(encoding='utf8')),a.priority_weight);text=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    if a.output:a.output.write_text(text,encoding='utf8')
    else:print(text)


if __name__=='__main__':main()
