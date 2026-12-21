"""Read-only KEPCO calendar adoption evidence. Never writes calendar or send history."""
from pathlib import Path
from datetime import datetime,timezone
import contextlib,hashlib,io,json,sys,os
STAGE=Path(os.environ['BID_REVIEW_STAGE'])
ROOT=Path(os.environ['BID_REVIEW_ROOT'])
def sha(v):return hashlib.sha256(v).hexdigest()
def main():
 sys.path[:0]=[str(STAGE),os.environ['BID_A_SOURCE']]
 capture=io.StringIO()
 with contextlib.redirect_stdout(capture):
  import kepco_qualification_history_shadow_v3 as hist
  import kepco_runtime_bridge_v1 as rt
  import kepco_batch_input_review_v1 as batch
  import main_send as sender
  from modules import calendar_sync as g
 legacy=batch.load_legacy();observer=legacy.load_observer()
 source=max((ROOT/'data').glob('KEPCO_VERIFIED_DETAIL_NO_SEND_*.json'),key=lambda p:p.stat().st_mtime)
 data=observer.validate(json.loads(source.read_text()),datetime.now(timezone.utc))
 service=g.get_gcal_service()
 if hasattr(service._http,'http'):service._http.http.timeout=20
 results=[]
 for rec in data['records']:
  bid=rec['bid'];entry={'bid':bid,'calendar_writes':0,'dispatch_enabled':False}
  try:
   text=observer.read_artifact(rec['text_relative_path']).decode()
   digest,scope=hist.inspect(text)
   if scope!='FIRE_NATIONWIDE_NO_JV':raise RuntimeError('OUTSIDE_REVIEWED_SCOPE')
   review=legacy.review_record(source,data,rec);row=review['normalized_candidate']
   history=hist.compare_history(legacy,rec,row)
   if not history['content_equivalent'] or not history['recipient_match']:raise RuntimeError('HISTORY_NOT_RECONCILED')
   if rec['native_source_record'].get('progressStatus')!='NotDetermined' or review['source_list_document_conflicts']:raise RuntimeError('LIFECYCLE_OR_SOURCE_CONFLICT')
   row.update(대표지역='전국',local_region='전국',scope='전국',공동도급지역='',공동도급비율='없음',_source='kepco')
   body=rt.message_body(row,sender,g);hits=[];token=None
   while True:
    v=service.events().list(calendarId=g.GCAL_CALENDAR_ID,q=bid,showDeleted=False,maxResults=250,pageToken=token,fields='items(id,summary,description,location,start,end,status,etag),nextPageToken').execute(num_retries=1)
    hits.extend(e for e in v.get('items',[]) if bid in str(e.get('description','')))
    token=v.get('nextPageToken')
    if not token:break
   if len(hits)!=1:raise RuntimeError('EVENT_NOT_UNIQUE')
   e=hits[0];expected=body['description'];actual=e.get('description','')
   old='공고번호 : '+bid+' - 000';new='공고번호 : '+bid+' - '+str(int(rec['official_revision'])).zfill(3)
   revision_only=actual.count(old)==1 and expected.count(new)==1 and actual.replace(old,new,1)==expected
   def same_time(key):
    actual_time=str(e.get(key,{}).get('dateTime',''))
    return actual_time[:19]==body[key]['dateTime'] and actual_time.endswith('+09:00')
   checks={'revision_only_description':revision_only,'summary':e.get('summary')==body['summary'],
    'location':e.get('location','')==body.get('location',''),'start':same_time('start'),'end':same_time('end'),'status':e.get('status')=='confirmed'}
   entry.update(event_id=e['id'],etag_sha256=sha(str(e.get('etag','')).encode()),checks=checks,
    decision='ADOPTION_CANDIDATE_NO_WRITE' if all(checks.values()) else 'HOLD_EVENT_DIFFERENCES',
    historical_official_revision_confirmed=False,official_revision=rec['official_revision'])
  except Exception as exc:entry.update(decision='HOLD',reason=str(exc)[:150])
  results.append(entry)
 proof={'source':source.name,'source_sha256':sha(source.read_bytes()),'records':results,'calendar_writes':0,'provider_calls':0,'production_ready':False}
 dest=ROOT/'logs'/('KEPCO_CALENDAR_ADOPTION_SHADOW_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
 dest.write_text(json.dumps(proof,ensure_ascii=False,indent=2));print(json.dumps(proof,ensure_ascii=False))
if __name__=='__main__':main()
