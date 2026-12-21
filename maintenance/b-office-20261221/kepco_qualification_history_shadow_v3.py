"""Read-only review of manually inspected KEPCO qualification sections."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,importlib.util,json,re,os
STAGE=Path(os.environ['BID_REVIEW_STAGE'])
ROOT=Path(os.environ['BID_REVIEW_ROOT'])
# Each digest covers the complete official section 3, with whitespace normalized.
# Supply independently reviewed section digests locally. Never publish operational evidence.
REVIEWED=json.loads(Path(os.environ['BID_REVIEW_POLICY']).read_text())
def sha(b):return hashlib.sha256(b).hexdigest()
def load():
 p=STAGE/'kepco_batch_input_review_v1.py'
 spec=importlib.util.spec_from_file_location('batch',p)
 m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def inspect(text):
 matches=re.findall(r'3[.]\s*입찰\s*참가.*?(?=4[.]\s*)',text,re.S)
 if len(matches)!=1:return None,'HOLD_AMBIGUOUS_SECTION'
 digest=sha(re.sub(r'\s+',' ',matches[0]).strip().encode())
 return digest,REVIEWED.get(digest,'HOLD_UNREVIEWED_SECTION')
def compare_history(legacy,rec,row):
 import sqlite3,sys
 archive=Path(os.environ['BID_SENT_ARCHIVE'])
 expected=os.environ['BID_SENT_ARCHIVE_SHA256']
 if sha(archive.read_bytes())!=expected:raise RuntimeError('ARCHIVE_CHANGED')
 old=legacy.exact_rows(archive,rec['bid'])
 doc=Path(str(old.get('공고문저장경로') or ''))
 allowed=Path(os.environ['BID_DOCUMENT_ARCHIVE']).resolve()
 if allowed not in doc.resolve().parents:raise RuntimeError('ARCHIVE_DOCUMENT_PATH')
 doc_equal=sha(doc.read_bytes())==sha((ROOT/'attachments'/rec['hwp_relative_path']).read_bytes())
 def query(db,sql,arg):
  with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True,timeout=10) as c:
   c.row_factory=sqlite3.Row;c.execute('pragma query_only=on')
   return [dict(x) for x in c.execute(sql,(arg,))]
 local=query(os.environ['BID_LOCAL_HISTORY'],'select fingerprint,receiver,status,title,sent_at from send_state where announce_no=?',rec['bid'])
 central=query(os.environ['BID_SHARED_HISTORY'],'select phone,status,title from alimtalk_send_guard where bid_key=?',rec['bid']+'-000')
 v=legacy.legacy_equivalence(old,legacy.row_from_native(rec),doc_equal,local,central)
 sys.path.insert(0,os.environ['BID_D2B_SOURCE']);import d2b_collect
 rules=d2b_collect.rules_engine(Path(os.environ['BID_MAIN_SOURCE']),Path(os.environ['BID_RECIPIENT_CONFIG']))
 if int(row['추정가격'])<1000000000:raise RuntimeError('BELOW_REVIEWED_SCOPE')
 candidate=dict(row,대표지역='전국',local_region='전국',scope='전국',공동도급지역='',공동도급비율='없음',_source='kepco',참가면허조건=[['0040'],['0038','0039']],공동수급여부='아니오')
 candidate['시작일시']=candidate['입찰시작일시'];candidate['입찰서접수개시일시']=candidate['입찰시작일시']
 receivers=sorted(sha(str(p).encode()) for p in rules['decide_receivers'](candidate))
 return {'content_equivalent':v['content_equivalent'],'reasons':v['reasons'],'already_sent_count':v['equivalent_already_sent_recipient_count'],
  'current_recipient_count':len(receivers),'recipient_match':bool(receivers) and receivers==v['recipient_sha256'],
  'historical_official_revision_confirmed':False,'archive_sha256':sha(archive.read_bytes())}
def main():
 batch=load();legacy=batch.load_legacy();observer=legacy.load_observer()
 source=max((ROOT/'data').glob('KEPCO_VERIFIED_DETAIL_NO_SEND_*.json'),key=lambda p:p.stat().st_mtime)
 data=observer.validate(json.loads(source.read_text()),datetime.now(timezone.utc))
 results=[]
 for rec in data['records']:
  entry={'bid':rec['bid'],'dispatch_enabled':False}
  try:
   text=observer.read_artifact(rec['text_relative_path']).decode()
   digest,scope=inspect(text)
   entry.update(section_sha256=digest,scope=scope)
   if scope.startswith('HOLD_'):raise RuntimeError(scope)
   review=legacy.review_record(source,data,rec)
   entry['source_document_conflicts']=review['source_list_document_conflicts']
   entry['legacy_content_equivalent']=review['legacy_review'].get('content_equivalent',False)
   entry['decision']='HOLD_ROUTING_AND_LIFECYCLE_REVIEW'
   if scope=='FIRE_NATIONWIDE_NO_JV':
    n=rec['native_source_record'];row=review['normalized_candidate']
    if n.get('areaCodeName') not in (None,'','전국'):raise RuntimeError('NATIVE_REGION_CONFLICT')
    if n.get('progressStatus')!='NotDetermined' or n.get('eliminated') not in (None,False):raise RuntimeError('LIFECYCLE_REVIEW')
    entry['history_comparison']=compare_history(legacy,rec,row)
    entry['decision']='HOLD_CALENDAR_AND_LIFECYCLE_REVIEW' if entry['history_comparison']['content_equivalent'] and entry['history_comparison']['recipient_match'] else 'HOLD_UNRECONCILED_HISTORY_OR_ROUTING'
   if scope=='MECHANICAL_REGIONAL_PARTNER_AND_SCAFFOLD_PARTNER':
    entry['decision']='HOLD_PARTNER_REGISTRATION_AND_REGION_REVIEW'
  except Exception as exc:entry.update(decision='HOLD',error=str(exc)[:300])
  results.append(entry)
 result={'source':source.name,'source_sha256':sha(source.read_bytes()),'records':results,'production_ready':False,'provider_calls':0}
 dest=ROOT/'logs'/('KEPCO_QUALIFICATION_HISTORY_SHADOW_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
 dest.write_text(json.dumps(result,ensure_ascii=False,indent=2))
 print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
