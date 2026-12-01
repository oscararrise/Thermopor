(() => {
const form=document.querySelector('#order-form');
if(!form)return;
const total=document.querySelector('#id_lines-TOTAL_FORMS'), list=document.querySelector('#line-list');
document.querySelector('#add-line').addEventListener('click',()=>{
 const n=Number(total.value); if(n>=100)return;
 list.insertAdjacentHTML('beforeend',document.querySelector('#empty-line').innerHTML.replaceAll('__prefix__',String(n)));
 total.value=n+1;
});
const customer=document.querySelector('#id_customer');
customer.addEventListener('change',async()=>{
 if(!customer.value)return;
 const id=customer.value;
 try{
 const response=await fetch('/datos/cliente/'+encodeURIComponent(id)+'/');
 if(!response.ok||customer.value!==id)return;
 const data=await response.json();
 for(const [field,key] of Object.entries({delivery_address:'address',delivery_city:'city',phone:'phone',contact:'contact',seller:'seller'}))document.querySelector('#id_'+field).value=data[key]??'';
 }catch(e){console.warn('No fue posible cargar los datos del cliente.');}
});
list.addEventListener('change',async e=>{
 if(!e.target.name||!e.target.name.endsWith('-product')||!customer.value||!e.target.value)return;
 const product=e.target.value, client=customer.value, input=e.target.closest('.line').querySelector('[name$="-unit_price"]');
 const params=new URLSearchParams({customer:client,product});
 try{
 const r=await fetch('/datos/precio/?'+params);
 if(r.ok&&e.target.value===product&&customer.value===client)input.value=(await r.json()).price;
 }catch(e){console.warn('No se pudo sugerir precio.');}
});
})();