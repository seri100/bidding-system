"""Candidate: deterministic immutable road notice object paths; no live writes."""
from pathlib import Path
import re, uuid, json, hashlib

HELPER = "def storage_prefix(bid, revision, native, identity, native_file, text_file):\n if not isinstance(bid,str) or not re.fullmatch(r'\\d{9}',bid):raise ValueError('Invalid storage notice')\n rev=native.get('official_revision')\n if type(rev) is not int or not 1<=rev<=999 or revision!=str(rev).zfill(3) or native.get('public_notice_number')!=bid or native.get('source_identity_verified') is not True or native.get('official_revision_verified') is not True:raise ValueError('Unverified storage revision')\n identifiers=[]\n for obj,key in [(native,'noti_id'),(native,'noti_cont_id'),(identity,'file_grp_cd'),(identity,'file_att_id')]:\n  value=obj.get(key)\n  if not isinstance(value,str) or str(uuid.UUID(value))!=value:raise ValueError('Invalid storage identifier')\n  identifiers.append(value)\n name=identity.get('name')\n if not isinstance(name,str) or Path(name).name!=name or '/' in name or '\\\\' in name or Path(name).suffix.lower() not in ('.hwp','.hwpx'):raise ValueError('Invalid storage name')\n if identity.get('official_response_metadata_verified') is not True or identity.get('official_size_verified') is not True:raise ValueError('Unverified storage metadata')\n material=[]\n for obj,limit in [(native_file,64*1024*1024),(text_file,4*1024*1024)]:\n  size=obj.get('bytes'); digest=obj.get('sha256')\n  if type(size) is not int or not 0<size<=limit or not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest):raise ValueError('Invalid storage size/hash')\n  material.extend([size,digest])\n if identity.get('bytes')!=native_file['bytes'] or identity.get('sha256')!=native_file['sha256']:raise ValueError('Storage metadata mismatch')\n key=hashlib.sha256(json.dumps(['ROAD_NOTICE_OBJECT_V1',bid,revision,*identifiers,name,*material],ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()\n return ('attachments','road-notice','_objects_v1',key,bid)\n"

