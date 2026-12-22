"""Public core-document evidence only. No sender/calendar imports or writes."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import argparse, base64, hashlib, io, importlib.util, json, math, os, re, shutil, signal, subprocess, time, unicodedata, zipfile
ROOT=Path('/home/bidadmin/bid-collectors-staging')
OUT=Path('/home/bidadmin/bid-sync/outbox')
class BudgetLimit(RuntimeError):pass

def normalized(text):return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(text))).lower()

def verify_payload(content, metadata):
    size=metadata.get('size'); expected=metadata.get('hashValue')
    if isinstance(size,bool) or not isinstance(size,int) or not 0<size<=64*1024*1024:raise RuntimeError('Invalid official size')
    if len(content)!=size:raise RuntimeError('Official size mismatch')
    if not isinstance(expected,str) or base64.b64encode(hashlib.sha256(content).digest()).decode()!=expected:raise RuntimeError('Official SHA256 missing or mismatched')
    suffix=Path(metadata.get('name','')).suffix.lower()
    ole=content.startswith(bytes.fromhex('d0cf11e0a1b11ae1'))
    if suffix in ('.hwp','.hwpx') and not ole:
        if not zipfile.is_zipfile(io.BytesIO(content)):raise RuntimeError('Invalid HWP/HWPX container')
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if 'mimetype' not in z.namelist() or 'Contents/section0.xml' not in z.namelist() or z.read('mimetype').strip()!=b'application/hwp+zip':raise RuntimeError('Not a valid HWPX document')
    elif suffix=='.pdf':
        if not content.startswith(b'%PDF-') or b'%%EOF' not in content[-2048:]:raise RuntimeError('Invalid PDF framing')
    elif suffix=='.xlsx':
        if not zipfile.is_zipfile(io.BytesIO(content)):raise RuntimeError('Invalid official XLSX container')
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            names=set(z.namelist())
            if '[Content_Types].xml' not in names or 'xl/workbook.xml' not in names:raise RuntimeError('Invalid OOXML workbook structure')
            if len(z.infolist())>1000 or sum(i.file_size for i in z.infolist())>256*1024*1024:raise RuntimeError('XLSX exceeds review limits')
            if any(Path(i.filename).is_absolute() or '..' in Path(i.filename).parts or '\\' in i.filename for i in z.infolist()):raise RuntimeError('Unsafe XLSX member path')
            if z.testzip() is not None:raise RuntimeError('XLSX CRC mismatch')
    elif suffix=='.zip':
        if not zipfile.is_zipfile(io.BytesIO(content)):raise RuntimeError('Invalid official ZIP')
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if len(z.infolist())>1000 or sum(i.file_size for i in z.infolist())>256*1024*1024:raise RuntimeError('ZIP exceeds review limits')
            if any(Path(i.filename).is_absolute() or '..' in Path(i.filename).parts or '\\' in i.filename for i in z.infolist()):raise RuntimeError('Unsafe ZIP member path')
            if z.testzip() is not None:raise RuntimeError('ZIP CRC mismatch')
    elif suffix not in ('.hwp','.hwpx'):raise RuntimeError('Unsupported official core format')
    return hashlib.sha256(content).hexdigest()

def read_hwpx_notice_text(path):
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(path) as z:
        sections=sorted(n for n in z.namelist() if re.fullmatch(r'Contents/section[0-9]+\.xml',n))
        if not sections or sum(z.getinfo(n).file_size for n in sections)>64*1024*1024:raise RuntimeError('Invalid HWPX sections')
        return '\n'.join(' '.join(ET.fromstring(z.read(n)).itertext()) for n in sections)

def normalized_notice_title(t):
    return re.sub(r'#([0-9]+)', lambda m: m.group(1)+'호기', normalized(t).replace('o/h','oh'))

def safe_name(name):
    if not name or name in ('.','..') or '/' in name or '\\' in name or len(name)>220:raise RuntimeError('Unsafe document filename')
    return name

def reusable_core_record(record,row,revision,targets):
    """Reuse retained bytes only after current detail revision and official metadata match."""
    try:
        encoded=json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
        if record.get('native_source_sha256')!=hashlib.sha256(encoded).hexdigest():return False
        if str(record.get('official_revision'))!=str(revision) or record.get('official_revision_verified') is not True:return False
        if record.get('title_verified') is not True or record.get('core_files_complete') is not True:return False
        prior=sorted((f['name'],f['official_size'],f['official_sha256_base64']) for f in record['core_files'])
        current=sorted((m['name'],m['size'],m['hashValue']) for _,m in targets)
        if not prior or prior!=current:return False
        paths=[]
        for f in record['core_files']:
            paths.append((f['relative_path'],f['sha256']))
        paths.extend([('attachments/'+record['hwp_relative_path'],record['hwp_sha256']),(record['text_relative_path'],record['text_sha256'])])
        root=OUT.resolve()
        for relative,expected in paths:
            path=(OUT/relative).resolve()
            if root not in path.parents or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:return False
        return True
    except (KeyError,TypeError,ValueError,OSError):
        return False

def read_owned_watch(registry,outbox,started):
    data=json.loads(Path(registry).read_text(encoding='utf-8'))
    if data.get('schema')!='KEPCO_OWNED_WATCH_V1' or not isinstance(data.get('records'),list) or len(data['records'])>50:raise RuntimeError('Invalid owned watch registry')
    watch=set();days=14
    for entry in data['records']:
        bid=entry.get('bid')
        if not isinstance(bid,str) or not re.fullmatch(r'E[0-9]{9}',bid) or bid in watch:raise RuntimeError('Invalid/duplicate watched identity')
        proof=(Path(outbox)/'logs'/entry['ownership_proof_file']).resolve()
        if (Path(outbox)/'logs').resolve() not in proof.parents:raise RuntimeError('Ownership proof escapes evidence folder')
        if hashlib.sha256(proof.read_bytes()).hexdigest()!=entry['ownership_proof_sha256']:raise RuntimeError('Ownership proof changed')
        owner=json.loads(proof.read_text(encoding='utf-8'))
        if owner.get('bid')!=bid or owner.get('calendar',{}).get('action') not in ('UPDATED','UNCHANGED','CREATED'):raise RuntimeError('Ownership proof not accepted')
        deadline=datetime.fromisoformat(entry['deadline'].replace('Z','+00:00'))
        announced=datetime.fromisoformat(entry['announce_date'].replace('Z','+00:00'))
        if deadline.tzinfo is None or announced.tzinfo is None:raise RuntimeError('Watch dates require timezones')
        # Keep owned notices under official lifecycle watch for 30 days after
        # deadline so delayed change/cancellation records cannot be missed.
        if started>deadline+timedelta(days=30):continue
        needed=(started.date()-announced.astimezone(started.tzinfo).date()).days+1
        if needed<0 or needed>60:raise RuntimeError('Owned notice requires unsupported source window')
        days=max(days,needed);watch.add(bid)
    return watch,days

class PaginationDrift(RuntimeError):pass

def capture_public_list(module,driver,search_days,check,audit,max_attempts=2,page_size=100):
    if type(max_attempts) is not int or max_attempts not in (1,2):raise ValueError('Unsupported snapshot retry bound')
    for attempt in range(1,max_attempts+1):
        rows=[];seen=set();total=None;first_ids=None
        try:
            check(60 if attempt>1 else 20)
            request=module.start_search(driver,search_days,page_size=page_size)
            if not isinstance(request,dict) or request.get('ok') is not True:raise RuntimeError('Public search request rejected')
            status=module.wait_store(driver,expected_page=1)
            total=status['total']
            if type(total) is not int or not 0<=total<=3000 or page_size not in (100,3000):raise RuntimeError('Unsupported official count/page size')
            pages=math.ceil(total/page_size)
            if not 0<=pages<=30:raise RuntimeError('Unexpected public list size')
            for page in range(1,max(1,pages)+1):
                check(20)
                if page>1:module.load_page(driver,page)
                before=module.store_status(driver)
                batch=module.read_records(driver)
                after=module.store_status(driver)
                expected=min(page_size,max(0,total-(page-1)*page_size))
                for state in [before,after]:
                    if not state.get('found') or state.get('loading') or state.get('currentPage')!=page or state.get('pageSize')!=page_size or state.get('total')!=total:raise PaginationDrift('Public page identity/total changed during snapshot')
                if len(batch)!=expected or before.get('count')!=len(batch) or after.get('count')!=len(batch):raise PaginationDrift('Public page row count differs from declared total')
                ids=[]
                for row in batch:
                    if not isinstance(row,dict) or row.get('id') in (None,''):raise RuntimeError('Native public record identity missing')
                    identity=str(row['id'])
                    if identity in seen:raise PaginationDrift('Public list repeated an identity during pagination')
                    ids.append(identity);seen.add(identity);rows.append(row)
                if page==1:first_ids=ids
            if len(rows)!=total:raise PaginationDrift('Native official total and actual list differ')
            check(20);module.load_page(driver,1)
            last=module.store_status(driver);recheck=module.read_records(driver)
            if last.get('loading') or last.get('currentPage')!=1 or last.get('total')!=total or len(recheck)!=len(first_ids) or {str(r.get('id')) for r in recheck}!=set(first_ids):raise PaginationDrift('Public first page changed during full-list traversal')
            audit.append({'attempt':attempt,'action':'COMPLETE_SNAPSHOT','official_total':total,'rows':len(rows),'first_page_rechecked':True,'page_size':page_size})
            return rows,total
        except PaginationDrift as exc:
            audit.append({'attempt':attempt,'action':'RESTART_WHOLE_SNAPSHOT' if attempt<max_attempts else 'HOLD_RETRY_EXHAUSTED','official_total':total,'discarded_rows':len(rows),'reason':str(exc)})
            if attempt==max_attempts:raise
        except Exception as exc:
            audit.append({'attempt':attempt,'action':'HOLD_NO_AUTOMATIC_RETRY','official_total':total,'discarded_rows':len(rows),'reason':type(exc).__name__+': '+str(exc)[:200]})
            raise

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--budget',type=int,default=150);ap.add_argument('--max-targets',type=int,default=3);ap.add_argument('--cancel-sample',action='store_true');args=ap.parse_args()
    if not 30<=args.budget<=210 or not 1<=args.max_targets<=5:raise RuntimeError('Unsupported verification budget')
    for name in ['HARD_NO_SEND','FORCE_NO_SEND','NO_SEND']:os.environ[name]='1'
    started=datetime.now(timezone(timedelta(hours=9)));stamp=started.strftime('%Y%m%d_%H%M%S_%f');deadline=time.monotonic()+args.budget
    work=Path('/home/bidadmin/bid-sync/evidence-staging/kepco-core')/stamp;work.mkdir(parents=True,exist_ok=False)
    verified=work/'verified';verified.mkdir();driver=None;records=[];errors=[];candidates=[];raw=[];total=None;source_complete=False;public_codebooks=[];cancel_candidates=[];lifecycle_cancels=[];watch_ids=set();search_days=None;watch_complete=False;sample_ids=set();pagination_attempts=[];source_page_size=3000;attempted=[]
    def check(reserve=10):
        if time.monotonic()+reserve>=deadline:raise BudgetLimit('Read-only detail budget exhausted; incomplete batch held')
    def terminate(*_):raise BudgetLimit('External read-only service budget expired')
    signal.signal(signal.SIGTERM,terminate)
    try:
        spec=importlib.util.spec_from_file_location('kepco_public_collector',ROOT/'kepco/kepco_srm_collect_B_TEST.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        check(30);driver=m.make_driver();driver.set_page_load_timeout(35)
        driver.get('https://srm.kepco.net/index.do');time.sleep(7);check(20)
        if not m.click_text(driver,'정보공개'):raise RuntimeError('Public information menu unavailable')
        time.sleep(2)
        if not m.click_text(driver,'통합공고'):raise RuntimeError('Public notice menu unavailable')
        time.sleep(7)
        if not m.find_component(driver):raise RuntimeError('Public notice component unavailable')
        watch_ids,search_days=read_owned_watch(ROOT/'kepco/kepco_owned_watch.json',OUT,started)
        raw,total=capture_public_list(m,driver,search_days,check,pagination_attempts,page_size=source_page_size)
        source_complete=True
        for index,row in enumerate(raw):
            page=index//source_page_size+1
            if row.get('rfxType')!='ServiceBid' or any(word in ''.join(str(row.get('announceName') or '').split()) for word in ('용역','구매')):continue
            if row.get('progressStatus')=='Cancel':
                if row.get('announceNo') in watch_ids:cancel_candidates.append((page,row))
            elif m.filter_reason(row)[0] or row.get('announceNo') in watch_ids:candidates.append((page,row))
        watch_complete=all(sum(str(r.get('announceNo'))==bid for r in raw)==1 for bid in watch_ids)
        if not watch_complete:raise RuntimeError('Owned notice missing/ambiguous in full public source; no absence-based cancellation')
        if args.cancel_sample:
            if len(candidates)+len(cancel_candidates)>=args.max_targets:raise RuntimeError('No budget slot for optional real cancellation sample')
            samples=[(i,r) for i,r in enumerate(raw) if r.get('progressStatus')=='Cancel' and r.get('rfxType')=='ServiceBid' and not any(word in ''.join(str(r.get('announceName') or '').split()) for word in ('용역','구매')) and r.get('announceNo') not in watch_ids]
            if not samples:raise RuntimeError('No real public construction cancellation sample')
            index,sample=samples[0];cancel_candidates.append((index//source_page_size+1,sample));sample_ids.add(sample['announceNo'])
        public_codebooks=driver.execute_script("return Ext.ComponentQuery.query('combobox').filter(c=>c.getFieldLabel&&/진행|상태|공고|입찰/.test(c.getFieldLabel())).map(c=>({label:c.getFieldLabel(),name:c.getName?c.getName():null,value:c.getValue?c.getValue():null,records:c.getStore?c.getStore().getRange().map(r=>JSON.parse(JSON.stringify(r.data))):[]}))")
        main_handle=driver.current_window_handle
        # Prioritize current source records with the oldest verified evidence.
        # This only schedules NO_SEND checks. It never approves production.
        prior_checks={};prior_records={}
        for report_path in (OUT/'data').glob('KEPCO_VERIFIED_DETAIL_NO_SEND_*.json'):
            try:
                previous=json.loads(report_path.read_text(encoding='utf-8'))
                stamp_value=previous.get('generated_at','')
                for rec in previous.get('records',[])+previous.get('lifecycle_cancel_records',[]):
                    if not rec.get('official_revision_verified'):continue
                    key=(rec.get('bid'),rec.get('native_source_sha256'))
                    prior_checks[key]=max(prior_checks.get(key,''),stamp_value)
                    record_key=(rec.get('bid'),rec.get('native_source_sha256'),str(rec.get('official_revision')))
                    if stamp_value>prior_records.get(record_key,('',None,None))[0]:
                        prior_records[record_key]=(stamp_value,report_path.name,rec)
            except (OSError,ValueError,TypeError):
                continue
        def review_rank(pair):
            page,row=pair
            encoded=json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
            key=(row.get('announceNo'),hashlib.sha256(encoded).hexdigest())
            return (prior_checks.get(key,''),page,str(row.get('announceNo','')))
        review_limit=min(10,args.max_targets+len(watch_ids))
        for page,row in sorted(candidates+cancel_candidates,key=review_rank)[:review_limit]:
            check(35);attempted.append(row['announceNo']);driver.switch_to.window(main_handle);m.load_page(driver,page)
            bid=row['announceNo'];title=row['announceName']
            if not re.fullmatch(r'E[0-9]{9}',bid):raise RuntimeError('Unexpected official notice ID')
            opened=driver.execute_script("var c=window.__srm_list_component,s=c.getViewModel().getStore('JoinPublicAnnounceStore'),r=s.findRecord('id',arguments[0],0,false,true,true);if(!r)return false;c.getController().onGridCellClick(r);return true",row['id'])
            if not opened:raise RuntimeError('Exact source record not present after page reload')
            time.sleep(8);popup=None
            for handle in driver.window_handles:
                driver.switch_to.window(handle);body=driver.find_element('tag name','body').text
                if '공사용역입찰 상세보기' in body and driver.execute_script("var bid=arguments[0];return Ext.ComponentQuery.query('*').some(c=>{try{return c.getValue&&String(c.getValue())===bid}catch(e){return false}})",bid):popup=handle;break
            if popup is None:raise RuntimeError('Exact public detail identity unavailable')
            fields=driver.execute_script("return Ext.ComponentQuery.query('*').filter(c=>c.getFieldLabel&&c.getFieldLabel()==='차수').map(c=>c.getValue())")
            revs={str(int(str(x))) for x in fields if re.fullmatch(r'[0-9]+',str(x))}
            if len(revs)!=1:raise RuntimeError('Official revision missing/ambiguous')
            revision=next(iter(revs))
            if row.get('progressStatus')=='Cancel':
                native_json=json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'))
                cancel_detail={'bid':bid,'srm_id':str(row['id']),'official_revision':revision,'official_revision_verified':True,'exact_detail_identity_verified':True,'native_source_record':row,'native_source_sha256':hashlib.sha256(native_json.encode('utf-8')).hexdigest(),'official_progress_status':'Cancel','detail_checked_at':datetime.now(timezone(timedelta(hours=9))).isoformat(),'production_send_allowed':False,'sample_only':bid in sample_ids}
                if popup!=main_handle:driver.close()
                driver.switch_to.window(main_handle);m.load_page(driver,page)
                refreshed=[r for r in m.read_records(driver) if str(r.get('id'))==str(row['id'])]
                if len(refreshed)!=1 or json.dumps(refreshed[0],ensure_ascii=False,sort_keys=True,separators=(',',':'))!=native_json or refreshed[0].get('progressStatus')!='Cancel':raise RuntimeError('Cancellation changed between list/detail/recheck; held')
                cancel_detail['official_cancel_rechecked']=True;cancel_detail['public_rechecked_at']=datetime.now(timezone(timedelta(hours=9))).isoformat()
                lifecycle_cancels.append(cancel_detail)
                print('[CANCEL_INPUT_VERIFIED]',bid,'revision='+revision,'sample_only='+str(bid in sample_ids),flush=True)
                continue
            download=work/'downloads'/bid;download.mkdir(parents=True)
            driver.execute_cdp_cmd('Page.setDownloadBehavior',{'behavior':'allow','downloadPath':str(download.resolve())})
            grids=driver.execute_script("return Ext.ComponentQuery.query('grid').filter(c=>c.getUploader).map(c=>({id:c.getId(),records:c.getStore().getRange().map(r=>r.data)}))")
            targets=[(g,r) for g in grids for r in g['records'] if r.get('hashValue')]
            if not 1<=len(targets)<=30:raise RuntimeError('No official hashed core document list')
            if len({r['name'] for _,r in targets})!=len(targets):raise RuntimeError('Ambiguous core filenames')
            targets.sort(key=lambda item:0 if '입찰공고문' in item[1]['name'] else 1)
            native_json=json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            native_sha=hashlib.sha256(native_json.encode('utf-8')).hexdigest()
            prior=prior_records.get((bid,native_sha,revision))
            if prior and reusable_core_record(prior[2],row,revision,targets):
                reused=json.loads(json.dumps(prior[2],ensure_ascii=False))
                reused.update({'srm_id':str(row['id']),'native_source_record':row,'native_source_sha256':native_sha,'official_title':title,
                    'evidence_reused':True,'evidence_reused_from_manifest':prior[1],
                    'official_metadata_rechecked_at':datetime.now(timezone(timedelta(hours=9))).isoformat(),
                    'detail_lifecycle_fields':driver.execute_script("return Ext.ComponentQuery.query('*').filter(c=>c.getFieldLabel&&/공고상태|진행상태|입찰상태/.test(c.getFieldLabel())).map(c=>({label:c.getFieldLabel(),value:c.getValue?String(c.getValue()):null,text:c.getRawValue?String(c.getRawValue()):null}))")})
                records.append(reused);print('[CORE_REUSED]',bid,'revision='+revision,'documents='+str(len(targets)),flush=True)
                if popup!=main_handle:driver.close()
                driver.switch_to.window(main_handle)
                continue
            target_dir=verified/bid;target_dir.mkdir();files=[]
            for grid,metadata in targets:
                check(12);name=safe_name(metadata['name']);before={p.name for p in download.iterdir()}
                driver.execute_script("var g=Ext.getCmp(arguments[0]),r=g.getStore().getRange().filter(r=>r.get('name')===arguments[1]);if(r.length!==1)throw 'Ambiguous file';g.getUploader().download(r[0]);",grid['id'],name)
                wait_until=min(time.monotonic()+12,deadline-8);saved=None;previous=None;stable=0
                while time.monotonic()<wait_until:
                    additions=[p for p in download.iterdir() if p.is_file() and p.name not in before and p.suffix!='.crdownload']
                    if len(additions)==1 and not list(download.glob('*.crdownload')):
                        state=(additions[0].name,additions[0].stat().st_size);stable=stable+1 if state==previous else 0;previous=state
                        if stable>=2:saved=additions[0];break
                    time.sleep(.4)
                if saved is None:raise RuntimeError('Native core download did not complete: bid='+bid+' file='+name+'; no fallback to unrelated files')
                content=saved.read_bytes();digest=verify_payload(content,metadata);canonical=target_dir/name;shutil.move(str(saved),str(canonical))
                files.append({'name':name,'relative_path':str((Path('attachments/kepco-core')/stamp/bid/name)),'bytes':len(content),'sha256':digest,'official_sha256_base64':metadata['hashValue'],'official_size':metadata['size']})
            notices=[f for f in files if re.match(r'^(?:[0-9]+\.\s*)?(?:\[공고용\]\s*)?(?:공사전자입찰공고|입찰공고문)(?:[ (._]|$)', f['name'])]
            if len(notices)!=1:raise RuntimeError('Official notice document ambiguous')
            notice=target_dir/notices[0]['name'];check(10)
            if notice.suffix.lower()=='.hwpx':
                text=read_hwpx_notice_text(notice)
            else:
                proc=subprocess.run([str(ROOT/'.venv/bin/hwp5txt'),str(notice)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=min(15,max(1,int(deadline-time.monotonic()-5))))
                if proc.returncode:raise RuntimeError('Official notice text conversion failed')
                text=proc.stdout.decode('utf-8')
            if normalized_notice_title(title) not in normalized_notice_title(text):raise RuntimeError('Official notice title mismatch')
            text_file=target_dir/'official_notice.txt';text_file.write_text(text,encoding='utf-8')
            native_json=json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            record={'bid':bid,'srm_id':str(row['id']),'native_source_record':row,'native_source_sha256':hashlib.sha256(native_json.encode('utf-8')).hexdigest(),'official_revision':revision,'official_revision_verified':True,'official_title':title,'title_verified':True,'hwp_relative_path':str(Path('kepco-core')/stamp/bid/notice.name),'hwp_sha256':notices[0]['sha256'],'text_relative_path':str(Path('attachments/kepco-core')/stamp/bid/text_file.name),'text_sha256':hashlib.sha256(text_file.read_bytes()).hexdigest(),'core_files':files,'core_files_complete':True,'common_files_verified':False}
            record['detail_lifecycle_fields']=driver.execute_script("return Ext.ComponentQuery.query('*').filter(c=>c.getFieldLabel&&/공고상태|진행상태|입찰상태/.test(c.getFieldLabel())).map(c=>({label:c.getFieldLabel(),value:c.getValue?String(c.getValue()):null,text:c.getRawValue?String(c.getRawValue()):null}))")
            records.append(record);print('[CORE_VERIFIED]',bid,'revision='+revision,'documents='+str(len(files)),flush=True)
            if popup!=main_handle:driver.close()
            driver.switch_to.window(main_handle)
    except Exception as exc:errors.append(type(exc).__name__+': '+str(exc)[:800])
    finally:
        if driver is not None:
            try:driver.quit()
            except Exception:pass
    destination=OUT/'attachments/kepco-core'/stamp;destination.parent.mkdir(parents=True,exist_ok=True);verified.rename(destination)
    report={'schema':'KEPCO_VERIFIED_DETAIL_NO_SEND_V1','generated_at':datetime.now(timezone(timedelta(hours=9))).isoformat(),'source_collected_at':started.isoformat(),'production_send_allowed':False,'source_list_complete':source_complete,'official_list_total':total,'source_list_rows':len(raw),'candidate_count':len(candidates) if source_complete else None,'processed_candidates':len(records),'batch_scope_complete':source_complete and watch_complete and not errors and len(records)==len(candidates) and len(lifecycle_cancels)==len(cancel_candidates),'core_detail_exercised':bool(records),'records':records,'errors':errors,'remaining_target_ids':[r['announceNo'] for _,r in candidates+cancel_candidates if r['announceNo'] not in {x['bid'] for x in records+lifecycle_cancels}],'scope':'hashed core notice documents only; common attachments and production lifecycle not approved','production_ready':False}
    native={'schema':'KEPCO_NATIVE_PUBLIC_LIST_V1','source_collected_at':started.isoformat(),'source_list_complete':source_complete,'official_list_total':total,'rows':raw,'public_codebooks':public_codebooks}
    native_raw=json.dumps(native,ensure_ascii=False,sort_keys=True,indent=2).encode('utf-8')
    native_target=OUT/'data'/('KEPCO_NATIVE_PUBLIC_LIST_'+stamp+'.json')
    native_tmp=work/'native-list.tmp';native_tmp.write_bytes(native_raw);native_tmp.rename(native_target)
    report['attempted_ids']=attempted;report['source_page_size']=source_page_size;report['pagination_attempts']=pagination_attempts;report['owned_watch_ids']=sorted(watch_ids);report['source_search_days']=search_days;report['source_watch_complete']=watch_complete;report['lifecycle_cancel_records']=lifecycle_cancels;report['lifecycle_cancel_candidate_count']=len(cancel_candidates)
    report['native_list_relative_path']='data/'+native_target.name;report['native_list_sha256']=hashlib.sha256(native_raw).hexdigest()
    target=OUT/'data'/('KEPCO_VERIFIED_DETAIL_NO_SEND_'+stamp+'.json');temp=work/'manifest.tmp';temp.write_text(json.dumps(report,ensure_ascii=False,indent=2));temp.rename(target)
    print('[MANIFEST]',target,flush=True)
    if errors:raise RuntimeError('Core verification incomplete: '+errors[0])
if __name__=='__main__':main()