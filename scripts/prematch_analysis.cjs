// Reuse the project's existing verified analytics, with the same league/season and historical cutoff.
const fs = require('node:fs');
const {compute, factors, summary, buildInsights, tactics, teamKey, sourceLeague, season, reconcileManual} = require('../advanced-stats.js');
const input = JSON.parse(fs.readFileSync(0,'utf8'));
const valid = m => Array.isArray(m.score) && m.score.length === 2 && m.score.every(x => Number.isInteger(x) && x >= 0 && x <= 99);
const time = s => String(s || '').padStart(5,'0');
const cutoff = input.date + 'T' + time(input.time);
const before = m => /^\d{4}-\d{2}-\d{2}$/.test(m.date||'') && /^\d{1,2}:\d{2}$/.test(m.time||'') && m.date+'T'+time(m.time) < cutoff;
let rows = [];
for (const [url, source] of Object.entries(input.data.sources || {})) {
  const league = sourceLeague(url,source);
  if (league !== input.league || url !== input.sourceUrl) continue;
  rows.push(...(source.matches || []).filter(m => m.team && valid(m) && before(m) && season(m.date)===season(input.date)).map(m=>({...m,league})));
}
rows = reconcileManual(rows, (input.events || []).filter(e=>before({date:e.date,time:e.startTime}))).filter(m=>before(m) && m.league===input.league && season(m.date)===season(input.date));
const opponent = rows.filter(m => teamKey(m.team)===teamKey(input.opponent));
const stats = compute(opponent), info=summary(opponent), f=factors(stats.c);
const insights = Object.fromEntries(buildInsights(opponent,stats));
const insightKeys = {
  score: 'Sk\u00f3rov\u00e1n\u00ed',
  strongEnd: 'Nejsiln\u011bj\u0161\u00ed end',
  weakEnd: 'Nejslab\u0161\u00ed end',
  lsdDirection: 'LSD podle sm\u011bru',
};

