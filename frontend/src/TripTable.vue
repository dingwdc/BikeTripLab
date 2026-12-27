<script setup lang="ts">
import { ArrowRight, ChevronRight, Repeat2 } from '@lucide/vue'
import { nf,dist,duration,type Method,type Trip } from './types'
defineProps<{rows:Trip[];method:Method;compact?:boolean}>()
defineEmits<{detail:[Trip]}>()
</script>
<template>
<div class="table-wrap">
<table class="trips-table" :class="{'is-compact':compact}">
<thead><tr><th>还车日排名</th><th>起点与终点</th><th>骑行时长</th><th>里程</th><th v-if="!compact">均速</th><th>观察到的特征</th><th aria-label="详情"></th></tr></thead>
<tbody><tr v-for="t in rows" :key="t.id" class="click-row" tabindex="0" @click="$emit('detail',t)" @keydown.enter.prevent="$emit('detail',t)">
 <td><span class="day">{{t.date.slice(5)}}</span><b class="rank">#{{t[('rank_'+method) as 'rank_balanced']}}</b></td>
 <td><div class="route" :title="t.origin+' → '+t.destination"><span>{{t.origin}}</span><Repeat2 v-if="t.same" :size="15"/><ArrowRight v-else :size="14"/><span>{{t.destination}}</span></div></td>
 <td>{{duration(t.seconds)}}</td><td>{{dist(t.meters)}}</td><td v-if="!compact">{{nf(t.speed,1)}} km/h</td>
 <td><span class="tag" :class="t.reason.includes('时长')?'orange':t.reason.includes('均速')?'blue':''">{{t.reason}}</span></td>
 <td><ChevronRight :size="16" class="muted"/></td>
</tr></tbody>
</table>
</div>
</template>
