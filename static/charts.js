document.addEventListener('DOMContentLoaded',()=>{
 if(!window.Chart)return;
 for(const panel of document.querySelectorAll('[data-chart]')){
  const canvas=panel.querySelector('canvas'); if(!canvas)continue;
  try{
   const labels=JSON.parse(panel.querySelectorAll('script[type="application/json"]')[0].textContent), data=JSON.parse(panel.querySelectorAll('script[type="application/json"]')[1].textContent);
   new Chart(canvas,{type:panel.dataset.type,data:{labels,datasets:[{data,label:'Valor',backgroundColor:'#155ba3',borderColor:'#155ba3',borderWidth:2,borderRadius:5,tension:.2}]},options:{responsive:true,maintainAspectRatio:true,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,grid:{color:'#e2e8f0'}},x:{grid:{display:false}}}}});
   panel.classList.add('chart-ready');
  }catch(error){console.warn('Gráfico no disponible; se conservan los datos tabulares.',error);}
 }
});