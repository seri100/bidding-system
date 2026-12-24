import {readSmart,upsertSmart,saveForecast} from "@/lib/smart-store";
import type {CalcInput} from "@/lib/smart-bid";
export const dynamic="force-dynamic";
export async function GET(){try{return Response.json(await readSmart(),{headers:{"Cache-Control":"private, no-store"}})}catch{return Response.json({error:"분석자료를 불러오지 못했습니다"},{status:500})}}
export async function POST(request:Request){if(request.headers.get("origin")!==new URL(request.url).origin)return Response.json({error:"접근을 확인할 수 없습니다"},{status:403});try{const r=await request.json() as Record<string,unknown>;if(r.action==="import"&&Array.isArray(r.records))return Response.json(await upsertSmart(r.records));if(r.action==="forecast"&&r.input&&typeof r.input==="object")return Response.json(await saveForecast(String(r.key),r.input as CalcInput));throw Error("지원하지 않는 요청입니다")}catch(e){return Response.json({error:e instanceof Error?e.message:"저장 실패"},{status:400})}}
