import g2b_request_cache
g2b_request_cache.cached_request=lambda request,log:request
from g2b_api02 import install,BASE,OPS
from requests.exceptions import Timeout
query=dict(serviceKey='synthetic',inqryDiv=1,inqryBgnDt='202601010000',inqryEndDt='202601010010',type='json')
counts={}
def fake(u,p,timeout=25):
 op=u.rsplit('/',1)[-1];counts[op]=counts.get(op,0)+1
 if op=='getBidPblancListInfoCnstwk02':return [dict(bidNtceNo='SYNTHETIC'+p['indstrytyCd'],bidNtceOrd='000')]
 return []
wrapped=install(fake,lambda s:None)
for n in range(5):wrapped(BASE+'getBidPblancListInfoCnstwk02',dict(query,indstrytyCd=str(n)))
assert all(counts[op]==1 for op in OPS),counts
print('FIVE_INDUSTRIES: detail requests 20 -> 4 with short cache disabled')
calls=[]
def fallback(u,p,timeout=25):
 op=u.rsplit('/',1)[-1]
 if op=='getBidPblancListInfoCnstwk02':return [dict(bidNtceNo='SYNTHETIC'+p['indstrytyCd'],bidNtceOrd='000')]
 if op==OPS[1]:
  if p.get('inqryDiv')==1:raise Timeout()
  calls.append(p['bidNtceNo']);return []
 return []
w=install(fallback,lambda s:None)
for n in range(2):w(BASE+'getBidPblancListInfoCnstwk02',dict(query,indstrytyCd=str(n)))
assert calls==['SYNTHETIC0','SYNTHETIC1'],calls
print('FALLBACK_SCOPE_OK')
