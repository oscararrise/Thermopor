(() => {
const form=document.querySelector('#order-form');
if(!form)return;
const total=document.querySelector('#id_lines-TOTAL_FORMS'), list=document.querySelector('#line-list');
const customer=document.querySelector('#id_customer'), addresses=document.querySelector('#delivery-options');
const money=new Intl.NumberFormat('es-CO',{style:'currency',currency:'COP',minimumFractionDigits:2,maximumFractionDigits:2,useGrouping:'always'});
let choices=[];
const search=document.querySelector('#customer-search');
if(search && !customer.disabled){
 const group=document.querySelector('#customer-search-group'), status=document.querySelector('#customer-search-status');
 const results=document.querySelector('#customer-results');
 const normalize=value=>String(value).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[\s.-]+/g,'');
 const blank=customer.options[0];
 let options=Array.from(customer.options).filter(o=>o.value), matches=[], cursor=-1, requestId=0;
 const selected=()=>customer.value ? customer.selectedOptions[0].textContent : '';
 group.hidden=false;
 customer.hidden=true;
 customer.required=false;
 search.required=true;
 search.value=selected();
 function close(){
   hidePicker(results);
   search.setAttribute('aria-expanded','false');
   search.removeAttribute('aria-activedescendant');
   cursor=-1;
 }
 function filterCustomers(){
   const query=normalize(search.value===selected()?'':search.value), current=customer.value;
   matches=options.filter(o=>normalize(o.textContent).includes(query));
   const visible=matches.filter(o=>!o.disabled);
   const chosen=options.find(o=>o.value===current&&!o.disabled);
   if(chosen&&!visible.includes(chosen))visible.push(chosen);
   customer.replaceChildren(blank,...visible);
   customer.value=chosen?current:'';
   cursor=-1;
   search.removeAttribute('aria-activedescendant');
   const fragment=document.createDocumentFragment();
   matches.forEach((option,i)=>{
     const entry=document.createElement('div');
     entry.id='customer-result-'+i;
     entry.setAttribute('role','option');
     entry.setAttribute('aria-disabled',String(option.disabled));
     entry.textContent=option.textContent+(option.disabled?' · Inactivo':'');
     entry.addEventListener('mousedown',event=>event.preventDefault());
     entry.addEventListener('click',()=>choose(option));
     fragment.append(entry);
   });
   results.replaceChildren(fragment);
   if(matches.length)showPicker(search,results);
   else hidePicker(results);
   search.setAttribute('aria-expanded',String(!results.hidden));
   status.textContent=matches.length?matches.length+' coincidencia(s). Selecciona un cliente.':'Sin coincidencias.';
 }
 function choose(option){
   if(!option||option.disabled)return;
   customer.replaceChildren(blank,...options.filter(o=>!o.disabled));
   customer.value=option.value;
   search.value=selected();
   search.setCustomValidity('');
   close();
   status.textContent='';
   customer.dispatchEvent(new Event('change',{bubbles:true}));
 }
 async function refresh(){
   const id=++requestId;
   try{
     const response=await fetch(group.dataset.url,{cache:'no-store'});
     if(!response.ok)throw Error();
     const data=await response.json();
     if(id!==requestId)return;
     options=data.customers.map(([pk,label,active])=>{
       const o=new Option(label,String(pk));o.disabled=!active;return o;
     });
     if(document.activeElement===search&&!results.hidden)filterCustomers();
     else if(document.activeElement===search&&!matches.length)filterCustomers();
   }catch{status.textContent='No se pudo actualizar la lista de clientes.';}
 }
 search.addEventListener('focus',()=>{search.select();filterCustomers();refresh();});
 search.addEventListener('click',()=>{if(results.hidden){search.select();filterCustomers();refresh();}});
 search.addEventListener('input',()=>{
   search.setCustomValidity('Selecciona un cliente de la lista.');
   filterCustomers();
 });
 search.addEventListener('keydown',event=>{
   if(event.key==='Escape'){
     event.preventDefault();search.value=selected();search.setCustomValidity('');status.textContent='';close();return;
   }
   if(event.key==='Enter'){
     event.preventDefault();
     const enabled=matches.filter(o=>!o.disabled);
     if(event.repeat||event.isComposing)return;
     if(!results.hidden)choose(cursor>=0?matches[cursor]:enabled.length===1?enabled[0]:null);
     if(customer.value&&search.value===selected()&&search.validity.valid){
       close();
       advanceField(search);
     }
     return;
   }
   if(!['ArrowDown','ArrowUp'].includes(event.key))return;
   event.preventDefault();
   if(results.hidden)filterCustomers();
   const step=event.key==='ArrowDown'?1:-1;
   let i=cursor<0&&step<0?matches.length:cursor;
   for(let n=0;n<matches.length;n++){
     i=(i+step+matches.length)%matches.length;
     if(matches[i].disabled)continue;
     if(cursor>=0)results.children[cursor].setAttribute('aria-selected','false');
     cursor=i;
     const row=results.children[i];
     row.setAttribute('aria-selected','true');
     search.setAttribute('aria-activedescendant',row.id);
     row.scrollIntoView({block:'nearest'});break;
   }
 });
 document.addEventListener('click',event=>{if(!group.contains(event.target))close();});
 document.addEventListener('focusin',event=>{if(!group.contains(event.target))close();});
 form.addEventListener('submit',event=>{
   if(!customer.value||search.value!==selected()){
     event.preventDefault();search.setCustomValidity('Selecciona un cliente de la lista.');search.reportValidity();
   }
 });
 const dialog=document.querySelector('#customer-dialog');
 if(dialog){
   const create=dialog.querySelector('form'), errors=dialog.querySelector('#customer-errors');
   document.querySelector('#open-customer').onclick=()=>{close();dialog.showModal();};
   document.querySelector('#cancel-customer').onclick=()=>dialog.close();
   create.addEventListener('submit',async event=>{
     event.preventDefault();
     const save=create.querySelector('[type=submit]');
     save.disabled=true;errors.textContent='';
     try{
       const response=await fetch(create.action,{method:'POST',body:new FormData(create)});
       const data=await response.json();
       if(!response.ok){errors.textContent=data.errors.flat().join(' ');return;}
       requestId++;
       const option=new Option(data.label,String(data.id));
       options=options.filter(o=>o.value!==option.value);
       options.push(option);choose(option);
       status.textContent='Cliente guardado y seleccionado.';
       create.reset();dialog.close();
     }catch{errors.textContent='No se pudo confirmar el registro. Busca el NIT antes de volver a guardar.';}
     finally{save.disabled=false;}
   });
 }
}
function fields(data){
 for(const [field,key] of Object.entries({delivery_address:'address',delivery_city:'city',phone:'phone',contact:'contact',seller:'seller'})){
  if(data[key]===undefined)continue;
  const input=document.getElementById('id_'+field);
  input.value=data[key]??'';
  if(field==='delivery_city'||field==='seller')input.dispatchEvent(new Event('change',{bubbles:true}));
  const notice=document.getElementById(field+'-notice');
  if(notice){
   notice.hidden=Boolean(input.value);
  }
 }
}
for(const field of ['delivery_city','seller']){
 const input=document.getElementById('id_'+field);
 input.addEventListener('change',()=>{
  if(input.value)document.getElementById(field+'-notice').hidden=true;
 });
}
function calc(){
 let subtotal=0,vat=0;
 for(const line of list.querySelectorAll('.line')){
  const lineTotal=line.querySelector('.line-total');
  if(line.querySelector('[name$="-DELETE"]').checked){if(lineTotal)lineTotal.value='—';continue;}
  const price=Number(line.querySelector('[name$="-unit_price"]').value||0), qty=Number(line.querySelector('[name$="-quantity"]').value||0);
  const v=Math.round(price*qty*100)/100;
  if(lineTotal)lineTotal.value=money.format(v);
  subtotal+=v;
  if(document.querySelector('#id_includes_vat').checked)vat+=Math.round(v*Number(line.dataset.rate||0))/100;
 }
 document.querySelector('#preview-subtotal').value=money.format(subtotal);
 document.querySelector('#preview-vat').value=money.format(vat);
 document.querySelector('#preview-total').value=money.format(subtotal+vat);
}
async function loadCustomer(fill){
 if(!customer.value)return;
 const id=customer.value;
 try{
  const response=await fetch('/datos/cliente/'+encodeURIComponent(id)+'/');
  if(!response.ok||customer.value!==id)return;
  const data=await response.json();
  document.querySelector('#customer-nit').value=data.identification;
  choices=data.addresses||[];
  addresses.replaceChildren(new Option('Dirección personalizada',''),...choices.map(x=>new Option(x.address,String(x.id))));
  if(fill)fields(data);
 }catch(e){console.warn('No se pudo cargar cliente.');}
}
async function loadPrice(line,fill){
 const product=line.querySelector('[name$="-product"]'), input=line.querySelector('[name$="-unit_price"]');
 if(!product.value||!customer.value){delete line.dataset.rate;calc();return;}
 const client=customer.value,p=product.value;
 const params=new URLSearchParams({customer:client,product:p});
 if(form.dataset.order)params.set('order',form.dataset.order);
 try{
  const response=await fetch('/datos/precio/?'+params);
  if(!response.ok||product.value!==p||customer.value!==client)return;
  const data=await response.json();
  line.dataset.rate=data.vat_rate;
  if(fill)input.value=data.price;
 }catch(e){console.warn('No se pudo sugerir precio.');}
 calc();
}
document.querySelector('#add-line').addEventListener('click',()=>{
 const n=Number(total.value);if(n>=100)return;
 list.insertAdjacentHTML('beforeend',document.querySelector('#empty-line').innerHTML.replaceAll('__prefix__',String(n)));
 total.value=n+1;
 queueMicrotask(()=>document.getElementById('id_lines-'+n+'-product-search')?.focus());
 calc();
});
customer.addEventListener('change',()=>{loadCustomer(true);for(const line of list.querySelectorAll('.line'))loadPrice(line,true);});
addresses.addEventListener('change',()=>{const value=choices.find(x=>String(x.id)===addresses.value);if(value)fields({address:value.address,city:value.city_id,phone:value.phone,contact:value.contact});});
list.addEventListener('change',e=>{if(e.target.name&&e.target.name.endsWith('-product'))loadPrice(e.target.closest('.line'),true);else calc();});
list.addEventListener('input',calc);
document.querySelector('#id_includes_vat').addEventListener('change',calc);
loadCustomer(false);
for(const line of list.querySelectorAll('.line'))loadPrice(line,false);
calc();
})();