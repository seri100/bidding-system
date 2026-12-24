#!/usr/bin/env python3
"""Opening-day retrospective comparison. The final 20% of days are untouched.

No first-rank/award success is inferred from appraisal rates or rounded winner
rates. Historical deadlines and decision mechanisms remain explicitly missing.
"""
import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
from pathlib import Path
import re

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline

MODELS = ['baseline100','v1_replay','recent_mean','recent_median','hierarchical_median','ridge']
LABELS = {'baseline100':'100% 기준','v1_replay':'기존 수축평균 구조식','recent_mean':'최근 180일 수축평균','recent_median':'최근 180일 중앙값','hierarchical_median':'지역·금액별 수축중앙값','ridge':'지역·규모·계절 Ridge'}


def province(raw):
    if '전국' in raw:
        return '전국'
    names = re.findall(r'서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충청북도|충청남도|충북|충남|전라북도|전라남도|전북|전남|경상북도|경상남도|경북|경남|제주',raw)
    convert = {'충청북도':'충북','충청남도':'충남','전라북도':'전북','전라남도':'전남','경상북도':'경북','경상남도':'경남'}
    names = set(convert.get(v,v) for v in names)
    return next(iter(names)) if len(names)==1 else '복수지역' if names else '미확인'


def metrics(actual, prediction):
    d = np.asarray(prediction) - np.asarray(actual)
    return dict(n=len(d),mae=float(np.mean(np.abs(d))),rmse=float(np.sqrt(np.mean(d*d))),
        bias=float(np.mean(d)),within005=float(np.mean(np.abs(d)<=.05)),within010=float(np.mean(np.abs(d)<=.1)),
        underPrediction=float(np.mean(d<0))) if len(d) else dict(n=0,mae=None,rmse=None,bias=None,within005=None,within010=None,underPrediction=None)


