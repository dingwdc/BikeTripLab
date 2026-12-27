<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowRight, ArrowUpRight} from '@lucide/vue'
import {nf,pct,colors,dist,duration,type Filters,type Report} from './types'
import Chart from './Chart.vue'
const {r}=defineProps<{r:Report}>()
defineEmits<{trips:[Partial<Filters>]}>()
const source=ref<'balanced'|'context'>('balanced')
const patterns=computed(()=>source.value==='balanced'?r.overview.patterns:r.overview.original_patterns)
const selected=ref(patterns.value[0].id)
const item=computed(()=>patterns.value.find(c=>c.id===selected.value)!)
const total=r.quality.splits.test.count
const daypart=computed(()=>({
 grid:{left:6,right:12,top:15,bottom:8,containLabel:true},
 xAxis:{type:'category',data:item.value.hours.map((_,i)=>i+':00')},
 yAxis:{type:'value',minInterval:1},tooltip:{trigger:'axis'},
 series:[{type:'bar',name:'出发量',data:item.value.hours,barMaxWidth:32,itemStyle:{color:colors[patterns.value.findIndex(c=>c.id===selected.value)],borderRadius:[5,5,0,0]}}]
}))
</script>
<template>
<section class="card panel">
 <div class="panel-title wrap-gap"><div><h2>各模式的入选情况</h2><p>按行程特征聚类。模式名称概括统计特征，不能推断个人出行目的。</p></div>
 <div class="tabs"><button :class="{active:source==='balanced'}" @click="source='balanced'">分组配额</button><button :class="{active:source==='context'}" @click="source='context'">分层模型</button></div></div>
 <div class="table-wrap">
 <table>
 <thead><tr><th>行为模式</th><th>行程数</th><th>测试集占比</th><th>时长中位数</th><th>里程中位数</th><th>候选数</th><th>每千单候选</th><th></th></tr></thead>
 <tbody>
 <tr v-for="(p,i) in patterns" :key="p.id" tabindex="0" class="click-row" :class="{selected:selected===p.id}" @click="selected=p.id" @keydown.enter="selected=p.id">
  <td><span class="flexline"><i class="spot" :style="{background:colors[i]}"></i><strong>{{p.name}}</strong></span></td><td>{{nf(p.n)}}</td>
  <td><div class="bar-inline"><div class="meter"><i :style="{width:p.n/total*100+'%',background:colors[i]}"></i></div>{{pct(p.n/total)}}</div></td>
  <td>{{duration(p.seconds)}}</td><td>{{dist(p.meters)}}</td><td>{{nf(p.picks)}}</td><td>{{nf(p.per1000,2)}}</td>
  <td><button class="text-btn" @click.stop="$emit('trips',{cluster:p.id,method:source,only:false})">行程<ArrowUpRight :size="14"/></button></td>
 </tr></tbody></table>
 </div>
</section>
<div class="two">
 <section class="card panel"><div class="panel-title"><h2>{{item.name}} · 出发时刻</h2><span>当地时间</span></div>
 <Chart :option="daypart" class="medium-plot" label="模式内每小时出发量" @select="h=>$emit('trips',{hour:h,cluster:selected,only:false,method:source})"/></section>
 <section class="card panel"><div class="panel-title"><h2>模式特征</h2><button class="text-btn" @click="$emit('trips',{cluster:selected,method:source})">查看候选<ArrowRight :size="14"/></button></div>
 <dl class="facts"><div><dt>出发峰值</dt><dd>{{item.peak}}:00 – {{item.peak+1}}:00</dd></div>
 <div><dt>周末出发占比</dt><dd>{{pct(item.weekend)}}</dd></div><div><dt>同站借还占比</dt><dd>{{pct(item.same)}}</dd></div>
 <div><dt>估算均速中位数</dt><dd>{{nf(item.speed,2)}} km/h</dd></div><div><dt>入选比例</dt><dd>{{pct(item.picks/item.n,2)}}</dd></div></dl></section>
</div>
</template>
