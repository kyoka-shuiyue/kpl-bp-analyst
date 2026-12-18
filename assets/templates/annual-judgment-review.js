// 差额用原评分表实得分计算。这里显示的动作与正文使用同一份分支证据。
{
  const panel = document.getElementById('pk-evidence');
  if (panel && PK.status === 'estimated' && PK.method !== 'outcome-gap-v1') {
    const rows = Object.keys(caps).map(key => {
      const blue = C.blue.points[key], red = C.red.points[key];
      return {key, blue, red, delta: blue - red};
    });
    const signed = n => (Math.abs(n) < 1e-10 ? '' : n > 0 ? '+' : '−') + fmt(Math.abs(n), 3);
    const headline = (side, sign) => {
      const largest = Math.max(...rows.map(row => sign * row.delta));
      if (largest < 1e-10) return `${esc(sideName[side])}没有单项领先`;
      const leaders = rows.filter(row => Math.abs(sign * row.delta - largest) < 1e-10);
      return `${esc(sideName[side])}领先最多的是${leaders.map(row => esc(names[row.key])).join('、')}（${fmt(largest, 3)} 分）`;
    };
    const body = rows.map(row =>
      `<tr data-point-key="${esc(row.key)}"><th scope="row">${esc(names[row.key])}</th><td>${fmt(row.blue,3)}</td><td>${fmt(row.red,3)}</td><td>${signed(row.delta)}</td></tr>`
    ).join('');
    const net = PK.blue.total - PK.red.total;
    panel.insertAdjacentHTML('beforeend', `<section class="judgment-deltas"><h3>哪些分项拉开了总分</h3>
      <p>${headline('blue',1)}。${headline('red',-1)}。</p>
      <details><summary>逐项对照 · 蓝方减红方合计 ${signed(net)} 分</summary>
      <table class="threshold-table"><caption>双方实际得分与差额</caption><thead><tr><th>分项</th>
      <th>${esc(sideName.blue)}</th><th>${esc(sideName.red)}</th><th>蓝减红</th></tr></thead>
      <tbody>${body}</tbody><tfoot><tr><th scope="row">总分</th><td>${fmt(PK.blue.total,3)}</td>
      <td>${fmt(PK.red.total,3)}</td><td>${signed(net)}</td></tr></tfoot></table></details></section>`);
  }

  const status = {committed:'本轮投入', spent:'已交', unavailable:'本轮不可用'};
  const labels = ids => ids.map(id => {
    const effect = effectsById.get(id);
    return `<a href="#effect-${esc(id)}">${esc(effect.label)}</a>`;
  }).join('、');
  for (const scene of A.common_scenarios) {
    const article = document.getElementById('scene-' + scene.id);
    const cards = article.querySelectorAll('.branch');
    scene.branches.forEach((branch, index) => {
      const active = labels(branch.effect_refs || []);
      const context = labels(branch.context_effect_refs || []);
      const claims = branch.resource_claims.map(claim => {
        const resource = TC.resources[claim.token];
        return `<li>${esc(resource.hero)} · ${esc(resource.slot)}（${status[claim.state || 'committed']}） · ${esc(claim.purpose)}</li>`;
      }).join('');
      if (!active && !context && !claims) return;
      cards[index].insertAdjacentHTML('beforeend', `<details class="branch-evidence"><summary>这条走法用到了什么</summary>
        ${active ? `<p>本轮兑现 · ${active}</p>` : ''}
        ${context ? `<p>背景或空窗 · ${context}</p>` : ''}
        ${claims ? `<ul>${claims}</ul>` : ''}</details>`);
    });
  }
}
