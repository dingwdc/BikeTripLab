<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch, shallowRef } from 'vue'
import { LayoutDashboard, Route, GitFork, ChartNoAxesCombined, FlaskConical, ClipboardCheck, Database,
  ChevronDown, ChevronRight, PanelLeft, Sun, Moon, Download, CircleHelp, X, RefreshCw, Menu, Check, ArrowUpRight } from '@lucide/vue'
import { api, pages, sources, nf, rangeText, type Page, type Filters, type Run, type RunInfo, type Trip } from './types'
import Overview from './Overview.vue'
import Trips from './Trips.vue'
import Detail from './Detail.vue'
import Patterns from './Patterns.vue'
import Temporal from './Temporal.vue'
import Experiments from './Experiments.vue'
import DataDesk from './DataDesk.vue'
import Review from './Review.vue'

const nav=[
 {key:'overview',icon:LayoutDashboard},{key:'trips',icon:Route},{key:'patterns',icon:GitFork},
 {key:'time',icon:ChartNoAxesCombined},{key:'experiments',icon:FlaskConical},
 {key:'review',icon:ClipboardCheck},{key:'data',icon:Database}
] as const
function pageFromHash(){const h=location.hash.slice(1);return Object.hasOwn(pages,h)?h as Page:'overview'}
const page=ref<Page>(pageFromHash())
interface ViewState {page:Page;runId?:string;filters:Partial<Filters>}
const params=shallowRef<Partial<Filters>>({})
const tripView=ref(0)
const switching=ref(false)
const loading=ref(true)
const db=ref('')
const errored=ref('')
const jobs=ref<Run[]>([])
const current=shallowRef<RunInfo>()
const report=computed(()=>current.value?.report)
const ready=computed(()=>jobs.value.filter(x=>x.state==='ready'))
const running=computed(()=>jobs.value.find(x=>x.state==='running'||x.state==='queued'))
const batchMenu=ref(false)
const slim=ref(false)
const mobile=ref(false)
const help=ref(false)
const detail=ref<Trip>()
const dark=ref(document.documentElement.dataset.theme==='dark')
const pending=ref('')
const notice=ref('')
let timer:number|undefined
let toasts:number|undefined
let refreshSerial=0
let active=true
function flash(s:string){notice.value=s;clearTimeout(toasts);toasts=window.setTimeout(()=>notice.value='',3600)}
// Keep station searches and route identifiers out of the address bar.
function savedView():ViewState{
  const p=pageFromHash(), state=history.state as ViewState|null
  return state?.page===p ? state : {page:p,filters:{}}
}
function saveView(push=false){
  const state:ViewState={page:page.value,runId:current.value?.id,filters:{...params.value}}
  if(push)history.pushState(state,'','#'+page.value)
  else history.replaceState(state,'',pageFromHash()===page.value?location.href:'#'+page.value)
}
function remember(filters:Filters){
  if(page.value!=='trips'||switching.value)return
  params.value=filters
  saveView()
}
function showView(p:Page,filters:Partial<Filters>,push:boolean){
  mobile.value=false;batchMenu.value=false;detail.value=undefined;help.value=false
  page.value=p;params.value=filters
  // Remount on navigation so restored page numbers bypass the new-filter reset.
  if(p==='trips')tripView.value++
  saveView(push)
  if(push)window.scrollTo({top:0})
}
function setPage(p:Page,filters:Partial<Filters>={}){
  if(!switching.value)showView(p,filters,location.hash!=='#'+p)
}
function historyPage(){
  const view=savedView()
  const target=ready.value.find(j=>j.id===view.runId)
  if(target && target.id!==current.value?.id){
    void choose(target.id,false,view)
    return
  }
  ++refreshSerial
  switching.value=false
  showView(view.page,target?view.filters:{},false)
  if(view.runId&&!target)flash('原批次不可用，已清除该批次的筛选条件。')
}
function drill(filters:Partial<Filters>){setPage('trips',filters)}
function theme(){dark.value=!dark.value;document.documentElement.dataset.theme=dark.value?'dark':'light';localStorage.setItem('btl-theme',dark.value?'dark':'light')}
async function choose(id:string,overview=false,restore?:ViewState){
 const seq=++refreshSerial
 batchMenu.value=false;mobile.value=false;detail.value=undefined;help.value=false
 if(id===current.value?.id&&!overview&&!restore){
   switching.value=false
   saveView()
   return
 }
 switching.value=true
 try{
   const r=await api<RunInfo>('/runs/'+id)
   if(seq!==refreshSerial)return
   if(r.state!=='ready'||!r.report)throw new Error('该批次还没有可用结果。')
   const changed=current.value?.id!==id
   const target=restore?.page??(overview?'overview':page.value)
   current.value=r
   localStorage.setItem('btl-run',id)
   showView(target,restore?.filters??{},!restore&&(changed||target!==page.value))
   errored.value=''
 }catch(e){
   if(seq!==refreshSerial)return
   errored.value='批次加载失败。'+String(e)
   if(current.value)saveView()
 }finally{if(seq===refreshSerial)switching.value=false}
}
async function refresh(){
 clearTimeout(timer)
 try{
   const [server,all]=await Promise.all([api<{database:string}>('/health'),api<Run[]>('/runs')])
   db.value=server.database==='sqlite'?'SQLite':'MySQL'
   jobs.value=all
   errored.value=''
   const expected=all.find(x=>x.id===pending.value)
   if(expected?.state==='ready'){
     pending.value=''
     await choose(expected.id,true)
     if(current.value?.id===expected.id)flash('分析已完成，已切换至新的结果。')
   }else if(expected?.state==='failed'){
     pending.value=''
     flash(expected.message)
     setPage('data')
   }else if(!current.value?.report && ready.value.length && !switching.value){
     const view=savedView()
     const target=ready.value.find(j=>j.id===view.runId)
     const saved=localStorage.getItem('btl-run')
     const fallback=ready.value.find(j=>j.id===saved)??ready.value[0]
     await choose((target??fallback).id,false,target?view:{page:view.page,filters:{}})
     if(view.runId&&!target)flash('原批次不可用，已清除该批次的筛选条件。')
   }else if(!ready.value.length && !running.value) setPage('data')
 }catch(e){errored.value='未能连接本地分析服务，请确认后端已启动。'}
 finally {
   loading.value=false
   if(active && (running.value||pending.value||errored.value))timer=window.setTimeout(refresh,1400)
 }
}
async function submitted(id:string,created:boolean){
 pending.value=id
 await refresh()
 if(!created)flash('相同数据与参数已有记录，已复用该批次。')
}
function escape(e:KeyboardEvent){
 if(e.key!=='Escape')return
 detail.value=undefined;batchMenu.value=false;mobile.value=false;help.value=false
}
onMounted(()=>{refresh();window.addEventListener('keydown',escape);window.addEventListener('popstate',historyPage)})
onBeforeUnmount(()=>{active=false;clearTimeout(toasts);clearTimeout(timer);window.removeEventListener('keydown',escape);window.removeEventListener('popstate',historyPage)})
watch(page,p=>document.title=pages[p]+' · BikeTripLab',{immediate:true})
watch(()=>!!detail.value||help.value,v=>document.body.classList.toggle('locked',v))
</script>

