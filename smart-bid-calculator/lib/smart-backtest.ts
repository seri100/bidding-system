import {getDb} from "@/db";
import {smartBacktests} from "@/db/schema";
import {desc} from "drizzle-orm";
export type BacktestMetric={n:number;mae:number;rmse:number;bias:number;within005:number;within010:number;underPrediction:number};
export type BacktestCase={number:string;title:string;day:string;industry:string;actual:number;prediction:number;v1:number;error:number;absoluteError:number;baselineError:number;predictedPlanned:string;plannedAmount:string;trainingN:number;model:string};
export type BacktestReport={id:string;createdAt:string;sourceHash:string;inventory:{files:number;rawRows:number;uniqueRecords:number;availability:Record<string,number>};targetCount:number;usableCount:number;period:string[];tuningStart:string;testStart:string;testCount:number;testDays:number;baseline:BacktestMetric;v1:BacktestMetric;selected:BacktestMetric;improvement:number;improvement95:number[];promotion:boolean;rankReady:boolean;actualDeadlineVerified:boolean;mechanismComplete:boolean;selections:Record<string,string>;labels:Record<string,string>;summaries:{industry:string;model:string;label:string;selected:boolean;tuning:BacktestMetric;test:BacktestMetric}[];assumptions:string[];samples:BacktestCase[];libraryUrl?:string};
export async function readBacktest(){const [row]=await getDb().select().from(smartBacktests).orderBy(desc(smartBacktests.createdAt)).limit(1);return row?JSON.parse(row.payload) as BacktestReport:null}
export async function saveBacktest(raw:unknown){
 const r=raw as BacktestReport;
 if(!r||typeof r!=="object"||!/^nara-retrospective-[\w-]{1,100}$/.test(r.id)||!/^\d{4}-\d\d-\d\dT/.test(r.createdAt)||!/^[a-f0-9]{64}$/.test(r.sourceHash))throw Error("과거 검증 보고서 식별자 확인 필요");
 if(!r.testCount||!r.testDays||!r.baseline||!r.selected||![r.baseline.mae,r.selected.mae,r.improvement].every(Number.isFinite)||!Array.isArray(r.samples)||r.samples.length>200||!Array.isArray(r.summaries)||r.summaries.length>30)throw Error("과거 검증 결과 확인 필요");
 if(r.promotion&&(!r.actualDeadlineVerified||!r.mechanismComplete||r.improvement<.05||(raw as Record<string,unknown>).incumbentImprovement===undefined||Number((raw as Record<string,unknown>).incumbentImprovement)<=0))throw Error("검증 조건을 충족하지 않은 모형을 승격할 수 없습니다");
 if(r.libraryUrl&&!r.libraryUrl.startsWith("https://chatgpt.com/library?file_id="))throw Error("검증 보고서 링크 확인 필요");
 const payload=JSON.stringify(r);if(payload.length>400000)throw Error("보고서 요약 크기 초과");
 await getDb().insert(smartBacktests).values({id:r.id,createdAt:r.createdAt,payload}).onConflictDoUpdate({target:smartBacktests.id,set:{createdAt:r.createdAt,payload}});
 return {ok:true,id:r.id,testCount:r.testCount};
}
