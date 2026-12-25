import {compareOutcome,time,type BidRecord,type CalcInput} from "./smart-bid.ts";
export type SavedScenario={id:string;key:string;createdAt:string;payload:{record:BidRecord;input:CalcInput;calculation:{bid:string|null};mode:string;strategy?:string}};
export function matchActual(record:BidRecord,records:BidRecord[]){
 const candidates=records.filter(r=>r.source===record.source&&r.number===record.number&&!!r.plannedAmount&&time(r.deadline)===time(record.deadline)&&(record.classification?(r.classification===record.classification&&r.rebid===record.rebid):(!r.rebid||/^0+$/.test(r.rebid))));
 return candidates.length===1?candidates[0]:undefined;
}
export function performanceSummary(snapshots:SavedScenario[],records:BidRecord[]){
 const groups:Record<string,{saved:number;paired:number;priceComparable:number;priceFirst:number;ties:number;mae:number|null;baselineMae:number|null}>={};
 const seen=new Set<string>();
 for(const s of [...snapshots].sort((a,b)=>time(b.createdAt)-time(a.createdAt))){
  const p=s.payload;if(time(s.createdAt)>=time(p.record.deadline)||p.record.plannedAmount)continue;
  const group=p.mode==="shadow"?`shadow:${p.strategy||"unknown"}`:p.mode;
  const base=group+":"+p.record.source+":"+p.record.number.replace(/-\d{3}$/,"");if(seen.has(base))continue;seen.add(base);
  const g=groups[group]??={saved:0,paired:0,priceComparable:0,priceFirst:0,ties:0,mae:null,baselineMae:null};g.saved++;
  const actual=matchActual(p.record,records),out=compareOutcome(p,actual);
  if(out.absoluteError!==null){g.mae=((g.mae??0)*g.paired+out.absoluteError)/(g.paired+1);g.baselineMae=((g.baselineMae??0)*g.paired+Math.abs(100-(Number(p.input.rate)-out.error!)))/(g.paired+1);g.paired++;}
  if(out.priceFirst!==null){g.priceComparable++;if(out.priceFirst)g.priceFirst++;}
  if(out.status.includes("동가"))g.ties++;
 }
 return {scope:"최근 200개 기록 · 전략별 동일 기초공고 마지막 기록",groups,actualWinRate:null,note:"가격 1순위 구간과 실제 제출·적격심사·최종 낙찰 성공을 구분합니다."};
}
