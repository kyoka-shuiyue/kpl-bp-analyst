#!/usr/bin/env python3
"""核验BP原始输入，复用白金弧面模板生成离线HTML；PNG由浏览器导出。"""
import argparse
import copy
import json
from pathlib import Path
from public_assets import report_assets
from report_provenance import build_context
from score_bp import compare, is_annual_input, RADAR, LABELS
from annual_coach_strength import VERSION_COACH, select_snapshot
from query_lineups import report_draft_process
from assessment_review import review_assessment
from lineup_realization import review_realization


def render(matchup, output, skill_dir=None, asset_manifest=None, audit_dir=None, *, fetch_missing=False):
    output=Path(output)
    if audit_dir is not None and Path(audit_dir).resolve()==output.parent.resolve():
        raise ValueError('审计目录须与正式交付目录分开')
    skill_dir=Path(skill_dir) if skill_dir else Path(__file__).resolve().parents[1]
    assessment=review_assessment(matchup)
    realization=review_realization(matchup)
    comparison=compare(matchup,skill_dir)
    context=build_context(matchup,skill_dir)
    asset_manifest=Path(asset_manifest) if asset_manifest else skill_dir/'assets/visual-assets.json'
    packed=json.loads(asset_manifest.read_text(encoding='utf8'))
    if packed.get('event_year') is not None and int(context['data_cutoff'][:4])!=packed['event_year']:
        raise ValueError('统计年份与年总主题素材年份不符，需要更新该年度主视觉。')
    hero_names = [hero for side in ('blue', 'red') for hero in matchup[side]['roles'].values()]
    if fetch_missing:
        from cache_portraits import cache_portraits
        cache_portraits(skill_dir, packed, hero_names, include_logo=True)
    background, assets = report_assets(skill_dir, packed, hero_names)
    presentation=matchup.get('presentation',{})
    conclusion=presentation.get('conclusion')
    if conclusion is not None:
        if (not isinstance(conclusion,dict) or
                not all(isinstance(conclusion.get(k),str) and conclusion[k].strip() for k in ('condition','watch')) or
                not isinstance(conclusion.get('points'),list) or not conclusion['points']):
            raise ValueError('presentation.conclusion需成立条件、关键观察点和理由列表')
        for point in conclusion['points']:
            if not isinstance(point,dict) or not all(isinstance(point.get(k),str) and point[k].strip() for k in ('title','text')):
                raise ValueError('结论的每条理由需title和text')
            if not isinstance(point.get('sources',[]),list):raise ValueError('结论来源须为列表')
            for source in point.get('sources',[]):
                if (not isinstance(source,dict) or not isinstance(source.get('title'),str) or not source['title'].strip() or
                        not isinstance(source.get('url'),str) or not source['url'].startswith(('https://','http://'))):
                    raise ValueError('结论来源需标题和HTTP(S)链接')
    team_counter=comparison.get('team_counter')
    if assessment is not None and isinstance(assessment.get('dimension_readout'), dict):
        assessment = copy.deepcopy(assessment)
        assessment['dimension_readout'] = [
            {**(row if isinstance(row, dict) else {'verdict': str(row)}), 'key': key}
            for key, row in assessment['dimension_readout'].items()]
    if team_counter is not None:
        assessment=copy.deepcopy(assessment)
        assessment['dimension_readout']=[d for d in assessment.get('dimension_readout',[]) if d['key']!='counter']
        assessment['dimension_readout'].append({'key':'counter','title':'五人实际克制','verdict':team_counter['verdict']})
    prediction=comparison.get('score_prediction')
    if prediction is not None:
        if prediction['status']=='estimated':
            favored=prediction['favored_side']
            gap_model = prediction['method'] == 'outcome-gap-v1'
            reviewed = (team_counter or {}).get('version') == 'team-counter-v2' or gap_model
            tied = favored == 'even' if reviewed else prediction['blue_percent'] == 50
            if tied:
                headline='综合判断：双方接近'
            else:
                name=presentation.get(favored+'_label', '蓝方' if favored=='blue' else '红方')
                estimate = prediction['blue_percent_unrounded'] if reviewed else prediction['blue_percent']
                headline=f'综合判断：{name}'+(' 略优' if abs(estimate-50)<5 else ' 占优')
            b, r = prediction['blue'], prediction['red']
            computed_basis = (
                f"按蓝、红方顺序，指标 {b['indicator_points']:.2f} / {r['indicator_points']:.2f}，"
                f"主观推演 {b['judgment_points']:.2f} / {r['judgment_points']:.2f}，"
                f"总分 {b['total']:.2f} / {r['total']:.2f}。")
            basis = (computed_basis + prediction['conversion_label'] + '；' + prediction['calibration']['reason_text'] + '。'
                     if gap_model else presentation.get('header_basis') or computed_basis)
        else:
            headline='综合胜率待评'
            basis=prediction['reason']
        presentation={**presentation, 'header_verdict':headline, 'header_basis':basis}
        assessment={**(assessment or {}), 'short_verdict':headline, 'verdict':headline+'。'+basis}
    analysis_sources=matchup.get('analysis_sources',[])
    if analysis_sources is None:analysis_sources=[]
    if not isinstance(analysis_sources,(list,dict)):
        raise ValueError('matchup.analysis_sources须为来源列表或映射')
    template_comparison=copy.deepcopy(comparison)
    # Keep older template text slots useful when v5 input supplies per-factor evidence only.
    for side in ['blue','red']:
        for profile in template_comparison[side]['hero_profiles'].values():
            if not profile.get('capability_evidence') and isinstance(profile.get('mechanism_evidence'),dict):
                profile['capability_evidence']='；'.join(str(v) for v in profile['mechanism_evidence'].values())
    # 页面只带实际使用的材料；完整复算结果可显式写入过程目录。
    for key in ('probability_kind','blue_probability_unrounded','blue_estimate_percent',
                'red_estimate_percent','probability_formula','probability_limits',
                'score_difference_blue_minus_red'):
        template_comparison.pop(key,None)
    template_assessment=copy.deepcopy(assessment)
    if template_assessment is not None:
        template_assessment.pop('legacy_audit',None)
    if comparison.get('formula_version') == VERSION_COACH:
        template_assessment = template_assessment or {}
        readout = {d['key']: d for d in template_assessment.get('dimension_readout', [])}
        readout['strength'] = {'key':'strength', 'title':'阵容强度',
            'verdict':'五位年总实际分路英雄分自动取均值；任一位置无分则基础轴待核，不补0。'}
        labels = comparison['dimension_labels']
        template_assessment['dimension_readout'] = [
            {**readout.get(key, {'key': key, 'title': labels[key], 'pending': True}),
             **({'title': labels[key]} if key == 'sidelane' else {})}
            for key in RADAR]
    if isinstance(analysis_sources,dict):analysis_sources=list(analysis_sources.values())
    template_version=('platinum-bp-template-7030-20261115' if prediction is not None
                      else 'platinum-bp-template-v1-restored-20261106')
    data={'mode':matchup.get('mode'),'comparison':template_comparison,'context':context,'presentation':presentation,'assets':assets,'assessment':assessment,
          'analysis_sources':analysis_sources,'template_version':template_version,
          'background':background,'players':matchup.get('players',{})}
    data['assessment']=template_assessment
    data['lineup_realization']=realization
    data['team_counter']=team_counter
    if comparison.get('formula_version') == VERSION_COACH:
        folder = skill_dir / 'references/data'
        data['draft_process'] = report_draft_process(matchup, folder, select_snapshot(folder, context['snapshot_id']))
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf8'))
        verification = manifest.get('latest_verification', {})
        if (verification.get('snapshot_id') == context['snapshot_id'] and
                verification.get('last_completed_date') == context['data_cutoff'] and
                verification.get('draft_games') == context['normal_games'] and
                verification.get('ultimate_games') == context['ultimate_games'] and
                verification.get('verified_game_records') == context['total_games'] and
                verification.get('differences') == []):
            data['data_verification'] = verification
    # JSON放在application/json节点；转义<避免用户文案形成脚本结束标签。
    payload=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    template_dir = skill_dir / 'assets/templates'
    template = (template_dir / 'annual-report.html').read_text(encoding='utf8')
    legacy_slot = '/*__LEGACY_APPENDICES__*/'
    if legacy_slot in template:
        appendices = ''
        if comparison.get('formula_version') != VERSION_COACH:
            appendices = (template_dir / 'legacy-report-appendices.js').read_text(encoding='utf8')
        elif (team_counter or {}).get('version') == 'team-counter-v2':
            appendices = (template_dir / 'annual-judgment-review.js').read_text(encoding='utf8')
        template = template.replace(legacy_slot, appendices)
    for slot, file in [('/*__PHASE_OUTLOOK__*/','phase-outlook.js'), ('/*__PHASE_STYLES__*/','phase-outlook.css')]:
        content = (template_dir/file).read_text(encoding='utf8') if 'phase_outlook' in comparison else ''
        template = template.replace(slot, content)
    if template.count('__REPORT_DATA__')!=1:raise ValueError('模板数据插槽必须且只能存在一次')
    html=template.replace('__REPORT_DATA__',payload)
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True);output.write_text(html,encoding='utf8')
    audit_files=[]
    if audit_dir is not None:
        audit_dir=Path(audit_dir)
        audit_dir.mkdir(parents=True,exist_ok=True)
        for suffix,obj in [('.comparison.json',comparison),('.provenance.json',context),('.assessment.json',assessment),
                           ('.prediction.json', prediction), ('.phase-outlook.json', comparison.get('phase_outlook')),
                           ('.draft-process.json', data.get('draft_process')),
                           ('.realization.json', realization), ('.team-counter.json', team_counter)]:
            if obj is None:continue
            path=audit_dir/(output.stem+suffix)
            path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
            audit_files.append(str(path.resolve()))
    return {'html':str(output.resolve()),'audit_files':audit_files,'png_not_yet_exported':True,
            'missing_avatars':[name for name, image in assets['heroes'].items() if image['kind']=='monogram'],
            'logo_cached':assets['logo']['kind']=='cache',
            'next_step':'浏览器等待__reportReady，使用导出首屏按钮保存一张PNG并实际查看；只交付PNG和HTML。'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('input', type=Path, nargs='?', help='本局的双方阵容与分析')
    inputs.add_argument('--preview', action='store_true', help='用已存档的完整复盘预览白金模板')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--assets', type=Path)
    parser.add_argument('--offline', action='store_true', help='只使用现有缓存和字徽，完全离线')
    parser.add_argument('--audit-dir', type=Path)
    parser.add_argument('--snapshot', help='显式选择历史统计快照')
    parser.add_argument('--before-date', help='仅用 YYYY-MM-DD 之前的赛事')
    parser.add_argument('--before-game', help='仅用已登记目标小局开打前的历史')
    args = parser.parse_args()
    path = args.input
    if args.preview:
        data_dir = Path(__file__).resolve().parents[1] / 'references/data'
        manifest = json.loads((data_dir / 'manifest.json').read_text(encoding='utf8'))
        path = data_dir / manifest['visualization']['example']
    matchup = json.loads(path.read_text(encoding='utf8'))
    for key, value in (('statistics_snapshot', args.snapshot), ('before_date', args.before_date),
                       ('before_game', args.before_game)):
        if value is not None:
            matchup[key] = value
    result = render(matchup, args.output, asset_manifest=args.assets, audit_dir=args.audit_dir,
                    fetch_missing=not args.offline)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__=='__main__':main()
