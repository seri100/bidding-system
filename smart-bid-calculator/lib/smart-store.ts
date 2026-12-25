import {getDb} from "@/db";
import {smartInputs,smartForecasts} from "@/db/schema";
import {desc,eq} from "drizzle-orm";
import {readBacktest} from "@/lib/smart-backtest";
import {mergeSmart} from "@/lib/smart-merge";
import {forecast,calculate,numeric,time,isSuperseded,type BidRecord,type CalcInput,type PriceRule} from "@/lib/smart-bid";
export async function readSmart(){const db=getDb();const [inputs,snapshots,backtest]=await Promise.all([db.select().from(smartInputs).limit(10000),db.select().from(smartForecasts).orderBy(desc(smartForecasts.createdAt)).limit(200),readBacktest()]);const all=inputs.map(r=>JSON.parse(r.payload) as BidRecord);const records=all.filter(r=>r.classification||!all.some(x=>x.number===r.number&&x.source===r.source&&x.classification));return {records,snapshots:snapshots.map(r=>({...r,payload:JSON.parse(r.payload)})),backtest}}
function text(v:unknown,max=500){return String(v??"").trim().slice(0,max)}
export function normalizeSmart(raw:Record<string,unknown>):BidRecord{
 const out:BidRecord={key:text(raw.key,180),number:text(raw.number,100),title:text(raw.title,300),kind:text(raw.kind,10),agency:text(raw.agency,200),industry:text(raw.industry,100),region:text(raw.region,100),deadline:text(raw.deadline,40),observedAt:text(raw.observedAt,40),sourceUrl:text(raw.sourceUrl,1000),source:text(raw.source,30),family:text(raw.family,100),baseAmount:text(raw.baseAmount,40),plannedAmount:text(raw.plannedAmount,40),aValue:text(raw.aValue,40),netCost:text(raw.netCost,40),lowerPercent:text(raw.lowerPercent,40),firstBidAmount:text(raw.firstBidAmount,40),ownRank:raw.ownRank===null||raw.ownRank===undefined?null:Number(raw.ownRank),ownBidAmount:text(raw.ownBidAmount,40),classification:text(raw.classification,30),rebid:text(raw.rebid,30),rule:null};
 if(!out.key||!out.number||!["공사","물품"].includes(out.kind)||!Number.isFinite(time(out.deadline))||!Number.isFinite(time(out.observedAt)))throw Error("분석자료 식별자·일시 확인 필요");
 for(const k of ["baseAmount","plannedAmount","aValue","netCost","lowerPercent","firstBidAmount","ownBidAmount"] as const)if(out[k]!==""&&numeric(out[k])===null)throw Error("분석자료 금액 확인 필요");
 if(out.plannedAmount&&time(out.deadline)>Date.now())throw Error("개찰 전 실제 예정가격을 등록할 수 없습니다");
 if(out.sourceUrl&&!out.sourceUrl.startsWith("https://"))throw Error("공식 원문 URL 확인 필요");
 if(raw.priceRegime&&typeof raw.priceRegime==="object"){
  const p=raw.priceRegime as Record<string,unknown>,valid=["apply","not_applicable","unknown"];
  if(!valid.includes(String(p.a))||!valid.includes(String(p.cost)))throw Error("A값·원가 적용구분 확인 필요");
  out.priceRegime={a:p.a as "apply"|"not_applicable"|"unknown",cost:p.cost as "apply"|"not_applicable"|"unknown",noticeDate:text(p.noticeDate,40),source:text(p.source,1000)};
 }
 if(raw.rule&&typeof raw.rule==="object"){
  const p=raw.rule as PriceRule;
  if(!p.source?.startsWith("https://")||typeof p.uses_a!=="boolean"||[p.lower_percent,p.maximum,p.coefficient,p.center,p.cap_ratio,p.cap_score].some(v=>typeof v!=="number"||!Number.isFinite(v))||p.floor!==null&&!Number.isFinite(p.floor))throw Error("가격평가 기준 확인 필요");
  out.rule={id:text(p.id,100),label:text(p.label,200),family:text(p.family,100),uses_a:p.uses_a,lower_percent:p.lower_percent,maximum:p.maximum,coefficient:p.coefficient,center:p.center,floor:p.floor,cap_ratio:p.cap_ratio,cap_score:p.cap_score,source:text(p.source,1000),effective:text(p.effective,30)};
 }
 return out;
}
export async function upsertSmart(rows:unknown[]){if(rows.length>100)throw Error("한 번에 100건까지 등록할 수 있습니다");const records=rows.map(r=>normalizeSmart(r as Record<string,unknown>)),db=getDb();for(const next of records){const [prior]=await db.select().from(smartInputs).where(eq(smartInputs.key,next.key)).limit(1);const r=mergeSmart(prior?JSON.parse(prior.payload):undefined,next);await db.insert(smartInputs).values({key:r.key,payload:JSON.stringify(r),updatedAt:new Date().toISOString()}).onConflictDoUpdate({target:smartInputs.key,set:{payload:JSON.stringify(r),updatedAt:new Date().toISOString()}});}return {ok:true,count:records.length}}
export async function saveForecast(key:string,input:CalcInput){const {records}=await readSmart(),r=records.find(r=>r.key===key);if(!r)throw Error("공고를 찾을 수 없습니다");if(isSuperseded(r,records))throw Error("변경공고의 최신 차수를 선택해 주세요");const createdAt=new Date().toISOString();if(time(r.deadline)<=time(createdAt)||r.plannedAmount)throw Error("예측은 입찰마감 전에만 저장할 수 있습니다");const prediction=forecast(records,r,createdAt),calculation=calculate(r,input);if(calculation.errors.length||!calculation.bid)throw Error(calculation.errors.join(" / ")||"계산값 확인 필요");const id=crypto.randomUUID();await getDb().insert(smartForecasts).values({id,key,createdAt,payload:JSON.stringify({record:r,input,prediction:{...prediction,history:prediction.history.map(r=>r.key)},calculation,mode:prediction.ready&&Math.abs(Number(input.rate)-prediction.center!)<.000001?"model":"manual"})});return {ok:true,id,createdAt}}

/** One immutable shadow per revision; no bid submission and no recommendation bypass. */
export async function saveShadowForecasts(){
 const {records}=await readSmart(),createdAt=new Date().toISOString(),now=time(createdAt),db=getDb();let count=0;
 for(const r of records.filter(r=>!r.plannedAmount&&time(r.deadline)>now+300000&&time(r.deadline)<=now+15*86400000&&!isSuperseded(r,records)).slice(0,100)){
  const id=`shadow-v1:${r.key}`;
  if((await db.select({id:smartForecasts.id}).from(smartForecasts).where(eq(smartForecasts.id,id)).limit(1)).length)continue;
  const prediction=forecast(records,r,createdAt),input:CalcInput={rate:prediction.ready?prediction.center!.toFixed(8):"100",lowerPercent:r.lowerPercent,usesA:r.kind==="공사",netCostRequired:r.kind==="공사",aApplicability:r.kind==="물품"?"not_applicable":r.priceRegime?.a??"unknown",costApplicability:r.kind==="물품"?"not_applicable":r.priceRegime?.cost??"unknown",cost:"",marginPercent:"",nonPriceScore:"",passingScore:""};
  const calculation=calculate(r,input);
  await db.insert(smartForecasts).values({id,key:r.key,createdAt,payload:JSON.stringify({record:r,input,prediction:{...prediction,history:prediction.history.map(r=>r.key)},calculation,mode:"shadow",strategy:prediction.ready?"model":"baseline100"})}).onConflictDoNothing();count++;
 }
 return count;
}
