// Keep suggestions clear of scrolling table cells without resizing the form.
let activePicker=null;
function positionPicker(){
 if(!activePicker)return;
 const {input,list}=activePicker;
 const rect=input.getBoundingClientRect();
 const viewport=window.visualViewport;
 const top=viewport?.offsetTop||0, bottom=top+(viewport?.height||innerHeight);
 const below=bottom-rect.bottom-8, above=rect.top-top-8;
 const up=below<180&&above>below;
 const width=Math.min(rect.width,document.documentElement.clientWidth-16);
 Object.assign(list.style,{
  width:width+'px',left:Math.max(8,Math.min(rect.left,document.documentElement.clientWidth-width-8))+'px',
  maxHeight:Math.max(0,Math.min(240,up?above:below))+'px',
  top:up?'auto':(rect.bottom+4)+'px',bottom:up?(innerHeight-rect.top+4)+'px':'auto'
 });
}
function showPicker(input,list){
 if(activePicker&&activePicker.list!==list)hidePicker(activePicker.list);
 activePicker={input,list};
 Object.assign(list.style,{position:'fixed',inset:'auto',margin:'0',padding:'0',height:'auto',
  boxSizing:'border-box',zIndex:'10000',whiteSpace:'normal',color:'#173451',textAlign:'left',
  boxShadow:'0 6px 18px #142c4824',overscrollBehavior:'contain'});
 if(list.showPopover)list.popover='manual';
 list.hidden=false;
 positionPicker();
 if(list.showPopover&&!list.matches(':popover-open'))list.showPopover();
 list.scrollTop=0;
 input.setAttribute('aria-expanded','true');
}
function hidePicker(list){
 if(activePicker?.list===list){
  activePicker.input.setAttribute('aria-expanded','false');
  activePicker=null;
 }
 if(list.hidePopover&&list.matches(':popover-open'))list.hidePopover();
 list.hidden=true;
}
window.addEventListener('scroll',event=>{
 if(activePicker&&event.target!==activePicker.list)positionPicker();
},true);
window.addEventListener('resize',positionPicker);
window.visualViewport?.addEventListener('resize',positionPicker);
window.visualViewport?.addEventListener('scroll',positionPicker);

function advanceField(input){
 const fields=[...(input.form||document).querySelectorAll('input,select,textarea,button[type=submit],button:not([type])')];
 const next=fields.slice(fields.indexOf(input)+1).find(field=>
  field.form===input.form&&!field.matches(':disabled,[readonly],[name$="-DELETE"]')&&
  field.tabIndex>=0&&field.getClientRects().length&&getComputedStyle(field).visibility!=='hidden');
 if(next){
  next.focus({preventScroll:true});
  next.scrollIntoView({block:'nearest',inline:'nearest'});
 }
}
document.addEventListener('keydown',event=>{
 const field=event.target;
 if(event.defaultPrevented||event.key!=='Enter'||event.isComposing||event.ctrlKey||event.metaKey||
    !field.matches('#order-form input:not([role=combobox]),#new-customer-form input:not([role=combobox])')||
    ['button','submit','reset','file'].includes(field.type))return;
 event.preventDefault();
 if(!event.repeat&&field.reportValidity())advanceField(field);
});

