<script setup lang="ts">
import { Clock3, Route, Gauge, TimerReset } from '@lucide/vue'
import { nf,dist,duration, type Evidence } from './types'
defineProps<{row:Evidence;label:string}>()
</script>
<template>
 <div class="station-pair">
  <div v-for="(title,i) in [row.origin,row.destination]" :key="i" class="station-row">
   <i></i><div><small>{{i?'还车':'借车'}} · {{i?row.b:row.a}}</small><b>{{title}}</b><p>{{(i?row.end:row.start).slice(0,19)}}</p></div>
  </div>
 </div>
 <div class="numbers">
  <div><small><Clock3/>记录时长</small><b>{{duration(row.seconds)}}</b></div>
  <div><small><Route/>骑行里程</small><b>{{dist(row.meters)}}</b></div>
  <div><small><Gauge/>估算均速</small><b>{{nf(row.speed,2)}} km/h</b></div>
  <div><small><TimerReset/>时间戳时长减记录时长</small><b>{{row.delta==null?'未提供':(row.delta>0?'+':'')+nf(row.delta,1)+' 秒'}}</b></div>
 </div>
 <div class="ref-box">
  <div class="panel-title"><h3>历史参照</h3><span class="tag green">{{label}}</span></div>
  <template v-if="row.n&&row.median">
   <p>同类样本 {{nf(row.n)}} 条，时长中位数为 {{duration(row.median)}}。</p>
   <div class="ref-bars">
    <div v-for="(item,i) in [row.seconds,row.median]" :key="i"><span>{{i?'历史中位':'当前行程'}}</span>
     <i><em :style="{width:Math.max(1,item/Math.max(row.seconds,row.median)*100)+'%'}"></em></i><b>{{nf(item,0)}} 秒</b>
    </div>
   </div>
   <p>中间 80% 的参照行程耗时 {{duration(row.lower)}} 至 {{duration(row.upper)}}。</p>
  </template>
  <p v-else>未找到达到最小样本数的历史分组。该行程使用基础模型分数。</p>
 </div>
</template>
