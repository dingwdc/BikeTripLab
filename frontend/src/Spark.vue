<script setup lang="ts">
import { computed, useId } from 'vue'
const props=defineProps<{values:number[];color:string}>()
const id='spark-'+useId()
const path=computed(()=>{
 const lo=Math.min(...props.values),hi=Math.max(...props.values)
 const points=props.values.map((v,i)=>[i*94/Math.max(1,props.values.length-1),hi===lo?17:28-(v-lo)/(hi-lo)*23])
 return points.map(([x,y],i)=>i===0?'M'+x+','+y:' L'+x.toFixed(1)+','+y.toFixed(1)).join('')
})
</script>
<template>
<svg class="spark" viewBox="-1 0 96 34" aria-hidden="true">
 <defs><linearGradient :id="id" x1="0" y1="0" x2="0" y2="1"><stop :stop-color="color" stop-opacity=".25"/><stop offset="1" :stop-color="color" stop-opacity=".01"/></linearGradient></defs>
 <path :d="path+' L94,34 L0,34 Z'" :fill="'url(#'+id+')'"/>
 <path :d="path" :stroke="color" fill="none" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
</template>
