// Contextiva shared browser memory: one localStorage store for index/app/dashboard.
// Same origin + same demo user => same memories on every page, surviving reload.
(function(){
'use strict';
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let demoUser=null;try{demoUser=JSON.parse((localStorage.getItem('contextiva_demo_user')||localStorage.getItem('evermind_demo_user'))||'null')}catch(e){}
function nsFor(u){if(!u||!u.email)return 'user-1';let h=0;for(const c of u.email)h=(h*31+c.charCodeAt(0))>>>0;
 return 'user-'+u.email.split('@')[0].toLowerCase().replace(/[^a-z0-9]+/g,'-').slice(0,24)+'-'+h.toString(36)}
const NS=nsFor(demoUser),KEY='contextiva_memories_'+NS,INIT='contextiva_memories_init_'+NS;
const norm=s=>String(s).trim().toLowerCase().replace(/\s+/g,' ');
const isSecret=s=>/\b(password|passwd|pin|otp|api[\s_-]?key|secret|token)\b\s*(is|:|=)\s*\S+/i.test(s)||/\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b/.test(s);
function load(){try{const v=JSON.parse(localStorage.getItem(KEY)||'null');if(Array.isArray(v))return v.filter(m=>m&&m.content).map(m=>({id:String(m.id||('local-'+Math.random().toString(36).slice(2))),content:String(m.content),example:!!m.example}))}catch(e){}
 try{const legacy=JSON.parse(localStorage.getItem('evermind_memories_'+NS)||'null');if(Array.isArray(legacy))return legacy.filter(m=>m&&m.content).map(m=>({id:String(m.id),content:String(m.content),example:!!m.example}))}catch(e){}
 return null}
function save(items){try{localStorage.setItem(KEY,JSON.stringify(items));localStorage.setItem(INIT,'1');return true}catch(e){return false}}
function ensure(){let items=load();
 if(items===null){let init=false;try{init=!!localStorage.getItem(INIT)}catch(e){}
  items=init?[]:[{id:'example-1',content:'Rina runs a saree shop in Dhaka',example:true},
                 {id:'example-2',content:'আমার মা লাল শাড়ি পছন্দ করেন',example:true}];
  save(items)}
 return items}
function add(items,text){const t=String(text||'').trim();
 if(!t)return{error:'Type a memory first.'};
 if(isSecret(t))return{error:'That looks like a password or secret — Contextiva will not save it.'};
 if(items.some(m=>norm(m.content)===norm(t)))return{error:'Already saved — duplicate blocked.',duplicate:true};
 const item={id:'local-'+Date.now()+'-'+Math.random().toString(36).slice(2,7),content:t};
 items.push(item);if(!save(items)){items.pop();return{error:'Could not save in this browser (storage full or blocked).'}}
 return{item}}
function correct(items,id,text){const t=String(text||'').trim(),i=items.findIndex(m=>m.id===id);
 if(i<0)return{error:'That memory is no longer there.'};
 if(!t)return{error:'Corrected memory cannot be empty.'};
 if(isSecret(t))return{error:'That looks like a password or secret — not saved. Old memory kept.'};
 if(items.some((m,j)=>j!==i&&norm(m.content)===norm(t)))return{error:'Another memory already says that — old memory kept.',duplicate:true};
 const old=items[i];items[i]={id:old.id,content:t}; // replaces old in place, same id/position
 if(!save(items)){items[i]=old;return{error:'Could not save in this browser. Old memory kept.'}}
 return{item:items[i],old}}
function remove(items,id){const i=items.findIndex(m=>m.id===id);if(i<0)return null;
 const item=items[i];items.splice(i,1);save(items);return{item,index:i}}
function restore(items,removed){if(!removed)return false;
 if(items.some(m=>m.id===removed.item.id))return false;
 items.splice(Math.min(removed.index,items.length),0,removed.item);save(items);return true}
function search(items,q){const words=String(q).toLowerCase().split(/[^\p{L}\p{M}\p{N}]+/u).filter(w=>w.length>=2);
 if(!words.length)return[];
 return items.map(m=>({item:m,t:m.content,s:words.filter(w=>m.content.toLowerCase().includes(w)).length}))
  .filter(h=>h.s>0).sort((a,b)=>b.s-a.s)}
function pack(items){const mine=items.filter(m=>!m.example);
 if(!mine.length)return'';
 return 'My Contextiva context pack — remember this about me:\n'+mine.map(m=>'- '+m.content).join('\n')+
  '\n\nUse this context in your replies. If I correct something, the newest version wins.'}
async function copyPack(items,msgEl){const text=pack(items);
 const show=(cls,t)=>{if(msgEl){msgEl.className='msg '+cls;msgEl.textContent=t}};
 if(!text){show('err','No saved memories yet — save one first, then copy your context pack.');return false}
 try{await navigator.clipboard.writeText(text);show('ok','Copied ✓ — paste it into ChatGPT, Claude, Gemini or DeepSeek.');return true}
 catch(e){const ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';
  document.body.appendChild(ta);ta.select();let ok=false;try{ok=document.execCommand('copy')}catch(_){}
  ta.remove();show(ok?'ok':'err',ok?'Copied ✓ — paste it into any AI.':'Copy blocked by the browser — use Export instead.');return ok}}
// Render memory cards with Correct/Edit + Delete; handlers supplied by page.
function renderList(el,items,handlers,emptyText){
 el.innerHTML=items.slice().reverse().map(m=>
  '<div class="mem" data-mem="'+esc(m.id)+'"><div class="mem-actions">'+
  '<button type="button" class="edit" data-edit="'+esc(m.id)+'">Correct / Edit</button>'+
  '<button type="button" class="del" data-del="'+esc(m.id)+'" aria-label="Delete memory">Delete</button></div>'+
  '<b>'+(m.example?'EXAMPLE MEMORY':'MEMORY')+'</b><p>'+esc(m.content)+'</p>'+
  '<div class="mem-edit" hidden><textarea rows="3" aria-label="Corrected memory">'+esc(m.content)+'</textarea>'+
  '<div class="mem-actions" style="margin-top:8px"><button type="button" class="edit" data-save-edit="'+esc(m.id)+'">Save correction</button>'+
  '<button type="button" class="edit" data-cancel-edit="'+esc(m.id)+'">Cancel</button></div></div></div>').join('')
  ||'<div class="mem"><p>'+esc(emptyText||'No memories yet — add your first one.')+'</p></div>';
 el.querySelectorAll('[data-del]').forEach(b=>b.onclick=()=>handlers.onDelete(b.dataset.del));
 el.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>{
  const box=b.closest('.mem').querySelector('.mem-edit');box.hidden=false;
  const ta=box.querySelector('textarea');ta.focus();ta.setSelectionRange(ta.value.length,ta.value.length)});
 el.querySelectorAll('[data-cancel-edit]').forEach(b=>b.onclick=()=>{b.closest('.mem-edit').hidden=true});
 el.querySelectorAll('[data-save-edit]').forEach(b=>b.onclick=()=>{
  const ta=b.closest('.mem-edit').querySelector('textarea');handlers.onCorrect(b.dataset.saveEdit,ta.value.trim())});
}
function showMsg(el,cls,text,undoFn){if(!el)return;el.className='msg '+cls;el.textContent=text;
 if(undoFn){const b=document.createElement('button');b.type='button';b.className='undo-btn';b.textContent='Undo';
  b.onclick=()=>{undoFn()};el.appendChild(document.createTextNode(' '));el.appendChild(b)}}
window.ContextivaStore={NS,KEY,esc,ensure,load,save,add,correct,remove,restore,search,pack,copyPack,renderList,showMsg,isSecret};
})();
