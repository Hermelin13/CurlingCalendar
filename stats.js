const $ = (s) => document.querySelector(s);

async function loadJson(url) {
  const res = await fetch(`${url}${url.includes('?') ? '&' : '?'}t=${Date.now()}`, { cache:'no-store' });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

function escapeHtml(value='') {
  return String(value).replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#039;','"':'&quot;'}[c]));
}

function formatDateCZ(dateStr) {
  const d = new Date(`${dateStr}T12:00:00`);
  return new Intl.DateTimeFormat('cs-CZ', { day:'numeric', month:'numeric', year:'numeric' }).format(d);
}

function outcomeLabel(outcome) {
  return outcome === 'win' ? 'V' : outcome === 'loss' ? 'P' : 'R';
}

function outcomeText(outcome) {
  return outcome === 'win' ? 'Výhra' : outcome === 'loss' ? 'Prohra' : 'Remíza';
}

// Overview across all competitions returned by /api/stats. Independent of advanced end data.
function renderOwnSummary(data) {
  const host=$('#own-summary-insights');
  const s=data.summary||{}, n=s.played||0, items=[];
  const fmt=v=>v.toLocaleString('cs-CZ',{minimumFractionDigits:1,maximumFractionDigits:1});
  const pc=(a,b)=>`${Math.round(100*a/b)} %`;
  const signed=v=>`${v>0?'+':''}${fmt(v)}`;
  if(n){
    const diff=(s.pointsFor-s.pointsAgainst)/n;
    items.push(['Skórování',`Na zápas získáváme Ø ${fmt(s.pointsFor/n)} a inkasujeme Ø ${fmt(s.pointsAgainst/n)} kamenů. Bilance ${signed(diff)} kamene na zápas.`]);
    items.push(['Výsledky',`Vyhráli jsme ${s.wins}/${n} zápasů (${pc(s.wins,n)}), ${s.draws} remizovali a ${s.losses} prohráli.`]);
    const recent=(data.form||[]).slice(0,5);
    if(recent.length)items.push(['Aktuální forma',`Z posledních ${recent.length} zápasů: ${recent.filter(o=>o==='win').length} výher, ${recent.filter(o=>o==='draw').length} remíz, ${recent.filter(o=>o==='loss').length} proher.`]);
    const close=(data.matches||[]).filter(m=>Math.abs(m.ourScore-m.opponentScore)===1);
    if(close.length)items.push(['Těsné zápasy',`O jediný kámen skončilo ${close.length} zápasů; ${close.filter(m=>m.outcome==='win').length} jsme vyhráli a ${close.filter(m=>m.outcome==='loss').length} prohráli.`]);
    if(s.lsdKnown)items.push(['Výhoda z LSD',`První end s výhodou v ${s.lsdAdvantages}/${s.lsdKnown} zápasů se známým LSD (${pc(s.lsdAdvantages,s.lsdKnown)}).`]);
    else items.push(['Výhoda z LSD','Zatím bez známých výsledků LSD.']);
    const comps=(data.competitions||[]).filter(c=>c.played>0);
    if(comps.length>1)items.push(['Rozdíly mezi soutěžemi',comps.map(c=>`${c.competition}: ${pc(c.wins,c.played)} výher (${c.wins}/${c.played}), Ø bilance ${signed((c.pointsFor-c.pointsAgainst)/c.played)} kamene na zápas`).join('; ')+'.']);
  }else items.push(['Bez dat','Zatím nejsou dostupné výsledky zápasů.']);
  host.innerHTML=items.map(([label,value])=>`<div class="analysis-insight"><strong>${escapeHtml(label)}</strong><p>${escapeHtml(value)}</p></div>`).join('')+'<p class="analysis-foot">Vyhodnocení všech zápasů dostupných v přehledu. Podrobná analýza endů a LSD je níže v sekci Divize; malé vzorky ber s rezervou.</p>';
}

function render(data) {
  renderOwnSummary(data);
  const s = data.summary || {};
  const cards = [
    ['Zápasy', s.played ?? 0],
    ['Výhry', s.wins ?? 0],
    ['Prohry', s.losses ?? 0],
    ['Remízy', s.draws ?? 0],
    ['Úspěšnost', `${s.winPct ?? 0} %`],
    ['Skóre', `${s.pointsFor ?? 0}:${s.pointsAgainst ?? 0}`],
    ['Rozdíl', `${(s.difference ?? 0) > 0 ? '+' : ''}${s.difference ?? 0}`],
    ['Výhoda z LSD', `${s.lsdAdvantages ?? 0} / ${s.lsdKnown ?? 0}`],
  ];
  $('#summary-cards').innerHTML = cards.map(([label,value]) =>
    `<article class="stat-card"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></article>`
  ).join('');

  $('#form-strip').innerHTML = (data.form || []).length
    ? data.form.map(o => `<span class="form-dot form-${o}" title="${outcomeText(o)}">${outcomeLabel(o)}</span>`).join('')
    : '<span class="small-muted">Zatím bez výsledků</span>';

  $('#competition-body').innerHTML = (data.competitions || []).map(c => `
    <tr>
      <td data-label="Soutěž"><strong>${escapeHtml(c.competition)}</strong></td>
      <td data-label="Pořadí"><strong class="standing-position">${Number.isInteger(c.position) ? `${c.position}.` : '—'}</strong></td>
      <td data-label="Zápasy">${c.played}</td>
      <td data-label="Výhry">${c.wins}</td>
      <td data-label="Remízy">${c.draws}</td>
      <td data-label="Prohry">${c.losses}</td>
      <td data-label="Skóre">${c.pointsFor}:${c.pointsAgainst}</td>
      <td data-label="+/-">${c.difference > 0 ? '+' : ''}${c.difference}</td>
      <td data-label="Úspěšnost">${c.winPct} %</td>
      <td data-label="Výhoda LSD">${c.lsdAdvantages ?? 0}/${c.lsdKnown ?? 0}</td>
    </tr>`).join('') || '<tr><td colspan="10" class="empty">Zatím nejsou zadané žádné výsledky.</td></tr>';

  $('#matches-body').innerHTML = (data.matches || []).map(m => `
    <tr class="match-row">
      <td data-label="Datum">${escapeHtml(formatDateCZ(m.date))}</td>
      <td data-label="Soupeř"><strong>${escapeHtml(m.opponent)}</strong></td>
      <td data-label="Soutěž">${escapeHtml(m.competition)}</td>
      <td data-label="Výsledek"><span class="match-result result-${m.outcome}">${m.ourScore}:${m.opponentScore}</span></td>
      <td data-label="Místo">${escapeHtml(m.location || '—')}</td>
    </tr>`).join('') || '<tr><td colspan="5" class="empty">Zatím nejsou zadané žádné výsledky.</td></tr>';
}

async function requestStats(base) {
  const res = await fetch(`${base}/api/stats?t=${Date.now()}`, { cache:'no-store' });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `API ${res.status}`);
  return body;
}

async function fetchStats(base) {
  let lastError = null;

  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      return await requestStats(base);
    } catch (err) {
      lastError = err;
      if (attempt === 0) await new Promise(resolve => setTimeout(resolve, 350));
    }
  }

  throw lastError || new Error('API není dostupné.');
}

async function boot() {
  const errorLabel = $('#stats-error');
  try {
    const config = await loadJson('config/config.json');
    const base = String(
      config.apiBase || 'https://cb-butchers-api.adamdaliborj.workers.dev'
    ).replace(/\/$/, '');

    const body = await fetchStats(base);
    render(body);
    errorLabel.textContent = '';
  } catch (err) {
    $('#own-summary-insights').textContent = 'Výsledky se nepodařilo načíst.';
    errorLabel.textContent =
      `Statistiky se nepodařilo načíst: ${err?.message || 'neznámá chyba'}`;
  }
}

boot();
