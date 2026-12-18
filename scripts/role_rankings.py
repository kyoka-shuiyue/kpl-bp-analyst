"""按现有年总主分生成五路榜。默认按需缓存图片，统计数据保持不变。"""
import argparse
import copy
from decimal import Decimal, ROUND_HALF_UP
import json
import math
from pathlib import Path

from annual_coach_strength import ROLES, VERSION_COACH, load_ratings
from public_assets import bp_mark, cached_image, hero_badge, portrait_source, report_assets

RANKING_VERSION = 'annual-role-rankings-v1'


def unbanned_appearance(games, bans, picks):
    """同一普通局切片内，本路出场次数除以该英雄实际未被禁的局数。"""
    if games is None or bans is None:
        return None, None
    if type(games) is not int or type(bans) is not int or not 0 <= bans <= games:
        raise ValueError('普通局数与实际禁用局数不相容')
    unbanned = games - bans
    if picks is not None and (type(picks) is not int or not 0 <= picks <= unbanned):
        raise ValueError('本路出场次数超过未禁局数或无效')
    return unbanned, picks / unbanned if unbanned and picks is not None else None


def build_rankings(ratings):
    if ratings.get('method') != VERSION_COACH:
        raise ValueError('分路榜只接受现行年总英雄主分，不接受历史K榜或阵容发挥率')
    groups = {role: [] for role in ROLES}
    unranked, seen = [], set()
    for source in ratings['heroes']:
        hero, role, score = source.get('hero'), source.get('role'), source.get('score')
        if not isinstance(hero, str) or not hero.strip() or role not in ROLES or (hero, role) in seen:
            raise ValueError('英雄与实际分路缺失、无效或重复')
        seen.add((hero, role))
        row = copy.deepcopy(source)
        row['unbanned_games'], row['unbanned_pick_rate'] = unbanned_appearance(
            ratings.get('games'), row.get('bans'), row.get('picks'))
        if score is None or source.get('picks') in (None, 0):
            unranked.append({**row, 'rank': None, 'reason': '缺该路确认样本或强度，保持待核'})
            continue
        if (not isinstance(score, (int, float)) or isinstance(score, bool) or not math.isfinite(score)
                or not 0 <= score <= 10 or type(row.get('picks')) is not int or row['picks'] < 1):
            raise ValueError('强度须为0–10有限数，本路选用须为正整数')
        row['score'] = float(Decimal(str(score)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
        row['pick_count_rank'] = row.pop('role_rank', None)
        row['low_sample'] = row['picks'] < 5
        groups[role].append(row)
    for role, rows in groups.items():
        rows.sort(key=lambda row: (-row['score'], -row['picks'], row['hero']))
        previous, rank = None, 0
        for index, row in enumerate(rows, 1):
            if row['score'] != previous:
                rank = index
            row['rank'] = rank
            previous = row['score']
    context = {k: copy.deepcopy(v) for k, v in ratings.items() if k not in ('heroes', 'hero_totals')}
    return dict(version=RANKING_VERSION, context=context, roles=groups, unranked=unranked,
                ranking_basis='年总英雄主分降序；显示到两位小数，同分并列（1、2、2、4）。同分按本路选用次数、英雄名排列，不改变名次。',
                scope_note='仅收入已有确认分路记录的英雄；不把选用次数名次、英雄历史胜率或阵容发挥率当强度排名。筛选不重排名次。')


def linked_assets(root, manifest, names):
    """公开预制页面只包含相对路径、固定公开链接和字徽，不内嵌第三方图片。"""
    background = cached_image(root, manifest.get('background') or manifest.get('kv'))
    if not background:
        raise ValueError('素材清单或本地缓存缺少背景')
    def urls(entry, logo=False):
        remote = portrait_source(entry, logo=logo)
        return ['../' + entry['file'], remote]
    links = {name: urls(manifest['heroes'][name]) for name in names if name in manifest['heroes']}
    links['logo'] = urls(manifest['logo'], logo=True)
    return dict(logo=bp_mark(), background=background, links=links,
                heroes={name: hero_badge(name) for name in names})


def render_rankings(output, json_output=None, skill_dir=None, snapshot_id=None, before_date=None, before_game=None,
                    *, linked_portraits=False, fetch_missing=False):
    root = Path(skill_dir) if skill_dir else Path(__file__).resolve().parents[1]
    data = build_rankings(load_ratings(root, snapshot_id, before_date, before_game))
    manifest = json.loads((root/'assets/visual-assets.json').read_text(encoding='utf8'))

    hero_names = {row['hero'] for rows in data['roles'].values() for row in rows}
    if linked_portraits:
        assets = linked_assets(root, manifest, sorted(hero_names))
        monograms = sorted(hero_names - set(assets['links']))
    else:
        if fetch_missing:
            from cache_portraits import cache_portraits
            cache_portraits(root, manifest, hero_names, include_logo=True)
        background, images = report_assets(root, manifest, hero_names)
        assets = dict(logo=images['logo']['uri'], background=background,
                      heroes={name: item['uri'] for name, item in images['heroes'].items()})
        monograms = [name for name, item in images['heroes'].items() if item['kind'] == 'monogram']
    payload = json.dumps(dict(**data, assets=assets), ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    template = (root/'assets/templates/role-rankings.html').read_text(encoding='utf8')
    if template.count('__RANKING_DATA__') != 1:
        raise ValueError('榜单模板需唯一数据插槽')
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(template.replace('__RANKING_DATA__', payload), encoding='utf8')
    if json_output is not None:
        path = Path(json_output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    return dict(html=str(output.resolve()), rows=sum(map(len, data['roles'].values())),
                counts={role: len(rows) for role, rows in data['roles'].items()},
                snapshot_id=data['context']['snapshot_id'], cutoff=data['context']['cutoff'],
                missing_avatars=monograms)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--json-output', type=Path)
    images = parser.add_mutually_exclusive_group()
    images.add_argument('--offline', action='store_true', help='只使用现有缓存和字徽，完全离线')
    images.add_argument('--linked-portraits', action='store_true',
                        help='生成 references 目录下的公开榜单，打开时依次使用相对路径、官方图片和字徽')
    parser.add_argument('--snapshot')
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--before-date')
    scope.add_argument('--before-game')
    args = parser.parse_args()
    print(json.dumps(render_rankings(args.output, args.json_output, snapshot_id=args.snapshot,
                                    before_date=args.before_date, before_game=args.before_game,
                                    linked_portraits=args.linked_portraits,
                                    fetch_missing=not args.offline and not args.linked_portraits), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
