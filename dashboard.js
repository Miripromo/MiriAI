'use strict';
const $=id=>document.getElementById(id);
const money=n=>typeof n==='number'&&Number.isFinite(n)?n.toLocaleString('en-US',{style:'currency',currency:'USD',maximumFractionDigits:2}):'—';
const stamp=t=>t?new Date(t*1000).toLocaleString([],{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
const clock=t=>t?new Date(t*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
const duration=n=>{n=Math.max(0,Math.floor(n||0));return String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0')};
let selected=new URLSearchParams(location.search).get('asset');
if(!['BTC','ETH'].includes(selected))selected='BTC';
let data=null,lastResponse=0,connected=false,windowSeconds=900,pollTimer=null;
function now(){return data?data.now+Math.floor((Date.now()-lastResponse)/1000):Math.floor(Date.now()/1000)}
function fresh(ts,max=60){const age=now()-Number(ts||0);return !!ts&&age>=0&&age<=max}
function active(m){const n=now();return !!m&&Number(m.open_ts)<=n&&n<Number(m.close_ts)&&['active','open'].includes(m.status)&&!m.result}
function setText(id,value){const el=$(id);if(el)el.textContent=value??'—'}
function setStatus(mode,label){const el=$('status');if(!el)return;el.classList.toggle('stale',mode==='stale');el.classList.toggle('down',mode==='down');const dot=el.querySelector('.dot');el.replaceChildren();if(dot)el.append(dot);el.append(document.createTextNode(' '+label))}
function selectedData(){return data?.symbols?.[selected]||{}}
function updateAssetCards(){document.querySelectorAll('[data-sym]').forEach(el=>{const chosen=el.dataset.sym===selected;el.classList.toggle('selected',chosen);el.setAttribute('aria-pressed',String(chosen));})}
function chart(x){
 const all=(x.history||[]).filter(v=>Number(v.ts)>=now()-windowSeconds&&Number.isFinite(Number(v.price)));
 const count=all.length;setText('sample-count',count+' real samples');
 const line=$('line');if(!line)return;
 if(count<2){line.setAttribute('d','');setText('chart-note','Collecting live market samples…');return}
 const min=Math.min(...all.map(v=>Number(v.price))),max=Math.max(...all.map(v=>Number(v.price))),range=max-min||1,span=Math.max(1,Number(all.at(-1).ts)-Number(all[0].ts));
 let previous=null;
 const path=all.map(v=>{const t=Number(v.ts),p=Number(v.price),cmd=previous&&t-previous<=Math.max(60,data.fresh_seconds*2)?'L':'M';previous=t;return cmd+((t-Number(all[0].ts))*730/span+10).toFixed(1)+','+(202-180*(p-min)/range).toFixed(1)}).join(' ');
 line.setAttribute('d',path);
 setText('chart-note',money(min)+' — '+money(max)+' · '+clock(all[0].ts)+' to '+clock(all.at(-1).ts));
}
function render(){
 if(!data)return;
 updateAssetCards();
 const x=selectedData(),m=x.market||{},s=x.signal||{},i=x.ichimoku||{},call=x.current_call||null,n=now();
 const live=active(m),spotOK=connected&&fresh(x.price_updated,data.fresh_seconds)&&!x.error;
 const marketOK=connected&&live&&fresh(m.updated_at,data.fresh_seconds)&&!x.market_error;
 const candleOK=connected&&i.ready&&fresh(i.bar_end,150)&&!i.error;
 setStatus(!connected?'down':spotOK&&marketOK&&candleOK?'up':'stale',!connected?'CONNECTION LOST':spotOK&&marketOK&&candleOK?'LIVE DATA':'CHECK FEEDS');
 for(const sym of ['BTC','ETH'])setText(sym.toLowerCase()+'p',money(data.symbols?.[sym]?.price));
 setText('market',selected+' · 15-minute market window');
 setText('spot',money(x.price));
 setText('round',live?clock(m.open_ts)+' — '+clock(m.close_ts):'NO ACTIVE CONTRACT');
 setText('target',money(m.target));
 setText('kticker',m.ticker||'Waiting for official contract');
 setText('yesask',m.yes_ask_cents==null?'—':Number(m.yes_ask_cents).toFixed(0)+'¢');
 setText('noask',m.no_ask_cents==null?'—':Number(m.no_ask_cents).toFixed(0)+'¢');
 setText('call-ticker',live?m.ticker:'NO ACTIVE CONTRACT');
 const eligible=spotOK&&marketOK&&candleOK&&n<m.close_ts-30&&s.ticker===m.ticker&&s.close_ts===m.close_ts&&call&&call.ticker===m.ticker&&Number(call.close_ts)===Number(m.close_ts)&&call.model_version===data.model_version;
 const direction=eligible&&['UP','DOWN'].includes(call.direction)?call.direction:'WAIT';
 const dir=$('direction');if(dir){dir.textContent=direction;dir.className='direction '+(direction==='UP'?'green':direction==='DOWN'?'red':'muted')}
 setText('signal-status',direction==='WAIT'?'WAITING':direction==='UP'?'UP · YES':'DOWN · NO');
 setText('call-expiry',live?'Current contract · closes '+stamp(m.close_ts):'Waiting for the next official active contract.');
 setText('call-recorded',call&&live?'Forecast locked '+clock(call.created):'No forecast locked for this contract.');
 setText('cutoff',live?n>=m.close_ts-30?'CLOSED':duration(m.close_ts-30-n):'—');
 setText('countdown',live?duration(m.close_ts-n):'--:--');
 let reason='Waiting for sufficient market confirmation.';
 if(!connected)reason='Cannot reach the Miri collector. No current research call is displayed.';
 else if(!live)reason='No active official Kalshi contract was found for this asset.';
 else if(!spotOK)reason=x.error||'Spot reference is stale or unavailable.';
 else if(!marketOK)reason=x.market_error||'Official contract lookup is stale or unavailable.';
 else if(!candleOK)reason=i.reason||'Completed one-minute candle data is not ready.';
 else if(n>=m.close_ts-30)reason='The recording window is closed for this contract.';
 else if(!call)reason=s.reason||'Waiting for a saved forecast that matches this contract.';
 else if(direction==='WAIT')reason=s.reason||'Research checks do not currently support a directional call.';
 else reason=s.reason||'A forecast is locked for this active contract.';
 setText('reason',reason);
 const checks=s.checks||[],passed=checks.filter(v=>v.passed).length;
 setText('checks-count',checks.length?passed+' / '+checks.length+' passed':'No checks');
 const bar=$('checks-bar');if(bar)bar.style.width=(checks.length?100*passed/checks.length:0)+'%';
 const criteria=$('criteria');if(criteria){criteria.replaceChildren();for(const c of checks){const item=document.createElement('span');item.textContent=(c.passed?'✓ ':'○ ')+c.label;item.title=c.detail||'';item.style.color=c.passed?'var(--green)':'var(--muted)';criteria.append(item)}}
 const feature=i.research_features||{};
 setText('inputs','EMA 5 '+money(feature.ema5)+' · EMA 13 '+money(feature.ema13)+' · RSI 7 '+(feature.rsi7??'—')+' · MACD '+(feature.macd_histogram_pct??'—')+'% · candles '+(i.bars??0));
 setText('phone-status',!data.phone_alerts?.enabled?'ALERTS OFF':!data.phone_alerts?.configured?'TELEGRAM SETUP NEEDED':data.phone_alerts?.last?.status==='sent'?'TELEGRAM ACCEPTED LAST ALERT':'TELEGRAM CONNECTED');
 const body=$('calls');if(body){body.replaceChildren();const calls=[...(x.calls||[]),...(x.legacy_calls||[])].sort((a,b)=>Number(b.created||0)-Number(a.created||0)).slice(0,30);
 if(!calls.length){const tr=body.insertRow(),td=tr.insertCell();td.colSpan=5;td.className='empty-state';td.textContent='No saved research calls yet.'}
 for(const c of calls){const tr=body.insertRow();const outcome=c.status==='verified'?(c.direction===c.result?'Correct':'Incorrect'):c.status==='pending'?'Pending':c.status||'Unresolved';[selected,c.direction||'—',money(c.reference_price),outcome,clock(c.created)].forEach(v=>tr.insertCell().textContent=v);tr.title=c.ticker||'';}
 }
 const stats=(x.stats||[]).find(v=>v.model_version===data.model_version)||{verified:0,wins:0,total:0};
 const verified=Number(stats.verified||0),wins=Number(stats.wins||0),total=Number(stats.total||0);
 setText('wins',wins);setText('losses',Math.max(0,verified-wins));setText('pending',Math.max(0,total-verified));setText('accuracy',verified?(100*wins/verified).toFixed(1)+'%':'—');
 setText('scored',verified+' finalized outcomes · '+selected);setText('model-name',data.model_version||'MODEL');
 setText('connection','Collector started '+stamp(data.started)+' · polling every '+data.poll_seconds+'s · updated '+clock(data.now));
 chart(x);
}
async function poll(){
 try{const response=await fetch('/api/state',{cache:'no-store',signal:AbortSignal.timeout(12000)});if(!response.ok)throw new Error('HTTP '+response.status);const next=await response.json();if(!next.symbols||!next.model_version)throw new Error('Unexpected API response');data=next;lastResponse=Date.now();connected=true;render();}
 catch(error){connected=false;setStatus('down','CONNECTION LOST');setText('reason','Collector connection error: '+error.message);setText('connection','Unable to reach the Miri collector.');}
 finally{pollTimer=setTimeout(poll,10000)}
}
function chooseAsset(sym){if(!['BTC','ETH'].includes(sym))return;selected=sym;const url=new URL(location.href);url.searchParams.set('asset',sym);history.replaceState({},'',url);render()}
document.querySelectorAll('[data-sym]').forEach(el=>{el.addEventListener('click',()=>chooseAsset(el.dataset.sym));el.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();chooseAsset(el.dataset.sym)}})});
document.querySelectorAll('[data-window]').forEach(el=>el.addEventListener('click',()=>{windowSeconds=Number(el.dataset.window)||900;document.querySelectorAll('[data-window]').forEach(b=>b.classList.toggle('active',b===el));chart(selectedData())}));
const exportButton=$('export');if(exportButton)exportButton.addEventListener('click',()=>{const rows=[...(selectedData().calls||[]),...(selectedData().legacy_calls||[])];const keys=['ticker','symbol','created','close_ts','direction','model_version','status','result','verified_at','reference_price'];const cell=v=>'"'+String(v??'').replaceAll('"','""')+'"';const csv=[keys.join(','),...rows.map(r=>keys.map(k=>cell(r[k])).join(','))].join('\r\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='miri-'+selected.toLowerCase()+'-research-history.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});
setInterval(()=>{if(data)render()},1000);
poll();