let pickerId=0;
function searchablePicker(select){
 if(select.disabled||select.multiple||select.hidden||select.dataset.picker||
    (select.id==='id_customer'&&document.getElementById('customer-search')))return;
 select.dataset.picker='true';
 if(!select.id)select.id='erp-select-'+(++pickerId);
 const city=['city','delivery_city','new-city'].includes(select.name);
 const title=select.getAttribute('aria-label')||select.labels?.[0]?.firstChild?.textContent?.trim()||
   ({state:'Estado',alert:'Seguimiento',active:'Estado',seller:'Vendedor','delivery-options':'Dirección'})[select.name||select.id]||'Opciones';
 const box=document.createElement('div'), input=document.createElement('input');
 const list=document.createElement('div');
 const choices=()=>Array.from(select.options).filter(o=>!o.disabled&&!o.closest('optgroup[disabled]')&&(o.value||(!input.required&&!/^[-—]+$/.test(o.text.trim()))));
 const normalize=text=>text.trim().toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g,'');
 const label=()=>select.value?select.selectedOptions[0].text:'';
 box.style.cssText='min-width:0;max-width:100%;position:relative';
 input.style.cssText='width:100%;min-width:0;box-sizing:border-box;padding-right:26px';
 const arrow=document.createElement('span');
 arrow.textContent='▾';
 arrow.setAttribute('aria-hidden','true');
 arrow.style.cssText='position:absolute;right:10px;top:12px;pointer-events:none;color:#516883';
 input.type='search';
 input.id=select.id+'-search';
 input.autocomplete='off';
 const emptyText=select.querySelector('option[value=""]')?.text.trim();
 input.placeholder=city?'Escribe una ciudad o departamento…':emptyText&&!/^[-—]+$/.test(emptyText)?emptyText:'Buscar…';
 input.required=select.required;
 input.setAttribute('role','combobox');
 input.setAttribute('aria-autocomplete','list');
 input.setAttribute('aria-expanded','false');
 input.setAttribute('aria-label',title);
 for(const l of Array.from(select.labels||[]))l.htmlFor=input.id;
 list.id=input.id+'-results';
 list.setAttribute('role','listbox');
 list.setAttribute('aria-label',title);
 list.hidden=true;
 list.style.cssText='max-height:215px;overflow:auto;background:white;border:1px solid #cbd9e6;border-radius:8px';
 input.setAttribute('aria-controls',list.id);
 box.append(input,arrow,list);
 select.before(box);
 select.required=false;
 select.hidden=true;
 select.style.setProperty('display','none','important');
 let matches=[], index=-1;
 function close(){
  hidePicker(list);
  input.setAttribute('aria-expanded','false');
  input.removeAttribute('aria-activedescendant');
  index=-1;
 }
 function sync(){
  input.value=label();
  input.setCustomValidity('');
  close();
 }
 function choose(option){
  if(!option)return;
  select.value=option.value;
  select.dispatchEvent(new Event('change',{bubbles:true}));
 }
 function highlight(i){
  if(index>=0){
   list.children[index].style.background='';
   list.children[index].setAttribute('aria-selected','false');
  }
  index=i;
  const row=list.children[i];
  row.style.background='#e3effc';
  row.setAttribute('aria-selected','true');
  input.setAttribute('aria-activedescendant',row.id);
 }
 function show(query){
  const q=normalize(query);
  index=-1;
  input.removeAttribute('aria-activedescendant');
  matches=choices().filter(o=>normalize(o.text).includes(q));
  const fragment=document.createDocumentFragment();
  matches.forEach((option,i)=>{
   const row=document.createElement('div');
   row.id=list.id+'-'+i;
   row.setAttribute('role','option');
   row.textContent=option.text;
   row.style.cssText='padding:10px 12px;cursor:pointer;overflow-wrap:anywhere';
   row.addEventListener('pointermove',()=>{if(index!==i)highlight(i);});
   row.addEventListener('mousedown',e=>e.preventDefault());
   row.addEventListener('click',()=>choose(option));
   fragment.append(row);
  });
  if(!matches.length){
   const empty=document.createElement('div');
   empty.textContent='Sin coincidencias';
   empty.style.padding='10px';
   fragment.append(empty);
  }
  list.replaceChildren(fragment);
  showPicker(input,list);
 }
 function open(){if(input.value===label()){input.select();show('');}else show(input.value);}
 input.addEventListener('focus',open);
 input.addEventListener('click',()=>{if(list.hidden)open();else if(input.value===label())input.select();});
 input.addEventListener('input',()=>{
  if(!input.value&&Array.from(select.options).some(o=>o.value==='')){
   select.value='';
   select.dispatchEvent(new Event('change',{bubbles:true}));
  }
  input.setCustomValidity(input.value!==label()?'Selecciona una opción de la lista.':'');
  show(input.value);
 });
 input.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!list.hidden){e.preventDefault();sync();return;}
  if(e.key==='Enter'&&!e.isComposing){
   e.preventDefault();
   if(e.repeat)return;
   const exact=matches.filter(o=>normalize(o.text)===normalize(input.value));
   const option=list.hidden?null:index>=0?matches[index]:matches.length===1?matches[0]:exact.length===1?exact[0]:null;
   if(option)choose(option);
   else if(input.value!==label()||!input.checkValidity()){open();return;}
   close();
   advanceField(input);
   return;
  }
  if(!['ArrowDown','ArrowUp'].includes(e.key))return;
  e.preventDefault();
  if(list.hidden)open();
  if(!matches.length)return;
  const next=index<0?(e.key==='ArrowDown'?0:matches.length-1):
    (index+(e.key==='ArrowDown'?1:-1)+matches.length)%matches.length;
  highlight(next);
  list.children[next].scrollIntoView({block:'nearest'});
 });
 document.addEventListener('click',e=>{if(!box.contains(e.target))close();});
 document.addEventListener('focusin',e=>{if(!box.contains(e.target))close();});
 select.addEventListener('change',sync);
 new MutationObserver(sync).observe(select,{childList:true,subtree:true});
 select.form?.addEventListener('reset',()=>setTimeout(sync,0));
 sync();
}

