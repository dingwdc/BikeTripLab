<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowRight,ArrowUpRight} from '@lucide/vue'
import {nf,weekdays,dist,duration,type Filters,type Report} from './types'
import Chart from './Chart.vue'
import FlowMap from './FlowMap.vue'
const props=defineProps<{r:Report}>()
const emit=defineEmits<{trips:[Partial<Filters>]}>()
const hits=ref(false)
const order=ref<'n'|'picks'|'rate'>('n')
const o=props.r.overview
const routes=computed(()=>[...o.routes].sort((a,b)=>b[order.value]-a[order.value]).slice(0,12))
const matrix=computed(()=>hits.value?o.hits:o.heat)
const heat=computed(()=>{
 const max=Math.max(...matrix.value.flat(),1)
 return {grid:{left:48,right:15,top:12,bottom:74},
   xAxis:{type:'category',data:Array.from({length:24},(_,i)=>i+'时'),axisLabel:{interval:'auto',fontSize:11}},
   yAxis:{type:'category',inverse:true,splitLine:{show:false},data:weekdays},
   visualMap:{min:0,max,orient:'horizontal',left:'center',bottom:0,calculable:true,inRange:{color:['#edf6ef','#b8e5d3','#60cbb0','#129576','#075644']}},
   tooltip:{formatter:(p:{data:number[]})=>weekdays[p.data[1]]+' '+p.data[0]+':00  '+nf(p.data[2])+' 条'},
   series:[{type:'heatmap',data:matrix.value.flatMap((day,d)=>day.map((count,h)=>[h,d,count])),
     itemStyle:{borderWidth:2,borderColor:'rgba(255,255,255,.88)',borderRadius:4},emphasis:{itemStyle:{borderColor:'#f4b967',borderWidth:3}}}]}
})
function drill(_idx:number,v:unknown){const [hour,weekday]=v as number[];emit('trips',{hour,weekday,only:hits.value})}
</script>
<template>
 <FlowMap v-if="r.spatial?.links.length" :report="r.spatial" :total="r.quality.splits.test.count" @trips="emit('trips',$event)"/>
 <section class="card panel"><div class="panel-title wrap-gap"><div><h2>一周出发热力图</h2><p>横轴为当地出发小时，点击色块查看对应行程。</p></div>
 <div class="tabs"><button :class="{active:!hits}" @click="hits=false">全部行程</button><button :class="{active:hits}" @click="hits=true">配额候选</button></div></div>
 <Chart class="heat-plot" :option="heat" label="按星期与出发小时汇总行程量" @select="drill"/>
 </section>
 <section class="card panel"><div class="panel-title wrap-gap"><div><h2>站点流向</h2><p>共 {{nf(o.stations)}} 个站点、{{nf(o.route_count)}} 个有向站点对。仅在最高频的 {{o.routes.length}} 对中排序，列出前 {{routes.length}} 对。</p></div>
  <select v-model="order" aria-label="流向排序"><option value="n">按行程量</option><option value="picks">按候选数</option><option value="rate">按每千单候选</option></select></div>
  <div class="table-wrap"><table><thead><tr><th>借车站</th><th></th><th>还车站</th><th>行程量</th><th>里程中位数</th><th>时长中位数</th><th>配额候选</th><th>每千单</th><th></th></tr></thead><tbody>
   <tr v-for="p in routes" :key="p.a+'|'+p.b" class="click-row" @click="emit('trips',{origin:p.a,destination:p.b,only:false})">
    <td>{{p.origin}} <small>{{p.a}}</small></td><td><ArrowRight :size="16"/></td><td>{{p.destination}} <small>{{p.b}}</small></td>
    <td>{{nf(p.n)}}</td><td>{{dist(p.meters)}}</td><td>{{duration(p.seconds)}}</td><td>{{nf(p.picks)}}</td><td>{{nf(p.rate,2)}}</td>
    <td><button class="text-btn">查看<ArrowUpRight :size="14"/></button></td>
   </tr></tbody></table></div>
 </section>
</template>