def storage_prefix(bid, revision, native, identity, native_file, text_file):
 if not isinstance(bid,str) or not re.fullmatch(r'\d{9}',bid):raise ValueError('Invalid storage notice')
 rev=native.get('official_revision')
 if type(rev) is not int or not 1<=rev<=999 or revision!=str(rev).zfill(3) or native.get('public_notice_number')!=bid or native.get('source_identity_verified') is not True or native.get('official_revision_verified') is not True:raise ValueError('Unverified storage revision')
 identifiers=[]
 for obj,key in [(native,'noti_id'),(native,'noti_cont_id'),(identity,'file_grp_cd'),(identity,'file_att_id')]:
  value=obj.get(key)
  if not isinstance(value,str) or str(uuid.UUID(value))!=value:raise ValueError('Invalid storage identifier')
  identifiers.append(value)
 name=identity.get('name')
 if not isinstance(name,str) or Path(name).name!=name or '/' in name or '\\' in name or Path(name).suffix.lower() not in ('.hwp','.hwpx'):raise ValueError('Invalid storage name')
 if identity.get('official_response_metadata_verified') is not True or identity.get('official_size_verified') is not True:raise ValueError('Unverified storage metadata')
 material=[]
 for obj,limit in [(native_file,64*1024*1024),(text_file,4*1024*1024)]:
  size=obj.get('bytes'); digest=obj.get('sha256')
  if type(size) is not int or not 0<size<=limit or not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest):raise ValueError('Invalid storage size/hash')
  material.extend([size,digest])
 if identity.get('bytes')!=native_file['bytes'] or identity.get('sha256')!=native_file['sha256']:raise ValueError('Storage metadata mismatch')
 key=hashlib.sha256(json.dumps(['ROAD_NOTICE_OBJECT_V1',bid,revision,*identifiers,name,*material],ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()
 return ('attachments','road-notice','_objects_v1',key,bid)

def producer_patch(s):
 def replace(old,new):
  nonlocal s
  if '\n' in old or '\n' in new:
   import textwrap
   lines=s.split('\n');n=len(old.split('\n'));normalized=textwrap.dedent(old)
   matches=[i for i in range(len(lines)-n+1) if textwrap.dedent('\n'.join(lines[i:i+n]))==normalized]
   assert len(matches)==1,(old,len(matches))
   i=matches[0];indent=lines[i][:len(lines[i])-len(lines[i].lstrip(' '))]
   lines[i:i+n]=textwrap.indent(textwrap.dedent(new),indent).split('\n')
   s='\n'.join(lines)
  else:
   assert s.count(old)==1,old
   s=s.replace(old,new)
 replace('def publish(source,relative,expected):',HELPER+'\ndef publish(source,relative,expected):')
 replace(" target=OUT/relative\n if OUT.resolve() not in target.resolve().parents:raise RuntimeError('Export path escapes outbox')\n if digest(source)!=expected:raise RuntimeError('Document changed before export')"," target=OUT/relative\n if OUT.resolve() not in target.resolve().parents or target.resolve()!=OUT.resolve()/relative:raise RuntimeError('Export path escapes outbox or aliases another path')\n if digest(source)!=expected:raise RuntimeError('Document changed before export')\n if target.exists():\n  if not target.is_file() or target.stat().st_size!=source.stat().st_size or digest(target)!=expected:raise RuntimeError('Immutable document export collision')\n  return {'relative_path':str(relative),'bytes':target.stat().st_size,'sha256':expected}")
 old="    relative=Path('attachments/road-notice')/run.name/bid/name\n    native=publish(source,relative,identity['sha256'])\n    text=source.with_suffix('.txt')"
 replace(old,"    text=source.with_suffix('.txt')")
 replace("    exported_text=publish(text,relative.with_suffix('.txt'),digest(text))","    native_meta={'bytes':source.stat().st_size,'sha256':identity['sha256']}\n    text_meta={'bytes':text.stat().st_size,'sha256':digest(text)}\n    prefix=storage_prefix(bid,row['bid_ord'],row['native_identity'],identity,native_meta,text_meta)\n    relative=Path(*prefix)/name\n    native=publish(source,relative,native_meta['sha256'])\n    exported_text=publish(text,relative.with_suffix('.txt'),text_meta['sha256'])")
 replace("'native_file':native,'text_file':exported_text,","'native_file':native,'text_file':exported_text,'storage_layout':'identity_bound_v1',")
 return s

def reader_patch(s):
 def replace(old,new):
  nonlocal s
  if '\n' in old or '\n' in new:
   import textwrap
   lines=s.split('\n');n=len(old.split('\n'));normalized=textwrap.dedent(old)
   matches=[i for i in range(len(lines)-n+1) if textwrap.dedent('\n'.join(lines[i:i+n]))==normalized]
   assert len(matches)==1,(old,len(matches))
   i=matches[0];indent=lines[i][:len(lines[i])-len(lines[i].lstrip(' '))]
   lines[i:i+n]=textwrap.indent(textwrap.dedent(new),indent).split('\n')
   s='\n'.join(lines)
  else:
   assert s.count(old)==1,old
   s=s.replace(old,new)
 replace('def artifact(root,item,prefix,limit):',HELPER+'\ndef artifact(root,item,prefix,limit):')
 replace("   prefix=('attachments','road-notice',run,bid)\n   native_file=record.get('native_file') or {};text_file=record.get('text_file') or {}\n   p=artifact(root,native_file,prefix,64*1024*1024);t=artifact(root,text_file,prefix,4*1024*1024)","   native_file=record.get('native_file') or {};text_file=record.get('text_file') or {}\n   layout=record.get('storage_layout')\n   if layout is None:\n    prefix=('attachments','road-notice',run,bid)\n   elif layout=='identity_bound_v1':\n    prefix=storage_prefix(bid,record['official_revision'],native,identity,native_file,text_file)\n    for obj,expected in [(native_file,name),(text_file,Path(name).with_suffix('.txt').name)]:\n     rel=Path(obj.get('relative_path',''))\n     require(rel.parts==prefix+(expected,), 'Object path/identity differs')\n     require((root/rel).resolve()==root.resolve()/rel,'Object path aliases another path')\n   else:raise Hold('Unknown storage layout')\n   p=artifact(root,native_file,prefix,64*1024*1024);t=artifact(root,text_file,prefix,4*1024*1024)")
 return s


def _selftest():
 import copy
 from tempfile import TemporaryDirectory
 bid='209900001'
 native={'official_revision':1,'public_notice_number':bid,'source_identity_verified':True,'official_revision_verified':True,'noti_id':str(uuid.UUID(int=1)),'noti_cont_id':str(uuid.UUID(int=2))}
 identity={'file_grp_cd':str(uuid.UUID(int=3)),'file_att_id':str(uuid.UUID(int=4)),'name':'notice.hwp','official_response_metadata_verified':True,'official_size_verified':True,'bytes':10,'sha256':'a'*64}
 native_file={'bytes':10,'sha256':'a'*64}
 text_file={'bytes':20,'sha256':'b'*64}
 args=[bid,'001',native,identity,native_file,text_file]
 expected=storage_prefix(*args)
 assert expected==storage_prefix(*copy.deepcopy(args))
 count=1
 for idx,k,v in [(2,'noti_id',str(uuid.UUID(int=6))),(2,'noti_cont_id',str(uuid.UUID(int=7))),(3,'file_grp_cd',str(uuid.UUID(int=8))),(3,'file_att_id',str(uuid.UUID(int=9))),(3,'name','other.hwp'),(5,'bytes',21),(5,'sha256','c'*64)]:
  a=copy.deepcopy(args);a[idx][k]=v;assert storage_prefix(*a)!=expected;count+=1
 a=copy.deepcopy(args);a[1]='002';a[2]['official_revision']=2;assert storage_prefix(*a)!=expected;count+=1
 a=copy.deepcopy(args);a[0]='209900002';a[2]['public_notice_number']=a[0];assert storage_prefix(*a)!=expected;count+=1
 for idx,k,v in [(2,'source_identity_verified',False),(2,'official_revision_verified',False),(3,'official_size_verified',False),(3,'official_response_metadata_verified',False),(3,'name','../notice.hwp'),(3,'file_att_id','invalid'),(4,'sha256','0'*64),(5,'bytes',0)]:
  a=copy.deepcopy(args);a[idx][k]=v
  try:storage_prefix(*a)
  except ValueError:count+=1
  else:raise AssertionError('Invalid identity accepted')
 # Minimal source-shaped fixtures with the actual one-space indentation style;
 # exercises full-line matching rather than relying on printed indentation.
 producer="""import os, uuid, hashlib, json, re, shutil
from pathlib import Path
OUT=Path('.')
def publish(source,relative,expected):
 target=OUT/relative
 if OUT.resolve() not in target.resolve().parents:raise RuntimeError('Export path escapes outbox')
 if digest(source)!=expected:raise RuntimeError('Document changed before export')
 return {}
def export(rows,candidate_ids,run):
 for row in rows:
  try:
   relative=Path('attachments/road-notice')/run.name/bid/name
   native=publish(source,relative,identity['sha256'])
   text=source.with_suffix('.txt')
   exported_text=publish(text,relative.with_suffix('.txt'),digest(text))
   records.append({'native_file':native,'text_file':exported_text,'x':1})
  except Exception:pass
"""
 reader="""import uuid,hashlib,json,re
from pathlib import Path
def artifact(root,item,prefix,limit):
 return root
def validate(data,root,now,source_name):
 for record in data:
  prefix=('attachments','road-notice',run,bid)
  native_file=record.get('native_file') or {};text_file=record.get('text_file') or {}
  p=artifact(root,native_file,prefix,64*1024*1024);t=artifact(root,text_file,prefix,4*1024*1024)
"""
 for f,source in [(producer_patch,producer),(reader_patch,reader)]:
  result=f(source);compile(result,'candidate','exec');assert 'def storage_prefix' in result and 'identity_bound_v1' in result;count+=1
  # Fail closed on an already changed source, never patch twice.
  try:f(result)
  except AssertionError:count+=1
  else:raise AssertionError('Repatch accepted')
 print(f'{count} synthetic contract tests passed; deployment not tested')
if __name__=='__main__':
 _selftest()
