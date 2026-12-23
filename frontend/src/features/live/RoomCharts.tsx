import type {ScriptableLineSegmentContext} from 'chart.js'
import {useEffect,useRef,useState} from 'react'
import Chart from 'chart.js/auto'
import {requestJson} from '../../shared/api/http'

type Point={metric:string;observed_at:string;value:number|null;quality:string;source_mode:string}
const groups=[
  [['hygiene_score:', 'Hygiene score']],
  [['mq135.relative_index','Air quality'],['mq3.relative_index','Alcohol response']],
  [['bme680.temperature_c','Temperature (°C)'],['bme680.relative_humidity_pct','Humidity (%)']]
]
export function RoomCharts({room,overview,markers,source}:{room:string;overview:boolean;markers:string[];source:string}){
 const [hours,setHours]=useState(.5)
 const [data,setData]=useState<{points:Point[];end:number;more:boolean}>()
 const [error,setError]=useState(false)
 useEffect(()=>{
  const ctrl=new AbortController()
  setData(undefined);setError(false)
  async function refresh(){
   const end=Date.now()
   const query=new URLSearchParams({washroom_id:room,source_mode:source,interval:hours===.5?'5m':'1h',from:new Date(end-hours*3600000).toISOString(),to:new Date(end).toISOString(),page_size:'500'})
   try{
    const result=await requestJson<{points:Point[];has_more:boolean}>('/analytics?'+query,{signal:ctrl.signal,cache:'no-store'})
    if(!ctrl.signal.aborted){setData({points:result.points.filter(p=>p.source_mode===source),end,more:result.has_more});setError(false)}
   }catch{if(!ctrl.signal.aborted)setError(true)}
  }
  void refresh()
  const timer=setInterval(refresh,30000)
  return ()=>{ctrl.abort();clearInterval(timer)}
 },[room,hours,source])
 const score=data?.points.some(p=>p.metric.startsWith('hygiene_score:')&&p.value!=null)
 return <section className="sheet">
 <div className="spread"><h2>{overview?'Last 30 minutes':'Reading trends'}</h2>{!overview&&<div>{[.5,24,168].map((n,i)=><button key={n} aria-pressed={hours===n} onClick={()=>setHours(n)}>{['30 minutes','24 hours','7 days'][i]}</button>)}</div>}</div>
 {error?<p role="alert">Could not load trends. Retrying automatically.</p>:!data?<p>Loading trends…</p>:<>
 <small>{hours===.5?'5-minute summaries':'Hourly summaries'} · updated every 30 seconds</small>
 {data.more&&<p>Showing the first 500 records in this period. Use the CSV for the full range.</p>}
 {groups.map((group,i)=>overview&&(i===2||i===1&&score)?null:<Plot key={i} group={group} points={data.points} end={data.end} hours={hours} markers={i===0?markers:[]}/>)}
 </>}
 </section>
}
function Plot({group,points,end,hours,markers}:{group:string[][];points:Point[];end:number;hours:number;markers:string[]}){
 const canvas=useRef<HTMLCanvasElement>(null)
 const series=group.map(([key,label])=>({label,data:points.filter(p=>p.metric.startsWith(key)).map(p=>({x:Date.parse(p.observed_at),y:['valid','uncalibrated','approved'].includes(p.quality)?p.value:null})).sort((a,b)=>a.x-b.x)}))
 const hasValues=series.some(s=>s.data.some(p=>p.y!=null))
 const times=markers.join(',')
 useEffect(()=>{
  if(!canvas.current)return
  const style=getComputedStyle(canvas.current)
  const color=(name:string)=>style.getPropertyValue('--'+name).trim()
  const chart=new Chart(canvas.current,{type:'line',data:{datasets:series.map((s,i)=>({...s,borderColor:color(i?'secondary':'teal'),backgroundColor:color(i?'secondary':'teal'),spanGaps:false,segment:{borderColor:(ctx:ScriptableLineSegmentContext)=>ctx.p1.parsed.x!-ctx.p0.parsed.x!>(hours===.5?300000:3600000)?'transparent':undefined},pointRadius:s.data.length>80?1:3,borderWidth:2}))},
  options:{animation:false,maintainAspectRatio:false,normalized:false,scales:{x:{type:'linear',min:end-hours*3600000,max:end,ticks:{maxTicksLimit:6,callback:v=>new Date(+v).toLocaleString('en-IN',hours>24?{day:'numeric',month:'short'}:{hour:'numeric',minute:'2-digit'})}},y:{suggestedMin:0,suggestedMax:100}},plugins:{tooltip:{callbacks:{title:items=>new Date(items[0].parsed.x!).toLocaleString('en-IN')}}}},
  plugins:[{id:'cleanings',afterDraw({ctx,chartArea:a,scales:{x}}){
   ctx.save();ctx.fillStyle=color('good')
   for(const time of markers){const px=x.getPixelForValue(Date.parse(time));if(px>=a.left&&px<=a.right){ctx.fillRect(px,a.top,1,a.height);ctx.fillText('Cleaned',px+3,a.top+12)}}
   ctx.restore()
  }}]})
  return ()=>chart.destroy()
 },[points,end,hours,times,group])
 return hasValues?<div className="plot"><canvas ref={canvas} role="img" aria-label={series.map(s=>s.label).join(' and ')+' trend'}/></div>:<p>{group.length===1?'No stored scores in this period. Room estimates are shown only on Overview.':'No '+group.map(s=>s[1].toLowerCase()).join(' or ')+' readings in this period.'}</p>
}

