'use strict';
const requestedAsset=new URLSearchParams(location.search).get('asset');
let selected=['BTC','ETH'].includes(requestedAsset)?requestedAsset:'BTC',data=null,windowSeconds=900,lastResponse=0,connectionOK=false;
const $=id=>document.getElementById(id);
const money=n=>typeof n==='number'&&Number.isFinite(n)?n.toLocaleString('en-US',{style:'currency',currency:'USD'}):'—';
const time=t=>t?new Date(t*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
const date=t=>t?new Date(t*1000).toLocaleString():'—';
const fmt=n=>String(Math.floor(Math.max(0,n)/60)).padStart(2,'0')+':'+String(Math.floor(Math.max(0,n)%60)).padStart(2,'0');
function now(){return data?data.now+Math.floor((Date.now()-lastResponse)/1000):Math.floor(Date.now()/1000);}
function recent(t,n,limit){return typeof t==='number'&&n-t>=0&&n-t<=limit;}
function active(m,n){return m&&m.open_ts<=n&&n<m.close_ts&&['active','open'].includes(m.status)&&!m.result;}

function timer(){
 if(!data)return;
 const x=data.symbols[selected]||{},m=x.market,s=x.signal||{},c=x.current_call,i=x.ichimoku||{},n=now();
 const connected=connectionOK&&Date.now()-lastResponse<30000,live=active(m,n);
 const spotFresh=connected&&!x.error&&recent(x.price_updated,n,data.fresh_seconds);
 const marketFresh=connected&&!x.market_error&&live&&recent(m?.updated_at,n,data.fresh_seconds);
 const candleFresh=connected&&i.ready&&!i.error&&recent(i.bar_end,n,150);
 $('countdown').textContent=live?fmt(m.close_ts-n):'—';
 $('cutoff').textContent=live?(n>=m.close_ts-30?'CLOSED':fmt(m.close_ts-30-n)):'—';
 $('status').textContent=!connected?'Connection lost':spotFresh&&marketFresh&&candleFresh?'● Feeds current':'● Check feeds';
 $('status').className='tag '+(spotFresh&&marketFresh&&candleFresh?'green':'red');
 $('spot-health').textContent=spotFresh?'● Current':'Stale / unavailable';$('spot-health').className='small '+(spotFresh?'green':'red');
 $('market-health').textContent=marketFresh?'● Current':'Stale / unavailable';$('market-health').className='small '+(marketFresh?'green':'red');
 $('spot-age').textContent='Last spot '+time(x.price_updated)+(x.price_updated?' · '+Math.max(0,n-x.price_updated)+'s ago':'')+(x.error?' · '+x.error:'');
 $('market-age').textContent='Last quote '+time(m?.updated_at)+(x.market_error?' · '+x.market_error:'');
 const valid=spotFresh&&marketFresh&&candleFresh&&n<m.close_ts-30&&s.ticker===m.ticker&&s.close_ts===m.close_ts&&c?.ticker===m.ticker&&c.close_ts===m.close_ts&&c.model_version===data.model_version&&c.direction===s.direction;
 const direction=valid&&['UP','DOWN'].includes(s.direction)?s.direction:'WAIT';
 $('direction').textContent=direction;$('direction').className='direction '+(direction==='UP'?'green':direction==='DOWN'?'red':'muted');
 $('signal-status').textContent=direction==='WAIT'?'No current call':direction==='UP'?'YES / UP':'NO / DOWN';
 $('call-ticker').textContent=live?m.ticker:'No active contract';
 $('call-expiry').textContent=live?'This contract only · ends '+date(m.close_ts):'Waiting for official current-contract discovery.';
 $('call-recorded').textContent=c&&live&&c.ticker===m.ticker?'One forecast saved '+time(c.created)+'. Conditions are rechecked; history stays fixed.':'';
 $('reason').textContent=!connected?'Collector connection lost; no current call.':!live?'No active current contract.':!spotFresh?'Spot feed stale or unavailable.':!marketFresh?'Current contract lookup stale or unavailable.':!candleFresh?'Completed Ichimoku candles stale or unavailable.':n>=m.close_ts-30?'Recording window closed; no current call.':s.reason||'Waiting for checks.';
 if(!spotFresh||!marketFresh||!candleFresh||!live||n>=m.close_ts-30){$('checks-count').textContent='Recheck required';$('checks-bar').style.width='0%';$('criteria').querySelectorAll('li').forEach(item=>item.className='muted');}
 else if(direction==='WAIT'&&['UP','DOWN'].includes(s.direction)){$('reason').textContent='Waiting for a matching saved call for this current contract.';}
 if(!live){$('round').textContent='No active contract';$('target').textContent='—';$('yesask').textContent='—';$('noask').textContent='—';$('kticker').textContent='Waiting for the next official active contract';}
}

function draw(x){
 const samples=(x.history||[]).filter(v=>v.ts>=data.now-windowSeconds);
 $('sample-count').textContent=samples.length+' real samples';
 $('chart-note').textContent=samples.length>1?money(Math.min(...samples.map(v=>v.price)))+' — '+money(Math.max(...samples.map(v=>v.price)))+' · '+time(samples[0].ts)+' to '+time(samples.at(-1).ts):'Collecting live samples…';
 if(samples.length<2){$('line').setAttribute('d','');return;}
 const min=Math.min(...samples.map(v=>v.price)),max=Math.max(...samples.map(v=>v.price)),range=max-min||1,span=samples.at(-1).ts-samples[0].ts||1;let prev;
 $('line').setAttribute('d',samples.map(v=>{const cmd=prev&&v.ts-prev.ts<=data.fresh_seconds?'L':'M';prev=v;return cmd+((v.ts-samples[0].ts)*660/span).toFixed(1)+','+(205-180*(v.price-min)/range).toFixed(1);}).join(' '));
}

function historyRows(x){return [...(x.calls||[]),...(x.legacy_calls||[])].sort((a,b)=>b.created-a.created).slice(0,200);}
function render(){
 document.querySelectorAll('[data-sym]').forEach(b=>{b.classList.toggle('active',b.dataset.sym===selected);b.setAttribute('aria-pressed',b.dataset.sym===selected);});
 $('market').textContent=selected+' 15 min';if(!data)return;
 for(const sym of ['BTC','ETH'])$(sym.toLowerCase()+'p').textContent=money(data.symbols[sym]?.price);
 const x=data.symbols[selected]||{},m=x.market||{},s=x.signal||{},i=x.ichimoku||{},momo=x.momentum||{};
 $('spot').textContent=money(x.price);$('round').textContent=m.close_ts?time(m.open_ts)+' – '+time(m.close_ts):'No active contract';$('target').textContent=money(m.target);
 $('yesask').textContent=m.yes_ask_cents==null?'—':m.yes_ask_cents+'¢';$('noask').textContent=m.no_ask_cents==null?'—':m.no_ask_cents+'¢';
 $('kticker').textContent=m.ticker||'No active contract';$('kerror').textContent=x.market_error||'Contract status: '+(m.status||'unavailable');
 $('rules').textContent=m.rules||'Official rules unavailable; no target inferred.';$('rules-secondary').textContent=m.rules_secondary||'';
 $('market-link').href=m.ticker?'https://kalshi.com/markets/'+encodeURIComponent(m.ticker.split('-')[0].toLowerCase())+'/'+encodeURIComponent(m.ticker.toLowerCase()):'https://kalshi.com';
 const checks=s.checks||[],passed=checks.filter(v=>v.passed).length;
 $('checks-count').textContent=passed+' / '+checks.length;$('checks-bar').style.width=(checks.length?100*passed/checks.length:0)+'%';
 const list=$('criteria');list.replaceChildren();for(const check of checks){const item=document.createElement('li');item.textContent=(check.passed?'✓ ':'○ ')+check.label;item.className=check.passed?'green':'muted';item.title=check.detail;list.append(item);}
 $('inputs').textContent='Tenkan '+money(i.tenkan)+' · Kijun '+money(i.kijun)+' · Current cloud '+money(i.cloud_bottom)+' to '+money(i.cloud_top)+' · Chikou '+(i.chikou||'unavailable')+' · Completed candle ended '+date(i.bar_end)+' · Momentum '+(momo.momentum_pct==null?'—':momo.momentum_pct.toFixed(4)+'%');
 const body=$('calls');body.replaceChildren();const calls=historyRows(x);
 if(!calls.length){const td=body.insertRow().insertCell();td.colSpan=5;td.className='empty';td.textContent='No saved calls yet. All checks must pass for a current contract.';}
 for(const c of calls){const tr=body.insertRow();tr.title=c.ticker;[date(c.close_ts),time(c.created),c.direction].forEach(value=>tr.insertCell().textContent=value);const td=tr.insertCell();td.className='evidence muted';td.textContent=c.model_version;
  if(c.evidence){const detail=document.createElement('details'),summary=document.createElement('summary'),text=document.createElement('p');summary.textContent='Saved criteria';text.textContent=c.evidence;detail.append(summary,text);td.append(detail);}
  tr.insertCell().textContent=c.status==='verified'?(c.direction===c.result?'Correct':'Wrong'):'Awaiting official settlement';
 }
 const stats=(x.stats||[]).find(v=>v.model_version===data.model_version)||{verified:0,wins:0,total:0};
 $('wins').textContent=stats.wins;$('losses').textContent=stats.verified-stats.wins;$('pending').textContent=stats.total-stats.verified;$('accuracy').textContent=stats.verified?(100*stats.wins/stats.verified).toFixed(1)+'%':'—';
 $('scored').textContent=stats.verified+' finalized outcomes · '+selected+' · combined model only';$('model-name').textContent=data.model_version;
 const alerts=data.phone_alerts||{},last=alerts.last||{};
 $('phone-status').textContent=!alerts.enabled?'Phone alerts are off. Follow PHONE-ALERTS.md to connect your Telegram bot.':!alerts.configured?'Phone alerts need Telegram setup in the server settings.':last.status==='sent'?'Telegram accepted the last alert '+date(last.sent_at)+'. Delivery to your phone depends on Telegram and your phone settings.':last.status==='retry'?'Telegram rate-limited the last attempt. A short, still-valid call may be retried.':['unknown','sending'].includes(last.status)?'Last delivery is unconfirmed; it will not be resent automatically.':last.status==='failed'?'Telegram rejected the last alert. Check the private bot and chat configuration.':'Telegram is configured. Waiting for a new confirmed current-contract call.';
 $('connection').textContent='Collector started '+date(data.started)+' · polling every '+data.poll_seconds+' seconds · last response '+time(data.now);draw(x);timer();
}
async function poll(){
 try{const response=await fetch('/api/state',{cache:'no-store',signal:AbortSignal.timeout(15000)});if(!response.ok)throw Error('HTTP '+response.status);const next=await response.json();if(!next.symbols||!next.model_version)throw Error('Invalid server response');data=next;lastResponse=Date.now();connectionOK=true;render();}
 catch(e){connectionOK=false;timer();$('status').textContent='Connection lost';$('status').className='tag red';$('connection').textContent='Cannot reach collector: '+e.message;}
 finally{setTimeout(poll,10000);}
}
document.querySelectorAll('[data-sym]').forEach(b=>b.onclick=()=>{selected=b.dataset.sym;render();});
document.querySelectorAll('[data-window]').forEach(b=>b.onclick=()=>{windowSeconds=Number(b.dataset.window);document.querySelectorAll('[data-window]').forEach(v=>v.classList.toggle('active',v===b));render();});
$('export').onclick=()=>{const calls=historyRows(data?.symbols[selected]||{}),keys=['ticker','symbol','created','close_ts','direction','model_version','status','result','verified_at','evidence','settlement_evidence'];const cell=v=>'"'+String(v??'').replaceAll('"','""')+'"';const csv=[keys.join(','),...calls.map(c=>keys.map(k=>cell(c[k])).join(','))].join('\r\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download='miri-'+selected+'-saved-calls.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
setInterval(timer,1000);poll();
