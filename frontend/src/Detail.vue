<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {X} from '@lucide/vue'
import Evidence from './Evidence.vue'
import {pct,nf, type Trip,type Report} from './types'
defineProps<{row:Trip;report:Report}>()
defineEmits<{close:[]}>()
const closeButton=ref<HTMLButtonElement>()
onMounted(()=>closeButton.value?.focus())
</script>
<template>
<div class="modal-back detail" @click.self="$emit('close')">
 <aside class="drawer" aria-label="行程证据" aria-modal="true" role="dialog">
  <header class="panel-title"><div><h2>行程证据</h2><p>{{row.source}} · 第 {{nf(row.line)}} 条记录（含表头）</p></div><button ref="closeButton" class="icon-btn" aria-label="关闭详情" @click="$emit('close')"><X/></button></header>
  <div class="drawer-body">
   <div class="flexline"><span class="tag orange">{{row.reason}}</span><span class="tag blue">{{report.overview.patterns.find(p=>p.id===row.cluster)?.name}}</span></div>
   <Evidence :row="row" :label="report.overview.levels[row.level].title"/>
   <h3 class="spaced">同一还车日的排名</h3>
   <div class="rank-grid"><div v-for="m in [['分组配额',row.rank_balanced],['分层模型',row.rank_context],['基础模型',row.rank_base],['全局 IQR',row.rank_iqr]]" :key="m[0]"><small>{{m[0]}}</small><strong>#{{nf(+m[1])}}</strong></div></div>
   <p v-if="row.n" class="body-hint">在历史参照组中，时长处于第 {{nf(row.p_time*100,1)}} 百分位，均速处于第 {{nf(row.p_speed*100,1)}} 百分位。</p>
   <p class="body-hint">分层模型分数在验证集中的相对位置为 {{pct(row.score_context,2)}}。分组配额改变入选顺序，不改变分数。偏离项是数据描述，不代表违规概率。</p>
  </div>
 </aside>
</div>
</template>