const leagueStats = compute(rows);
const leagueFactors = factors(leagueStats.c);
const notes = opponent.length ? tactics(stats,leagueStats,true,opponent) : [['Bez dat','V této sezóně a lize nejsou ověřené historické údaje pro tohoto soupeře.']];
const fmt = x => Number.isFinite(x) ? x.toLocaleString('cs-CZ',{maximumFractionDigits:2,minimumFractionDigits:2}) : '—';
const pct = x => Number.isFinite(x) ? Math.round(x*100)+' %' : '—';
const c=stats.c;
// Add matchup-specific suggestions only when the sample supports them.
if (info.n) {
  const compared=stats.ends.filter(e=>e.played>=4).map(e=>({...e,diff:(e.for-e.against)/e.played}));
  const early=compared.filter(e=>e.end<=3 && e.diff<=-0.75).map(e=>e.end);
  if (early.length) notes.push(['Začátek zápasu','Slabší endy '+early.join(', ')+': vyvíjej tlak hned od začátku a snaž se vytvořit náskok.']);
  if(c.sdD>=8 && f.sd>=0.5 && !notes.some(([name])=>name==='Ztráty s výhodou')) notes.push(['Bez výhody','V '+(c.sdD-c.sdN)+'/'+c.sdD+' endů s posledním kamenem soupeř inkasoval steal. Chraň bodovací kámen a zkus omezit přístup do středu.']);
  if(compared.some(e=>e.end>=6 && e.diff>0) && !notes.some(([name])=>name==='Na co pozor')) notes.push(['Závěr zápasu','V pozdějších endech má soupeř některé kladné bilance; při vedení uprav riziko podle skóre a zbývajících endů.']);
}
// Keep presentation data numeric so Discord can show real fields and bars
// without extracting values from localized prose.
const comparable = stats.ends.filter(e => e.played >= 2).map(e => ({
  end: e.end, played: e.played, diff: (e.for-e.against)/e.played,
}));
const highest = comparable.length ? Math.max(...comparable.map(e => e.diff)) : null;
const lowest = comparable.length ? Math.min(...comparable.map(e => e.diff)) : null;
const highlights = comparable.length >= 2 && highest !== lowest ? {
  strong: comparable.filter(e => e.diff === highest).sort((a,b) => a.end-b.end),
  weak: comparable.filter(e => e.diff === lowest).sort((a,b) => a.end-b.end),
} : null;
const directional = stats.lsd.reduce((a,p) => ({
  cwN: a.cwN+p.cwN, ccwN: a.ccwN+p.ccwN,
  cwSum: a.cwSum+(p.cwAvg??0)*p.cwN,
  ccwSum: a.ccwSum+(p.ccwAvg??0)*p.ccwN,
}), {cwN:0, ccwN:0, cwSum:0, ccwSum:0});
const rateRow = (id, numerator, denominator, leagueValue, leagueCount) => ({
  id, numerator, denominator, value: denominator ? numerator/denominator : null,
  leagueValue, leagueCount,
});
// Short instructions for the match-day card. The longer site analysis keeps
// the full statistical context (including league comparisons).
const conciseNotes = notes.map(([label,detail]) => ({
  label,
  detail: detail.replace(/^\d+\/\d+ \(\d+(?:[.,]\d+)? %\), liga \d+(?:[.,]\d+)? %\.\s*/, ''),
}));
const result = {
  n:info.n, knownHammer:stats.knownHammer,
  overview: {
    wins: info.wins, losses: info.losses, draws: info.draws,
    winPct: info.winPct,
    pointsFor: info.n ? info.points/info.n : null,
    pointsAgainst: info.n ? info.lost/info.n : null,
  },
  rates: [
    rateRow('lossWithHammer', c.sdD-c.sdN, c.sdD, leagueFactors.sd, leagueStats.c.sdD),
    rateRow('steal', c.seN, c.seD, leagueFactors.se, leagueStats.c.seD),
    rateRow('multiWithHammer', c.heN, c.heD, leagueFactors.he, leagueStats.c.heD),
    rateRow('forceOne', c.feN, c.feD, leagueFactors.fe, leagueStats.c.feD),
  ],
  hammerFactors: {hf:f.hf, whf:f.whf},
  endHighlights: highlights,
  lsdDirections: {
    cw: {avg: directional.cwN ? directional.cwSum/directional.cwN : null, count: directional.cwN},
    ccw: {avg: directional.ccwN ? directional.ccwSum/directional.ccwN : null, count: directional.ccwN},
  },
  tacticItems: conciseNotes,
  form:info.n ? insights.Forma + '\n' + insights[insightKeys.score] : 'Bez historických zápasů ve stejné lize a sezóně.',
  metrics:info.n ? [
    'HF '+fmt(f.hf)+' · WHF '+fmt(f.whf),
    'Dva a více bodů s výhodou: '+pct(f.he)+' ('+c.heN+'/'+c.heD+')',
    'Ztráta endu s výhodou: '+pct(f.sd)+' ('+(c.sdD-c.sdN)+'/'+c.sdD+')',
    'Steal bez výhody: '+pct(f.se)+' ('+c.seN+'/'+c.seD+')',
    'Donucení soupeře k 1 bodu: '+pct(f.fe)+' ('+c.feN+'/'+c.feD+')',
  ].join('\n') : '',
  ends: [insights[insightKeys.strongEnd] && 'Silný: '+insights[insightKeys.strongEnd],insights[insightKeys.weakEnd] && 'Slabý: '+insights[insightKeys.weakEnd]].filter(Boolean).join('\n'),
  lsd: info.n ? (insights[insightKeys.lsdDirection] || insights.LSD || '') : '',
  tactics:notes.map(([title,desc])=>'**'+title+':** '+desc).join('\n')
};
process.stdout.write(JSON.stringify(result));
