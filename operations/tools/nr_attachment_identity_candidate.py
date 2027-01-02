"""Fail-closed attachment identity evidence for an isolated NO_SEND collector.
No network, scheduler, persistence, archive reuse, or production integration.
A successful result is only a candidate mapping, not an integrity PASS.
Caller must supply a trusted, locked, isolated per-run directory and independently
verify the complete official attachment listing and revision. No archive deduplication
or historical file deletion is authorized by this helper.
Synthetic fixture checks: same-name collision; rejection of skipped/failed fresh
transfer, missing/mismatched revision, incomplete/conflicting identities, duplicate
transfer, manifest size/hash mismatch, extra file, tampering, and symlink (13/13).
Actual official responses, real archive consumer compatibility and production
integration have not been verified.
"""
import hashlib
import os
import re
from pathlib import Path

def verify_mapping(bid, revision, links, downloads, directory, source_files):
    """links: parsed official (file_id, original_name, dir_id) triples.
    downloads: successful *current invocation* (link, destination) pairs.
    source_files: independently recorded name/bytes/sha256 of current files.
    Any ambiguity or missing current download evidence raises ValueError.
    """
    def need(condition, reason):
        if not condition:
            raise ValueError(reason)

    need(isinstance(bid, str) and re.fullmatch(r"\d{4}-\d{2}-\d{6}-\d{2}", bid), "invalid notice key")
    need(isinstance(revision, str) and re.fullmatch(r"\d{2}", revision) and bid.rsplit("-",1)[1] == revision, "unverified revision")
    def triple(value):
        need(isinstance(value,(tuple,list)) and len(value)==3 and all(isinstance(x,str) and x.strip() and not any(ord(c)<32 for c in x) for x in value), "missing attachment identity")
        return tuple(value)
    expected = [triple(x) for x in links]
    need(expected and len(set(expected))==len(expected), "missing or duplicate official links")
    need(len({(x[0],x[2]) for x in expected})==len(expected), "conflicting attachment identity")
    need(len(downloads)==len(expected)==len(source_files), "incomplete current download evidence")
    root=Path(directory)
    need(root.is_dir() and not root.is_symlink() and root.name==bid, "invalid attachment directory")
    root=root.resolve()
    manifest={}
    for item in source_files:
        need(isinstance(item,dict) and isinstance(item.get("name"),str) and isinstance(item.get("bytes"),int) and not isinstance(item.get("bytes"),bool) and item["bytes"]>0 and isinstance(item.get("sha256"),str) and re.fullmatch(r"[0-9a-f]{64}",item["sha256"]), "invalid source manifest")
        name=item["name"]
        need(name not in manifest and Path(name).name==name and name not in (".",".."), "duplicate or unsafe manifest name")
        manifest[name]=item
    need(len({name.casefold() for name in manifest})==len(manifest), "case-colliding manifest names")
    need(set(p.name for p in root.iterdir())==set(manifest), "unaccounted directory evidence")
    seen_links=set();seen_names=set();result=[]
    for raw_link, raw_path in downloads:
        link=triple(raw_link);p=Path(raw_path)
        need(link in expected and link not in seen_links, "unexpected or repeated download")
        need(not p.is_symlink() and p.is_file() and p.resolve().parent==root, "invalid destination")
        name=p.name
        need(name in manifest and name not in seen_names, "missing or repeated destination")
        item=manifest[name]
        with p.open("rb") as stream:
            before=os.fstat(stream.fileno())
            need(before.st_size==item["bytes"], "size mismatch")
            sha=hashlib.sha256()
            for chunk in iter(lambda:stream.read(1024*1024), b""):
                sha.update(chunk)
            after=os.fstat(stream.fileno())
            final=p.stat()
        need((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)==(final.st_dev,final.st_ino,final.st_size,final.st_mtime_ns,final.st_ctime_ns), "file changed while reading")
        need(sha.hexdigest()==item["sha256"], "content mismatch")
        seen_links.add(link);seen_names.add(name)
        result.append({"bid":bid,"official_revision":revision,"official_file_id":link[0],"official_original_name":link[1],"official_directory_id":link[2],"name":name,"bytes":item["bytes"],"sha256":item["sha256"]})
    need(seen_links==set(expected) and seen_names==set(manifest), "incomplete mapping")
    return sorted(result,key=lambda x:(x["official_file_id"],x["official_directory_id"],x["official_original_name"]))
