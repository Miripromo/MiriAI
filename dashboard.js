'use strict';
const $=id=>document.getElementById(id);
const money=n=>typeof n==='number'&&Number.isFinite(n)?n.toLocaleString('en-US',{style:'currency',currency:'USD',maximumFractionDigits:2}):'—';
const stamp=t=>t?new Date(t*1000).toLocaleString([],{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
const clock=t=>t?new Date(t*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
const duration=n=>{n=Math.max(0,Math.floor(n||0));return String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0')};
let selected=new URLSearchParams(location.search).get('asset');
if(!['BTC','ETH'].includes(selected))selected='BTC';
let data=null,lastResponse=0,connected=false,windowSeconds=900,pollTimer=null;
const livePrices={BTC:null,ETH:null},liveHistory={BTC:[],ETH:[]},liveReceivedAt={BTC:0,ETH:0};
let liveSocket=null,socketReady=false,reconnectDelay=1000,reconnectTimer=null,lastHeartbeatAt=0;
let researchData=null,researchConnected=false,researchRenderKey='';
function now(){return data?data.now+Math.floor((Date.now()-lastResponse)/1000):Math.floor(Date.now()/1000)}
function fresh(ts,max=60){const age=now()-Number(ts||0);return !!ts&&age>=0&&age<=max}
function active(m){const n=now();return !!m&&Number(m.open_ts)<=n&&n<Number(m.close_ts)&&['active','open'].includes(m.status)&&!m.result}
function setText(id,value){const el=$(id);if(el)el.textContent=value??'—'}
function setStatus(mode,label){const el=$('status');if(!el)return;el.classList.toggle('stale',mode==='stale');el.classList.toggle('down',mode==='down');const dot=el.querySelector('.dot');el.replaceChildren();if(dot)el.append(dot);el.append(document.createTextNode(' '+label))}
function selectedData(){return data?.symbols?.[selected]||{}}
function updateAssetCards(){document.querySelectorAll('[data-sym]').forEach(el=>{const chosen=el.dataset.sym===selected;el.classList.toggle('selected',chosen);el.setAttribute('aria-pressed',String(chosen));})}
function liveFresh(sym,maxAge=15000){return socketReady&&liveReceivedAt[sym]>0&&Date.now()-liveReceivedAt[sym]<=maxAge}
function chart(x){
 const cutoff=now()-windowSeconds;
 const byTime=new Map();
 for(const v of [...(x.history||[]),...(liveHistory[selected]||[])]) {
  const ts=Number(v.ts),price=Number(v.price);
  if(Number.isFinite(ts)&&Number.isFinite(price)&&ts>=cutoff)byTime.set(ts,{ts,price});
 }
 const all=[...byTime.values()].sort((a,b)=>a.ts-b.ts);
 const count=all.length;setText('sample-count',count+' live samples');
 const line=$('line'),area=$('area'),glow=$('glow'),dot=$('chart-dot');if(!line)return;
 if(count<2){line.setAttribute('d','');area?.setAttribute('d','');glow?.setAttribute('d','');dot?.setAttribute('visibility','hidden');setText('axis-high','—');setText('axis-mid','—');setText('axis-low','—');setText('chart-note','Connecting to live market feed…');return}
 const rawTarget=Number(selectedData().market?.target);
 const hasTarget=Number.isFinite(rawTarget)&&rawTarget>0;
 const min=Math.min(...all.map(v=>v.price),...(hasTarget?[rawTarget]:[])),max=Math.max(...all.map(v=>v.price),...(hasTarget?[rawTarget]:[]));
 const pad=Math.max((max-min)*.12,max*.00008,0.01),lo=min-pad,hi=max+pad,range=hi-lo;
 const first=all[0].ts,last=all.at(-1).ts,span=Math.max(1,last-first);
 const yFor=price=>202-180*(price-lo)/range;
 const axisHigh=$('axis-high'),axisMid=$('axis-mid'),axisLow=$('axis-low');
 if(axisHigh){axisHigh.textContent=money(hi);axisHigh.setAttribute('y',Math.max(12,yFor(hi)-5).toFixed(2))}
 if(axisMid){axisMid.textContent=money((lo+hi)/2);axisMid.setAttribute('y',(yFor((lo+hi)/2)-5).toFixed(2))}
 if(axisLow){axisLow.textContent=money(lo);axisLow.setAttribute('y',Math.min(212,yFor(lo)-5).toFixed(2))}
 const pts=all.map(v=>({x:75+(v.ts-first)*675/span,y:yFor(v.price)}));
 const targetLine=$('target-line'),targetLabel=$('target-label');
 if(targetLine&&targetLabel&&hasTarget){
  const ty=yFor(rawTarget);
  targetLine.setAttribute('d','M 75 '+ty.toFixed(2)+' H 750');
  targetLine.setAttribute('visibility','visible');
  targetLabel.setAttribute('x','748');targetLabel.setAttribute('y',Math.max(12,Math.min(198,ty-6)).toFixed(2));
  targetLabel.textContent='TARGET '+money(rawTarget);
 }else{targetLine?.setAttribute('visibility','hidden');targetLabel?.setAttribute('visibility','hidden')}
 if(targetLabel&&hasTarget)targetLabel.setAttribute('visibility','visible');
 const aboveTarget=hasTarget?all.at(-1).price>=rawTarget:true;
 const trendColor=aboveTarget?'#6edb8a':'#ff7777';
 line.style.stroke=trendColor;glow&&(glow.style.stroke=aboveTarget?'rgba(110,219,138,.18)':'rgba(255,119,119,.18)');
 dot?.setAttribute('fill',trendColor);
 area?.style.setProperty('fill',aboveTarget?'rgba(110,219,138,.12)':'rgba(255,119,119,.12)');
 let path='M '+pts[0].x.toFixed(2)+' '+pts[0].y.toFixed(2);
 for(let i=0;i<pts.length-1;i++){
  const p0=pts[Math.max(0,i-1)],p1=pts[i],p2=pts[i+1],p3=pts[Math.min(pts.length-1,i+2)];
  const dx1=(p2.x-p0.x)/6,dy1=(p2.y-p0.y)/6,dx2=(p3.x-p1.x)/6,dy2=(p3.y-p1.y)/6;
  path+=' C '+(p1.x+dx1).toFixed(2)+' '+(p1.y+dy1).toFixed(2)+' '+(p2.x-dx2).toFixed(2)+' '+(p2.y-dy2).toFixed(2)+' '+p2.x.toFixed(2)+' '+p2.y.toFixed(2);
 }
 line.setAttribute('d',path);glow?.setAttribute('d',path);
 area?.setAttribute('d',path+' L '+pts.at(-1).x.toFixed(2)+' 220 L '+pts[0].x.toFixed(2)+' 220 Z');
 if(dot){dot.setAttribute('cx',pts.at(-1).x);dot.setAttribute('cy',pts.at(-1).y);dot.setAttribute('visibility','visible')}
 const source=liveFresh(selected)?'COINBASE LIVE TICKS':'BACKEND FALLBACK · LIVE SOCKET '+(socketReady?'WAITING':'RECONNECTING');
 setText('chart-note',source+' · '+(hasTarget?(aboveTarget?'ABOVE CONTRACT TARGET':'BELOW CONTRACT TARGET')+' · ':'')+money(min)+' — '+money(max));
}
function render(){
 if(!data)return;
 updateAssetCards();
 const x=selectedData(),m=x.market||{},s=x.signal||{},i=x.ichimoku||{},call=x.current_call||null,n=now();
 const live=active(m),spotOK=connected&&fresh(x.price_updated,data.fresh_seconds)&&!x.error;
 const marketOK=connected&&live&&fresh(m.updated_at,data.fresh_seconds)&&!x.market_error;
 const candleOK=connected&&i.ready&&fresh(i.bar_end,150)&&!i.error;
 setStatus(!connected?'down':spotOK&&marketOK&&candleOK?'up':'stale',!connected?'CONNECTION LOST':spotOK&&marketOK&&candleOK?'LIVE DATA':'CHECK FEEDS');
 for(const sym of ['BTC','ETH'])setText(sym.toLowerCase()+'p',money(liveFresh(sym)?livePrices[sym]:data.symbols?.[sym]?.price));
 const rangeLabel=windowSeconds===60?'1 minute':windowSeconds===900?'15 minutes':'1 hour';
 setText('market',selected+' · last '+rangeLabel);
 setText('spot',money(liveFresh(selected)?livePrices[selected]:x.price));
 setText('round',live?clock(m.open_ts)+' — '+clock(m.close_ts):'NO ACTIVE CONTRACT');
 setText('target',money(m.target));
 setText('kticker',m.ticker||'Waiting for official contract');
 setText('yesask',m.yes_ask_cents==null?'—':Number(m.yes_ask_cents).toFixed(0)+'¢');
 setText('noask',m.no_ask_cents==null?'—':Number(m.no_ask_cents).toFixed(0)+'¢');
 setText('call-ticker',live?m.ticker:'NO ACTIVE CONTRACT');
 const eligible=spotOK&&marketOK&&candleOK&&n<m.close_ts-30&&s.ticker===m.ticker&&s.close_ts===m.close_ts&&call&&call.ticker===m.ticker&&Number(call.close_ts)===Number(m.close_ts)&&call.model_version===data.model_version;
 const direction=eligible&&['UP','DOWN'].includes(call.direction)?call.direction:'WAIT';
 const dir=$('direction');if(dir){dir.textContent=direction;dir.className='direction '+(direction==='UP'?'green':direction==='DOWN'?'red':'muted')}
 const closedContract=!!m&&Number(m.close_ts)<=n;
 setText('signal-status',closedContract?'WINDOW CLOSED':direction==='WAIT'?'WAITING':direction==='UP'?'UP · YES':'DOWN · NO');
 const directionContext=$('direction-context');
 if(directionContext){directionContext.hidden=!closedContract;directionContext.textContent=closedContract?'Previous contract ended '+stamp(m.close_ts)+'. WAIT is not a new forecast.':' ';}
 setText('call-expiry',live?'Current contract · closes '+stamp(m.close_ts):closedContract?'This contract has ended · no active contract':'Waiting for the next official active contract.');
 setText('call-recorded',call&&live?'Forecast locked '+clock(call.created):'No forecast locked for this contract.');
 setText('cutoff',live?n>=m.close_ts-30?'CLOSED':duration(m.close_ts-30-n):'—');
 setText('countdown',live?duration(m.close_ts-n):'--:--');
 let reason='Waiting for sufficient market confirmation.';
 if(!connected)reason='Cannot reach the Miri collector. No current research call is displayed.';
 else if(closedContract)reason='The previous contract window ended. Waiting for the next official contract; no new forecast is being shown.';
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
 const feature=i.research_features||{},emaFast=feature.ema9??feature.ema5,emaSlow=feature.ema21??feature.ema13,rsi=feature.rsi14??feature.rsi7;
 setText('inputs','EMA 9 '+money(emaFast)+' · EMA 21 '+money(emaSlow)+' · RSI 14 '+(rsi??'—')+' · candles '+(i.bars??0));
 setText('phone-status',!data.phone_alerts?.enabled?'ALERTS OFF':!data.phone_alerts?.configured?'TELEGRAM SETUP NEEDED':data.phone_alerts?.last?.status==='sent'?'TELEGRAM ACCEPTED LAST ALERT':'TELEGRAM CONNECTED');
 const body=$('calls');if(body){body.replaceChildren();const calls=[...(x.calls||[]),...(x.legacy_calls||[])].sort((a,b)=>Number(b.created||0)-Number(a.created||0)).slice(0,30);if(!calls.length){const tr=body.insertRow(),td=tr.insertCell();td.colSpan=5;td.className='empty-state';td.textContent='No saved research calls yet.'}for(const c of calls){const tr=body.insertRow();const outcome=c.status==='verified'?(c.direction===c.result?'Correct':'Incorrect'):c.status==='pending'?'Pending':c.status||'Unresolved';[selected,c.direction||'—',money(c.reference_price),outcome,clock(c.created)].forEach(v=>tr.insertCell().textContent=v);tr.title=c.ticker||'';}}
 const stats=(x.stats||[]).find(v=>v.model_version===data.model_version)||{verified:0,wins:0,total:0};
 const verified=Number(stats.verified||0),wins=Number(stats.wins||0),total=Number(stats.total||0);
 setText('wins',wins);setText('losses',Math.max(0,verified-wins));setText('pending',Math.max(0,total-verified));setText('accuracy',verified?(100*wins/verified).toFixed(1)+'%':'—');
 setText('scored',verified+' finalized outcomes · '+selected+' only');setText('model-name',data.model_version||'MODEL');
 setText('connection','Collector started '+stamp(data.started)+' · polling every '+data.poll_seconds+'s · updated '+clock(data.now));
 chart(x);renderResearch();
}
async function poll(){try{const response=await fetch('/api/state',{cache:'no-store',signal:AbortSignal.timeout(12000)});if(!response.ok)throw new Error('HTTP '+response.status);const next=await response.json();if(!next.symbols||!next.model_version)throw new Error('Unexpected API response');data=next;lastResponse=Date.now();connected=true;render()}catch(error){connected=false;setStatus('down','CONNECTION LOST');setText('reason','Collector connection error: '+error.message);setText('connection','Unable to reach the Miri collector.')}finally{pollTimer=setTimeout(poll,10000)}}
function scheduleLiveReconnect(){if(reconnectTimer)return;const delay=reconnectDelay;reconnectTimer=setTimeout(()=>{reconnectTimer=null;connectLiveFeed()},delay);reconnectDelay=Math.min(30000,reconnectDelay*2)}
function connectLiveFeed(){if(liveSocket&&(liveSocket.readyState===WebSocket.CONNECTING||liveSocket.readyState===WebSocket.OPEN))return;try{liveSocket=new WebSocket('wss://ws-feed.exchange.coinbase.com');liveSocket.onopen=()=>{socketReady=true;lastHeartbeatAt=Date.now();reconnectDelay=1000;liveSocket.send(JSON.stringify({type:'subscribe',product_ids:['BTC-USD','ETH-USD'],channels:['ticker','heartbeat']}));if(data)chart(selectedData())};liveSocket.onmessage=event=>{let msg;try{msg=JSON.parse(event.data)}catch{return}lastHeartbeatAt=Date.now();if(msg.type!=='ticker'||!['BTC-USD','ETH-USD'].includes(msg.product_id))return;const sym=msg.product_id.startsWith('BTC')?'BTC':'ETH',price=Number(msg.price);if(!Number.isFinite(price)||price<=0)return;const parsed=msg.time?Date.parse(msg.time)/1000:NaN,ts=Number.isFinite(parsed)?parsed:Date.now()/1000;livePrices[sym]=price;liveReceivedAt[sym]=Date.now();const points=liveHistory[sym],last=points.at(-1);if(!last||Math.floor(ts)>Math.floor(last.ts))points.push({ts,price});else if(Math.floor(ts)===Math.floor(last.ts))last.price=price;while(points.length&&points[0].ts<Date.now()/1000-3700)points.shift();if(sym===selected){setText('spot',money(price));if(data)chart(selectedData())}setText(sym.toLowerCase()+'p',money(price))};liveSocket.onerror=()=>{socketReady=false;try{liveSocket.close()}catch{}};liveSocket.onclose=()=>{socketReady=false;liveReceivedAt.BTC=0;liveReceivedAt.ETH=0;if(data)render();scheduleLiveReconnect()}}catch(error){socketReady=false;scheduleLiveReconnect()}}
setInterval(()=>{if(socketReady&&Date.now()-lastHeartbeatAt>25000){try{liveSocket.close()}catch{socketReady=false;scheduleLiveReconnect()}}else if(!socketReady&&!reconnectTimer)scheduleLiveReconnect()},5000);
async function pollResearch(){try{const response=await fetch('/api/research',{cache:'no-store',signal:AbortSignal.timeout(15000)});if(!response.ok)throw new Error('HTTP '+response.status);const next=await response.json();if(!next.report||!next.report.models||typeof next.report.models!=='object')throw new Error('Unexpected research response');const currentModels=Object.keys(next.report.models),previousModels=Object.keys(researchData?.report?.models||{});if(currentModels.length===0&&previousModels.length>0){researchConnected=false;setText('research-updated','STALE · REPORT EMPTY');setText('research-insight','The latest response contains no model summaries. Showing the last successful report; live monitoring and signals are unaffected. Check collector DB access and report generation.');return}researchData=next;researchConnected=true;renderResearch()}catch(error){researchConnected=false;if(researchData){setText('research-updated','STALE · LAST GOOD DATA');setText('research-insight','The latest refresh failed. Showing the last successful report; live monitoring and signals are unaffected.')}else{setText('research-updated','RESEARCH FEED UNAVAILABLE');setText('research-insight','Settlement diagnostics could not refresh. This does not affect the live monitor or signal engine.')}}}
function renderResearch(){const modelName=data?.model_version,model=researchData?.report?.models?.[modelName],overall=model?.overall;if(!researchData)return;if(!overall){setText('research-accuracy','—');setText('research-sample','No verified report available for current model');setText('research-updated',(researchConnected?'NO DATA FOR CURRENT MODEL':'STALE · LAST GOOD DATA')+' · '+clock(researchData.generated_at));setText('research-calls','—');setText('research-verified','—');setText('research-pending','—');setText('research-wins','—');setText('research-losses','—');const cohorts=$('research-cohorts');if(cohorts)cohorts.replaceChildren();const trades=$('research-trades');if(trades){trades.replaceChildren();const tr=trades.insertRow(),td=tr.insertCell();td.colSpan=8;td.className='empty-state';td.textContent='No current-model frozen diagnostics in this report.'}setText('research-insight','The report has no summary for '+(modelName||'the current model')+'. Other model records are not a substitute for this model’s official outcomes.');return}const renderKey=String(modelName)+'|'+String(researchData.generated_at);if(renderKey===researchRenderKey){if(!researchConnected){setText('research-updated','STALE · LAST GOOD DATA');setText('research-insight','The latest refresh failed. Showing the last successful verified-settlement report. Live monitoring and signal logic are unaffected.')}return}researchRenderKey=renderKey;const verified=Number(overall.verified||0),wins=Number(overall.wins||0),losses=Number(overall.losses||0),pending=Number(overall.pending_or_unresolved||0),minimum=Number(researchData.report.minimum_verified_for_interpretation??30),ready=verified>=minimum;setText('research-accuracy',ready?(overall.accuracy_pct??'—')+'%':'—');setText('research-sample',`${verified} verified · ${minimum} minimum for interpretation · BTC + ETH combined`);setText('research-updated',(researchConnected?'UPDATED ':'STALE · LAST GOOD DATA · ')+clock(researchData.generated_at));setText('research-calls',overall.calls);setText('research-verified',verified);setText('research-pending',pending);setText('research-wins',wins);setText('research-losses',losses);setText('research-model',modelName||'MODEL');const cohorts=$('research-cohorts');if(cohorts){cohorts.replaceChildren();const labels={momentum_alignment:'Momentum alignment',rsi7_zone:'RSI 7 legacy zone',rsi14_zone:'RSI 14 zone',atr14_pct_regime:'ATR 14 volatility',ichimoku_strength:'Legacy confluence strength',ichimoku_direction:'Ichimoku direction',momentum_strength:'Separate momentum score'};let validated=0;for(const [feature,buckets] of Object.entries(model.feature_splits||{})){const group=document.createElement('div');group.className='cohort-group';const heading=document.createElement('div');heading.className='cohort-heading';heading.textContent=labels[feature]||feature;group.append(heading);for(const [bucket,summary] of Object.entries(buckets||{})){const n=Number(summary.verified||0),mature=n>=minimum;if(mature)validated++;const row=document.createElement('div');row.className='cohort-row';const name=document.createElement('span');name.textContent=bucket.replaceAll('_',' ');const detail=document.createElement('span');detail.textContent=n+' verified · '+(mature&&summary.accuracy_pct!=null?summary.accuracy_pct+'%':`below ${minimum}`);detail.className=mature?'cohort-mature':'cohort-small';row.append(name,detail);group.append(row)}cohorts.append(group)}const tradeBody=$('research-trades');if(tradeBody){tradeBody.replaceChildren();const trades=model.trade_diagnostics||[];if(!trades.length){const tr=tradeBody.insertRow(),td=tr.insertCell();td.colSpan=8;td.className='empty-state';td.textContent='No frozen trade diagnostics available yet.'}for(const d of trades.slice(0,30)){const tr=tradeBody.insertRow(),targetGap=d.spot_minus_target==null?'—':(d.spot_minus_target>=0?'+':'')+money(d.spot_minus_target),fast=d.ema9??d.ema5,slow=d.ema21??d.ema13,ema=fast==null||slow==null?'—':fast>slow?'BULLISH':fast<slow?'BEARISH':'FLAT',remaining=d.seconds_to_close_at_recording==null?'—':duration(d.seconds_to_close_at_recording),settlement=d.status==='verified'?(d.correct?'WIN':'LOSS'):String(d.status||'UNKNOWN').toUpperCase(),checks=d.checks_total?d.checks_passed+'/'+d.checks_total:'—',rsi=d.rsi14??d.rsi7,values=[(d.symbol||'—')+' · '+(d.direction||'—'),targetGap,rsi==null?'—':Number(rsi).toFixed(1),ema,(d.momentum_direction||'—')+' · '+(d.momentum_score==null?'—':Number(d.momentum_score).toFixed(1)),remaining,checks,settlement];values.forEach((v,index)=>{const td=tr.insertCell();td.textContent=v;if(index===7)td.style.color=d.status==='verified'?(d.correct?'var(--green)':'var(--red)'):'var(--muted)'});tr.title=(d.ticker||'')+' · '+stamp(d.created)+' · target '+(d.contract_target==null?'unknown':money(d.contract_target))}}const coverage=model.diagnostic_coverage||{};setText('research-insight',ready?(validated?'At least one feature cohort has '+minimum+'+ verified outcomes. Differences remain descriptive, not proof of a predictive edge. ':'Overall sample reached '+minimum+', but no individual feature cohort has '+minimum+' verified outcomes yet.'):'Collecting official Kalshi settlements. Keep comparisons exploratory until each relevant group has at least '+minimum+' verified outcomes.')+' Frozen diagnostics coverage: target '+(coverage.calls_with_target||0)+' · RSI '+((coverage.calls_with_rsi14||0)+(coverage.calls_with_rsi7||0))+' · EMA '+(coverage.calls_with_ema_alignment||0)+' · timing '+(coverage.calls_with_remaining_time||0)+' of '+overall.calls+' calls.'}
function chooseAsset(sym){if(!['BTC','ETH'].includes(sym))return;selected=sym;const url=new URL(location.href);url.searchParams.set('asset',sym);history.replaceState({},'',url);render()}
document.querySelectorAll('[data-sym]').forEach(el=>{el.addEventListener('click',()=>chooseAsset(el.dataset.sym));el.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();chooseAsset(el.dataset.sym)}})});
document.querySelectorAll('[data-window]').forEach(el=>el.addEventListener('click',()=>{windowSeconds=Number(el.dataset.window)||900;document.querySelectorAll('[data-window]').forEach(b=>{const active=b===el;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active))});chart(selectedData())}));
const exportButton=$('export');if(exportButton)exportButton.addEventListener('click',()=>{const rows=[...(selectedData().calls||[]),...(selectedData().legacy_calls||[])];const keys=['ticker','symbol','created','close_ts','direction','model_version','status','result','verified_at','reference_price'];const cell=v=>'"'+String(v??'').replaceAll('"','""')+'"';const csv=[keys.join(','),...rows.map(r=>keys.map(k=>cell(r[k])).join(','))].join('\r\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='miri-'+selected.toLowerCase()+'-research-history.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});
setInterval(()=>{if(data)render()},1000);connectLiveFeed();poll();pollResearch();setInterval(pollResearch,60000);