def bootstrap(days, actual, base, candidate):
    dates = sorted(set(days));rng=np.random.default_rng(20261224)
    per=np.array([[np.sum(np.abs(base[days==d]-actual[days==d])),np.sum(np.abs(candidate[days==d]-actual[days==d])),np.sum(days==d)] for d in dates])
    gains=[]
    for _ in range(1500):
        # Five consecutive opening days remain together; denominators stay paired.
        starts=rng.integers(0,len(dates),size=(len(dates)+4)//5)
        ix=np.array([(s+j)%len(dates) for s in starts for j in range(5)])[:len(dates)]
        sums=per[ix].sum(axis=0)
        if sums[0]>0:gains.append(1-sums[1]/sums[0])
    return [float(v) for v in np.quantile(gains,[.025,.975])] if gains else [None,None]


def prepare(records):
    seen=set();out=[];excluded=Counter()
    for r in sorted(records,key=lambda r:(r['openedAt'],r['availableAt'],r['number'])):
        if r['labelConflict']:
            excluded['conflicting_label']+=1;continue
        if r['kind']!='공사':
            excluded['kind_unconfirmed']+=1;continue
        key=r['number'].rsplit('-',1)[0]
        if key in seen:
            excluded['repeat_base_notice']+=1;continue
        seen.add(key)
        r=dict(r)
        r['regionGroup']=province(r['region'])
        r['actualRate']=float(Decimal(r['plannedAmount'])/Decimal(r['baseAmount'])*100)
        r['day']=r['openedAt'][:10]
        r['budgetGroup']=int(np.digitize(float(r['baseAmount']),[2e8,4e8,1e9,5e9,1e10]))
        out.append(r)
    return out,dict(excluded)


def run(data, source_hash):
    rows,excluded=prepare(data['target'])
    dates=sorted({r['day'] for r in rows});fixed=data.get('fixedSplits',{});first_tune=fixed.get('tuningStart',dates[int(len(dates)*.6)]);first_test=fixed.get('testStart',dates[int(len(dates)*.8)])
    y=np.array([r['actualRate'] for r in rows]);days=np.array([r['day'] for r in rows])
    opened=np.array([np.datetime64(r['openedAt'][:19]) for r in rows]);available=np.array([np.datetime64(r['availableAt'][:19]) for r in rows])
    industry=np.array([r['industry'] for r in rows]);region=np.array([r['regionGroup'] for r in rows]);family=np.array([r['family'] or '기관미분류' for r in rows]);budget=np.array([r['budgetGroup'] for r in rows])
    x=[]
    for r in rows:
        d=datetime.fromisoformat(r['openedAt']);phase=2*np.pi*(d.timetuple().tm_yday-1)/365.25
        x.append([r['regionGroup'],r['industry'],r['family'] or '기관미분류',np.log10(float(r['baseAmount'])),np.sin(phase),np.cos(phase)])
    x=np.array(x,dtype=object)
    pred=np.full((len(rows),len(MODELS)),np.nan);train_count=np.zeros(len(rows),dtype=int)
    for day in dates:
        at=np.datetime64(day+'T00:00:00');test=np.flatnonzero(days==day)
        train=np.flatnonzero((available<at)&(opened<at))
        if len(train)<100:continue
        pred[test,0]=100;train_count[test]=len(train)
        recent=train[opened[train]>=at-np.timedelta64(180,'D')]
        annual=train[opened[train]>=at-np.timedelta64(365,'D')]
        for i in test:
            broad=train[family[train]==family[i]][-1000:]
            specific=broad[industry[broad]==industry[i]]
            pool=specific if len(specific)>=40 else broad
            pred[i,1]=(float(y[pool].sum())+30*100)/(len(pool)+30) if len(pool) else 100
            p=recent[industry[recent]==industry[i]]
            if len(p)<30:p=train[industry[train]==industry[i]]
            pred[i,2]=(float(y[p].sum())+30*100)/(len(p)+30) if len(p) else 100
            pred[i,3]=(len(p)*float(np.median(y[p]))+30*100)/(len(p)+30) if len(p) else 100
            p=annual[industry[annual]==industry[i]]
            bg=float(np.median(y[p])) if len(p) else 100
            local=p[(region[p]==region[i])&(budget[p]==budget[i])]
            if len(local)<40:local=p[region[p]==region[i]]
            center=(len(local)*float(np.median(y[local]))+30*bg)/(len(local)+30) if len(local)>=40 else bg
            pred[i,4]=(len(p)*center+30*100)/(len(p)+30)
        transform=ColumnTransformer([('categorical',OneHotEncoder(handle_unknown='ignore'),[0,1,2]),('numeric',StandardScaler(),[3,4,5])])
        model=make_pipeline(transform,Ridge(alpha=100))
        model.fit(x[train],y[train]);pred[test,5]=np.clip(model.predict(x[test]),90,110)
    valid=np.isfinite(pred).all(axis=1)
    tuning=valid&(days>=first_tune)&(days<first_test);test=valid&(days>=first_test)
    selections={};summaries=[]
    for name in sorted(set(industry)):
        tune=tuning&(industry==name);hold=test&(industry==name)
        losses=[np.mean(np.abs(pred[tune,j]-y[tune])) for j in range(len(MODELS))]
        selected=int(np.argmin(losses));selections[name]=MODELS[selected]
        for j,model_name in enumerate(MODELS):
            summaries.append(dict(industry=name,model=model_name,label=LABELS[model_name],selected=j==selected,
                tuning=metrics(y[tune],pred[tune,j]),test=metrics(y[hold],pred[hold,j])))
    selected_pred=np.array([pred[i,MODELS.index(selections[industry[i]])] for i in range(len(rows))])
    overall=metrics(y[test],selected_pred[test]);base=metrics(y[test],pred[test,0]);v1=metrics(y[test],pred[test,1]);ci=bootstrap(days[test],y[test],pred[test,0],selected_pred[test])
    improvement=1-overall['mae']/base['mae']
    incumbent_improvement=1-overall['mae']/v1['mae']
    incumbent_ci=bootstrap(days[test],y[test],pred[test,1],selected_pred[test])
    cutoff_verified=False # The archive has opening times, not original bid deadlines.
    mechanism_complete=all(bool(r['family']) for r in rows)
    rank_ready=all(data['availability'].get(k,0)>0 for k in ['firstBidAmount','aValue','netCost','lowerPercent','deadline'])
    eligible_promotion=improvement>=.05 and ci[0]>0 and incumbent_improvement>0 and incumbent_ci[0]>0 and len(set(days[test]))>=20 and int(test.sum())>=200 and cutoff_verified and mechanism_complete
    cases=[]
    for i,r in enumerate(rows):
        if not valid[i]:continue
        p=selected_pred[i];stage='test' if test[i] else 'tuning' if tuning[i] else 'training'
        if stage!='test':continue
        planned=int((Decimal(r['baseAmount'])*Decimal(str(p))/100).to_integral_value(rounding=ROUND_CEILING))
        cases.append(dict(number=r['number'],title=r['title'],day=r['day'],availableAt=r['availableAt'],
            industry=r['industry'],region=r['regionGroup'],family=r['family'],baseAmount=r['baseAmount'],plannedAmount=r['plannedAmount'],
            actual=r['actualRate'],baseline=100,v1=float(pred[i,1]),prediction=float(p),model=selections[r['industry']],
            error=float(p-r['actualRate']),absoluteError=float(abs(p-r['actualRate'])),baselineError=float(abs(100-r['actualRate'])),
            predictedPlanned=str(planned),plannedError=str(planned-int(Decimal(r['plannedAmount']))),
            stage=stage,trainingN=int(train_count[i]),sourceFile=r['sourceFile'],sourceRow=r['sourceRow'],priceRegime='unverified_historical'))
    report=dict(id='nara-retrospective-20261224-v2',createdAt=datetime.now().astimezone().isoformat(),sourceHash=source_hash,
        inventory={k:v for k,v in data.items() if k!='target'},targetCount=len(data['target']),usableCount=len(rows),excluded=excluded,
        period=[dates[0],dates[-1]],openingDays=len(dates),tuningStart=first_tune,testStart=first_test,
        tuningCount=int(tuning.sum()),testCount=int(test.sum()),testDays=len(set(days[test])),
        modelVersion='nara-opening-day-v2-six-prespecified',models=MODELS,labels=LABELS,selections=selections,summaries=summaries,
        baseline=base,v1=v1,selected=overall,improvement=improvement,improvement95=ci,promotion=bool(eligible_promotion),
        incumbentImprovement=incumbent_improvement,incumbentImprovement95=incumbent_ci,
        pricingCohorts={'confirmed_apply':0,'confirmed_not_applicable':0,'unverified':len(rows)},
        rankReady=rank_ready,actualDeadlineVerified=cutoff_verified,mechanismComplete=mechanism_complete,
        assumptions=['개찰일 00:00 KST 기준 재현이며 실제 입찰마감 전 검증과 구분합니다.',
          '파일명에 기록된 최초 확보시각 이전에는 해당 개찰결과를 학습하지 않습니다.',
          '기관 미분류 자료는 별도 집계합니다. 공종은 공고명으로 분류한 자료입니다.',
          '면허 확인이 없는 전기공사 제목 및 건축·토목·조경 복합 제목은 후보군에서 제외합니다.',
          'A값·원가는 공고일 당시 적용·비적용·미확인으로 구분하며, 빈칸을 0이나 비적용으로 바꾸지 않습니다.',
          '검증 뒤쪽 20%의 결과는 모형 선택에 사용하지 않습니다.',
          '실제 참가업체수·투찰률·낙찰자 정보는 예측 변수로 사용하지 않습니다.',
          '사정률 과소예측 비율은 가격하한 미달률이나 1순위 성공률이 아닙니다.',
          '기존 구조식은 추천 보류 여부와 별개로 계산식 자체를 재현한 진단입니다.'],
        sources=['X:\\VOL1\\bid\\result\\nara','https://www.data.go.kr/data/15129397/openapi.do','https://otexts.com/fpp3/tscv.html'],
        cases=cases)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('input',type=Path);parser.add_argument('output',type=Path);args=parser.parse_args()
    raw=args.input.read_bytes();report=run(json.loads(raw),hashlib.sha256(raw).hexdigest());args.output.write_text(json.dumps(report,ensure_ascii=False,separators=(',',':')))
    print(json.dumps({k:report[k] for k in ['targetCount','usableCount','excluded','period','tuningStart','testStart','testCount','testDays','selections','baseline','v1','selected','improvement','improvement95','promotion','rankReady']},ensure_ascii=False,indent=2))
