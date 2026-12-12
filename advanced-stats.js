(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const num = new Intl.NumberFormat('cs-CZ', {maximumFractionDigits:1, minimumFractionDigits:1});
  const format = n => Number.isFinite(n) ? num.format(n) : '—';
  const percent = (n,d) => d ? `${format(100*n/d)} %` : '—';
  const avg = a => a.length ? a.reduce((x,y)=>x+y,0)/a.length : null;
  const minimum = a => a.length ? Math.min(...a) : null;
  const keyName = name => String(name || '').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
  const teamKey = name => keyName(name).replace(/^ceskoslov kvartet$/, 'ceskoslovensky kvartet').replace(/\s/g,'');
  const ownKey = teamKey('CB Butchers');
  const isOwn = name => teamKey(name)===ownKey;
  const teamOf = m => m.team || 'CB Butchers';
  // Source metadata is authoritative; legacy 2026/27 archives can be identified by URL.
  const currentLeagues = new Map([[366,'Extraliga'],[367,'1. liga'],[352,'2. liga'],[363,'3. liga'],[356,'4. liga'],[351,'5. liga']]);
  function sourceLeague(url, source) {
    if(typeof source.league==='string' && source.league.trim()) return source.league;
    try {const params=new URL(url).searchParams; if(params.get('seasonId')==='6') return currentLeagues.get(Number(params.get('leagueId')))||'';} catch { /* legacy source without URL */ }
    return '';
  }
  const leagueOrder = name => name==='Extraliga'?0:/^\d+\. liga$/.test(name)?Number.parseInt(name,10):99;
  function manualLeague(rows,date) {
    const known=[...new Set(rows.filter(m=>isOwn(teamOf(m))&&season(m.date)===season(date)&&m.league).map(m=>m.league))];
    return known.length===1?known[0]:known.length===0&&season(date)===2026?'5. liga':'';
  }
  function inPeriod(m, year, mode) {
    if(mode==='all')return true;
    if(season(m.date)!==year)return false;
    const month=Number(m.date.slice(5,7));
    return mode==='season'||(mode==='first'&&month>=7)||(mode==='second'&&month<7);
  }
  function opponentChoices(rows, year, mode, league='') {
    const names=new Map();
    for(const m of rows) {
      if(!validScore(m.score)||!inPeriod(m,year,mode)||(league&&m.league!==league))continue;
      if(!isOwn(teamOf(m)))names.set(teamKey(teamOf(m)),teamOf(m));
    }
    return [...names].sort((a,b)=>a[1].localeCompare(b[1],'cs'));
  }
  // DOM references are initialized only in the browser, not in Node tests.
  let ui;
  const opponentPage = () => Boolean(ui.team);
  const validScore = s => Array.isArray(s) && s.length===2 && s.every(v=>Number.isInteger(v)&&v>=0&&v<=99);
  // Match a manual result only within the same date and opponent. Time is
  // used to distinguish repeat meetings, not to guess another date.
  function reconcileManual(rows, events) {
    const manual = events.filter(e=>e.source?.type==='pdf' && e.result?.source==='manual' && !e.cancelled && validScore([e.result.ourScore,e.result.opponentScore]));
    const out=rows.map(m=>({...m}));
    let unmatchedManual=0;
    for (const e of manual) {
      const a=out.filter(m=>isOwn(teamOf(m))&&m.date===e.date&&teamKey(m.opponent)===teamKey(e.opponent));
      const exact=a.filter(m=>m.time===e.startTime);
      const selected=exact.length===1?exact[0]:a.length===1?a[0]:null;
      if(!selected && a.length) {
        // Never choose between ambiguous meetings: omit the affected analytics.
        unmatchedManual++;
        for(const m of a) m.ambiguousManual=true;
        for(const m of out) if(isOwn(m.opponent)&&teamKey(teamOf(m))===teamKey(e.opponent)&&m.date===e.date)m.ambiguousManual=true;
        continue;
      }
      const score=[e.result.ourScore,e.result.opponentScore];
      if (!selected) {
        const uncertain=out.filter(m=>isOwn(teamOf(m))&&season(m.date)===season(e.date)&&(teamKey(m.opponent)===teamKey(e.opponent)||(m.date===e.date&&m.time===e.startTime)));
        if(uncertain.length){
          for(const m of uncertain){m.ambiguousManual=true;for(const rev of out)if(isOwn(rev.opponent)&&teamKey(teamOf(rev))===teamKey(m.opponent)&&rev.date===m.date&&rev.time===m.time)rev.ambiguousManual=true;}
          unmatchedManual++;
        }
        // Manual-only result has no end breakdown or individual LSD evidence.
        // Include only when there is no competing official match on this date
        // for the same opponent; keep data honest if spelling differs.
        const league=manualLeague(rows,e.date);
        out.push({id:`manual|${e.id}|own`,league,team:'CB Butchers',date:e.date,time:e.startTime||'',opponent:e.opponent,score,ends:[],lsd:[],players:[],manual:true});
        if(e.opponent)out.push({id:`manual|${e.id}|opp`,league,team:e.opponent,date:e.date,time:e.startTime||'',opponent:'CB Butchers',score:[score[1],score[0]],ends:[],lsd:[],players:[],manual:true});
        continue;
      }
      const apply=(m,s)=>{m.manual=true;if(m.score[0]!==s[0]||m.score[1]!==s[1]){m.ends=[];m.manualConflict=true;}m.score=s;};
      apply(selected,score);
      const reverse=out.filter(m=>isOwn(m.opponent)&&teamKey(teamOf(m))===teamKey(e.opponent)&&m.date===selected.date&&m.time===selected.time);
      if(reverse.length===1)apply(reverse[0],[score[1],score[0]]);else if(reverse.length>1)for(const m of reverse)m.ambiguousManual=true;
    }
    const filtered=out.filter(m=>!m.ambiguousManual);
    filtered.unmatchedManual=unmatchedManual;
    return filtered;
  }
  const season = d => Number(d.slice(0,4)) - (Number(d.slice(5,7)) < 7 ? 1 : 0);
  let matches = [], sortKey='totalAvg', ascending=true;
  const columns = [
    ['name','Hráč'], ['cwN','Po směru · počet'], ['cwAvg','Po směru · Ø cm'], ['cwBest','Po směru · min cm'],
    ['ccwN','Proti směru · počet'], ['ccwAvg','Proti směru · Ø cm'], ['ccwBest','Proti směru · min cm'],
    ['totalN','Celkem · počet'], ['totalAvg','Celkem · Ø cm'], ['totalBest','Celkem · min cm']
  ];
  function compute(rows) {
    const c = {heN:0,heD:0,feN:0,feD:0,seN:0,seD:0,sdN:0,sdD:0};
    const ends = new Map(), players = new Map();
    let playedEnds=0, knownHammer=0, completeMatches=0, unknownThrows=0;
    function player(name) {
      const key=keyName(name);
      if(!players.has(key)) players.set(key,{name,cw:[],ccw:[]});
      return players.get(key);
    }
    for (const match of rows) {
      for(const name of match.players||[]) if(typeof name==='string' && name.trim()) player(name);
      if (match.ends?.length) completeMatches++;
      for(const e of match.ends||[]) {
        if(!Number.isInteger(e.end)||e.end<1||!Number.isInteger(e.for)||!Number.isInteger(e.against)||e.for<0||e.against<0||(e.for&&e.against)) continue;
        playedEnds++;
        if(!ends.has(e.end)) ends.set(e.end,{end:e.end,for:0,against:0,played:0});
        const x=ends.get(e.end); x.for+=e.for; x.against+=e.against; x.played++;
        if(typeof e.hammer!=='boolean') continue;
        knownHammer++;
        if(e.hammer) {
          if(e.for||e.against) { c.heD++; if(e.for>=2)c.heN++; }
          c.sdD++; if(e.against===0)c.sdN++;
        } else {
          if(e.against>0) { c.feD++; if(e.against===1)c.feN++; }
          c.seD++; if(e.for>0)c.seN++;
        }
      }
      for(const l of match.lsd||[]) {
        if(!Number.isFinite(l.cm)||l.cm<0||l.cm>199.6||!['cw','ccw'].includes(l.direction)) continue;
        if(typeof l.player!=='string'||!l.player.trim()) { unknownThrows++; continue; }
        player(l.player)[l.direction].push(l.cm);
      }
    }
    const lsd=[...players.values()].map(({name,cw,ccw})=>{
      const all=[...cw,...ccw];
      return {name,cwN:cw.length,cwAvg:avg(cw),cwBest:minimum(cw),ccwN:ccw.length,ccwAvg:avg(ccw),ccwBest:minimum(ccw),totalN:all.length,totalAvg:avg(all),totalBest:minimum(all)};
    });
    return {c, ends:[...ends.values()].sort((a,b)=>a.end-b.end),lsd,playedEnds,knownHammer,completeMatches,unknownThrows};
  }
  function el(tag,txt,cls) {
    const node=document.createElement(tag); if(txt!==undefined) node.textContent=txt; if(cls)node.className=cls; return node;
  }
  function selected(team = opponentPage() ? ui.team.value : ownKey) {
    const y=Number(ui.season.value); const mode=ui.period.value;
    const league=opponentPage()&&team!==ownKey?ui.league.value:'';
    return matches.filter(m=>teamKey(teamOf(m))===team&&inPeriod(m,y,mode)&&(!league||m.league===league));
  }
  function renderLsd(rows) {
    const ths=$('adv-lsd-head'); ths.replaceChildren();
    for(const [key,label] of columns) {
      const th=el('th'); th.scope='col';
      th.setAttribute('aria-sort',sortKey===key?(ascending?'ascending':'descending'):'none');
      const button=el('button',label+(sortKey===key?(ascending?' ↑':' ↓'):' ↕'),'adv-sort'); button.type='button';
      button.addEventListener('click',()=>{ if(sortKey===key)ascending=!ascending;else{sortKey=key;ascending=key==='name'||!key.endsWith('N');} renderLsd(rows); });
      th.append(button); ths.append(th);
    }
    const sorted=[...rows].sort((a,b)=>{
      const x=a[sortKey],y=b[sortKey];
      if(x===null||y===null) return x===y?a.name.localeCompare(b.name,'cs'):x===null?1:-1;
      const cmp=typeof x==='string'?x.localeCompare(y,'cs'):x-y;
      return (ascending?cmp:-cmp)||a.name.localeCompare(b.name,'cs');
    });
    const body=$('adv-lsd-body'); body.replaceChildren();
    if(!sorted.length){const tr=el('tr');const td=el('td','Pro zvolené období nejsou přiřazená LSD.');td.colSpan=columns.length;tr.append(td);body.append(tr);return;}
    for(const r of sorted) {
      const tr=el('tr');
      for(const [key] of columns) {
        const value=r[key]; const td=el('td',key==='name'?value:key.endsWith('N')?String(value):format(value));
        tr.append(td);
      }
      body.append(tr);
    }
  }
  function render() {
    ui.season.disabled=ui.period.value==='all';
    const rows=selected(), stats=compute(rows), {c}=stats;
    if(opponentPage()) renderOpponent(rows,stats);
    else renderInsights($('own-advanced-insights'), buildInsights(rows,stats), 'Co říkají čísla – Divize');
    $('adv-coverage').textContent=`${rows.length} zápasů · ${stats.completeMatches} s úplnými endy · ${stats.knownHammer}/${stats.playedEnds} endů se známou výhodou${rows.some(m=>m.manualConflict)?' · Endy s nesouladem ručního skóre vynechány.':''}${matches.unmatchedManual?' · Některé zápasy nebylo možné jednoznačně spárovat s ručním skóre; nejednoznačné oficiální záznamy jsou vynechány.':''}`;
    const grid=$('adv-efficiency');grid.replaceChildren();
    for(const [title,n,d,desc] of [
      ['Hammer efficiency',c.heN,c.heD,'Zisk 2+ kamenů s výhodou, bez blanků'],
      ['Force efficiency',c.feN,c.feD,'Soupeř získá jen 1 kámen z endů, v nichž skóroval s výhodou'],
      ['Steal efficiency',c.seN,c.seD,'Skórování bez výhody (včetně nulových endů)'],
      ['Obrana proti krádeži',c.sdN,c.sdD,'Endy s výhodou bez ztraceného kamene (včetně blanků)']
    ]) {
      const card=el('article',undefined,'stat-card adv-metric');
      card.append(el('span',title),el('strong',percent(n,d)),el('small',`${n}/${d} · ${desc}`));grid.append(card);
    }
    const list=$('adv-ends'); list.replaceChildren();
    const max=Math.max(1,...stats.ends.flatMap(x=>[x.for,x.against]));
    for(const x of stats.ends) {
      const row=el('div',undefined,'adv-end-row');
      const label=el('div',undefined,'adv-end-label'); label.append(el('strong',`${x.end}. end`),el('small',`${x.played}× odehrán`));
      const chart=el('div',undefined,'adv-bars');
      for(const [value,cls,labelText] of [[x.for,'adv-gain','Získané'],[x.against,'adv-loss','Ztracené']]){
        const line=el('div',undefined,'adv-bar-line');const track=el('div',undefined,'adv-track');const fill=el('div',undefined,`adv-fill ${cls}`);fill.style.width=`${100*value/max}%`;track.append(fill);line.append(track,el('span',`${value}`));line.setAttribute('aria-label',`${labelText}: ${value}`);chart.append(line);
      }
      const diff=x.for-x.against;row.append(label,chart,el('strong',`${diff>0?'+':''}${diff}`,'adv-diff'));list.append(row);
    }
    if(!stats.ends.length)list.append(el('p','Pro zvolené období nejsou úplné výsledky endů.','adv-note'));
    $('adv-lsd-note').textContent=`Průměry a minima v cm; méně je lépe. LSD1 = po směru, LSD2 = proti směru. ${stats.unknownThrows?`${stats.unknownThrows} hodů bez jednoznačně přiřazeného hráče není započítáno.`:''}`;
    renderLsd(stats.lsd);
  }
  function summary(rows) {
    const sorted=rows.filter(m=>validScore(m.score)).sort((a,b)=>(b.date+(b.time||'')).localeCompare(a.date+(a.time||'')));
    const wins=sorted.filter(m=>m.score[0]>m.score[1]).length, losses=sorted.filter(m=>m.score[0]<m.score[1]).length;
    const points=sorted.reduce((a,m)=>a+m.score[0],0), lost=sorted.reduce((a,m)=>a+m.score[1],0);
    return {sorted,n:sorted.length,wins,losses,draws:sorted.length-wins-losses,points,lost,winPct:sorted.length?wins/sorted.length*100:null};
  }
  const rate = (n,d) => d ? 100*n/d : null;
  const pc = n => Number.isFinite(n) ? `${Math.round(n)} %` : '—';
  const signed = n => `${n>0?'+':''}${format(n)}`;
  // Pure descriptive analysis. No external AI or fixed example values.
  function buildInsights(rows, stats) {
    const a=summary(rows), c=stats.c, result=[];
    if(!a.n) return [['Bez dat','Pro zvolené období nejsou dostupné výsledky zápasů.']];
    const diff=(a.points-a.lost)/a.n;
    result.push(['Skórování',`Průměr na zápas: ${format(a.points/a.n)} získaných a ${format(a.lost/a.n)} inkasovaných kamenů. ${diff>0?'Kladná':diff<0?'Záporná':'Vyrovnaná'} bilance (${signed(diff)} na zápas).`]);
    const recent=a.sorted.slice(0,5), wins=recent.filter(m=>m.score[0]>m.score[1]).length;
    result.push(['Forma',`Výhry ${a.wins}/${a.n} (${pc(a.winPct)}), remízy ${a.draws}, prohry ${a.losses}. Z posledních ${recent.length} zápasů ${wins} vítězných.`]);
    // Compare mean differences, not sums: later ends may be played less often.
    const ordered=stats.ends.filter(e=>e.played>=2).sort((x,y)=>(y.for-y.against)/y.played-(x.for-x.against)/x.played||x.end-y.end);
    if(ordered.length>=2){
      const val=e=>(e.for-e.against)/e.played;
      const describe=es=>es.map(e=>`${e.end}. end (${e.played}×, bilance ${e.for-e.against>0?'+':''}${e.for-e.against})`).join('; ');
      if(val(ordered[0])===val(ordered.at(-1))) result.push(['Bilance endů','V porovnatelných endech je průměrná bilance stejná.']);
      else {
        result.push(['Nejsilnější end',`${describe(ordered.filter(e=>val(e)===val(ordered[0])))} · Ø rozdíl ${signed(val(ordered[0]))} kamenů na odehrání.`]);
        result.push(['Nejslabší end',`${describe(ordered.filter(e=>val(e)===val(ordered.at(-1))))} · Ø rozdíl ${signed(val(ordered.at(-1)))} kamenů na odehrání.`]);
      }
    }else result.push(['Bilance endů','Pro porovnání je třeba alespoň dvou endů s nejméně dvěma odehráními.']);
    if(c.heD)result.push(['Hra s výhodou',`Dva a více kamenů v ${c.heN}/${c.heD} nenulových endů s posledním kamenem (${pc(rate(c.heN,c.heD))}). ${c.heD-c.heN} takových endů skončilo ziskem nejvýše jednoho kamene nebo ztrátou.`]);
    if(c.seD)result.push(['Hra bez výhody',`Skórování bez posledního kamene v ${c.seN}/${c.seD} endů (${pc(rate(c.seN,c.seD))}).`]);
    if(c.feD)result.push(['Omezení soupeře',`Při skórování soupeře s výhodou byl jeho zisk omezen na jeden kámen v ${c.feN}/${c.feD} endů (${pc(rate(c.feN,c.feD))}).`]);
    if(c.sdD)result.push(['Obrana proti krádeži',`Soupeř ukradl kámen v ${c.sdD-c.sdN}/${c.sdD} endů s výhodou (${pc(rate(c.sdD-c.sdN,c.sdD))}).`]);
    if(!stats.knownHammer)result.push(['Výhoda posledního kamene','Pro vybrané období nejsou dostupné známé výhody endů.']);
    const directional=stats.lsd.reduce((a,p)=>({cwN:a.cwN+p.cwN,ccwN:a.ccwN+p.ccwN,cwSum:a.cwSum+(p.cwAvg??0)*p.cwN,ccwSum:a.ccwSum+(p.ccwAvg??0)*p.ccwN}),{cwN:0,ccwN:0,cwSum:0,ccwSum:0});
    if(directional.cwN&&directional.ccwN){const cw=directional.cwSum/directional.cwN,ccw=directional.ccwSum/directional.ccwN;result.push(['LSD podle směru',`Po směru Ø ${format(cw)} cm (${directional.cwN} hodů), proti směru Ø ${format(ccw)} cm (${directional.ccwN} hodů). ${Math.abs(cw-ccw)<0.05?'Průměry jsou téměř shodné.':`Menší vzdálenost vychází ${cw<ccw?'po směru':'proti směru'} o ${format(Math.abs(cw-ccw))} cm.`}`]);}
    else if(directional.cwN||directional.ccwN){const cw=directional.cwN>0,n=cw?directional.cwN:directional.ccwN;result.push(['LSD',`Pouze ${cw?'po směru':'proti směru'}: Ø ${format((cw?directional.cwSum:directional.ccwSum)/n)} cm (${n} hodů). Druhý směr nelze porovnat.`]);}
    else result.push(['LSD','Bez dostupných přiřazených hodů.']);
    return result;
  }
  function renderInsights(host, insights, title='Co říkají čísla') {
    host.replaceChildren(el('h3',title));
    for(const [label,value] of insights){const item=el('div',undefined,'analysis-insight');item.append(el('strong',label),el('p',value));host.append(item);}
    host.append(el('p','Popisné vyhodnocení dostupných dat, nikoli předpověď výsledku. Malé vzorky ber s rezervou.','analysis-foot'));
  }
  function renderOpponent(rows, stats) {
    const host=$('opp-overview');host.replaceChildren();
    const a=summary(rows), ownRows=selected(ownKey), b=summary(ownRows), ourStats=compute(ownRows);
    const team=ui.team.selectedOptions[0]?.textContent||'Soupeř';
    const leagues=[...new Set(rows.map(m=>m.league||'Neuvedená liga'))].sort((a,b)=>leagueOrder(a)-leagueOrder(b));
    const profile=el('div',undefined,'opp-profile-head'), title=el('div');title.append(el('p','Profil soupeře','eyebrow'),el('h2',team),el('p',ui.period.value==='all'?'Všechny dostupné sezóny':`${ui.season.selectedOptions[0]?.textContent} · ${ui.period.selectedOptions[0]?.textContent}`,'analysis-foot'));
    if(leagues.length)title.append(el('p',leagues.join(' · '),'analysis-foot'));
    const formArea=el('div',undefined,'opp-form-area'),form=el('div',undefined,'form-strip');
    for(const m of a.sorted.slice(0,5).reverse()){const win=m.score[0]>m.score[1],loss=m.score[0]<m.score[1];const dot=el('span',win?'V':loss?'P':'R','form-dot form-'+(win?'win':loss?'loss':'draw'));dot.title=win?'Výhra':loss?'Prohra':'Remíza';form.append(dot);}
    if(!a.n)form.append(el('span','—'));formArea.append(el('p','Posledních 5 zápasů · nejnovější vpravo','analysis-foot'),form);profile.append(title,formArea);host.append(profile);
    const cards=el('div',undefined,'stats-cards');
    for(const [label,val] of [['Zápasy',a.n],['Výhry',a.wins],['Prohry',a.losses],['Remízy',a.draws],['Úspěšnost',a.winPct===null?'—':format(a.winPct)+' %'],['Skóre',`${a.points}:${a.lost}`],['Ø získané',format(a.n?a.points/a.n:null)],['Ø ztracené',format(a.n?a.lost/a.n:null)]]){
      const card=el('article',undefined,'stat-card');card.append(el('span',label),el('strong',String(val)));cards.append(card);
    }
    host.append(cards);
    const section=$('opp-comparison');section.replaceChildren(el('p','Srovnání','eyebrow'),el('h2','CB Butchers vs. soupeř'));
    const grid=el('div',undefined,'analysis-comparison'), chart=el('div',undefined,'analysis-inner'),head=el('div',undefined,'compare-team-names');head.append(el('strong','CB Butchers','compare-own'),el('strong',team,'compare-other'));chart.append(head);
    const mean=(s,key)=>s.n?s[key]/s.n:null;
    for(const [label,x,y,isPct] of [
      ['Úspěšnost',b.winPct,a.winPct,true],['Ø získaných kamenů',mean(b,'points'),mean(a,'points'),false],['Ø inkasovaných kamenů',mean(b,'lost'),mean(a,'lost'),false],['Hammer efficiency',rate(ourStats.c.heN,ourStats.c.heD),rate(stats.c.heN,stats.c.heD),true],['Force efficiency',rate(ourStats.c.feN,ourStats.c.feD),rate(stats.c.feN,stats.c.feD),true],['Steal efficiency',rate(ourStats.c.seN,ourStats.c.seD),rate(stats.c.seN,stats.c.seD),true],['Obrana proti krádeži',rate(ourStats.c.sdN,ourStats.c.sdD),rate(stats.c.sdN,stats.c.sdD),true]
    ]){const line=el('div',undefined,'compare-line'),labels=el('div',undefined,'compare-labels'),f=isPct?(v=>Number.isFinite(v)?format(v)+' %':'—'):format;labels.append(el('strong',f(x)),el('span',label),el('strong',f(y)));const twin=el('div',undefined,'compare-twin');twin.setAttribute('aria-hidden','true');const max=isPct?100:Math.max(x??0,y??0,1);for(const [v,cls] of [[x,'compare-own'],[y,'compare-other']]){const track=el('div'),fill=el('i',undefined,cls);fill.style.width=`${100*(v??0)/max}%`;track.append(fill);twin.append(track);}line.append(labels,twin);chart.append(line);}
    chart.append(el('p',`CB Butchers: ${b.n} zápasů · ${ourStats.knownHammer} endů se známou výhodou. ${team}: ${a.n} zápasů · ${stats.knownHammer} endů se známou výhodou. Delší pruh znamená vyšší hodnotu, nikoli vždy lepší výkon. — = bez dat.`,'analysis-foot'));
    const ownLeagues=[...new Set(ownRows.map(m=>m.league||'Neuvedená liga'))];
    if(leagues.length&&ownLeagues.length&&(leagues.length!==1||ownLeagues.length!==1||leagues[0]!==ownLeagues[0]))chart.append(el('p',`CB Butchers: ${ownLeagues.join(', ')} · ${team}: ${leagues.join(', ')}. Srovnání mezi ligami nezohledňuje sílu soupeřů. Nejde o předpověď vzájemného zápasu.`,'analysis-foot'));
    const insights=el('section',undefined,'analysis-inner');renderInsights(insights,buildInsights(rows,stats));grid.append(chart,insights);section.append(grid);
    const history=$('opp-history');history.replaceChildren();
    function list(title,items,reverse=false){const panel=el('section',undefined,'analysis-section');panel.append(el('p',reverse?'Vzájemné zápasy':'Historie','eyebrow'),el('h2',title));history.append(panel);if(!items.length){panel.append(el('p','Žádné zápasy v období.','adv-note'));return;}for(const m of items){const row=el('div',undefined,'opp-history-row');const score=reverse?[m.score[1],m.score[0]]:m.score;row.append(el('span',m.date.split('-').reverse().join('.')),el('span',(reverse?team:isOwn(m.opponent)?'CB Butchers':m.opponent)+(m.league?' · '+m.league:'')+(m.manual?' · ručně':'')),el('strong',score.join(' : '),score[0]>score[1]?'analysis-positive':score[0]<score[1]?'analysis-negative':''));panel.append(row);}}
    list('CB Butchers vs. '+team+' · skóre CB Butchers první',a.sorted.filter(m=>isOwn(m.opponent)),true);list('Odehrané zápasy soupeře',a.sorted);
  }
  async function fetchManualEvents() {
    const configResponse=await fetch('config/config.json',{cache:'no-store'});
    if(!configResponse.ok)throw new Error('Konfigurace API nedostupná');
    const config=await configResponse.json();const base=String(config.apiBase||'').replace(/\/$/,'');
    if(!base)throw new Error('Chybí API');
    const response=await fetch(`${base}/api/events?t=${Date.now()}`,{cache:'no-store'});
    if(!response.ok)throw new Error('Výsledky z API nedostupné');
    const data=await response.json();if(!Array.isArray(data.events))throw new Error('Neplatná data API');
    return data.events;
  }
  async function fetchAnalytics() {
    const response=await fetch('data/advanced_stats.json',{cache:'no-store'});
    if(!response.ok)throw new Error(`HTTP ${response.status}`);
    const data=await response.json();
    if(data.schemaVersion!==1||!data.sources||typeof data.sources!=='object')throw new Error('Neplatný formát dat');
    return data;
  }
  async function boot() {
    ui={team:$('adv-team'),league:$('adv-league'),season:$('adv-season'),period:$('adv-period'),
        analyze:$('adv-analyze'),results:$('adv-opponent-results'),status:$('adv-status')};
    try {
      const data=await fetchAnalytics();
      const unique=new Map();
      for(const [url,source] of Object.entries(data.sources)) for(const m of source.matches||[]) if(m.id&&/^\d{4}-\d{2}-\d{2}$/.test(m.date))unique.set(m.id,{...m,league:sourceLeague(url,source)});
      matches=reconcileManual([...unique.values()],await fetchManualEvents());
      const now=new Date();const current=season(new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Prague',year:'numeric',month:'2-digit',day:'2-digit'}).format(now));
      const seasons=[...new Set([current,...matches.map(m=>season(m.date))])].sort((a,b)=>b-a);
      const sel=ui.season;sel.replaceChildren();for(const year of seasons){const opt=el('option',`${year}/${String(year+1).slice(-2)}`);opt.value=year;sel.append(opt);}sel.value=current;
      if(opponentPage()){
        const teamSelect=ui.team, leagueSelect=ui.league;
        const leagueNames=[...new Set([...currentLeagues.values(),...matches.map(m=>m.league).filter(Boolean)])].sort((a,b)=>leagueOrder(a)-leagueOrder(b)||a.localeCompare(b,'cs'));
        for(const name of leagueNames){const opt=el('option',name);opt.value=name;leagueSelect.append(opt);}
        const hide=()=>{ui.results.hidden=true;$('opp-waiting').hidden=false;sel.disabled=ui.period.value==='all';};
        const refresh=()=>{
          const previous=teamSelect.value;
          const names=opponentChoices(matches,Number(sel.value),ui.period.value,leagueSelect.value);
          teamSelect.replaceChildren();
          for(const [key,name] of names){const opt=el('option',name);opt.value=key;teamSelect.append(opt);}
          if(names.some(([key])=>key===previous))teamSelect.value=previous;
          if(!names.length){const opt=el('option','Žádné týmy s výsledky');opt.value='';teamSelect.append(opt);}
          teamSelect.disabled=!names.length;ui.analyze.disabled=!names.length;
          $('opp-waiting').textContent=names.length?`${names.length} týmů s výsledky · vyber soupeře a spusť analýzu.`:'Pro zvolenou ligu a období zatím nejsou dostupné výsledky.';
          hide();
        };
        for(const control of [ui.period,sel,leagueSelect])control.addEventListener('change',refresh);
        teamSelect.addEventListener('change',hide);
        ui.analyze.addEventListener('click',()=>{if(!teamSelect.value)return;ui.results.hidden=false;$('opp-waiting').hidden=true;render();});refresh();
      }else{ui.period.addEventListener('change',render);sel.addEventListener('change',render);}
      const stamps=Object.values(data.sources).map(s=>Date.parse(s.updatedAt)).filter(Number.isFinite);
      ui.status.textContent=stamps.length?`Poslední úspěšný import: ${new Intl.DateTimeFormat('cs-CZ',{dateStyle:'medium',timeStyle:'short',timeZone:'Europe/Prague'}).format(new Date(Math.min(...stamps)))}`:'Zatím bez importu.';
      if(opponentPage()){
        const imported=new Set(Object.entries(data.sources).filter(([,source])=>source.matches?.length).map(([url,source])=>{try{return new URL(url).searchParams.get('seasonId')==='6'?sourceLeague(url,source):'';}catch{return '';}}));
        const missing=[...currentLeagues.values()].filter(name=>!imported.has(name));
        ui.status.textContent+=` · Sezóna 2026/27: ${6-missing.length}/6 lig s výsledky.`+(missing.length?` Zatím bez dat: ${missing.join(', ')}.`:'');
      }
      $('adv-content').hidden=false;if(!opponentPage())render();
    } catch (error) {
      ui.status.textContent='Pokročilá data zatím nejsou dostupná. Spusť aktualizaci kalendáře; stávající statistiky tím nejsou ovlivněny.';
      console.warn('Pokročilé statistiky:',error.message);
    }
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={compute,season,reconcileManual,summary,teamKey,buildInsights,sourceLeague,opponentChoices,inPeriod,manualLeague};else boot();
})();
