<script setup lang="ts">
import {onMounted, ref, computed} from 'vue'
import {ChevronLeft,ChevronRight, Download,EyeOff, Check,ArrowRight} from '@lucide/vue'
import {api,nf,pct,type ReviewItem,type ReviewSummary} from './types'
import Evidence from './Evidence.vue'
const props=defineProps<{id:string}>()
const emit=defineEmits<{notice:[string]}>()
const item=ref<ReviewItem>(),summary=ref<ReviewSummary>()
const error=ref(''),busy=ref(false)
const verdict=ref<ReviewItem['judgement']>(null),note=ref('')
const number=computed(()=>Number(item.value?.case.slice(1)||0))
const path='/runs/'+props.id+'/review'
const choices=[{code:'review',name:'值得复核',note:'有具体矛盾需要进一步核查。'},{code:'explain',name:'可合理解释',note:'存在充分的常规行为解释。'},{code:'unclear',name:'证据不足',note:'现有记录和参照不足以下判断。'}] as const
async function load(num?:number){
 busy.value=true;error.value=''
 try{
  const res=await api<{item:ReviewItem;summary:ReviewSummary}>(path+(num?'?case=R'+String(num).padStart(4,'0'):''))
  summary.value=res.summary;item.value=res.item
  verdict.value=res.item.judgement;note.value=res.item.note||''
 }catch(e){error.value=String(e)}
 finally{busy.value=false}
}
async function save(){
 if(!item.value||!verdict.value||!note.value.trim())return
 busy.value=true;error.value=''
 try{
  const res=await api<ReviewSummary>(path+'/'+item.value.case,{judgement:verdict.value,note:note.value},'PUT')
  summary.value=res;emit('notice',res.complete?'本批复核已完成，支持率已计算。':'已保存复核意见。')
  await load(res.complete?number.value:undefined)
 }catch(e){error.value=String(e)}
 finally{busy.value=false}
}
onMounted(()=>load())
</script>
<template>
<p class="warning" v-if="error">{{error}}</p>
<template v-if="item&&summary">
 <section class="card panel review-head">
  <div><div class="hgroup"><EyeOff :size="18"/><h2>匿名案例 {{item.case}}</h2><span class="tag green">{{summary.answered}} / {{summary.total}} 已复核</span></div>
  <p>样本取自 {{summary.days.join('、')}}。来源方法、分数和排名已隐藏。</p></div>
  <div class="flexline"><button class="icon-btn" :disabled="busy||number===1" aria-label="上一案例" @click="load(number-1)"><ChevronLeft/></button>
  <button class="icon-btn" :disabled="busy||number>=summary.total" aria-label="下一案例" @click="load(number+1)"><ChevronRight/></button>
  <button class="btn" v-if="!summary.complete" :disabled="busy" @click="load()">下一条待复核</button>
  <a class="btn" :href="'/api'+path+'.csv'"><Download :size="15"/>导出复核表</a></div>
 </section>
 <div class="two review-columns">
  <section class="card panel"><div class="panel-title"><h2>行程记录</h2><span class="tag">{{item.same?'同站借还':'异站借还'}}</span></div>
   <Evidence :row="item" :label="item.level_name"/>
  </section>
  <section class="card panel"><h2>你的判断</h2><p class="body-hint">仅凭同站、耗时长或时段少见，无法确认订单异常。请综合里程、时间与参照分布判断。</p>
    <button v-for="opt in choices" :key="opt.code" class="verdict" :aria-pressed="verdict===opt.code" @click="verdict=opt.code">
     <span><b>{{opt.name}}</b><small>{{opt.note}}</small></span><Check v-if="verdict===opt.code" :size="18"/>
    </button>
    <label class="field">判断依据<textarea v-model="note" maxlength="400" rows="4" placeholder="记录支持判断的事实或缺失的证据"></textarea></label>
    <button class="btn primary wide" :disabled="!verdict||!note.trim()||busy" @click="save">{{summary.complete?'更新判断':'保存并继续'}}<ArrowRight :size="16"/></button>
    <p class="body-hint">意见保存在本机数据库。完成全部复核后才会显示各组支持率。</p>
  </section>
 </div>
 <section v-if="summary.complete" class="card panel"><h2>本批人工复核汇总</h2>
 <div class="table-wrap"><table><thead><tr><th>方法</th><th>名单数</th><th>值得复核</th><th>可解释</th><th>证据不足</th><th>支持率</th></tr></thead><tbody>
 <tr v-for="m in summary.metrics" :key="m.method"><td>{{m.name}}</td><td>{{nf(m.total)}}</td><td>{{m.review}}</td><td>{{m.explain}}</td><td>{{m.unclear}}</td><td>{{pct(m.support)}}</td></tr></tbody></table></div></section>
</template>
</template>
