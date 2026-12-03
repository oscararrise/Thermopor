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
