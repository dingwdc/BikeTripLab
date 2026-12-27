<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { Bike, CalendarDays, Flag, MapPin, ArrowRight, Gauge, Timer, ArrowUpRight, ShieldCheck } from '@lucide/vue'
import { api,nf,pct,colors,type Filters,type Page,type Report,type Trip } from './types'
import Chart from './Chart.vue'
import Spark from './Spark.vue'
import TripTable from './TripTable.vue'
const props=defineProps<{r:Report;id:string}>()
const emit=defineEmits<{trips:[Partial<Filters>];detail:[Trip];navigate:[Page]}>()
const r=props.r,o=r.overview,a=r.audit,total=r.quality.splits.test.count
const rows=ref<Trip[]>([])
const listError=ref('')
const view=ref<'day'|'hour'>('day')
const choice=computed(()=>a.metrics.find(m=>m.method==='balanced')!)
const distRate=o.same/total
const stats=[
 {title:'测试行程',num:nf(total),unit:'条',caption:a.days.length+' 天 · 日均 '+nf(total/a.days.length)+' 条',icon:Bike,c:'#07966e',spark:a.daily_total,filter:{only:false},hint:'每日还车量'},
 {title:'复核候选',num:nf(choice.value.selected),unit:'条',caption:'每日最多 '+r.options.daily+' 条',icon:Flag,c:'#e78b24',spark:o.hits[0].map((_,i)=>o.hits.reduce((s,d)=>s+d[i],0)),filter:{only:true},hint:'候选行程的出发小时分布'},
 {title:'同站借还',num:pct(distRate,2).replace('%',''),unit:'%',caption:nf(o.same)+' 条同站行程',icon:MapPin,c:'#586fde',spark:a.daily_same,filter:{same:true,only:false},hint:'每日同站比例'},
 {title:'时长中位数',num:nf(o.median_seconds/60,1),unit:'分钟',caption:'里程中位数 '+nf(o.median_meters/1000,2)+' km',icon:Timer,c:'#9b71ca',spark:a.daily_median_seconds,filter:null,hint:'每日时长中位数'}
]
const plot=computed(()=>{
 const day=view.value==='day'
 const y=day?a.daily_total:o.hours
 return {grid:{left:6,right:15,top:18,bottom:7,containLabel:true},
  tooltip:{trigger:'axis',axisPointer:{type:'line',lineStyle:{color:'#72bba7',type:'dashed'}}},
  xAxis:{type:'category',boundaryGap:!day,data:day?a.days.map(d=>d.slice(5).replace('-','/')):y.map((_,i)=>i+':00')},
  yAxis:{type:'value',minInterval:1},series:[day?{name:'还车行程',type:'line',data:y,smooth:.24,showSymbol:false,triggerLineEvent:true,
    lineStyle:{color:'#099879',width:2.8},itemStyle:{color:'#0a9b7a'},areaStyle:{color:{type:'linear',x:0,y:0,x2:0,y2:1,colorStops:[{offset:0,color:'#0ba78054'},{offset:1,color:'#0ba78003'}]}}}
  :{name:'出发行程',type:'bar',data:y,itemStyle:{color:'#10a27f',borderRadius:[4,4,0,0]},barMaxWidth:28}]}
})
const segments=computed(()=>o.patterns.map((p,i)=>({name:p.name,value:p.n,itemStyle:{color:colors[i]}})))
const donut=computed(()=>({tooltip:{trigger:'item'},series:[{type:'pie',radius:['69%','92%'],center:['50%','50%'],itemStyle:{borderRadius:3},
  data:segments.value,label:{show:false},padAngle:1.9,avoidLabelOverlap:true}]}))
const hi=Math.max(...a.daily_total)
function pickDate(i:number){if(!Number.isInteger(i))return;emit('trips',view.value==='day'?{date:a.days[i],only:false}:{hour:i,only:false})}
onMounted(async()=>{try{rows.value=(await api<{items:Trip[]}>('/runs/'+props.id+'/trips?size=5')).items}catch(e){listError.value=String(e)}})
</script>
<template>
 <div class="stats">
  <button v-for="stat in stats" :key="stat.title" class="card stat" :style="{'--tint':stat.c}" @click="stat.filter?$emit('trips',stat.filter):emit('navigate','patterns')">
   <div class="stat-top"><span class="stat-icon"><component :is="stat.icon" :size="18"/></span>{{stat.title}}<ArrowUpRight :size="14" class="go"/></div>
   <div class="stat-main">{{stat.num}}<small>{{stat.unit}}</small></div>
   <p>{{stat.caption}}</p>
   <Spark v-if="stat.spark" :values="stat.spark" :color="stat.c" :title="stat.hint"/>
  </button>
 </div>
 <div class="two overview-first">
  <section class="card panel trend">
   <div class="panel-title"><h2>骑行趋势</h2><div class="tabs">
    <button :class="{active:view==='day'}" @click="view='day'">按日</button>
    <button :class="{active:view==='hour'}" @click="view='hour'">按小时</button></div></div>
   <div class="subhead"><i class="spot mint"></i>{{view==='day'?'每日还车量':'各时段出发量'}} <span class="divider"></span>
    峰值 {{view==='day'?a.days[a.daily_total.indexOf(hi)].slice(5):o.hours.indexOf(Math.max(...o.hours))+':00'}} · {{nf(view==='day'?hi:Math.max(...o.hours))}} 条</div>
   <Chart class="trend-plot" :option="plot" label="骑行趋势，切换日和小时" @select="pickDate"/>
   <p class="trend-hint">{{view==='day'?'点击折线图查看当天还车的全部行程':'点击柱形查看该小时出发的全部行程'}}，切换到“候选名单”可查看复核候选。</p>
  </section>
  <section class="card panel modes">
    <div class="panel-title"><h2>行为模式构成</h2><button class="text-btn" @click="emit('navigate','patterns')">查看详情 <ArrowRight :size="14"/></button></div>
    <div class="donut-flex">
     <div class="donut"><Chart :option="donut" label="行为模式占比" @select="i=>$emit('trips',{cluster:o.patterns[i].id,only:false})"/><div class="donut-mid"><b>{{o.patterns.length}}</b><small>种模式</small></div></div>
     <div class="legend">
      <button v-for="(m,i) in o.patterns" :key="m.id" @click="$emit('trips',{cluster:m.id,only:false})">
        <i :style="{background:colors[i]}" class="spot"></i><span>{{m.name}}</span><strong>{{pct(m.n/total,1)}}</strong>
      </button>
     </div>
    </div>
  </section>
 </div>
 <section class="card panel recent">
  <div class="panel-title">
    <div class="hgroup"><h2>优先复核订单</h2><span class="tag green">分组配额</span></div>
    <button class="text-btn" @click="$emit('trips',{})">全部候选 <ArrowRight :size="15"/></button>
  </div>
  <TripTable v-if="rows.length" :rows="rows" method="balanced" compact @detail="$emit('detail',$event)"/>
  <p class="empty" v-else>{{listError||'正在加载候选记录…'}}</p>
 </section>
 <section class="card panel foot-panel">
  <ShieldCheck :size="22"/><div><h3>数据质量</h3><p>共读取 {{nf(r.quality.raw)}} 条记录，{{nf(r.quality.valid)}} 条通过基础检查，{{nf(r.quality.invalid)}} 条已单独列出。</p></div>
  <button class="btn" @click="emit('navigate','data')">查看清洗报告</button>
 </section>
</template>
