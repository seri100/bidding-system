#!/usr/bin/env python3
"""Publish a minimal, read-only server health snapshot. No commands from Drive."""
import argparse, configparser, datetime as dt, fcntl, hashlib, json, pwd
import os, re, shutil, socket, stat, subprocess, tempfile, time, uuid
from pathlib import Path

KST = dt.timezone(dt.timedelta(hours=9))
HOME = Path.home()
BASE = HOME / '.local/state/bid-status-bridge'
SAFE_STATES = {'active','inactive','failed','activating','deactivating','reloading','not-found','loaded','masked','enabled','disabled','static','indirect','generated','success','exit-code','timeout','signal','start-limit-hit','unknown','dead','running','waiting','elapsed','exited','resource','resources','protocol','watchdog','core-dump','condition','oom-kill'}
REMOTE = "bid-status-onedrive"
APP_SCOPES = {"Files.ReadWrite.AppFolder", "offline_access"}
COLLECT_DEADLINE_SECONDS = 120
UNIT_RE = re.compile(r'^[a-zA-Z0-9_.@-]+\.(timer|service)$')

def run_bytes(args, timeout=15, env=None):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout, check=False, env=env)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 125, b''


def run(args, timeout=15, env=None):
    rc, raw = run_bytes(args, timeout, env)
    return rc, raw.decode("utf-8", errors="replace").strip()


def config_ok(path, drive_id, root_id, client_id):
    """Fail closed for absent, broad, ambiguous or unverified configuration.

    The declaring scopes are not proof of the granted OAuth scopes. Before
    activation, an administrator must verify the actual consent and the pinned
    drive and app folder IDs using authenticated provider metadata. Encrypted
    or shared configs are deliberately unsupported by this candidate.
    """
    if not path or not drive_id or not root_id or not client_id:
        return False
    try:
        p = Path(path)
        if not p.is_absolute() or p.is_symlink() or p.parent.is_symlink():
            return False
        info, parent = p.stat(), p.parent.stat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or parent.st_uid != os.getuid()
                or parent.st_mode & 0o077 or info.st_size > 128*1024):
            return False
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        with p.open(encoding="utf-8") as f:
            parser.read_file(f)
        if parser.sections() != [REMOTE] or parser.defaults():
            return False
        r = parser[REMOTE]
        return (r.get("type") == "onedrive"
                and set(r.get("access_scopes", "").split()) == APP_SCOPES
                and r.get("drive_id") == drive_id
                and r.get("root_folder_id") == root_id
                and r.get("client_id") == client_id
                and r.get("drive_type") in {"personal", "business", "documentLibrary"}
                and bool(r.get("token")))
    except (OSError, UnicodeError, configparser.Error, ValueError):
        return False


def rclone_env():
    # No inherited rclone remote/scope/backend overrides.
    return {k: v for k, v in os.environ.items() if not k.upper().startswith("RCLONE_")}


