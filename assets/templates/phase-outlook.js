(function mountPhaseOutlook() {
  const outlook = C.phase_outlook;
  const range = w => w.end_minute === null ? `${w.start_minute} 分钟起` : `${w.start_minute} 至 ${w.end_minute} 分钟前`;
  const time = w => `${w.anchor_minute}:00`;
  const team = {blue:esc(sideName.blue), red:esc(sideName.red)};

  function pair(w) {
    if (w.status !== 'estimated') return '<span class="phase-pair phase-pending">待评</span>';
    return `<span class="phase-pair"><b class="blue-text">${fmt(w.blue_percent,2)}%</b><b class="red-text">${fmt(w.red_percent,2)}%</b></span>`;
  }

  function basis(w) {
    const rows = Object.entries(w.indicators).map(([key,r]) =>
      `<tr><th scope="row">${key==='sidelane'?'运营能力':esc(names[key])} / ${fmt(r.cap,0)}</th><td>${fmt(r.blue,2)}</td><td>${fmt(r.red,2)}</td><td>${esc(r.reason)}</td></tr>`).join('');
    const totals = [['指标实得 / 70','indicator_points'],['主观实得 / 30','judgment_points'],['时点总分 / 100','total']]
      .map(([label,k])=>`<tr><th scope="row">${label}</th><td>${fmt(w.blue[k],3)}</td><td>${fmt(w.red[k],3)}</td></tr>`).join('');
    return `<details class="phase-basis"><summary>查看双方评分与换算</summary>
      <p>指标原分满分 10，按各项上限折算。主观部分按路线可行性 18 分、回应后兑现 12 分折算。</p>
      <div class="phase-scroll" tabindex="0" role="region" aria-label="指标原分与理由，可横向滚动"><table class="phase-table"><thead><tr><th>指标 / 上限</th><th>${team.blue}</th><th>${team.red}</th><th>本时点的比较理由</th></tr></thead><tbody>${rows}
      <tr><th scope="row">路线可行性 / 18</th><td>${fmt(w.judgment.blue.feasible,2)}</td><td>${fmt(w.judgment.red.feasible,2)}</td><td>见双方获胜路线</td></tr>
      <tr><th scope="row">回应后兑现 / 12</th><td>${fmt(w.judgment.blue.response,2)}</td><td>${fmt(w.judgment.red.response,2)}</td><td>见对手应对后的实际所得</td></tr></tbody></table></div>
      <table class="phase-table phase-totals"><thead><tr><th>分数</th><th>${team.blue}</th><th>${team.red}</th></tr></thead><tbody>${totals}</tbody></table>
      <p>使用未舍入总分。${team.blue} 的 ${fmt(w.blue.total,3)} 分占两队总分之和约 ${fmt(w.blue_percent,2)}%，${team.red} 为 ${fmt(w.red_percent,2)}%。</p></details>`;
  }

  function detail(w) {
    const summary = `<summary><span class="phase-when">${w.label} · ${time(w)} 均势</span>${pair(w)}</summary>`;
    let body;
    if (w.status === 'estimated') {
      const routes = ['blue','red'].map(s=>`<div><h3 class="${s}-text">${team[s]} 的获胜路线</h3><p>${esc(w.judgment[s].plan)}</p><p><strong>对手回应后</strong>　${esc(w.judgment[s].after_reply)}</p></div>`).join('');
      body = `<p><strong>共同起点</strong>　${esc(w.state)}</p><div class="phase-routes">${routes}</div><p><strong>可能改变判断的条件</strong>　${esc(w.swing)}</p>${basis(w)}`;
    } else {
      body = `<p>${esc(w.reason)}</p>`;
    }
    return `<details class="phase-detail" id="phase-${w.key}">${summary}${body}</details>`;
  }

  function phaseLink(w) {
    const ready = w.status === 'estimated';
    const label = `${esc(w.label)} · ${time(w)}`;
    const values = ready ? `${team.blue} ${fmt(w.blue_percent,2)}%，${team.red} ${fmt(w.red_percent,2)}%` : '待评';
    const head = ready
      ? `<b class="blue-text">${fmt(w.blue_percent,2)}%</b><span class="phase-name">${label}</span><b class="red-text">${fmt(w.red_percent,2)}%</b>`
      : `<span class="phase-name">${label}</span><span class="phase-pending">待评</span>`;
    return `<a class="phase-link" href="#phase-${w.key}" aria-controls="phase-${w.key}" aria-label="${label} 均势，${values}。查看评分理由"><span class="phase-line${ready?'':' pending'}">${head}</span>${predictionTrack(ready?fmt(w.blue_percent,2):null)}</a>`;
  }
  const legend = `<span class="blue-text">${team.blue}</span> / <span class="red-text">${team.red}</span>`;
  const main = document.querySelector('.pk-banner');
  const panel = document.createElement('section');
  panel.className = 'pk-group';
  panel.setAttribute('aria-label','整局与分时阵容胜率');
  main.before(panel);
  panel.append(main);
  main.querySelector('.pk-caption b').textContent = '整体阵容胜率';
  if (PK.status === 'estimated') {
    const gap = Number(displayPercent('red')) - Number(displayPercent('blue'));
    const lead = gap === 0 ? '双方显示持平' : `${gap>0?'红':'蓝'}方领先 ${fmt(Math.abs(gap),2)} 个百分点`;
    main.querySelector('.pk-meta').insertAdjacentHTML('afterbegin',`<strong class="pk-gap">${lead}</strong>`);
  }
  panel.insertAdjacentHTML('beforeend', `<div class="phase-summary"><h2 id="phase-strip-label">分时胜率 <small>双方均势到该时点后，最终赢下整局的机会</small></h2><div class="phase-links">${outlook.windows.map(phaseLink).join('')}</div></div>`);
  const placement = $('draft-process') || $('conclusion') || $('overview');
  const ranges = outlook.windows.map(w=>`${w.label}为${range(w)}`).join('，');
  placement.insertAdjacentHTML('afterend', `<section class="chapter phase-chapter" id="phase-outlook" aria-labelledby="phase-heading"><h2 id="phase-heading">均势进入这个时点，谁更容易赢下整局？</h2>
    <p>${ranges}。整体从 0:00 算，前期另取 6:00 观察首次发育后的局面。三段分别假设经济、经验、塔况和关键资源相近，判断一直延伸到比赛结束。</p>
    <p>下列百分比按 ${legend} 排列。各时点独立估计，尚缺同分钟均势样本做实战校准。</p>
    ${outlook.windows.map(detail).join('')}</section>`);
  function openLinkedPhase() {
    const w = outlook.windows.find(item=>location.hash === '#phase-'+item.key);
    if (w) $('phase-'+w.key).open = true;
  }
  document.querySelectorAll('.phase-link').forEach(link=>link.addEventListener('click',()=>{ $(link.hash.slice(1)).open = true; }));
  addEventListener('hashchange',openLinkedPhase);
  openLinkedPhase();
})();
