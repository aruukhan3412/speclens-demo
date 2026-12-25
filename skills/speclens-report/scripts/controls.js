'use strict';
const byId=id=>document.getElementById(id);
const rows=[...document.querySelectorAll('details[data-id]')];
const tabs=[...document.querySelectorAll('[data-pick]')];
const wrong=r=>r.querySelector('input').checked;
let pick='all';
function apply(){
  for(const r of rows){r.classList.toggle('ignored',wrong(r));r.hidden=pick!=='all'&&pick!==r.dataset.kind;}
  for(const t of tabs) t.setAttribute('aria-pressed',t.dataset.pick===pick);
  for(const g of document.querySelectorAll('.group')) g.hidden=!g.querySelector('details:not([hidden])');
}
function save(text,name){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));
  a.download=name;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1500);
}
const words=(r,q)=>r.querySelector(q).textContent.trim();
if(byId('tools')) byId('tools').hidden=false;
if(byId('download')) byId('download').onclick=()=>save(JSON.stringify(rows.filter(r=>!r.hidden&&!wrong(r)).map(r=>({
  id:r.dataset.id,issue:words(r,'strong'),kind:r.dataset.kind,priority:r.dataset.priority,impact:words(r,'.title p span'),
  values:[...r.querySelectorAll('.versus>span')].map(x=>x.innerText.replace(/\s+/g,' ').trim()),fix:words(r,'.fix'),
  sources:[...r.querySelectorAll('aside [data-source]')].map(a=>a.dataset.source)
})),null,2),'speclens-tasks.json');
if(byId('base')) byId('base').onclick=()=>save(byId('snapshot').textContent,'speclens-baseline.json');
for(const t of tabs) t.onclick=()=>{pick=t.dataset.pick;apply();};
for(const r of rows) r.querySelector('input').onchange=apply;
const all=[...document.querySelectorAll('details')];
let closed=[];
addEventListener('beforeprint',()=>{closed=all.filter(r=>!r.open);for(const r of closed) r.open=true;});
addEventListener('afterprint',()=>{for(const r of closed) r.open=false;});
apply();
