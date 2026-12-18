"""核验独立的阵容发挥率输入；不推算百分比，不改变原有评分。"""
import copy
from urllib.parse import urlparse

VERSION = 'lineup-realization-v1'
BASELINE = '100% 为同一英雄、同等合理经济与熟练执行下的理想适配上限。'
DISCLAIMER = '战术估计，非胜率或贡献占比；各英雄独立，不计入年总强度与总分。'


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label}: 需具体说明')


def _percent(value):
    return type(value) is int and 0 <= value <= 100 and value % 5 == 0


def review_realization(matchup):
    raw = matchup.get('lineup_realization')
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get('version') != VERSION:
        raise ValueError('lineup_realization: 版本或对象无效')
    if raw.get('method') != 'analyst_estimate':
        raise ValueError('阵容发挥率仅支持 analyst_estimate，不是实测概率')
    _text(raw.get('shared_state'), 'shared_state')
    if not isinstance(raw.get('limits'), list) or not raw['limits']:
        raise ValueError('阵容发挥率须记录证据限制')
    for note in raw['limits']:
        _text(note, 'limit')
    for side in ('blue', 'red'):
        rows = raw.get(side)
        roles = matchup[side]['roles']
        if not isinstance(rows, dict) or set(rows) != set(roles.values()):
            raise ValueError(f'{side}: 发挥率须逐一覆盖本方实际英雄')
        for role, hero in roles.items():
            row = rows[hero]
            if not isinstance(row, dict) or row.get('role') != role:
                raise ValueError(f'{side}/{hero}: 分路不符')
            _text(row.get('reason'), hero + '/reason')
            sources = row.get('sources', [])
            if not isinstance(sources, list):
                raise ValueError(f'{hero}: sources 须为列表')
            for source in sources:
                if not isinstance(source, dict):
                    raise ValueError(f'{hero}: 来源须为对象')
                _text(source.get('title'), hero + '/source/title')
                url = source.get('url')
                if not isinstance(url, str) or urlparse(url).scheme not in ('http', 'https') or not urlparse(url).netloc:
                    raise ValueError(f'{hero}: 来源须为公开 HTTP(S) 链接')
            if 'percent' not in row or 'range' not in row:
                raise ValueError(f'{hero}: 须明确 percent 和 range，未知填 null')
            point, interval = row['percent'], row['range']
            if point is None:
                if interval is not None:
                    raise ValueError(f'{hero}: 待评不可填数值区间')
                continue
            if not _percent(point):
                raise ValueError(f'{hero}: 百分比须为 0–100 的 5 倍数')
            if (not isinstance(interval, list) or len(interval) != 2 or
                    not all(_percent(v) for v in interval) or
                    not interval[0] <= point <= interval[1] or interval[0] == interval[1]):
                raise ValueError(f'{hero}: 区间须包含点估计、边界有效且有非零宽度')
            for key in ('duty', 'benefit', 'constraint', 'swing'):
                _text(row.get(key), hero + '/' + key)
    result = copy.deepcopy(raw)
    result.update(baseline=BASELINE, disclaimer=DISCLAIMER,
                  structure_checked=True, calibrated=False)
    return result
