function cityPicker(select){
 const box=document.createElement('div'), input=document.createElement('input');
 const list=document.createElement('div');
 const options=Array.from(select.options).filter(o=>o.value&&!o.disabled);
 const normalize=text=>text.trim().toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g,'');
 const label=()=>select.value?select.selectedOptions[0].text:'';
 input.type='search';
 input.id=select.id+'-search';
 input.autocomplete='off';
 input.placeholder='Escribe una ciudad o departamento…';
 input.required=select.required;
 input.setAttribute('role','combobox');
 input.setAttribute('aria-autocomplete','list');
 input.setAttribute('aria-expanded','false');
 input.setAttribute('aria-label',select.labels?.[0]?.textContent||'Ciudad');
 for(const l of Array.from(select.labels||[]))l.htmlFor=input.id;
 list.id=input.id+'-results';
 list.setAttribute('role','listbox');
 list.setAttribute('aria-label','Ciudades');
 list.hidden=true;
 list.style.cssText='max-height:215px;overflow:auto;background:white;border:1px solid #cbd9e6;border-radius:8px';
 input.setAttribute('aria-controls',list.id);
 box.append(input,list);
 select.before(box);
 select.required=false;
 select.hidden=true;
 select.style.setProperty('display','none','important');
 let matches=[], index=-1;
 function close(){
  list.hidden=true;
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
  matches=options.filter(o=>normalize(o.text).includes(q));
  const fragment=document.createDocumentFragment();
  matches.forEach((option,i)=>{
   const row=document.createElement('div');
   row.id=list.id+'-'+i;
   row.setAttribute('role','option');
   row.textContent=option.text;
   row.style.cssText='padding:10px 12px;cursor:pointer;overflow-wrap:anywhere';
   row.addEventListener('mouseenter',()=>highlight(i));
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
  list.scrollTop=0;
  list.hidden=false;
  input.setAttribute('aria-expanded','true');
 }
 function open(){if(input.value===label()){input.select();show('');}else show(input.value);}
 input.addEventListener('focus',open);
 input.addEventListener('click',()=>{if(list.hidden)open();});
 input.addEventListener('input',()=>{
  if(!input.value){
   select.value='';
   select.dispatchEvent(new Event('change',{bubbles:true}));
  }
  input.setCustomValidity(input.value&&input.value!==label()?'Selecciona una ciudad de la lista.':'');
  show(input.value);
 });
 input.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!list.hidden){e.preventDefault();sync();return;}
  if(e.key==='Enter'&&!list.hidden){
   e.preventDefault();
   choose(index>=0?matches[index]:matches.length===1?matches[0]:null);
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
 for(const select of document.querySelectorAll('select')){
  if(!select.disabled&&!select.multiple&&['city','delivery_city','new-city'].includes(select.name)){
   cityPicker(select);
   continue;
  }
  if(select.disabled || (select.id==='id_customer' && document.getElementById('customer-search')) || select.options.length<9)continue;
  const input=document.createElement('input');
  input.type='search';input.className='search-select';input.placeholder='Buscar opción…';input.setAttribute('aria-label','Buscar opciones');
  select.before(input);
  input.addEventListener('input',()=>{
   const q=input.value.toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g,'');
   for(const option of select.options){
    const match=option.text.toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g,'').includes(q);
    option.hidden=Boolean(option.value)&&!match&&!option.selected;
   }
  });
 }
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
