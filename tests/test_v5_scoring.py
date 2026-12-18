import copy
import hashlib
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import report_provenance
import render_report
import score_bp
from mechanism_strength import MECHANISM_WEIGHTS, mechanism_strength


def v5_matchup():
    def team(prefix):
        heroes = [f'{prefix}{index}' for index in range(5)]
        roles = dict(zip(sorted(score_bp.ROLES), heroes))
        factors = {'role_execution': 8, 'reliability': 7, 'utility': 6, 'economy': 6}
        strength = mechanism_strength(factors)
        profiles = {}
        for role, hero in roles.items():
            profiles[hero] = {
                'role': role,
                'strength': strength,
                'damage': 7,
                'tanking': 5,
                'rating_basis': 'analyst',
                'strength_source': 'mechanism_baseline',
                'mechanism_factors': dict(factors),
                'mechanism_evidence': {key: f'{key}按该位置可重复的技能职责与限制进行判断。' for key in factors},
                'scope_notes': f'在{role}承担明确的团队职责；比赛服版本未知，版本调整可能改变判断。',
                'kpl_role_games': 5,
                'kpl_wins': 1,
                'kpl_losses': 4,
                'peak_lookup': 'unavailable',
                'peak_note': '低样本时仅作独立旁证，本测试没有巅峰候选行。',
            }
        dimensions = {
            key: {
                'parts': {part: strength for part in score_bp.PARTS[key]},
                'evidence': [{'id': f'{prefix}-{key}', 'claim': '测试依据用于验证固定公式和评分边界，不代表真实阵容结论。', 'status': 'inference'}],
                **({'scenario': {
                    'trigger': '双方关键技能均可使用且路线已处理。',
                    'own_action': '按职责分配位置并保留后续应对技能。',
                    'opponent_response': '对手可以撤离或改变接战角度。',
                    'interaction': '此项只记录本阶段的边际决策影响。',
                    'failure': '条件不成立时放弃接战并先处理兵线。',
                    'incremental': True,
                }} if key in score_bp.SIMULATION else {}),
            }
            for key in score_bp.CAPS
        }
        return {
            'roles': roles,
            'hero_profiles': profiles,
            'dimensions': dimensions,
            'synergy_links': [
                {'heroes': heroes[:2], 'score': 7, 'level': '强', 'chain': '先控制目标再由队友补充后续输出。', 'counterplay': '对手可以拉开距离并等关键技能结束。'},
                {'heroes': heroes[2:4], 'score': 5, 'level': '中', 'chain': '队友按兵线和技能冷却决定先后到场。', 'counterplay': '对手可以先压制一条边线打断支援。'},
            ],
        }

    blue, red = team('b'), team('r')
    blue_heroes = list(blue['roles'].values())
    red_heroes = list(red['roles'].values())
    blue['counter_links'] = [
        {'id': 'blue-c1', 'actors': [blue_heroes[0]], 'targets': [red_heroes[0]], 'score': 7, 'level': '强',
         'mechanism': '先以边线控制限制目标移动，再让近身队友跟进输出。',
         'condition': '侧翼视野已建立且对方位移技能刚刚交出。',
         'response': '对手可提前散开站位，并保留净化或反手控制。'},
        {'id': 'blue-c2', 'actors': [blue_heroes[1]], 'targets': [red_heroes[1]], 'score': 5, 'level': '中',
         'mechanism': '远端进场能切入后排，但需要队友同步封住撤退路线。',
         'condition': '对方核心与保护位距离过远且己方支援能够及时到场。',
         'response': '对手可分区拖延，让先手目标与后续输出脱节。'},
    ]
    red['counter_links'] = [
        {'id': 'red-c1', 'actors': [red_heroes[0]], 'targets': [blue_heroes[0]], 'score': 7, 'level': '强',
         'mechanism': '边线留人命中后由队友从第二角度进入，迫使目标交位移。',
         'condition': '目标身边缺少即时保护且红方技能衔接仍然可用。',
         'response': '对手可让前排先接近，核心保持安全距离并反向开团。'},
        {'id': 'red-c2', 'actors': [red_heroes[1]], 'targets': [blue_heroes[1]], 'score': 5, 'level': '中',
         'mechanism': '侧翼威胁迫使对方核心移动，短暂切断其持续输出角度。',
         'condition': '红方先处理侧面视野，且蓝方关键控制已用于清线。',
         'response': '对手可以放弃当前位置并换取目标区外的兵线和视野。'},
    ]
    return {'formula_version': score_bp.VERSION_V5, 'mode': 'draft', 'blue': blue, 'red': red,
            'analysis_sources': [{'title': '机制判断参考', 'url': 'https://example.invalid/mechanism'}]}


