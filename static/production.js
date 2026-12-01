(() => {
const button=document.getElementById('add-production');
if(!button)return;
button.addEventListener('click',()=>{
 const count=document.getElementById('id_production-TOTAL_FORMS'), n=Number(count.value);
 if(n>=100)return;
 document.getElementById('production-rows').insertAdjacentHTML('beforeend',document.getElementById('production-empty').innerHTML.replaceAll('__prefix__',String(n)));
 count.value=n+1;
});
})();