<template>
<div class="shell" :class="{slim, mobile}">
 <div v-if="mobile" class="mobile-veil" @click="mobile=false"></div>
 <aside class="rail">
  <button class="identity" :disabled="switching" @click="setPage('overview')" aria-label="BikeTripLab 首页">
    <img src="/logo.svg" alt=""><span>BikeTrip<b>Lab</b></span>
  </button>
  <nav aria-label="工作台导航">
   <template v-for="(item,i) in nav" :key="item.key">
    <div v-if="i===0||i===4" class="nav-mark">{{i?'研究工具':'行程分析'}}</div>
    <button :title="pages[item.key]" :aria-current="page===item.key?'page':undefined" :disabled="switching||(!report&&item.key!=='data')" @click="setPage(item.key)">
     <component :is="item.icon" :size="18"/><span>{{pages[item.key]}}</span>
     <i v-if="item.key==='data'&&running" class="ping"></i>
    </button>
   </template>
  </nav>
  <footer class="rail-end">
   <button class="nav-help" @click="help=true" title="使用说明"><CircleHelp :size="18"/><span>使用说明</span></button>
   <div class="connection"><i :class="{'down':errored}"></i><span>{{errored?'服务未连接':db+' · 本地分析'}}</span></div>
  </footer>
 </aside>
 <div class="main">
  <header class="topbar">
    <button class="icon-btn mobile-menu" @click="mobile=true" aria-label="打开菜单"><Menu/></button>
    <button class="icon-btn rail-toggle" @click="slim=!slim" aria-label="切换侧栏"><PanelLeft/></button>
    <span class="breadcrumb">工作台<ChevronRight :size="14"/><strong>{{pages[page]}}</strong></span>
    <div class="top-actions">
     <div class="switcher" v-if="ready.length">
      <button class="source-toggle" @click="batchMenu=!batchMenu" :aria-expanded="batchMenu"><Database :size="15"/><span>{{switching?'正在切换批次…':current?.name || '选择数据'}}</span><ChevronDown :size="15"/></button>
      <div class="veil" v-if="batchMenu" @click="batchMenu=false"></div>
      <div class="menu" v-if="batchMenu">
       <p>选择分析批次</p>
       <button v-for="job in ready" :key="job.id" @click="choose(job.id)">
        <span><b>{{job.name}}</b><small>{{job.created.slice(0,10)}} · 每天 {{job.config.options.daily}} 条 · {{job.id.slice(0,6)}}</small></span>
        <Check v-if="job.id===current?.id" :size="16"/>
       </button>
       <button class="menu-link" :disabled="switching" @click="setPage('data')">新增数据或调整参数<ArrowUpRight :size="16"/></button>
      </div>
     </div>
     <button class="icon-btn" @click="theme" :title="dark?'浅色模式':'深色模式'" aria-label="切换主题"><Sun v-if="dark"/><Moon v-else/></button>
     <a class="btn primary export" v-if="report&&!switching" :href="'/api/runs/'+current?.id+'/report.zip'" title="导出报告"><Download :size="16"/><span>导出报告</span></a>
    </div>
  </header>
  <main>
   <div class="warning" role="alert" v-if="errored">{{errored}} <button class="text-btn" @click="refresh">重试</button></div>
   <button v-if="!switching&&running&&page!=='data'&&report" class="taskline" @click="setPage('data')"><RefreshCw class="spin" :size="15"/>{{running.name}} · {{running.message}} {{running.progress}}% <span>查看任务 →</span></button>
   <div v-if="switching" class="start-state card" role="status">正在加载分析批次…</div>
   <div v-else-if="!report&&page!=='data'" class="start-state card">
    <img src="/logo.svg" alt=""><h1>{{loading?'正在连接工作台':running?'正在准备首个分析批次':'暂时没有可用数据'}}</h1>
    <template v-if="running"><p>{{running.message}} · {{running.progress}}%</p><progress :value="running.progress" max="100"></progress></template>
    <button class="btn" @click="setPage('data')">打开数据工作台</button>
   </div>
   <template v-else>
    <div class="page-head">
     <div><h1>{{pages[page]}}</h1><p v-if="report && current && page!=='data'"><span class="source-name">{{sources[current.kind]}}</span> {{rangeText(report.audit.days)}} <span class="separator">·</span> {{nf(report.quality.splits.test.count)}} 条测试行程</p>
     <p v-else>选择公开数据或导入本地 CSV，管理分析批次与模型参数。</p></div>
     <div v-if="report&&page==='overview'" class="soft-label"><span class="status-dot"></span> 按还车日期统计</div>
    </div>
    <DataDesk v-if="page==='data'" :jobs="jobs" :info="current" @submitted="submitted" @choose="id=>choose(id,true)" @refresh="refresh" />
    <div v-else-if="report&&current" :key="current.id">
     <Overview v-if="page==='overview'" :r="report" :id="current.id" @detail="detail=$event" @navigate="setPage" @trips="drill"/>
     <Trips v-else-if="page==='trips'" :key="tripView" :r="report" :initial="params" :id="current.id" @filters="remember" @detail="detail=$event"/>
     <Patterns v-else-if="page==='patterns'" :r="report" @trips="drill"/>
     <Temporal v-else-if="page==='time'" :r="report" @trips="drill"/>
     <Experiments v-else-if="page==='experiments'" :r="report" @trips="drill"/>
     <Review v-else-if="page==='review'" :id="current.id" @notice="flash"/>
    </div>
   </template>
   <footer class="page-foot" v-if="current&&!switching"><span v-if="current.kind!=='upload'">行程 © City Bike Finland · 站点 © <a href="https://www.hsl.fi/en/hsl/open-data" target="_blank" rel="noopener noreferrer">HSL</a> · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a> · 2026-12-27 获取并加工</span><span v-else>本机导入 · 请按原始授权使用</span><span>候选记录仅供复核，不代表违规。</span></footer>
  </main>
 </div>
 <Detail v-if="detail&&report" :row="detail" :report="report" @close="detail=undefined"/>
 <div v-if="help" class="modal-back" @click.self="help=false">
  <section class="dialog card" role="dialog" aria-modal="true" aria-label="使用说明">
   <div class="panel-title"><h2>如何使用 BikeTripLab</h2><button class="icon-btn" @click="help=false" aria-label="关闭"><X/></button></div>
   <h3>01　选择数据</h3><p>首次启动自动分析 48,000 条真实抽样记录。在数据工作台可下载完整月份或导入有权限使用的站点式单车 CSV。任务在本机执行。</p>
   <h3>02　阅读候选名单</h3><p>分组配额按当天同站与异站比例分配名额。分数代表相对排序，不能当作违规概率。点击曲线、模式或订单可逐层查看。</p>
   <h3>03　比较方法与盲评</h3><p>时长差是辅助指标。复核页隐藏算法来源和排名，完成全部案例才计算支持率。右上角可下载本批次的统计和参数。</p>
   <button class="btn primary" :disabled="switching" @click="help=false;setPage('data')">前往数据工作台</button>
  </section>
 </div>
 <div class="toast" role="status" v-if="notice">{{notice}}</div>
</div>
</template>
