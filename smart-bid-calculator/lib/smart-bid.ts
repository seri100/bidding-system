/** Smart bid v1. Exact won arithmetic, explicit labels, chronological validation. */
export type PriceRule = {id:string;label:string;family:string;uses_a:boolean;lower_percent:number;maximum:number;coefficient:number;center:number;floor:number|null;cap_ratio:number;cap_score:number;source:string;effective:string};
export type Applicability="apply"|"not_applicable"|"unknown";
export type PriceRegime={a:Applicability;cost:Applicability;noticeDate:string;source:string};
export type BidRecord = {key:string;number:string;title:string;kind:string;agency:string;industry:string;region:string;deadline:string;observedAt:string;sourceUrl:string;source:string;family:string;baseAmount:string;plannedAmount:string;aValue:string;netCost:string;lowerPercent:string;rule:PriceRule|null;firstBidAmount:string;ownRank:number|null;ownBidAmount:string;classification:string;rebid:string;priceRegime?:PriceRegime};
export type Forecast = {version:string;count:number;days:number;sampleMean:number|null;center:number|null;low:number|null;high:number|null;ready:boolean;reason:string;validation:{n:number;days:number;mae:number|null;baselineMae:number|null;improvement:number|null;coverage:number|null};history:BidRecord[]};
export function numeric(v:unknown):number|null{if(v===null||v===undefined||String(v).trim()==="")return null;const s=String(v).replaceAll(",","").trim();if(!/^\d+(?:\.\d+)?$/.test(s))return null;const n=Number(s);return Number.isFinite(n)?n:null}
function won(v:unknown):bigint|null{const s=String(v??"").replaceAll(",","").trim();return /^\d+$/.test(s)?BigInt(s):null}
function decimal(v:unknown):[bigint,bigint]|null{const s=String(v??"").trim();if(!/^\d+(?:\.\d{1,8})?$/.test(s))return null;const [a,b=""]=s.split(".");return [BigInt(a+b),10n**BigInt(b.length)]}
function ceil(n:bigint,d:bigint){return (n+d-1n)/d}
export function kstDay(value:string){const d=new Date(value.length===16?value+":00+09:00":value);if(!Number.isFinite(+d))return "";return new Date(+d+9*3600000).toISOString().slice(0,10)}
export function time(value:string){return +new Date(value.length===16?value+":00+09:00":value)}
export function isSuperseded(record:BidRecord,records:BidRecord[]){const m=/^(.*)-(\d+)$/.exec(record.number);return !!m&&records.some(r=>{const n=/^(.*)-(\d+)$/.exec(r.number);return r.source===record.source&&n?.[1]===m[1]&&Number(n[2])>Number(m[2])})}
export function ratio(r:BidRecord){const b=numeric(r.baseAmount),p=numeric(r.plannedAmount);return b&&p?p/b*100:null}
function group(r:BidRecord){return [r.source,r.kind,r.family].join("|")}
function quantile(xs:number[],p:number){const s=[...xs].sort((a,b)=>a-b),pos=(s.length-1)*p,lo=Math.floor(pos);return s[lo]+(s[Math.min(lo+1,s.length-1)]-s[lo])*(pos-lo)}
function summary(rows:BidRecord[],target:BidRecord){
 const broad=rows.filter(r=>group(r)===group(target)),industry=broad.filter(r=>r.industry===target.industry&&target.industry),agency=industry.filter(r=>r.agency===target.agency&&target.agency);
 const pool=agency.length>=40?agency:industry.length>=40?industry:broad;
 const ys=pool.map(r=>ratio(r)!),mean=ys.reduce((a,b)=>a+b,0)/ys.length;
 // Fixed shrinkage, not tuned on the holdout: 30 observations at the 100% baseline.
 const center=(ys.length*mean+30*100)/(ys.length+30);
 return {pool,mean,center,low:ys.length>=30?quantile(ys,.1):null,high:ys.length>=30?quantile(ys,.9):null};
}
export function eligibleHistory(records:BidRecord[],target:BidRecord,cutoff:string){
 const limit=Math.min(time(cutoff),time(target.deadline));const day=kstDay(new Date(limit).toISOString());
 const seen=new Set<string>();return [...records].sort((a,b)=>time(b.observedAt)-time(a.observedAt)).filter(r=>{
  const y=ratio(r),ok=r.key!==target.key&&r.number.replace(/-\d{3}$/,"")!==target.number.replace(/-\d{3}$/,"")&&!!r.family&&group(r)===group(target)&&y!==null&&y>=90&&y<=110&&time(r.observedAt)<limit&&kstDay(r.deadline)<day&&time(r.deadline)<limit;
  // One observation per base notice: revisions, lots and rebids are not independent draws.
  const base=r.source+":"+r.number.replace(/-\d{3}$/,"");if(!ok||seen.has(base))return false;seen.add(base);return true;
 }).sort((a,b)=>time(a.deadline)-time(b.deadline));
}
export function forecast(records:BidRecord[],target:BidRecord,cutoff:string):Forecast{
 const history=target.family?eligibleHistory(records,target,cutoff).slice(-1000):[],s=history.length?summary(history,target):null,pool=s?.pool??[],days=new Set(pool.map(r=>kstDay(r.deadline))).size;
 // The last 30% of opening days form an untouched evaluation period. No same-day training.
 const dates=[...new Set(pool.map(r=>kstDay(r.deadline)))].sort(),holdout=new Set(dates.slice(Math.floor(dates.length*.7)));
 const checks:{error:number;base:number;covered:boolean;day:string}[]=[];
 for(const r of pool){if(!holdout.has(kstDay(r.deadline)))continue;const prior=eligibleHistory(history,r,r.deadline);if(prior.length<30)continue;const p=summary(prior,r);const actual=ratio(r)!;checks.push({error:Math.abs(p.center-actual),base:Math.abs(100-actual),covered:p.low!==null&&actual>=p.low&&actual<=p.high!,day:kstDay(r.deadline)})}
 const n=checks.length,mae=n?checks.reduce((a,b)=>a+b.error,0)/n:null,baselineMae=n?checks.reduce((a,b)=>a+b.base,0)/n:null,improvement=mae!==null&&baselineMae?1-mae/baselineMae:null,coverage=n?checks.filter(r=>r.covered).length/n:null,checkDays=new Set(checks.map(r=>r.day)).size;
 const ready=pool.length>=100&&days>=20&&n>=50&&checkDays>=10&&improvement!==null&&improvement>=.05;
 const reason=!target.family?"기관별 예정가격 결정방식 확인 필요":pool.length<100||days<20?"학습자료 부족 · 100건 및 20개 개찰일 이상 필요":n<50||checkDays<10?"시간순 검증자료 부족 · 50건 및 10개 개찰일 이상 필요":!ready?"100% 기준 대비 오차 개선 5% 미충족":"시간순 검증 기준 충족 · 향후 성능 보장 아님";
 return {version:"smart-bid-v1-fixed-shrinkage",count:pool.length,days,sampleMean:s?.mean??null,center:ready?s!.center:null,low:s?.low??null,high:s?.high??null,ready,reason,validation:{n,days:checkDays,mae,baselineMae,improvement,coverage},history:pool.slice(-100).reverse()};
}
export type CalcInput={rate:string;lowerPercent:string;usesA:boolean;netCostRequired:boolean;cost:string;marginPercent:string;nonPriceScore:string;passingScore:string;baseAmountOverride?:string;aValueOverride?:string;netCostOverride?:string;aApplicability?:Applicability;costApplicability?:Applicability};
export function calculate(record:BidRecord,input:CalcInput){
 input={...input,usesA:input.aApplicability?input.aApplicability==="apply":input.usesA,netCostRequired:input.costApplicability?input.costApplicability==="apply":input.netCostRequired};
 record={...record,baseAmount:input.baseAmountOverride??record.baseAmount,aValue:input.aValueOverride??record.aValue,netCost:input.netCostOverride??record.netCost};
 const errors:string[]=[],base=won(record.baseAmount),rate=decimal(input.rate),lower=decimal(input.lowerPercent),a=input.usesA?won(record.aValue):0n,net=won(record.netCost);
 if(record.kind==="공사"&&input.aApplicability==="unknown")errors.push("공고 당시 A값 적용 여부 확인 필요");
 if(record.kind==="공사"&&input.costApplicability==="unknown")errors.push("공고 당시 순공사원가 기준 적용 여부 확인 필요");
 if(!base||!rate||numeric(input.rate)!<90||numeric(input.rate)!>110)errors.push("기초금액·사정률(90~110%) 확인 필요");
 if(!lower||numeric(input.lowerPercent)!<=0||numeric(input.lowerPercent)!>100)errors.push("공고 낙찰하한율 확인 필요");
 if(a===null)errors.push("A값 미확인 · 0으로 가정하지 않습니다");
 if(input.netCostRequired&&(net===null||net===0n))errors.push("기초 순공사원가 미확인");
 if(record.kind==="물품"&&(input.usesA||input.netCostRequired))errors.push("물품에는 공사용 A값·원가기준을 적용할 수 없습니다");
 if(errors.length||!base||!rate||!lower||a===null)return {errors,planned:null,priceFloor:null,costFloor:null,businessFloor:null,bid:null,score:null,totalScore:null,assessment:"계산 보류"};
 const planned=ceil(base*rate[0],rate[1]*100n);
 if(input.netCostRequired&&planned>=10000000000n)return {errors:["가정 예정가격 100억원 이상 · 순공사원가 기준 별도 확인 필요"],planned:String(planned),priceFloor:null,costFloor:null,businessFloor:null,bid:null,score:null,totalScore:null,assessment:"계산 보류"};
 if(planned<=a)return {errors:["예정가격이 A값보다 커야 합니다"],planned:null,priceFloor:null,costFloor:null,businessFloor:null,bid:null,score:null,totalScore:null,assessment:"계산 보류"};
 const priceFloor=ceil((planned-a)*lower[0],lower[1]*100n)+a;
 const costFloor=input.netCostRequired&&net!==null?ceil(ceil(net*planned,base)*98n,100n):null;
 const cost=won(input.cost),margin=decimal(input.marginPercent);let businessFloor:bigint|null=null;
 if(input.cost||input.marginPercent){if(cost===null||!margin||numeric(input.marginPercent)!>=100)errors.push("예상 실행원가·목표 매출이익률(0~100% 미만) 확인 필요");else businessFloor=ceil(cost*100n*margin[1],100n*margin[1]-margin[0])}
 const bid=[priceFloor,costFloor??0n,businessFloor??0n].reduce((a,b)=>a>b?a:b);
 let score:number|null=null;
 const p=record.rule;
 if(p&&p.uses_a===input.usesA&&Math.abs(p.lower_percent-Number(input.lowerPercent))<.000001){
  const rounded=Number(((bid-a)*10000n*2n+(planned-a))/(2n*(planned-a)))/10000;
  const raw=bid<=planned&&Number(bid-a)/Number(planned-a)>=p.cap_ratio?p.cap_score:p.maximum-p.coefficient*Math.abs((p.center-rounded)*100);
  score=Number((p.floor===null?raw:Math.max(p.floor,raw)).toFixed(6));
 }
 const np=numeric(input.nonPriceScore),pass=numeric(input.passingScore),totalScore=score!==null&&np!==null?score+np:null;
 if(bid>planned)errors.push("계산금액이 가정 예정가격을 초과합니다");
 if(totalScore!==null&&pass!==null&&totalScore<pass)errors.push("비가격점수 합산 시 적격심사 기준 미달");
 return {errors,planned:String(planned),priceFloor:String(priceFloor),costFloor:costFloor===null?null:String(costFloor),businessFloor:businessFloor===null?null:String(businessFloor),bid:String(bid),score,totalScore,assessment:errors.length?"조건 재검토":score===null?"금액 계산 완료 · 가격평가 기준 확인 필요":np===null||pass===null?"금액 계산 완료 · 적격심사 총점 확인 필요":"입력 조건 충족 · 제출 전 공고 확인"};
}

