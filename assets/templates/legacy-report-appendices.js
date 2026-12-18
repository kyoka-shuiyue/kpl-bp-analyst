// 旧版量表复盘使用的两章。生成器只把这段代码打包进历史公式报告。
{
 const nav=document.querySelector('.nav-links');
 nav.insertAdjacentHTML('beforeend','<a href="#statistics">职业数据</a><a href="#evidence">依据</a>');
 document.querySelector('main > footer').insertAdjacentHTML('beforebegin',
  '<section class="chapter" id="statistics"></section><section class="chapter" id="evidence"></section>');

 const rows=['blue','red'].flatMap(side=>roleEntries(side).map(([role,hero],i)=>{
  const stats=X.heroes[side][hero];
  const sample=stats.picks==null?'本路场数待核':stats.picks<5?'低样本，仅作旁证':'来源计数已核对';
  return `<tr class="${side==='red'&&!i?'team-divider':''}">
    <td><span class="stats-hero"><img src="${H[hero].uri}" alt="${esc(hero)}">${esc(hero)}</span></td>
    <td>${esc(sideName[side])} · ${esc(D.players?.[side]?.[hero]||'未提供')}</td><td>${esc(role)}</td>
    <td>${stats.picks??'—'}</td><td>${stats.wins??'—'}</td><td>${stats.losses??'—'}</td>
    <td>${pct(stats.win_rate)}</td><td>${pct(stats.pick_rate)}</td><td>${pct(stats.bp_rate)}</td><td>${sample}</td>
   </tr>`;
 })).join('');
 const timing=isRetrospective
  ?`本场在 ${esc(P.match_date)} 举行，统计截至 ${esc(X.data_cutoff)}，包含比赛日之后的小局。`
  :'统计采用所选快照的已完赛小局。';
 $('statistics').innerHTML=heading('05','十英雄职业统计 · 逐项核对','按实际分路统计；出场率与总体 BP 率不是同一个指标，职业小样本保留原数。')+
  `<div class="stats-wrap"><table class="stats-table"><thead><tr><th>英雄</th><th>战队 / 选手</th><th>分路</th><th>P</th><th>W</th><th>L</th><th>胜率</th><th>出场率</th><th>总体 BP 率</th><th>样本状态</th></tr></thead>
    <tbody>${rows}</tbody></table></div>
    <p class="statistics-note">统计截止 ${esc(X.data_cutoff)}，普通征召 ${X.normal_games} 局；${X.ultimate_games} 局巅峰对决单列。${timing}${D.mode==='ultimate'?' 本局为盲选的巅峰对决，双方可以选同一英雄。':''}</p>`;

 const effects=A.effect_ledger.map(e=>`<article class="ledger"><h3>${esc(e.actors.join('＋'))} → ${esc(e.targets.join('／')||'己方联动')} · ${esc(e.target_mode)}</h3>
   <p>${esc(e.mechanism)}</p><p class="constraint">${esc(e.constraint)}</p>
   <p><a href="${esc(e.source_url)}" target="_blank" rel="noopener noreferrer">查看机制来源 ↗</a></p></article>`).join('');
 const sources=[...sourceMap].map(([url,title])=>`<li><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a></li>`).join('');
 $('evidence').innerHTML=heading('06','机制边界与直接来源','区分职业统计核对、官网技能文本、比赛服对应与人工推断。')+
  `<div class="limits"><b>本页的已知限制</b><ul>${A.blockers.map(t=>`<li>${esc(t)}</li>`).join('')}</ul>
    <p>${esc(A.basis)} 版本未知不自动填成中等分，也不把结构检查当成预测验证。</p></div>
    <div class="ledger-grid">${effects}</div><ul class="sources">${sources}</ul>`;
}
