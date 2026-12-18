"""固定阵容评级的比较起点；不在这里加减任何分。"""
from functools import lru_cache
import json
from pathlib import Path

VERSION = 'shared-start-linear-v1'


@lru_cache(maxsize=1)
def _defaults():
    path = Path(__file__).resolve().parents[1] / 'references/rating-starts.json'
    return json.loads(path.read_text(encoding='utf8'))


def resolve_frame(matchup):
    if 'rating_frame' not in matchup:
        return None
    raw = matchup['rating_frame']
    if not isinstance(raw, dict) or raw.get('version') != VERSION or matchup.get('prediction_model') != 'outcome-gap-v1':
        raise ValueError('rating_frame 须声明受支持的版本并使用70/30阵容预测')
    if raw.keys() - {'version','overrides','counter_phase','counter_reason'}:
        raise ValueError('rating_frame 含未知字段')
    starts = _defaults().copy()
    overrides = raw.get('overrides', {})
    if not isinstance(overrides, dict) or overrides.keys() - starts.keys():
        raise ValueError('起点改动须对应原有四阶段')
    for phase, source in overrides.items():
        if not isinstance(source,dict) or set(source) != {'start','basis'} or not all(
                isinstance(v,str) and v.strip() for v in source.values()):
            raise ValueError('改动起点须提供赛前来源或明确的局面条件')
        starts[phase] = source['start']
    phase = raw.get('counter_phase', 'first_fight')
    if not isinstance(phase,str) or phase not in starts:
        raise ValueError('需声明有效的克制基准阶段')
    if (phase != 'first_fight' or 'counter_reason' in raw) and not (
            isinstance(raw.get('counter_reason'),str) and raw['counter_reason'].strip()):
        raise ValueError('更换克制基准阶段须说明原因')
    for side in ('blue','red'):
        dims=matchup.get(side,{}).get('dimensions',{})
        for key, start in starts.items():
            if key in dims and dims[key] is not None:
                dim=dims[key]
                scene=dim.get('scenario') if isinstance(dim,dict) else None
                if not isinstance(scene,dict) or scene.get('trigger') != start:
                    raise ValueError(f'{side}/{key} 与评前确定的起点不一致')
    counter=matchup.get('team_counter')
    if counter is not None:
        if not isinstance(counter,dict) or counter.get('version')!='team-counter-v2':
            raise ValueError('连续克制评级需使用 team-counter-v2')
        assessment=matchup.get('assessment') or {}
        actual=next((s.get('shared_state') for s in assessment.get('common_scenarios',[])
                     if s.get('id')==counter.get('baseline_scenario')),None)
        if actual!=starts[phase]:
            raise ValueError('克制图和连续评分须沿用同一阶段的起点')
    return dict(version=VERSION,starts=starts,counter_phase=phase,overrides=overrides,
                counter_reason=raw.get('counter_reason'))
