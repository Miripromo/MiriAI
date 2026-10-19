/* Manual records only. No calls, feed prices, or outcomes create trades. */
(function(root){
'use strict';
function validate(t){
 if(!t||typeof t.ticker!=='string'||!t.ticker.trim()||t.ticker.length>160)throw Error('Enter a contract ticker.');
 if(!['YES','NO'].includes(t.side))throw Error('Choose YES or NO.');
 for(const k of ['quantity','entry','fees'])if(typeof t[k]!=='number'||!Number.isFinite(t[k]))throw Error('Enter valid numeric values.');
 if(!Number.isInteger(t.quantity)||t.quantity<=0||t.quantity>10000000)throw Error('Quantity must be a positive whole number.');
 if(t.entry<0||t.entry>100||t.fees<0)throw Error('Entry must be 0–100 cents and fees nonnegative.');
 if(t.exit!==null&&(typeof t.exit!=='number'||!Number.isFinite(t.exit)||t.exit<0||t.exit>100))throw Error('Exit must be blank or 0–100 cents.');
 if(!Number.isFinite(Date.parse(t.opened)))throw Error('Enter the entry date.');
 if(t.exit!==null&&(!Number.isFinite(Date.parse(t.closed))||Date.parse(t.closed)<Date.parse(t.opened)))throw Error('Exit date must follow entry date.');
 return t;
}
function pnl(t){return t.exit===null?null:Math.round((t.quantity*(t.exit-t.entry)/100-t.fees)*100)/100;}
function analytics(trades){
 const closed=trades.filter(t=>t.exit!==null).sort((a,b)=>Date.parse(a.closed)-Date.parse(b.closed));
 let net=0,peak=0,drawdown=0,wins=0,grossWins=0,grossLosses=0,cost=0;
 for(const t of closed){const p=pnl(t);net+=p;peak=Math.max(peak,net);drawdown=Math.max(drawdown,peak-net);if(p>0){wins++;grossWins+=p;}if(p<0)grossLosses-=p;cost+=t.quantity*t.entry/100+t.fees;}
 return {closed:closed.length,open:trades.length-closed.length,net,wins,winRate:closed.length?100*wins/closed.length:null,roi:cost?100*net/cost:null,drawdown,profitFactor:grossLosses?grossWins/grossLosses:null};
}
const api={validate,pnl,analytics};
if(typeof module!=='undefined')module.exports=api;
if(!root.document)return;
const $=id=>document.getElementById(id),key='miri.manual-ledger.v1';let trades=[],editing=null;
const money=n=>n===null?'—':n.toLocaleString('en-US',{style:'currency',currency:'USD'});
function save(next){localStorage.setItem(key,JSON.stringify(next));trades=next;render();}
function render(){
 const a=analytics(trades);$('ledger-summary').textContent=`Realized ${money(a.net)} · ${a.closed} closed · ${a.open} open · Win rate ${a.winRate===null?'—':a.winRate.toFixed(1)+'%'} · ROI ${a.roi===null?'—':a.roi.toFixed(1)+'%'} · Max drawdown ${money(a.drawdown)} · Profit factor ${a.profitFactor===null?'—':a.profitFactor.toFixed(2)}`;
 const body=$('trades');body.replaceChildren();
 if(!trades.length){const td=body.insertRow().insertCell();td.colSpan=9;td.textContent='No manual trades recorded. Saved predictions never create trades.';}
 trades.forEach((t,i)=>{const row=body.insertRow();[t.ticker,t.side,t.quantity,t.entry+'¢',t.exit===null?'Open':t.exit+'¢',money(t.fees),money(pnl(t)),new Date(t.opened).toLocaleString()+(t.closed?' → '+new Date(t.closed).toLocaleString():'')].forEach(v=>row.insertCell().textContent=v);const cell=row.insertCell();const b=document.createElement('button');b.type='button';b.className='button';b.textContent='Edit / close';b.onclick=()=>{editing=i;for(const k of ['ticker','side','quantity','entry','exit','fees','opened','closed'])$('trade-'+k).value=t[k]??'';$('trade-save').textContent='Save changes';$('trade-ticker').focus();};cell.append(b);});
}
try{const raw=JSON.parse(localStorage.getItem(key)||'[]');if(!Array.isArray(raw))throw Error('Invalid ledger');trades=raw.map(validate);}catch(e){$('ledger-message').textContent='Saved ledger could not be loaded: '+e.message+' Existing storage has not been changed.';$('trade-save').disabled=true;}
$('trade-form').onsubmit=e=>{e.preventDefault();try{const t={};for(const k of ['ticker','side','opened','closed'])t[k]=$('trade-'+k).value;for(const k of ['quantity','entry','fees'])t[k]=Number($('trade-'+k).value);t.exit=$('trade-exit').value===''?null:Number($('trade-exit').value);if(t.exit===null)t.closed='';validate(t);const next=trades.slice();if(editing===null)next.push(t);else next[editing]=t;save(next);$('trade-form').reset();editing=null;$('trade-save').textContent='Add manual trade';$('ledger-message').textContent='Saved on this browser only.';}catch(e){$('ledger-message').textContent=e.message;}};
$('trade-cancel').onclick=()=>{editing=null;$('trade-form').reset();$('trade-save').textContent='Add manual trade';};
$('ledger-export').onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(trades,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='miri-manual-trades.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
$('ledger-import').onchange=async e=>{try{const file=e.target.files[0];if(!file)return;if(file.size>2000000)throw Error('Backup is too large.');const next=JSON.parse(await file.text());if(!Array.isArray(next)||next.length>10000)throw Error('Invalid backup.');next.forEach(validate);if(trades.length)throw Error('Import requires an empty ledger. Use a separate browser profile to inspect another backup.');save(next);$('ledger-message').textContent='Backup restored.';}catch(e){$('ledger-message').textContent=e.message;}finally{e.target.value='';}};
render();
})(globalThis);
