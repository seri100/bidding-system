import type {BidRecord} from "./smart-bid.ts";
/** Less complete backfill must not erase verified live values. Conflicts wait. */
export function mergeSmart(prior:BidRecord|undefined,next:BidRecord):BidRecord{
 if(!prior)return next;
 if(prior.key!==next.key||prior.source!==next.source||prior.number!==next.number||prior.classification!==next.classification||prior.rebid!==next.rebid)throw Error("분석자료 식별자 충돌");
 const out={...next,observedAt:new Date(Math.max(+new Date(prior.observedAt),+new Date(next.observedAt))).toISOString()};
 for(const field of ["baseAmount","plannedAmount","aValue","netCost","firstBidAmount","lowerPercent"] as const){
  if(prior[field]&&next[field]&&Number(prior[field])!==Number(next[field]))throw Error("공식 금액 충돌 · 원문 대조 필요");
  if(!out[field])out[field]=prior[field];
 }
 for(const field of ["family","agency","industry","region","sourceUrl","ownBidAmount"] as const)if(!out[field])out[field]=prior[field];
 if(out.ownRank===null)out.ownRank=prior.ownRank;
 if(!out.rule)out.rule=prior.rule;
 if(prior.priceRegime&&out.priceRegime){
  out.priceRegime={...out.priceRegime};
  for(const field of ["a","cost"] as const)if(out.priceRegime[field]==="unknown")out.priceRegime[field]=prior.priceRegime[field];
 }else if(!out.priceRegime)out.priceRegime=prior.priceRegime;
 return out;
}
