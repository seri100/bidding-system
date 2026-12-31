#!/usr/bin/env python3
"""Publish a minimal, read-only server health snapshot. No commands from Drive."""
import argparse, datetime as dt, fcntl, json, os, re, shutil, subprocess, tempfile
from pathlib import Path

KST = dt.timezone(dt.timedelta(hours=9))
HOME = Path.home()
BASE = HOME / '.local/state/bid-status-bridge'
SAFE_STATES = {'active','inactive','failed','activating','deactivating','reloading','not-found','loaded','masked','enabled','disabled','static','indirect','generated','success','exit-code','timeout','signal','start-limit-hit','unknown','dead','running','waiting','elapsed','exited','resource','resources','protocol','watchdog','core-dump','condition','oom-kill'}
UNIT_RE = re.compile(r'^[a-zA-Z0-9_.@-]+\.(timer|service)$')

def run(args, timeout=15):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 125, ''

def collect_units(role):
    rc, out = run(['systemctl','list-unit-files','--no-legend','--no-pager','--type=timer,service'])
    if rc: return {'observed':False,'units':{}}
    names = []
    for line in out.splitlines():
        name = line.split()[0] if line.split() else ''
        if not UNIT_RE.fullmatch(name): continue
        if name in ('ssh.service','sshd.service','tailscaled.service','cron.service') or (role=='A' and name.startswith(('main_send.','lh6-','bid-nr','bid-d2b','exroad','bid_elec','kepco','water','kiscon'))) or (role=='B' and name.startswith(('bid-b-','bid-sync.','g2b-notice-watch.'))):
            names.append(name)
    result = {}
    for name in sorted(set(names))[:80]:
        rc, val = run(['systemctl','show',name,'--property=LoadState,ActiveState,SubState,UnitFileState,Result,ExecMainStatus,LastTriggerUSec,NextElapseUSecRealtime','--no-pager'])
        fields = {}
        if not rc:
            for line in val.splitlines():
                k, _, v = line.partition('=')
                if k in ('LoadState','ActiveState','SubState','UnitFileState','Result'):
                    fields[k] = v if v in SAFE_STATES else 'unknown'
                elif k == 'ExecMainStatus' and re.fullmatch(r'-?\d{1,6}', v): fields[k] = int(v)
                elif k in ('LastTriggerUSec','NextElapseUSecRealtime') and len(v)<80 and re.fullmatch(r'[A-Za-z0-9 :+\-./]+',v): fields[k] = v
        result[name] = fields or {'observed':False}
    return {'observed':True,'units':result}

def notice():
    p = HOME/'g2b-notice-watch/status.json'
    try:
        data = json.loads(p.read_text())
        result = {'status':data.get('status') if data.get('status') in ('ok','partial','incomplete') else 'unknown'}
        for k in ('started_at','finished_at','last_success_at'):
            v=data.get(k)
            if isinstance(v,str):
                t=dt.datetime.fromisoformat(v)
                if t.tzinfo: result[k]=t.isoformat()
        for k in ('recent_7d_covered','no_send'):
            if isinstance(data.get(k),bool): result[k]=data[k]
        for k in ('new_or_modified','pages'):
            if type(data.get(k)) is int and 0<=data[k]<=100000: result[k]=data[k]
        return result
    except (OSError,ValueError,TypeError,AttributeError): return {'status':'unobserved'}

def collect(role):
    d=shutil.disk_usage('/')
    try: uptime=int(float(Path('/proc/uptime').read_text().split()[0]))
    except (ValueError,OSError,IndexError): uptime=None
    return {'schema':1,'role':role,'observed_at':dt.datetime.now(KST).isoformat(), 'uptime_seconds':uptime,'root_disk_used_pct':round(100*d.used/d.total,1),'root_disk_free_mib':d.free//(1024*1024),'services':collect_units(role),'g2b_notice':notice() if role=='B' else None,'scope':'operational metadata only; service success is not data-integrity verification'}

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--role',choices=['A','B'],required=True); parser.add_argument('--remote',default='bid-status-onedrive'); parser.add_argument('--publish',action='store_true'); args=parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,40}',args.remote): parser.error('Invalid remote name')
    os.umask(0o077); BASE.mkdir(parents=True,exist_ok=True)
    with (BASE/'lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return 0
        payload=json.dumps(collect(args.role),ensure_ascii=False,indent=2)+'\n'
        with tempfile.NamedTemporaryFile(mode='w',dir=BASE,delete=False,encoding='utf-8') as f:
            f.write(payload); name=f.name
        dest=BASE/'status.json'; os.replace(name,dest)
        if not args.publish: print('LOCAL SNAPSHOT OK'); return 0
        rc, remotes=run(['rclone','listremotes','--long'])
        matches=[line.split() for line in remotes.splitlines() if len(line.split())>=2 and line.split()[0].rstrip(':')==args.remote]
        if rc or len(matches)!=1 or matches[0][1].lower() != 'onedrive':
            print('ONEDRIVE REMOTE NOT VERIFIED; UPLOAD BLOCKED'); return 3
        remote=f'{args.remote}:BidServerStatus-{args.role}/status.json'
        flags=['--contimeout','10s','--timeout','30s','--retries','2','--low-level-retries','2']
        rc,_=run(['rclone','copyto',str(dest),remote,*flags],timeout=100)
        if rc: print('UPLOAD FAILED',rc); return 1
        rc,readback=run(['rclone','cat',remote,*flags],timeout=100)
        if rc or readback!=payload.strip(): print('READBACK FAILED'); return 2
        print('UPLOAD AND READBACK OK'); return 0
if __name__=='__main__': raise SystemExit(main())