def current_data_matchup():
    data_dir = ROOT / 'references' / 'data'
    manifest = json.loads((data_dir / 'manifest.json').read_text(encoding='utf-8'))
    role_input = json.loads((data_dir / manifest['role_index']['input']).read_text(encoding='utf-8'))
    by_role = {role: [] for role in score_bp.ROLES}
    for row in role_input['rows']:
        by_role[row['role']].append(row)

    sides = {}
    for side_name, pick_offset in [('blue', 0), ('red', 1)]:
        roles, profiles = {}, {}
        for role in sorted(score_bp.ROLES):
            row = by_role[role][pick_offset]
            hero = row['hero']
            roles[role] = hero
            profiles[hero] = {
                'role': role,
                'strength': 6.5,
                'rating_basis': 'analyst',
                'strength_source': 'mechanism_baseline',
                'kpl_role_games': row.get('picks'),
                'kpl_wins': row.get('wins'),
                'kpl_losses': row.get('losses'),
                'peak_lookup': 'retrieved' if row.get('picks') is None or row.get('picks') < 5 else 'unavailable',
                'peak_note': '职业样本较少时只读取独立候选统计，绝不用于机制分。',
            }
        sides[side_name] = {'roles': roles, 'hero_profiles': profiles}
    return {'formula_version': score_bp.VERSION_V5, **sides}, role_input


