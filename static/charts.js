document.addEventListener('DOMContentLoaded',()=>{
 if(!window.Chart)return;
 for(const panel of document.querySelectorAll('[data-chart]')){
  const canvas=panel.querySelector('canvas'); if(!canvas)continue;
  try{
   const payload=panel.querySelectorAll('script[type="application/json"]');
   const labels=JSON.parse(payload[0].textContent);
   const series=JSON.parse(payload[2].textContent);
   const colors=['#155ba3','#16836d','#d27b16','#7652a3','#0891b2','#be4563','#6c8c42'];
   const circular=['pie','doughnut','polarArea'].includes(panel.dataset.type);
   const currency=panel.dataset.currency==='true';
   const datasets=series.map((item,index)=>({
    data:item.values,
    label:item.label,
    backgroundColor:circular?item.values.map((_,colorIndex)=>colors[colorIndex%colors.length]):colors[index%colors.length],
    borderColor:circular?'#fff':colors[index%colors.length],
    borderWidth:circular?2:1,
    borderRadius:panel.dataset.type==='bar'?5:0,
    tension:.25,
    fill:false
   }));
   const currencyLabel=value=>`$ ${new Intl.NumberFormat('es-CO',{useGrouping:"always",minimumFractionDigits:2,maximumFractionDigits:2}).format(value)}`;
   new Chart(canvas,{
    type:panel.dataset.type,
    data:{labels,datasets},
    options:{
     responsive:true,
     maintainAspectRatio:false,
     indexAxis:panel.dataset.axis||'x',
     cutout:panel.dataset.type==='doughnut'?'62%':undefined,
     plugins:{
      legend:{display:circular||series.length>1,position:'bottom',labels:{boxWidth:10,padding:12}},
      tooltip:{callbacks:{label:context=>{
       const value=circular?context.parsed:context.parsed?.[panel.dataset.axis==='y'?'x':'y']??context.parsed;
       if(circular){
        const total=context.dataset.data.reduce((sum,item)=>sum+Number(item||0),0);
        const share=total?` (${new Intl.NumberFormat('es-CO',{maximumFractionDigits:1}).format(value*100/total)}%)`:'';
        return `${context.label}: ${currency?currencyLabel(value):new Intl.NumberFormat('es-CO',{useGrouping:'always'}).format(value)}${share}`;
       }
       return `${context.dataset.label}: ${currency?currencyLabel(value):new Intl.NumberFormat('es-CO',{useGrouping:'always'}).format(value)}`;
      }}}
     },
     scales:circular?{}:{
      [panel.dataset.axis==='y'?'x':'y']:{beginAtZero:true,grid:{color:'#e2e8f0'},ticks:{callback:value=>currency?currencyLabel(value):new Intl.NumberFormat('es-CO',{useGrouping:'always'}).format(value)}},
      [panel.dataset.axis==='y'?'y':'x']:{grid:{display:false}}
     }
    }
   });
   panel.classList.add('chart-ready');
  }catch(error){console.warn('Gráfico no disponible; se conservan los datos tabulares.',error);}
 }
});