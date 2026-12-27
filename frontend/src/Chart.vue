<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { init, use, type ECharts, type EChartsCoreOption } from 'echarts/core'
import { BarChart, LineChart, PieChart, HeatmapChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, VisualMapComponent, MarkLineComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

use([BarChart, LineChart, PieChart, HeatmapChart, GridComponent, TooltipComponent, LegendComponent, VisualMapComponent, MarkLineComponent, CanvasRenderer])
const props=defineProps<{option:EChartsCoreOption; label:string}>()
const emit=defineEmits<{select:[number,unknown]}>()
const root=ref<HTMLElement>()
let chart:ECharts|undefined
let resize:ResizeObserver|undefined
let observer:MutationObserver|undefined
function draw(){
  if(!chart)return
  const css=getComputedStyle(document.documentElement)
  const dark=document.documentElement.dataset.theme==='dark'
  const ink=css.getPropertyValue('--ink').trim()
  const muted=css.getPropertyValue('--muted').trim()
  const line=css.getPropertyValue('--line').trim()
  const baseAxis={axisLine:{show:false},axisTick:{show:false},axisLabel:{color:muted,fontSize:11,margin:12,hideOverlap:true},splitLine:{lineStyle:{color:line,type:'dashed'}}}
  const opt=props.option
  const opts={darkMode:dark,animationDuration:380,animation:!matchMedia('(prefers-reduced-motion: reduce)').matches,
    textStyle:{fontFamily:css.getPropertyValue('--font'),color:muted},
    ...opt,
    tooltip:{renderMode:'richText',confine:true,backgroundColor:css.getPropertyValue('--card').trim(),borderColor:line,
      textStyle:{color:ink,fontSize:12},...(opt.tooltip as object|undefined)},
    ...(opt.xAxis?{xAxis:{...baseAxis,splitLine:{show:false},...opt.xAxis}}:{}),
    ...(opt.yAxis?{yAxis:{...baseAxis,...opt.yAxis}}:{})
  }
  chart.setOption(opts,{notMerge:true})
}
onMounted(()=>{
  if(!root.value)return
  chart=init(root.value)
  chart.on('click',e=>{if(e.seriesType!=='line')emit('select',e.dataIndex,e.value)})
  chart.getZr().on('click',e=>{
    const first=(props.option.series as {type:string;data:unknown[]}[])?.[0]
    if(!chart || first?.type!=='line')return
    const pixel=[e.offsetX,e.offsetY]
    if(!chart.containPixel({gridIndex:0},pixel))return
    const index=Math.round(chart.convertFromPixel({xAxisIndex:0},pixel[0]) as number)
    if(index>=0&&index<first.data.length)emit('select',index,first.data[index])
  })
  resize=new ResizeObserver(()=>chart?.resize())
  resize.observe(root.value)
  observer=new MutationObserver(draw)
  observer.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']})
  draw()
})
watch(()=>props.option,draw)
onBeforeUnmount(()=>{resize?.disconnect();observer?.disconnect();chart?.dispose()})
</script>
<template><div ref="root" class="chart" role="img" :aria-label="label"></div></template>
