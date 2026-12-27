<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowRight, ArrowUpRight, Minus, Plus} from '@lucide/vue'
import {dist,nf,pct,type SpatialReport,type Filters} from './types'
const {report,total}=defineProps<{report:SpatialReport;total:number}>()
defineEmits<{trips:[Partial<Filters>]}>()
const current=ref(0)
const zoomed=ref(false)
const pair=computed(()=>report.links[current.value])
// Equirectangular local projection. The plot uses kilometres in both axes.
const nodes=report.nodes.map(([id,name,lon,lat,uses])=>({
  id,name,x:(lon-24.94)*111.195*Math.cos(60.21*Math.PI/180),y:(60.21-lat)*111.195,uses,
}))
const byId=new Map(nodes.map(s=>[s.id,s]))
const a=computed(()=>byId.get(pair.value[0])!)
const b=computed(()=>byId.get(pair.value[1])!)
const view=computed(()=>{
  const x=zoomed.value?(a.value.x+b.value.x)/2:0
  const y=zoomed.value?(a.value.y+b.value.y)/2:0
  const scale=zoomed.value?Math.min(160,300/Math.max(.2,Math.abs(a.value.y-b.value.y)),580/Math.max(.2,Math.abs(a.value.x-b.value.x))):23
  return {x,y,scale}
})
function xy(node:typeof nodes[number]){
  return [345+(node.x-view.value.x)*view.value.scale,195+(node.y-view.value.y)*view.value.scale]
}
const maxUses=Math.max(...report.nodes.map(s=>s[4]))
const points=computed(()=>nodes.map(n=>{
 const [x,y]=xy(n)
 return {...n,x,y,r:1.5+3.8*Math.sqrt(n.uses/maxUses)}
}))
const curve=computed(()=>{
 const [x1,y1]=xy(a.value),[x2,y2]=xy(b.value)
 const dx=x2-x1,dy=y2-y1
 return 'M'+x1+','+y1+' Q'+((x1+x2)/2-dy*.2)+','+((y1+y2)/2+dx*.2)+' '+x2+','+y2
})
const unit=computed(()=>view.value.scale>=80?.5:view.value.scale>=40?1:2)
const focus=computed(()=>[a.value,b.value].map((p,i)=>{
 const [x,y]=xy(p)
 return {...p,x,y,color:i?'#d47b25':'#08795f',dy:i?27:-15}
}))
const selected=computed(()=>report.counts.find(r=>r.method==='balanced'))
</script>
<template>
 <section class="card panel geo">
  <div class="panel-title wrap-gap">
   <div><h2>站点分布与高频流向</h2><p>两端站号与站名均匹配的行程占 {{pct(report.matched/total,2)}}，图中包含 {{nf(nodes.length)}} 个站点。</p></div>
   <button class="btn" @click="zoomed=!zoomed"><component :is="zoomed?Minus:Plus" :size="15"/>{{zoomed?'查看全域':'放大站点对'}}</button>
  </div>
  <div class="geo-wrap">
   <div class="plot">
    <svg viewBox="0 0 690 390" role="img" :aria-label="a.name+' 至 '+b.name+' 的站点示意图'">
     <defs><pattern id="station-grid" width="38" height="38" patternUnits="userSpaceOnUse"><path d="M0 38V0H38" fill="none" stroke="var(--edge)" stroke-width="1"/></pattern></defs>
     <rect width="690" height="390" fill="url(#station-grid)"/>
     <g fill="var(--brand)" fill-opacity=".42"><circle v-for="n in points" :key="n.id" :cx="n.x" :cy="n.y" :r="n.r">
      <title>{{n.id}} · {{n.name}} · {{nf(n.uses)}} 次借还</title></circle></g>
     <path :d="curve" fill="none" stroke="var(--card)" stroke-width="5"/>
     <path :d="curve" fill="none" stroke="var(--brand)" stroke-width="2.6"/>
     <g v-for="(s,i) in focus" :key="s.id" :transform="'translate('+s.x+' '+s.y+')'">
      <circle r="8" :fill="s.color" stroke="var(--card)" stroke-width="2"/>
      <text :y="s.dy" :fill="s.color" stroke="var(--card)" stroke-width="4" paint-order="stroke" :text-anchor="s.x<85?'start':s.x>600?'end':'middle'" font-size="16" font-weight="700">{{i?'还':'借'}} {{s.id}}</text>
     </g>
     <g fill="var(--body)" font-size="13" text-anchor="middle"><text x="659" y="26">N</text><path d="M659 32l-7 19 7-5 7 5z"/>
      <path :d="'M22 354v6h'+unit*view.scale+'v-6'" stroke="var(--body)" fill="none" stroke-width="2"/>
      <text :x="22+unit*view.scale/2" y="378">{{unit}} km</text></g>
    </svg>
    <span>圆点大小代表借还总次数</span>
   </div>
   <div class="geo-side">
    <label class="field">按匹配行程量排序 · 前 {{report.links.length}} 对
     <select v-model="current" aria-label="地图站点对">
      <option v-for="([from,to,n],i) in report.links" :key="i" :value="i">{{i+1}}　{{from}} → {{to}}　{{nf(n)}} 条</option>
     </select>
    </label>
    <div class="ends"><strong>{{a.name}}</strong><ArrowRight :size="16"/><strong>{{b.name}}</strong></div>
    <dl class="facts tight"><div><dt>匹配行程</dt><dd>{{nf(pair[2])}} 条</dd></div>
     <div><dt>其中配额候选</dt><dd>{{nf(pair[3])}} 条</dd></div><div><dt>站间球面距离</dt><dd>{{dist(pair[4])}}</dd></div></dl>
    <button class="btn wide" @click="$emit('trips',{origin:a.id,destination:b.id,only:false})">查看此站点对全部行程<ArrowUpRight :size="15"/></button>
   </div>
  </div>
  <p class="body-hint">站点资料来自 HSL，条目更新于 {{report.source.item_modified}}。连线只表示借还方向。位置可能变更，无法据此还原骑行轨迹。</p>
  <details class="geo-check" v-if="selected">
   <summary>展开跨来源里程核对</summary>
   <p class="body-hint">仅比较异站且两端可匹配的行程。记录里程低于站间球面距离的 80% 且差额大于 200 米时标记。该检查未参与建模，站点迁移和设备误差都可能造成差异。</p>
   <div class="table-wrap"><table><thead><tr><th>范围</th><th>可核对行程</th><th>差额超过门槛</th><th>占可核对行程</th></tr></thead><tbody>
    <tr v-for="item in [report.counts[0],selected]" :key="item.method"><td>{{item.method==='all'?'全体测试':'配额候选'}}</td><td>{{nf(item.eligible)}}</td><td>{{nf(item.gap_200)}}</td><td>{{item.eligible?pct(item.gap_200/item.eligible,2):'—'}}</td></tr>
   </tbody></table></div>
  </details>
 </section>
</template>
<style scoped>
.geo-wrap{display:grid;grid-template-columns:minmax(0,2.25fr) minmax(245px,1fr);gap:24px;align-items:center;margin-top:18px}
.plot{background:var(--soft);position:relative;border:1px solid var(--line);border-radius:12px;overflow:hidden}
.plot svg{display:block;width:100%}.plot span{position:absolute;right:10px;bottom:8px;color:var(--muted);font-size:11px}
.ends{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:20px 0 10px;overflow-wrap:anywhere}
.ends strong{color:var(--brand);font-size:15px}.ends strong:last-child{color:var(--orange);text-align:right}.ends svg{flex:none}
.geo-check{margin-top:10px}.geo-check summary{color:var(--brand);cursor:pointer;font-size:13px;font-weight:600}
.geo-side .btn{margin-top:13px}.geo .body-hint{margin:13px 0 0}
@media(max-width:950px){.geo-wrap{grid-template-columns:1fr;gap:12px}.plot span{font-size:9px;bottom:4px}.geo-side{min-width:0}}
</style>
