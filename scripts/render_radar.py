#!/usr/bin/env python3
"""从v4比较结果生成独立SVG六维图及带详情的HTML；不依赖第三方库。"""
import argparse
import html
import json
import math
from pathlib import Path
from score_bp import RADAR, LABELS, VERSION


def render(data, title='KPL BP 六维评分'):
    if data.get('formula_version')!=VERSION: raise ValueError('需要v4比较结果')
    esc=lambda s:html.escape(str(s),quote=True)
    cx,cy,r=360,320,205
    def xy(i,v=10):
        angle=-math.pi/2+i*math.pi/3
        return cx+r*v/10*math.cos(angle),cy+r*v/10*math.sin(angle)
    def polygon(vals):return ' '.join(f'{x:.2f},{y:.2f}' for i,v in enumerate(vals) for x,y in [xy(i,v)])
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 680" role="img" aria-labelledby="chart-title chart-desc">',
         f'<title id="chart-title">{esc(title)}</title>',
         '<desc id="chart-desc">六个轴均为0至10；权重得分相加为55分，后台15分与推演30分单列。</desc>',
         '<style>text{font-family:Microsoft YaHei,PingFang SC,sans-serif;fill:#24334a}.small{font-size:15px}.label{font-size:18px;font-weight:600}</style>',
         '<rect width="1080" height="680" rx="22" fill="#f7f9fd"/>',
         f'<text x="42" y="48" font-size="25" font-weight="700">{esc(title)}</text>',
         '<text x="42" y="78" class="small">六维55分 · 补充15分 · 对局推演30分</text>']
    for v in [2,4,6,8,10]:
        svg.append(f'<polygon points="{polygon([v]*6)}" fill="none" stroke="#d5deec"/>')
        svg.append(f'<text x="{cx+6}" y="{cy-r*v/10+17}" font-size="12" opacity=".55">{v}</text>')
    for i,(k,cap) in enumerate(RADAR.items()):
        x,y=xy(i);lx,ly=xy(i,11.5);anchor='middle' if i in [0,3] else ('start' if i<3 else 'end')
        svg.append(f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" stroke="#d5deec"/>')
        svg.append(f'<text x="{lx}" y="{ly}" text-anchor="{anchor}" class="label">{LABELS[k]} {cap}</text>')
    for side,color in [('blue','#2e6fe8'),('red','#e16a53')]:
        vals=data[side]['radar_scores_0_10']
        if set(vals)!=set(RADAR) or any(not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=10 for v in vals.values()):
            raise ValueError('雷达需要六个有效的0–10分轴')
        svg.append(f'<polygon points="{polygon([vals[k] for k in RADAR])}" fill="{color}" fill-opacity=".13" stroke="{color}" stroke-width="3"/>')
        for i,k in enumerate(RADAR):
            x,y=xy(i,vals[k]);svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{color}"/>')
    svg.extend(['<text x="705" y="128" class="label">得分构成</text>',
                '<text x="886" y="128" class="label" style="fill:#2e6fe8">蓝方</text>',
                '<text x="979" y="128" class="label" style="fill:#e16a53">红方</text>'])
    for j,(label,key,cap) in enumerate([*[(LABELS[k],k,c) for k,c in RADAR.items()],('六维合计','radar_total',55),('补充评分','supplement_total',15),('对局推演','simulation_total',30),('综合总分','total',100)]):
        y=165+j*36
        svg.append(f'<text x="705" y="{y}" class="small">{label} /{cap}</text>')
        for side,x in [('blue',885),('red',978)]:
            v=data[side]['points'][key] if key in RADAR else data[side][key]
            svg.append(f'<text x="{x}" y="{y}" class="small">{v:.2f}</text>')
    svg.append(f'<text x="705" y="558" class="label">比分换算：{data["blue_estimate_percent"]}% : {data["red_estimate_percent"]}%</text>')
    svg.extend(['<text x="42" y="610" class="small">图形统一使用0–10分；右表按各维权重计分。雷达面积不参与总分计算。</text>',
                '<text x="42" y="642" class="small">比分按未舍入值合计；胜率按总分占比换算，未校准。样例范围见配套报告。</text>','</svg>'])
    return '\n'.join(svg)


def page(data, svg, title):
    esc=lambda s:html.escape(str(s),quote=True)
    source_names={'kpl_role':'职业参考指数','peak1000_reference':'千强参考指数','mechanism_assumption':'暂定机制分'}
    scene_names={'trigger':'触发状态','own_action':'己方行动','opponent_response':'对方应对','interaction':'技能交互','failure':'失效与退路'}
    content=[]
    for side,name in [('blue','蓝方'),('red','红方')]:
        t=data[side]
        rows=''.join(f'<tr><td>{esc(r)}</td><td>{esc(h)}</td><td>{p["strength"]:.2f}</td><td>{p["damage"]:.1f}</td><td>{p["tanking"]:.1f}</td><td>{esc(source_names[p["strength_source"]])}</td></tr>' for r,h in t['roles'].items() for p in [t['hero_profiles'][h]])
        details=''.join(f'<details><summary>{esc(LABELS[k])}：{t["points"][k]:.2f}分</summary><p>{esc("；".join(e["claim"] for e in d["evidence"]))}</p>'+
                        (''.join(f'<p>{esc(scene_names[n])}：{esc(d["scenario"][n])}</p>' for n in scene_names) if 'scenario' in d else '')+'</details>' for k,d in t['dimensions'].items())
        profiles='<details><summary>英雄评分依据与数据范围</summary>'+''.join(f'<p><b>{esc(h)}</b>：职业同位置样本{esc(p["kpl_role_games"] if p["kpl_role_games"] is not None else "未知")}场。{esc(p["strength_evidence"])} {esc(p["capability_evidence"])} {esc(p["data_scope"])} {esc(p.get("peak_note",""))}</p>' for h,p in t['hero_profiles'].items())+'</details>'
        content.append(f'<section><h2>{name} · {t["total"]:.2f}/100</h2><p>基础分为统计参考；输出与承伤为人工机制估分。</p><table><thead><tr><th>分路</th><th>英雄</th><th>基础参考</th><th>输出·人工</th><th>承伤·人工</th><th>基础分依据</th></tr></thead><tbody>{rows}</tbody></table>{profiles}{details}</section>')
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(title)+'</title><style>body{font:16px/1.7 "Microsoft YaHei",sans-serif;margin:0;background:#edf1f7;color:#24334a}main{max-width:1160px;margin:24px auto;padding:16px}svg{width:100%;height:auto}section{background:white;border-radius:16px;padding:24px;margin:20px 0}table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:10px;text-align:left;border-bottom:1px solid #e2e8f0}details{padding:10px 0;border-bottom:1px solid #edf1f7}summary{cursor:pointer}p{max-width:90ch}@media(max-width:650px){main{padding:8px}section{padding:12px;overflow:auto}}</style><main>'+svg+'<p>此页展示评分结构；英雄统计、人工能力量表和对局推演分别标注。图中数字不表示实际比赛预测准确率。</p>'+''.join(content)+'</main></html>'


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--title',default='KPL BP 六维评分');a=p.parse_args()
    data=json.loads(a.input.read_text(encoding='utf8'));svg=render(data,a.title)
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.with_suffix('.svg').write_text(svg,encoding='utf8')
    a.output.with_suffix('.html').write_text(page(data,svg,a.title),encoding='utf8')
    print(a.output.with_suffix('.html'))


if __name__=='__main__': main()
