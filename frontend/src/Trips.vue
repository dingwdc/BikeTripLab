<script setup lang="ts">
import { ref, reactive, computed, watch } from 'vue'
import { Search, Download, ChevronLeft, ChevronRight, RotateCcw, X } from '@lucide/vue'
import { api, nf, params, methodNames, weekdays,type Filters, type Report, type Trip } from './types'
import TripTable from './TripTable.vue'
const props=defineProps<{initial:Partial<Filters>;r:Report;id:string}>()
const emit=defineEmits<{detail:[Trip];filters:[Filters]}>()
const blank:Filters={only:true,method:'balanced',page:1,size:12,q:'',date:'',cluster:undefined,reason:'',level:undefined,
  hour:undefined,weekday:undefined,origin:'',destination:'',same:undefined}
const f=reactive<Filters>({...blank,...props.initial})
const rows=ref<Trip[]>([]),total=ref(0),busy=ref(false),error=ref('')
const pages=computed(()=>Math.max(1,Math.ceil(total.value/f.size)))
const days=props.r.audit.days
const desc=computed(()=>f.method==='balanced'?'每日按同站、异站行程的实际占比分配复核名额，组内按分层模型分数排序。':'同一还车日内按所选方法从高到低排序，跨日先比较日内名次。')
const query=computed(()=>params(f))
watch(()=>[f.q,f.date,f.cluster,f.level,f.only,f.method,f.same,f.hour,f.weekday,f.size,f.origin,f.destination,f.reason],()=>{f.page=1})
watch(query,(q,_,onCleanup)=>{
 // Never label a previous page with the new method or leave its rows actionable.
 busy.value=true;error.value='';rows.value=[];total.value=0
 emit('filters',{...f})
 let stale=false
 const timer=window.setTimeout(async()=>{
  try{
   const result=await api<{items:Trip[];total:number}>('/runs/'+props.id+'/trips?'+q)
   if(!stale){rows.value=result.items;total.value=result.total}
  }catch(e){if(!stale)error.value=String(e)}
  finally{if(!stale)busy.value=false}
 },160)
 onCleanup(()=>{stale=true;clearTimeout(timer)})
},{immediate:true})
function reset(){Object.assign(f,blank)}
</script>
<template>
<section class="card panel">
 <div class="panel-title wrap-gap">
  <div class="tabs large"><button :class="{active:f.only}" @click="f.only=true">候选名单</button><button :class="{active:!f.only}" @click="f.only=false">全部测试行程</button></div>
  <button v-if="busy||error" class="btn" disabled><Download :size="16"/>导出筛选结果</button>
  <a v-else class="btn" :href="'/api/runs/'+id+'/trips.csv?'+query"><Download :size="16"/>导出筛选结果</a>
 </div>
 <div class="filters">
  <label class="search"><Search :size="16"/><input v-model="f.q" type="search" maxlength="120" placeholder="按站名或编号搜索" aria-label="搜索站点"></label>
  <select v-model="f.method" aria-label="排序方法"><option v-for="(v,k) in methodNames" :key="k" :value="k">{{v}}</option></select>
  <select v-model="f.date" aria-label="还车日"><option value="">全部还车日</option><option v-for="d in days" :key="d" :value="d">{{d}}</option></select>
  <select v-model="f.cluster" aria-label="行为模式"><option :value="undefined">全部模式</option><option v-for="p in r.overview.patterns" :key="p.id" :value="p.id">{{p.name}}</option></select>
  <select v-model="f.same" aria-label="借还关系"><option :value="undefined">全部站型</option><option :value="true">同站借还</option><option :value="false">异站借还</option></select>
  <select v-model="f.level" aria-label="参照类型"><option :value="undefined">全部参照</option><option v-for="g in r.overview.levels" :key="g.level" :value="g.level">{{g.title}}</option></select>
  <button class="text-btn" @click="reset"><RotateCcw :size="14"/>重置</button>
 </div>
 <div class="flexline" v-if="f.hour!=null||f.origin||f.reason">
  <button class="tag green" v-if="f.hour!=null" @click="f.weekday=undefined;f.hour=undefined">{{f.weekday==null?'':weekdays[f.weekday]}} {{f.hour}} 时出发 <X :size="14"/></button>
  <button class="tag green" v-if="f.origin" @click="f.origin='';f.destination=''">{{f.origin}} → {{f.destination}} <X :size="14"/></button>
  <button class="tag green" v-if="f.reason" @click="f.reason=''">{{f.reason}} <X :size="14"/></button>
 </div>
 <p class="body-hint">{{desc}} 点击任意记录查看证据。</p>
 <p v-if="error" class="warning">{{error}}</p>
 <div class="empty" v-if="busy" role="status">正在查询行程…</div>
 <TripTable v-else-if="rows.length" :rows="rows" :method="f.method" @detail="$emit('detail',$event)"/>
 <div class="empty" v-else-if="!error"><h3>没有匹配的行程</h3><button class="text-btn" @click="reset">清除筛选条件</button></div>
 <div v-if="!busy&&!error" class="pager"><span>共 {{nf(total)}} 条</span><select v-model="f.size" aria-label="每页条数"><option v-for="n in [12,25,50]" :key="n" :value="n">{{n}} 条 / 页</option></select>
  <div class="flexline"><button aria-label="上一页" class="icon-btn" :disabled="f.page<=1" @click="f.page--"><ChevronLeft/></button>
  <input v-model.lazy.number="f.page" aria-label="页码" type="number" min="1" :max="pages" @change="f.page=Math.max(1,Math.min(pages,Math.round(f.page||1)))"><span> / {{nf(pages)}}</span>
  <button aria-label="下一页" class="icon-btn" :disabled="f.page>=pages" @click="f.page++"><ChevronRight/></button></div>
 </div>
</section>
</template>
