const assert=require('node:assert/strict');
const {compute,factors,validatedEnds,leagueRanking,tactics,teamKey,reconcileManual}=require('../advanced-stats.js');
const sample={team:'Test',score:[4,3],ends:[
  {end:1,for:0,against:0,hammer:true},
  {end:2,for:0,against:1,hammer:false}, // intentionally wrong stored hammer
  {end:3,for:2,against:0,hammer:false},
  {end:4,for:1,against:0,hammer:true},
  {end:5,for:0,against:2,hammer:true},
  {end:6,for:1,against:0,hammer:false}
]};
assert.deepEqual(validatedEnds(sample).map(e=>e.hammer),[true,true,true,false,false,true]);
const c=compute([sample]).c,f=factors(c);
assert.equal(c.heN,1);assert.equal(c.heD,3);assert.equal(c.sdD,4);assert.equal(f.sd,1/4);assert.equal(f.hf,1/3-1/4);assert.equal(f.fe,0);assert.equal(f.se,1/2);assert.equal(f.whf,1/2);
assert.equal(validatedEnds({...sample,score:[99,0]}).length,0);
assert.equal(validatedEnds({...sample,ends:[...sample.ends,{end:7,for:null,against:null}]}).length,0);
assert.equal(validatedEnds({...sample,ends:sample.ends.map((e,i)=>i===0?{...e,hammer:null}:e)})[1].hammer,null);
assert.equal(validatedEnds({...sample,ends:sample.ends.map((e,i)=>i===0?{...e,hammer:null}:e)})[2].hammer,true);
assert.equal(factors(compute([]).c).hf,null);
assert.deepEqual(tactics(compute([]),compute([]),false),[['Malý vzorek','Zatím není dost endů pro doporučení na základě srovnání s ligou.']]);
assert.equal(tactics(compute([sample]),compute([sample]),true)[0][0],'Malý vzorek');
const d=require('../data/advanced_stats.json'),rows=Object.values(d.sources).flatMap(s=>s.matches.map(m=>({...m,league:s.league})));
for(const r of rows)if(r.ends.length)assert.equal(validatedEnds(r).length,r.ends.length,r.id);
const own=rows.filter(m=>teamKey(m.team)==='cbbutchers'),stats=compute(own);
assert.equal(stats.c.heD,stats.c.heN+stats.c.hOne+stats.c.sdD-stats.c.sdN);
// Regression for the supplied archive; subsequent imports may change these totals.
if(Object.values(d.sources).find(s=>s.league==='5. liga')?.updatedAt==='2026-12-13T19:03:52.937815+00:00'){
 assert.equal(own.length,6);assert.equal(stats.completeMatches,5);assert.equal(stats.knownHammer,33);assert.equal(stats.c.heN,7);assert.equal(stats.c.heD,14);assert.equal(stats.c.sdD-stats.c.sdN,6);assert.equal(factors(stats.c).hf,0.5-6/14);
 assert.equal(leagueRanking(rows.filter(m=>m.league==='5. liga')).length,7);
}
const reverse=rows.find(m=>m.team===own[0].opponent&&teamKey(m.opponent)==='cbbutchers'&&m.date===own[0].date);
assert.ok(reverse);const rec=reconcileManual([own[0],reverse],[{id:'m',source:{type:'pdf'},result:{source:'manual',ourScore:2,opponentScore:3},date:own[0].date,startTime:own[0].time,opponent:own[0].opponent}]);
assert.equal(rec.every(m=>m.ends.length===0),true);assert.equal(rec[0].score[0],2);assert.equal(rec[1].score[0],3);
console.log('OK: hammer, blank, steal, incomplete data, manual conflict, current dataset, league ranking, tactics');
