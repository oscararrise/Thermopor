document.addEventListener('DOMContentLoaded',()=>{
 for(const a of document.querySelectorAll('nav a')){
  if(a.pathname===location.pathname && (a.search===location.search || (!a.search && !new URLSearchParams(location.search).has('state')))){
     a.classList.add('active');a.setAttribute('aria-current','page');a.closest('.module')?.classList.add('active-group');
    }
 }
 for(const select of document.querySelectorAll('select')){
  if(select.options.length<9)continue;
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