/** Compare a saved scenario to official outcomes; never call this actual bidding success. */
export function compareOutcome(saved:{record:BidRecord;input:CalcInput;calculation:{bid:string|null}},actual:BidRecord|undefined){
 const y=actual?ratio(actual):null,error=y===null?null:Number(saved.input.rate)-y;
 const result=(status:string,priceFirst:boolean|null=null)=>({error,absoluteError:error===null?null:Math.abs(error),status,priceFirst});
 if(!actual||y===null)return result("개찰 대기");
 if(actual.source!==saved.record.source||actual.number!==saved.record.number||saved.record.classification&&(actual.classification!==saved.record.classification||actual.rebid!==saved.record.rebid))return {error:null,absoluteError:null,status:"공고·입찰분류 확인 필요",priceFirst:null};
 const bid=won(saved.calculation.bid),planned=won(actual.plannedAmount),base=won(actual.baseAmount),lower=decimal(actual.lowerPercent),p=actual.rule;
 if(bid===null||!planned||!base||!lower)return result("공식 가격·심사기준 확인 필요");
 const aMode=actual.kind==="물품"?"not_applicable":actual.priceRegime?.a??(p?(p.uses_a?"apply":"not_applicable"):saved.input.aApplicability??"unknown");
 const costMode=actual.kind==="물품"?"not_applicable":actual.priceRegime?.cost??saved.input.costApplicability??(p?(saved.input.netCostRequired?"apply":"not_applicable"):"unknown");
 if(aMode==="unknown"||costMode==="unknown")return result("공고 당시 적용기준 확인 필요");
 const a=aMode==="apply"?won(actual.aValue):0n;
 if(a===null||planned<=a)return result("A값 확인 필요");
 let floor=ceil((planned-a)*lower[0],lower[1]*100n)+a;
 if(actual.kind==="공사"&&costMode==="apply"){
  const net=won(actual.netCost);if(net===null||planned>=10000000000n)return result("원가기준 확인 필요");
  const costFloor=ceil(ceil(net*planned,base)*98n,100n);if(costFloor>floor)floor=costFloor;
 }
 if(bid<floor)return result("가격하한 미달",false);
 if(bid>planned)return result("예정가격 초과",false);
 const first=won(actual.firstBidAmount);if(first===null||first===0n)return result("공식 1순위 금액 대기");
 if(bid===first)return result("1순위 동가 · 추첨 별도");
 return bid<first?result("가격 1순위 구간 · 심사 별도",true):result("공식 1순위보다 높음",false);
}
