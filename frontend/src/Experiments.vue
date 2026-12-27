<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUpRight, Info} from '@lucide/vue'
import {nf,pct,methodNames,type Method,type Report,type Filters} from './types'
import Chart from './Chart.vue'
const {r}=defineProps<{r:Report}>()
defineEmits<{trips:[Partial<Filters>]}>()
const test=ref<'methods'|'ablation'>('methods')
const t=ref(60)
const methods=['balanced','context','base','iqr','random']
const ablation=['context','no_od','no_slot','no_same','elapsed']
const table=computed(()=>(test.value==='methods'?methods:ablation).flatMap(k=>{
  const m=r.audit.metrics.find(a=>a.method===k)
  const v=r.coverage.find(a=>a.method===k)
  return m&&v?[{...m,...v}]:[]
}))
const metric=ref<'routes'|'same'|'flagged'>('routes')
const metricLabels={routes:'覆盖站点对',same:'同站借还',flagged:'时长差超限'}
const comparison=computed(()=>({
 grid:{containLabel:true,left:5,right:43,top:4,bottom:8},tooltip:{trigger:'axis',axisPointer:{type:'shadow'}},
 yAxis:{type:'category',inverse:true,data:table.value.map(m=>m.name),splitLine:{show:false}},
 xAxis:{type:'value',minInterval:1},
 series:[{type:'bar',name:metricLabels[metric.value],barMaxWidth:19,
   data:table.value.map(m=>({value:metric.value==='flagged'?m.threshold_counts[String(t.value)]??null:m[metric.value],
   itemStyle:{borderRadius:[0,5,5,0],color:m.method==='balanced'?'#079b78':m.method==='context'?'#5271d4':'#94bac0'}})),
   label:{position:'right',show:true,fontSize:11,color:'#82949c'}}]}))
</script>
<template>
 <section class="card panel">
 <div class="panel-title wrap-gap"><div><h2>同等复核名额下的比较</h2><p>每天最多 {{r.options.daily}} 条，按 {{r.audit.days.length}} 个还车日独立排序。</p></div>
  <div v-if="r.options.extended" class="tabs"><button :class="{active:test==='methods'}" @click="test='methods'">方法对比</button><button :class="{active:test==='ablation'}" @click="test='ablation'">消融与敏感性</button></div></div>
 <div class="metric-select">
  <select v-model="metric" aria-label="对比指标"><option v-for="(v,k) in metricLabels" :key="k" :value="k" :disabled="k==='flagged'&&!r.audit.clock_total">{{v}}</option></select>
  <select v-model="t" v-if="r.audit.clock_total" aria-label="时长差阈值"><option v-for="x in [30,60,300]" :key="x" :value="x">时长差超过 {{x}} 秒</option></select>
 </div>
 <Chart :option="comparison" class="compare-plot" label="同等名额下的排序对比"/>
 <div class="table-wrap"><table><thead><tr><th>方法</th><th>候选</th><th>同站占比</th><th>覆盖站点对</th><th>覆盖模式</th><th>时长差 &gt; {{t}} 秒</th><th>与分层名单交并比</th><th></th></tr></thead>
  <tbody><tr v-for="m in table" :key="m.method" :class="{selected:m.method==='balanced'}">
   <td><strong>{{m.name}}</strong></td><td>{{nf(m.selected)}}</td><td>{{pct(m.same/m.selected)}}</td><td>{{nf(m.routes)}}</td><td>{{m.clusters}}</td>
   <td>{{nf(m.threshold_counts[t])}}</td><td>{{pct(m.jaccard)}}</td>
   <td><button class="text-btn" v-if="m.method in methodNames" @click="$emit('trips',{method:m.method as Method})">名单<ArrowUpRight :size="14"/></button></td>
  </tr></tbody></table></div>
 <p class="callout"><Info :size="17"/><span v-if="r.audit.clock_total">时长差比较时间戳跨度与记录时长的绝对差值，只衡量数据一致性。按时间戳重训会直接用到该信息，因此不统计其超限数。真实复核支持率以盲评为准。</span>
  <span v-else>本批数据未提供独立记录时长，系统已根据时间戳计算时长。超限数不适用。</span></p>
 </section>
 <div class="two">
  <section class="card panel"><div class="panel-title"><div><h2>聚类验证</h2><p>验证子样本 {{nf(r.cluster_grid.sample)}} 条 · 3 个随机种子</p></div><span class="tag green">{{r.cluster_grid.k}} 个模式</span></div>
  <div class="table-wrap"><table><thead><tr><th>簇数</th><th>轮廓系数</th><th>调整兰德指数</th><th>最小簇占比</th><th>综合分</th></tr></thead>
   <tbody><tr v-for="g in r.cluster_grid.grid" :key="g.k" :class="{selected:g.k===r.cluster_grid.k}"><td>{{g.k}}</td><td>{{nf(g.silhouette,3)}}</td><td>{{nf(g.ari,3)}}</td><td>{{pct(g.smallest,2)}}</td><td>{{nf(g.merit,3)}}</td></tr></tbody></table></div>
  <p class="body-hint">综合分为轮廓系数加 0.15 倍调整兰德指数。最小簇小于 1% 时扣 0.25 分。无法区分时保留单一模式。</p>
  </section>
  <section class="card panel"><div class="panel-title"><h2>历史样本门槛</h2><span class="tag green">{{r.minimum}} 条</span></div>
   <div class="table-wrap"><table><thead><tr><th>最少样本</th><th>对数时长绝对误差</th><th>覆盖率</th></tr></thead>
    <tbody><tr v-for="g in r.minimum_grid" :key="g.minimum" :class="{selected:g.minimum===r.minimum}"><td>{{g.minimum}}</td><td>{{nf(g.mae_log,4)}}</td><td>{{pct(g.coverage,2)}}</td></tr></tbody></table></div>
   <dl class="facts tight"><div><dt>森林树数 / 随机种子</dt><dd>{{r.options.trees}} / {{r.options.seed}}</dd></div><div><dt>参照时段宽度</dt><dd>{{r.options.width}} 小时</dd></div>
    <div><dt>分析计算，不含入库</dt><dd>{{nf(r.analysis_seconds,2)}} 秒</dd></div><div><dt>scikit-learn</dt><dd>{{r.runtime.scikit_learn}}</dd></div></dl>
  </section>
 </div>
</template>
