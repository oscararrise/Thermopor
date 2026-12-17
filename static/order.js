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
 const options=Array.from(customer.options);
 const normalize=value=>String(value).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
 let matches=[];
 function filterCustomers(){
  const query=normalize(search.value), selected=customer.value;
  matches=options.filter(option=>option.value && normalize(option.textContent).includes(query));
  customer.replaceChildren(...options.filter(option=>!option.value||option.value===selected||matches.includes(option)));
  customer.value=selected;
  status.textContent=query?(matches.length===0?'Sin coincidencias. La selección actual se conserva.':matches.length+' coincidencia(s). Selecciona un cliente.'): 'Escribe para filtrar la lista de clientes.';
 }
 group.hidden=false;
 search.addEventListener('input',filterCustomers);
 search.addEventListener('keydown',event=>{
  if(event.key==='Enter'){
   event.preventDefault();
   if(matches.length===1){
    customer.value=matches[0].value;
    customer.dispatchEvent(new Event('change',{bubbles:true}));
    customer.focus();
   }
  }
  if(event.key==='Escape'){search.value='';filterCustomers();}
 });
 customer.addEventListener('change',()=>{search.value='';filterCustomers();});
}
function fields(data){
 for(const [field,key] of Object.entries({delivery_address:'address',delivery_city:'city',phone:'phone',contact:'contact',seller:'seller'})){
  if(data[key]===undefined)continue;
  const input=document.getElementById('id_'+field);
  input.value=data[key]??'';
  const notice=document.getElementById(field+'-notice');
  if(notice){
   const searchInput=input.previousElementSibling;
   if(searchInput?.classList.contains('search-select')){
    searchInput.value='';
    searchInput.dispatchEvent(new Event('input'));
   }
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