class V5ScoringTests(unittest.TestCase):
    def test_professional_wins_picks_and_bp_rates_do_not_change_mechanism_strength(self):
        original = v5_matchup()
        base = score_bp.compare(original)
        changed = copy.deepcopy(original)
        for profile in changed['blue']['hero_profiles'].values():
            profile.update(kpl_role_games=100, kpl_wins=0, kpl_losses=100, pick_rate=1.0, bp_rate=1.0)
        scored = score_bp.compare(changed)
        self.assertEqual(scored['blue']['hero_profiles'], changed['blue']['hero_profiles'])
        self.assertEqual(scored['blue']['scores_0_10']['strength'], base['blue']['scores_0_10']['strength'])
        self.assertEqual(scored['blue']['total'], base['blue']['total'])

    def test_high_pick_low_win_does_not_auto_lower_m(self):
        matchup = v5_matchup()
        baseline = score_bp.compare(matchup)['blue']['scores_0_10']['strength']
        for profile in matchup['blue']['hero_profiles'].values():
            profile.update(kpl_role_games=80, kpl_wins=0, kpl_losses=80)
        self.assertEqual(score_bp.compare(matchup)['blue']['scores_0_10']['strength'], baseline)

    def test_zero_wins_in_three_games_does_not_auto_lower_m(self):
        matchup = v5_matchup()
        baseline = score_bp.compare(matchup)['blue']['scores_0_10']['strength']
        for profile in matchup['blue']['hero_profiles'].values():
            profile.update(kpl_role_games=3, kpl_wins=0, kpl_losses=3,
                           peak_lookup='unavailable', peak_note='三场职业样本只作旁证，不参与四因子机制分。')
        self.assertEqual(score_bp.compare(matchup)['blue']['scores_0_10']['strength'], baseline)

    def test_nan_missing_factor_wrong_weight_and_strength_mismatch_are_rejected(self):
        with self.assertRaises(ValueError):
            mechanism_strength({'role_execution': math.nan, 'reliability': 5, 'utility': 5, 'economy': 5})
        with self.assertRaises(ValueError):
            mechanism_strength({'role_execution': 5, 'reliability': 5, 'utility': 5})
        with self.assertRaises(ValueError):
            mechanism_strength({'role_execution': 5, 'reliability': 5, 'utility': 5, 'economy': 5},
                               {**MECHANISM_WEIGHTS, 'economy': 0.21})

        for mutation in (
            lambda p: p['mechanism_factors'].update(role_execution=float('nan')),
            lambda p: p['mechanism_factors'].pop('utility'),
            lambda p: p.update(mechanism_weights={**MECHANISM_WEIGHTS, 'economy': 0.21}),
            lambda p: p.update(strength=p['strength'] + 0.1),
        ):
            matchup = v5_matchup()
            mutation(next(iter(matchup['blue']['hero_profiles'].values())))
            with self.assertRaises(ValueError):
                score_bp.compare(matchup)

    def test_cross_side_counter_relation_is_rejected_and_valid_links_are_copied(self):
        matchup = v5_matchup()
        comparison = score_bp.compare(matchup)
        self.assertEqual(comparison['blue']['counter_links'], matchup['blue']['counter_links'])
        self.assertIsNot(comparison['blue']['counter_links'], matchup['blue']['counter_links'])

        bad = copy.deepcopy(matchup)
        bad['blue']['counter_links'][0]['actors'] = [bad['red']['roles']['对抗路']]
        with self.assertRaises(ValueError):
            score_bp.compare(bad)

    def test_v4_selftest_and_probability_complement_are_preserved(self):
        score_bp.self_test()
        matchup = v5_matchup()
        first = score_bp.compare(matchup)
        swapped = score_bp.compare({**matchup, 'blue': matchup['red'], 'red': matchup['blue']})
        self.assertTrue(math.isclose(first['blue_probability_unrounded'] + swapped['blue_probability_unrounded'], 100))
        self.assertEqual(first['blue_estimate_percent'] + swapped['blue_estimate_percent'], 100)

    def test_v5_provenance_uses_current_role_input_counts_and_keeps_unknown_as_null(self):
        matchup, role_input = current_data_matchup()
        context = report_provenance.build_context(matchup, ROOT)
        source_rows = {(row['hero'], row['role']): row for row in role_input['rows']}
        for side in ('blue', 'red'):
            for role, hero in matchup[side]['roles'].items():
                row = source_rows[(hero, role)]
                stats = context['heroes'][side][hero]
                self.assertEqual(stats['picks'], row['picks'])
                self.assertEqual(stats['wins'], row['wins'])
                self.assertEqual(stats['losses'], row['losses'])
                self.assertEqual(stats['pick_rate'], row['pick_rate'])
                self.assertEqual(stats['bp_rate'], row['bp_rate'])
                self.assertTrue(stats['statistics_verified'])
                self.assertFalse(stats['mechanism_reviewed'])
                self.assertFalse(stats['verified'])
                self.assertEqual(stats['rating_basis'], 'analyst')

        mismatched = copy.deepcopy(matchup)
        first_hero = mismatched['blue']['roles'][sorted(score_bp.ROLES)[0]]
        mismatched['blue']['hero_profiles'][first_hero]['kpl_wins'] += 1
        with self.assertRaises(ValueError):
            report_provenance.build_context(mismatched, ROOT)

        unknown = copy.deepcopy(matchup)
        unknown_role = sorted(score_bp.ROLES)[0]
        old_hero = unknown['blue']['roles'][unknown_role]
        del unknown['blue']['hero_profiles'][old_hero]
        unknown_hero = '__unknown_role_row__'
        unknown['blue']['roles'][unknown_role] = unknown_hero
        unknown['blue']['hero_profiles'][unknown_hero] = {
            'role': unknown_role, 'strength': 6.5, 'rating_basis': 'analyst',
            'strength_source': 'mechanism_baseline', 'kpl_role_games': None,
            'kpl_wins': None, 'kpl_losses': None,
        }
        unknown_context = report_provenance.build_context(unknown, ROOT)['heroes']['blue'][unknown_hero]
        for field in ('picks', 'wins', 'losses', 'win_rate', 'pick_rate', 'bp_rate'):
            self.assertIsNone(unknown_context[field])
        self.assertFalse(unknown_context['statistics_verified'])
        self.assertFalse(unknown_context['statistics_source_row_found'])

    def test_low_sample_peak_rows_are_separate_context_not_strength_inputs(self):
        matchup, _ = current_data_matchup()
        context = report_provenance.build_context(matchup, ROOT)
        low_sample_profiles = []
        for side in ('blue', 'red'):
            for hero, profile in matchup[side]['hero_profiles'].items():
                if profile['kpl_role_games'] is not None and profile['kpl_role_games'] < 5:
                    low_sample_profiles.append(context['heroes'][side][hero])
        self.assertTrue(low_sample_profiles, 'fixture should include at least one low-sample same-role row')
        self.assertTrue(all('peak_statistics' in row for row in low_sample_profiles))

    def test_offline_renderer_keeps_sources_without_duplicate_payload_or_default_sidecars(self):
        matchup = v5_matchup()
        byte_data = b'\x89PNG\r\n\x1a\n'
        digest = hashlib.sha256(byte_data).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            skill_dir = Path(temporary)
            (skill_dir / 'assets' / 'templates').mkdir(parents=True)
            (skill_dir / 'assets' / 'templates' / 'annual-report.html').write_text('<script>__REPORT_DATA__</script>', encoding='utf-8')
            entries = {}
            hero_names = list(matchup['blue']['roles'].values()) + list(matchup['red']['roles'].values())
            for index, name in enumerate(['kv', 'logo', *hero_names]):
                filename = f'{index}.png'
                (skill_dir / 'assets' / filename).write_bytes(byte_data)
                entries[name] = {'file': f'assets/{filename}', 'source_url': f'https://example.invalid/{name}', 'sha256': digest}
                if name not in ('kv', 'logo'):
                    entries[name]['hero_id'] = index
            manifest_path = skill_dir / 'assets' / 'visual-assets.json'
            manifest_path.write_text(json.dumps({'event_year': 2026, 'kv': entries['kv'], 'logo': entries['logo'],
                                                 'heroes': {key: value for key, value in entries.items() if key not in ('kv', 'logo')},
                                                 'sources': []}), encoding='utf-8')
            comparison = {'blue': {'roles': matchup['blue']['roles'], 'hero_profiles': matchup['blue']['hero_profiles']},
                          'red': {'roles': matchup['red']['roles'], 'hero_profiles': matchup['red']['hero_profiles']}}
            context = {'data_cutoff': '2026-10-29', 'sources': []}
            output = skill_dir / 'out' / 'report.html'
            with patch.object(render_report, 'compare', return_value=comparison), \
                    patch.object(render_report, 'build_context', return_value=context):
                result = render_report.render(matchup, output, skill_dir=skill_dir, asset_manifest=manifest_path)
                invalid=output.with_name('invalid.html')
                with self.assertRaises(ValueError):
                    render_report.render(matchup,invalid,skill_dir=skill_dir,asset_manifest=manifest_path,audit_dir=invalid.parent)
                self.assertFalse(invalid.exists())

            html = output.read_text(encoding='utf-8')
            payload = json.loads(html.removeprefix('<script>').removesuffix('</script>'))
            self.assertNotIn('matchup',payload)
            self.assertEqual(payload['analysis_sources'], matchup['analysis_sources'])
            self.assertEqual(payload['template_version'], 'platinum-bp-template-v1-restored-20261106')
            self.assertEqual(result['audit_files'],[])
            self.assertEqual(list(output.parent.iterdir()),[output])
            self.assertTrue(result['png_not_yet_exported'])


if __name__ == '__main__':
    unittest.main()
