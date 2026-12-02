document.addEventListener('DOMContentLoaded',()=>{
 if(!window.Chart)return;
 for(const panel of document.querySelectorAll('[data-chart]')){
  const canvas=panel.querySelector('canvas'); if(!canvas)continue;
  try{
   const payload=panel.querySelectorAll('script[type="application/json"]');
   const labels=JSON.parse(payload[0].textContent);
   const series=JSON.parse(payload[2].textContent);
   const colors=['#155ba3','#16836d','#d27b16','#7652a3'];
   new Chart(canvas,{type:panel.dataset.type,data:{labels,datasets:series.map((item,index)=>({data:item.values,label:item.label,backgroundColor:colors[index%colors.length],borderColor:colors[index%colors.length],borderWidth:2,borderRadius:5,tension:.2}))},options:{responsive:true,maintainAspectRatio:true,plugins:{legend:{display:series.length>1,position:'bottom'}},scales:{y:{beginAtZero:true,grid:{color:'#e2e8f0'}},x:{grid:{display:false}}}}});
   panel.classList.add('chart-ready');
  }catch(error){console.warn('Gráfico no disponible; se conservan los datos tabulares.',error);}
 }
});