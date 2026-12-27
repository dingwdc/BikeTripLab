export type Page = 'overview'|'trips'|'patterns'|'time'|'experiments'|'review'|'data'
export type Kind = 'demo'|'full'|'september'|'upload'
export type Method = 'balanced'|'context'|'base'|'iqr'
export interface Options {
  seed: number; trees: number; daily: number; clusters: number; minimum: number; width: number; extended: boolean
}
export interface Run {
  id:string; kind:Kind; name:string; created:string; state:'running'|'ready'|'queued'|'failed'
  progress:number; message:string; config:{options:Options}
}
export interface Interval {start:string; end:string; count:number}
export interface ReviewSummary {total:number; answered:number; complete:boolean; days:string[]
  metrics:{method:string;name:string;total:number;review:number;explain:number;unclear:number;support:number;unclear_rate:number}[]}
export interface Source {file:string;sha256:string;raw:number;valid:number;invalid:number;duration_source:string;timezone:string}
export interface Pattern {
  id:number; name:string; n:number; picks:number; per1000:number; peak:number; same:number; weekend:number
  seconds:number; meters:number; speed:number; hours:number[]
}
export interface Route {a:string;b:string;origin:string;destination:string;n:number;picks:number;rate:number;seconds:number;meters:number}
export interface Rate {
  method:string; name:string; selected:number; flagged:number|null; rate:number|null; lift:number|null
  same:number; shared:number; jaccard:number; day_hits:number[]; threshold_counts:Record<string,number>
}
export interface SpatialReport {
  source:{item_modified:string;catalog:string}
  nodes:[string,string,number,number,number][]
  links:[string,string,number,number,number][]
  counts:{method:string;n:number;matched:number;eligible:number;gap_100:number;gap_200:number;gap_500:number}[]
  stations:number;matched:number;eligible:number;route_count:number
}
export interface Report {
  spatial?:SpatialReport
  quality:{files:Source[];raw:number;valid:number;invalid:number;outside:number;skipped:number;overlap:number
    reasons:Record<string, number>; splits:Record<'test'|'history'|'train'|'validation',Interval>;scheme:string}
  options:Options; minimum:number; analysis_seconds:number; load_seconds?:number
  minimum_grid:{minimum:number;mae_log:number;coverage:number}[]
  cluster_grid:{k:number; sample:number; grid:{k:number;silhouette:number;ari:number;smallest:number;merit:number}[]}
  audit:{days:string[];daily_total:number[];daily_same:number[];daily_median_seconds:number[];clock_flags:number|null;clock_rate:number|null;clock_total:number
    limit:number;metrics:Rate[];paired: Record<string,{mean:number;wins:number;ties:number;interval:number[]}>}
  overview:{stations:number;route_count:number;same:number;median_meters:number;total_meters:number;median_speed:number
    median_seconds:number;hours:number[];heat:number[][];hits:number[][];patterns:Pattern[];original_patterns:Pattern[]
    levels:{level:number;title:string;n:number;picked:number}[];reasons:Record<string,number>;routes:Route[]}
  coverage:{method:string;name:string;picked:number;same:number;routes:number;origins:number;clusters:number;max_diff:number;mean_diff:number}[]
  review:ReviewSummary;runtime:Record<string,string>;times:Record<string,number>
}
export interface RunInfo extends Run {report: Report|null; fingerprint:string}
export interface Evidence {
  start:string; end:string; a:string; b:string; origin:string; destination:string; meters:number; seconds:number; delta:number|null
  speed:number; same:boolean; level:number; n:number; lower:number|null; median:number|null; upper:number|null
}
export interface Trip extends Evidence {
  id:number; source:string; line:number; date:string; reason:string; cluster:number; p_time:number;p_speed:number;ratio:number
  score_context:number;score_base:number;score_iqr:number;rank_base:number;rank_iqr:number;rank_context:number;rank_balanced:number
}
export interface Filters {
  only:boolean;method:Method; page:number;size:number;q?:string;date?:string;reason?:string;level?:number;cluster?:number
  hour?:number;weekday?:number;origin?:string;destination?:string;same?:boolean
}
export interface ReviewItem extends Evidence {
  case:string; judgement:'review'|'explain'|'unclear'|null;note:string|null;level_name:string
}
export interface Upload {
  id:string;name:string;size:number;sha256:string;columns:string[];mapping:Record<string,string>;encoding:string
}
export const pages:Record<Page,string>={overview:'分析总览',trips:'异常订单',patterns:'行为模式',time:'时空分布',experiments:'对比实验',review:'盲评复核',data:'数据工作台'}
export const methodNames:Record<Method,string>={balanced:'分组配额',context:'分层孤立森林',base:'基础孤立森林',iqr:'全局 IQR'}
export const colors=['#099978','#5973da','#f0a143','#9a72d2','#39a5c3','#e07677','#8fa643','#c579b2']
export const weekdays=['周一','周二','周三','周四','周五','周六','周日']
export const sources:Record<Kind,string>={demo:'公开样本',full:'8 月全量',september:'9 月复验',upload:'本地导入'}
export const nf=(n:number|null|undefined,digits=0)=>n==null?'—':n.toLocaleString('en-US',{maximumFractionDigits:digits,minimumFractionDigits:digits})
export const pct=(n:number|null,d=1)=>n==null?'—':nf(n*100,d)+'%'
export const dist=(v:number)=>v>=1000?nf(v/1000,2)+' km':nf(v,v%1?1:0)+' m'
export const duration=(s:number|null)=>s==null?'—':s>=3600?nf(s/3600,2)+' 小时':s>=60?nf(Math.floor(s/60))+' 分 '+nf(Math.floor(s%60))+' 秒':nf(s,s%1?1:0)+' 秒'
export const rangeText=(d:string[])=>d.length>1?d[0]+' 至 '+d[d.length-1]:d[0]
export function params(fields:object) {
  const p=new URLSearchParams()
  for(const [key,v] of Object.entries(fields)) if(v!==null && v!==undefined && v!=='') p.set(key,String(v))
  return p.toString()
}
export async function api<T>(url:string, data?:unknown, method='POST'):Promise<T>{
  const payload=data instanceof FormData?data:JSON.stringify(data)
  const res=await fetch('/api'+url,data===undefined?{}:{method,body:payload,headers:data instanceof FormData?{}:{'Content-Type':'application/json'}})
  if(!res.ok){
    let msg='请求未完成，请检查服务状态。'
    try {
      const info=(await res.json()).detail
      msg=Array.isArray(info)?info[0].msg:info||msg
    } catch {}
    throw new Error(msg)
  }
  return res.json()
}
