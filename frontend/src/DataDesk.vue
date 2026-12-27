<script setup lang="ts">
import {computed,ref,reactive} from 'vue'
import {FileUp,CloudDownload,Database,SlidersHorizontal,Play,Download,ChevronRight,RefreshCw,CheckCircle2,FileSpreadsheet} from '@lucide/vue'
import {api,nf,pct,type Run,type RunInfo,type Kind,type Options,type Upload} from './types'
const props=defineProps<{jobs:Run[];info?:RunInfo}>()
const emit=defineEmits<{submitted:[string,boolean];choose:[string];refresh:[]}>()
const kind=ref<Kind>('demo')
const sourceList=[
 {key:'demo',title:'本地公开样本',desc:'48,000 条 · 无需联网',icon:Database},
 {key:'full',title:'8 月全量实验',desc:'5 至 8 月 · 约 153 MB',icon:CloudDownload},
 {key:'september',title:'9 月独立复验',desc:'5 至 9 月 · 约 182 MB',icon:CloudDownload},
 {key:'upload',title:'导入自己的数据',desc:'CSV · 最大 96 MiB',icon:FileUp},
] as const
const advice:Record<Kind,string>={
 demo:'每月不放回抽取 12,000 条真实行程，保留原文件及记录号。结果用于体验流程。',
 full:'首次下载会校验四个官方文件。按还车日期分区，用 5 月建立参照、6 月拟合、7 月验证、8 月测试。',
 september:'沿用 5 至 7 月历史、训练和验证分区。跳过 8 月归还记录，仅检验 9 月归还的行程。',
 upload:'至少 80 条通过检查的行程。使用形如 2025-06-10 08:30:00 的本地时间，按还车时刻划分约 25%、30%、20%、25%。'
}
const columns=[['start','借车时间'],['end','还车时间'],['a','借车站编号'],['b','还车站编号'],['meters','骑行里程'],['seconds','记录时长'],['origin','借车站名'],['destination','还车站名']]
const opt=reactive<Options>({daily:50,trees:128,seed:2027,minimum:0,width:4,clusters:0,extended:true})
const uploaded=ref<Upload>()
const busy=ref(false),error=ref(''),advanced=ref(false)
const distance=ref('m'),duration=ref('s'),tz=ref('Asia/Shanghai')
const q=computed(()=>props.info?.report?.quality)
const valid=computed(()=>kind.value!=='upload'||(uploaded.value&&columns.slice(0,5).every(([key])=>uploaded.value?.mapping[key])))
const reasonNames:Record<string,string>={duplicate:'重复记录',bad_time:'时间无法解析',time_order:'还车不晚于借车',bad_station:'站号为空或过长',bad_distance:'里程无效或非正',bad_duration:'时长无效或非正'}
const parts={history:'历史参照',train:'模型训练',validation:'验证调参',test:'测试评价'} as const
async function fileChange(e:Event){
 const field=e.target as HTMLInputElement
 if(!field.files?.[0])return
 const form=new FormData();form.append('file',field.files[0]);error.value='';busy.value=true;uploaded.value=undefined
 try{
  uploaded.value=await api<Upload>('/uploads',form)
  // A different file may use an entirely different clock and unit system.
  const map=uploaded.value.mapping
  const hsl=map.start==='Departure'&&map.end==='Return'
    &&map.a==='Departure station id'&&map.b==='Return station id'&&map.meters==='Covered distance (m)'
  distance.value='m'
  duration.value='s'
  tz.value=hsl?'Europe/Helsinki':'Asia/Shanghai'
 }catch(e){error.value=String(e)}
 finally{busy.value=false;field.value=''}
}
async function submit(){
 error.value='';busy.value=true
 const payload=kind.value==='upload'?{upload:uploaded.value?.id,mapping:uploaded.value?.mapping,
  distance_unit:distance.value,duration_unit:duration.value,timezone:tz.value}:{}
 try{
  const result=await api<{id:string;created:boolean}>('/runs',{kind:kind.value,...opt,...payload})
  emit('submitted',result.id,result.created)
 }catch(e){error.value=String(e)}
 finally{busy.value=false}
}
</script>
<template>
 <section class="card panel">
  <div class="panel-title"><h2>新建分析</h2><a href="/api/template.csv" class="text-btn"><Download :size="15"/>下载 CSV 示例</a></div>
  <div class="source-grid">
   <button v-for="s in sourceList" :key="s.key" :aria-pressed="kind===s.key" @click="kind=s.key;error=''">
    <component :is="s.icon" :size="21"/><strong>{{s.title}}</strong><small>{{s.desc}}</small>
   </button>
  </div>
  <p class="body-hint">{{advice[kind]}}</p>
  <template v-if="kind==='upload'">
   <label class="drop"><input type="file" accept=".csv,text/csv" @change="fileChange" :disabled="busy" aria-label="选择 CSV"><FileSpreadsheet :size="23"/>
    <b>{{uploaded?.name||'选择本地 CSV 文件'}}</b>
    <span>{{uploaded?nf(uploaded.size/1024,1)+' KB · '+uploaded.encoding:'仅在本机保存和处理。请勿导入姓名、手机号或支付信息。'}}</span>
   </label>
   <p class="body-hint" v-if="uploaded">每次换文件都会重置单位和时区，请按这份 CSV 的实际情况确认。未选择记录时长时，将根据借还时间计算。</p>
   <div class="form-grid" v-if="uploaded">
    <label class="field" v-for="([key,label],i) in columns" :key="key">{{label}}{{i<5?' *':''}}
     <select v-model="uploaded.mapping[key]"><option value="">{{i<5?'请选择':i===5?'使用时间戳计算':'使用站号'}}</option>
     <option v-for="v in uploaded.columns" :key="v" :value="v">{{v}}</option></select></label>
    <label class="field">里程单位<select v-model="distance"><option value="m">米</option><option value="km">千米</option></select></label>
    <label class="field">时长单位<select v-model="duration"><option value="s">秒</option><option value="min">分钟</option></select></label>
    <label class="field">当地时区<input v-model="tz" list="tz"><datalist id="tz"><option>Asia/Shanghai</option><option>Europe/Helsinki</option><option>UTC</option></datalist></label>
   </div>
  </template>
  <div class="form-grid advanced" v-if="advanced">
   <label class="field">每日名额<input type="number" min="1" max="200" v-model.number="opt.daily"></label>
   <label class="field">孤立树数量<input type="number" min="16" max="300" v-model.number="opt.trees"></label>
   <label class="field">参照时段宽度<select v-model="opt.width"><option v-for="x in [2,3,4,6,8,12]" :key="x" :value="x">{{x}} 小时</option></select></label>
   <label class="field">历史样本门槛<select v-model="opt.minimum"><option v-for="x in [0,10,20,30]" :key="x" :value="x">{{x||'自动选择'}}</option></select></label>
   <label class="field">模式数量<select v-model="opt.clusters"><option v-for="x in [0,3,4,5,6,7,8]" :key="x" :value="x">{{x||'自动选择'}}</option></select></label>
   <label class="field">随机种子<input type="number" min="0" max="2147483644" v-model.number="opt.seed"></label>
   <label class="check"><input type="checkbox" v-model="opt.extended">消融与敏感性实验</label>
  </div>
  <p class="warning" v-if="error" role="alert">{{error}}</p>
  <div class="panel-title action-row"><button class="btn" @click="advanced=!advanced"><SlidersHorizontal :size="16"/>{{advanced?'收起参数':'算法参数'}}</button>
   <button class="btn primary" :disabled="busy||!valid" @click="submit"><Play :size="15"/>{{busy?'正在处理':'运行分析'}}</button></div>
 </section>
 <section class="card panel">
  <div class="panel-title"><h2>分析批次</h2><button class="text-btn" @click="emit('refresh')"><RefreshCw :size="15"/>刷新</button></div>
  <p v-if="!jobs.length" class="body-hint">尚未运行分析。</p>
  <div v-for="j in jobs" :key="j.id" class="job">
   <div><b>{{j.name}}</b><p>{{j.created.slice(0,10)}} · {{j.id.slice(0,6)}} · 每天 {{j.config.options.daily}} 条 · {{j.config.options.trees}} 棵树</p></div>
   <button v-if="j.state==='ready'" class="text-btn" @click="emit('choose',j.id)"><CheckCircle2 :size="15"/>{{j.id===info?.id?'当前批次':'查看结果'}}<ChevronRight :size="15"/></button>
   <p v-else-if="j.state==='failed'" class="failed">{{j.message}}</p>
   <div v-else><small>{{j.message}} · {{j.progress}}%</small><progress :value="j.progress" max="100"></progress></div>
  </div>
 </section>
 <template v-if="q&&info">
 <section class="card panel">
  <div class="panel-title wrap-gap"><div><h2>清洗报告 · {{info.name}}</h2><p>原始 {{nf(q.raw)}} 条，通过 {{nf(q.valid)}} 条，通过率 {{pct(q.valid/q.raw,2)}}。</p></div>
   <a class="btn" v-if="q.invalid" :href="'/api/runs/'+info.id+'/issues.csv'"><Download :size="16"/>导出问题行号</a></div>
  <div class="table-wrap"><table><thead><tr><th>来源文件</th><th>原始行</th><th>通过</th><th>未通过</th><th>时区</th><th>SHA-256</th></tr></thead>
  <tbody><tr v-for="s in q.files" :key="s.sha256"><td>{{s.file}}</td><td>{{nf(s.raw)}}</td><td>{{nf(s.valid)}}</td><td>{{nf(s.invalid)}}</td><td>{{s.timezone}}</td><td :title="s.sha256">{{s.sha256.slice(0,14)}}…</td></tr></tbody></table></div>
  <div class="flexline quality"><span class="tag" v-for="(n,key) in q.reasons" :key="key">{{reasonNames[key]}} {{nf(n)}}</span></div>
  <p class="body-hint">有 {{nf(q.overlap)}} 条同时触发多项检查。问题记录单独保留，不进入检测模型。</p>
 </section>
 <section class="card panel"><h2>时间分区</h2>
 <div class="table-wrap"><table><thead><tr><th>用途</th><th>第一条还车记录</th><th>最后一条还车记录</th><th>行程数</th></tr></thead>
 <tbody><tr v-for="(label,key) in parts" :key="key"><td>{{label}}</td><td>{{q.splits[key].start.slice(0,19).replace('T',' ')}}</td><td>{{q.splits[key].end.slice(0,19).replace('T',' ')}}</td><td>{{nf(q.splits[key].count)}}</td></tr></tbody></table></div>
 <p class="body-hint">按还车时刻分区。截止时间后归还 {{nf(q.outside)}} 条，本次隔离 {{nf(q.skipped)}} 条。</p></section>
 </template>
</template>
