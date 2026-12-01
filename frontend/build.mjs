import {mkdirSync,copyFileSync} from 'node:fs';
mkdirSync('static/vendor',{recursive:true});
copyFileSync('node_modules/chart.js/dist/chart.umd.js','static/vendor/chart.umd.js');
copyFileSync('node_modules/htmx.org/dist/htmx.min.js','static/vendor/htmx.min.js');
for(const name of ['layout-dashboard','package','clipboard-list','truck','users','chart-no-axes-combined','menu','plus']){
 copyFileSync('node_modules/lucide-static/icons/'+name+'.svg','static/vendor/'+name+'.svg');
}