def atomic_bytes(dest, content):
    fd, name = tempfile.mkstemp(dir=dest.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, dest)
        dirfd = os.open(dest.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def collect_units(role):
    """Observe actual system units and timer targets, not uninstantiated templates.

    A template name such as example@.service is not an execution target. An
    instance may be absent from list-unit-files and currently unloaded, so
    use the configured timer's Unit property as well as loaded units.
    This is system manager scope only; failure is partial, never inferred OK.
    """
    deadline = time.monotonic() + COLLECT_DEADLINE_SECONDS

    def query(args):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return 125, ""
        return run(args, timeout=min(15, remaining))

    def allowed(name):
        return (UNIT_RE.fullmatch(name) is not None
                and not name.endswith(("@.service", "@.timer"))
                and (name in ("ssh.service", "sshd.service", "tailscaled.service", "cron.service")
                     or (role == "A" and name.startswith(("main_send.", "lh6-", "bid-nr", "bid-d2b", "exroad", "bid_elec", "kepco", "water", "kiscon")))
                     or (role == "B" and name.startswith(("bid-b-", "bid-sync.", "g2b-notice-watch.")))))

    names = set()
    complete = True
    for args in (
        ["systemctl", "list-unit-files", "--no-legend", "--no-pager", "--type=timer,service"],
        ["systemctl", "list-units", "--all", "--plain", "--no-legend", "--no-pager", "--type=timer,service"],
    ):
        rc, out = query(args)
        if rc:
            complete = False
            continue
        for line in out.splitlines():
            words = line.split()
            if words and words[0] == "●":
                words = words[1:]
            if words and allowed(words[0]):
                names.add(words[0])

    # Query timer target before selecting concrete service names. Do not
    # synthesize a service name from a template or use an arbitrary target.
    for timer in sorted(n for n in names if n.endswith(".timer"))[:80]:
        rc, target = query(["systemctl", "show", timer, "--property=Unit", "--value", "--no-pager"])
        if rc or not target.endswith(".service") or not allowed(target):
            complete = False
        else:
            names.add(target)

    result = {}
    unique = sorted(names)
    complete = complete and len(unique) <= 80
    for name in unique[:80]:
        rc, val = query(["systemctl", "show", name, "--property=LoadState,ActiveState,SubState,UnitFileState,Result,ExecMainStatus,LastTriggerUSec,NextElapseUSecRealtime", "--no-pager"])
        fields = {}
        if not rc:
            for line in val.splitlines():
                k, _, v = line.partition("=")
                if k in ("LoadState", "ActiveState", "SubState", "UnitFileState", "Result"):
                    fields[k] = v if v in SAFE_STATES or (k == "SubState" and v == "start") else "unknown"
                elif k == "ExecMainStatus" and re.fullmatch(r"-?\d{1,6}", v):
                    fields[k] = int(v)
                elif k in ("LastTriggerUSec", "NextElapseUSecRealtime") and len(v) < 80 and re.fullmatch(r"[A-Za-z0-9 :+\-./]+", v):
                    fields[k] = v
        if any(fields.get(k, "unknown") == "unknown" for k in ("LoadState", "ActiveState", "SubState")):
            complete = False
        result[name] = fields or {"observed": False}
    return {"observed": complete, "units": result}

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

def publish(args, dest, payload, run_id):
    """Local receipt includes no hostnames, paths, credentials or contents."""
    receipt = {"run_id":run_id, "role":args.role, "sha256":hashlib.sha256(payload).hexdigest(),
               "started_at":dt.datetime.now(KST).isoformat(), "state":"started"}
    def mark(state):
        receipt["state"] = state
        receipt["updated_at"] = dt.datetime.now(KST).isoformat()
        atomic_bytes(BASE/"publication.json", (json.dumps(receipt)+"\n").encode())
        print(json.dumps(receipt), flush=True)
    mark("started")
    if (args.remote != REMOTE or not args.expected_hostname or not args.expected_user
            or socket.gethostname() != args.expected_hostname
            or pwd.getpwuid(os.geteuid()).pw_name != args.expected_user
            or not config_ok(args.config, args.approved_drive_id, args.approved_app_root_id, args.approved_client_id)):
        mark("blocked")
        return 3
    env = rclone_env()
    prefix = ["rclone", "--config", args.config]
    rc, remotes = run(prefix+["listremotes","--long"], env=env)
    matches = [line.split() for line in remotes.splitlines()
               if len(line.split())>=2 and line.split()[0].rstrip(":")==REMOTE]
    if rc or len(matches)!=1 or matches[0][1].lower()!="onedrive":
        mark("blocked")
        return 3
    remote = f"{REMOTE}:BidServerStatus-{args.role}/status.json"
    flags = ["--contimeout","10s","--timeout","30s","--retries","2","--low-level-retries","2"]
    rc,_ = run_bytes(prefix+["copyto",str(dest),remote]+flags, timeout=100, env=env)
    if rc:
        mark("upload_unverified")
        return 1
    rc,readback = run_bytes(prefix+["cat",remote]+flags, timeout=100, env=env)
    if rc or readback!=payload:
        mark("readback_unverified")
        return 2
    mark("upload_readback_ok")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=["A","B"], required=True)
    parser.add_argument("--remote", default=REMOTE, choices=[REMOTE])
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--config", help="Dedicated private rclone config, not a shared config")
    parser.add_argument("--expected-hostname")
    parser.add_argument("--expected-user")
    parser.add_argument("--approved-drive-id")
    parser.add_argument("--approved-app-root-id")
    parser.add_argument("--approved-client-id")
    args = parser.parse_args()
    os.umask(0o077)
    BASE.mkdir(parents=True, exist_ok=True)
    st = BASE.stat()
    if BASE.is_symlink() or st.st_uid != os.getuid() or st.st_mode & 0o077:
        print("PRIVATE STATE DIRECTORY REQUIRED", flush=True)
        return 3
    with (BASE/"lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print("SKIPPED LOCK BUSY", flush=True)
            return 75
        payload = (json.dumps(collect(args.role), ensure_ascii=False, indent=2)+"\n").encode("utf-8")
        dest = BASE/"status.json"
        atomic_bytes(dest, payload)
        if not args.publish:
            print("LOCAL SNAPSHOT OK")
            return 0
        return publish(args, dest, payload, uuid.uuid4().hex)


if __name__=="__main__":
    raise SystemExit(main())
