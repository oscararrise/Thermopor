document.addEventListener('DOMContentLoaded',()=>{
 for(const a of document.querySelectorAll('nav a')){
  if(a.pathname===location.pathname && a.search===location.search)a.classList.add('active');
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