document.addEventListener('DOMContentLoaded',()=>{
 const state=new URLSearchParams(location.search).get('state')||'';
 const links=[...document.querySelectorAll('nav a')];
 let active=links.find(a=>a.pathname===location.pathname&&(new URLSearchParams(a.search).get('state')||'')===state);
 if(!active&&location.pathname.startsWith('/pedidos/'))active=links.find(a=>a.dataset.match==='orders');
 if(!active&&location.pathname.startsWith('/maestros/'))active=links.find(a=>location.pathname.startsWith(a.pathname)&&a.pathname!=='/');
 if(!active&&location.pathname.startsWith('/inventario/'))active=links.find(a=>a.pathname==='/inventario/');
 if(active){active.classList.add('active');active.setAttribute('aria-current','page');active.closest('.module')?.classList.add('active-group');}
 const context=document.getElementById('screen-context');
 if(context)context.textContent=active?.textContent.trim()||document.querySelector('main h1')?.textContent.trim()||'Espacio de trabajo';
 for(const select of document.querySelectorAll('select'))searchablePicker(select);
 new MutationObserver(records=>{
  for(const record of records)for(const node of record.addedNodes){
   if(node.nodeType!==1||node.getAttribute('role')==='option')continue;
   if(node.matches('select'))searchablePicker(node);
   else node.querySelectorAll('select').forEach(searchablePicker);
  }
 }).observe(document.body,{childList:true,subtree:true});
});
document.addEventListener('DOMContentLoaded',()=>{
 const menus=[...document.querySelectorAll('.module,.account-menu')];
 for(const menu of menus)menu.addEventListener('toggle',()=>{if(menu.open)for(const other of menus)if(other!==menu)other.open=false;});
 document.addEventListener('click',event=>{for(const menu of menus)if(!menu.contains(event.target))menu.open=false;});
 document.addEventListener('keydown',event=>{if(event.key==='Escape')for(const menu of menus)if(menu.open){menu.open=false;menu.querySelector('summary').focus();}});
});

document.addEventListener('DOMContentLoaded',()=>{
 const toggle=document.querySelector('.nav-toggle'),scrim=document.querySelector('.nav-scrim'),sidebar=document.querySelector('.app-sidebar');
 if(!toggle||!sidebar)return;
 const mobile=matchMedia('(max-width:900px)');
 const sync=()=>{const open=mobile.matches?document.body.classList.contains('nav-open'):!document.body.classList.contains('sidebar-collapsed');toggle.setAttribute('aria-expanded',String(open));scrim.hidden=!(mobile.matches&&open);};
 const close=()=>{document.body.classList.remove('nav-open');sync();toggle.focus();};
 toggle.addEventListener('click',()=>{if(mobile.matches){document.body.classList.toggle('nav-open');sync();if(document.body.classList.contains('nav-open'))sidebar.querySelector('nav a')?.focus();}else{document.body.classList.toggle('sidebar-collapsed');sync();}});
 scrim.addEventListener('click',close);
 mobile.addEventListener('change',()=>{document.body.classList.remove('nav-open');sync();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.body.classList.contains('nav-open'))close();});
 sync();
});
