"""Resolve a stable source and its dependencies without ever running the upstream installer."""
import ast
import http.client
import json
import hashlib
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from builder.adapter import ROOT, digest, imports, need, patch
from native.maintenance import PRODUCT

POLICY=json.loads((ROOT/"policy.json").read_text(encoding="utf-8"))
REPO=POLICY["repo"]
API="https://api.github.com/repos/"
STABLE=re.compile(r"(?:[vV]|release[-_/])?(\d+)\.(\d+)\.(\d+)")
PRE=re.compile(r"(?i)(?:^|[\s_.-])(nightly|alpha|beta|preview|snapshot|dev|rc|pre[- ]?release)(?:\b|\d)")

def get(url, optional=False, limit=8*1024*1024):
    headers={"User-Agent":"SwiftSlate-native-builder", "Accept":"application/vnd.github+json"}
    if url.startswith(API) and os.getenv("GH_TOKEN"):
        headers["Authorization"]="Bearer "+os.environ["GH_TOKEN"]
    for attempt in range(4):
        try:
            req=urllib.request.Request(url,headers=headers)
            with urllib.request.urlopen(req,timeout=45) as r:
                need(urllib.parse.urlparse(r.url).hostname==urllib.parse.urlparse(url).hostname and
                     r.url.startswith("https://"), "UNEXPECTED_REDIRECT")
                body=r.read(limit+1)
                need(0<len(body)<=limit,"DOWNLOAD_SIZE: "+url)
                return body
        except urllib.error.HTTPError as e:
            if optional and e.code==404:
                return None
            if e.code not in (408,429,500,502,503,504,403) or attempt==3:
                raise RuntimeError(f"HTTP {e.code} {url}, rate reset {e.headers.get('X-RateLimit-Reset')}") from e
            delay=min(15,int(e.headers.get("Retry-After","0")) or 2**attempt)
        except (OSError,TimeoutError, http.client.IncompleteRead):
            if attempt==3:
                raise
            delay=2**attempt
        time.sleep(delay)

def api(repo,path="",optional=False):
    body=get(API+repo+path,optional)
    return json.loads(body) if body else None

def pages(path):
    result=[]
    for page in range(1,11):
        batch=api(REPO,f"/{path}?per_page=100&page={page}")
        need(isinstance(batch,list),"API_SHAPE")
        result.extend(batch)
        if len(batch)<100:
            return result
    raise ValueError("PAGINATION_LIMIT: no partial selection allowed")

def choose(releases,tags):
    versions={}
    blocked=set()
    for r in releases:
        tag=r["tag_name"]
        if r["draft"] or r["prerelease"] or PRE.search(r["name"] or ""):
            blocked.add(tag)
        elif (match:=STABLE.fullmatch(tag)):
            versions[tuple(map(int,match.groups()))]=("release",tag)
    for t in tags:
        tag=t["name"]
        if tag not in blocked and (match:=STABLE.fullmatch(tag)):
            versions.setdefault(tuple(map(int,match.groups())),("tag",tag))
    if versions:
        return versions[max(versions)]
    need(not releases and not tags,"NO_STABLE_VERSION: no compatible stable tags")
    return ("manifest",None)

def commit(repo,ref):
    result=api(repo,"/commits/"+urllib.parse.quote(ref,safe=""))
    sha=result["sha"]
    need(re.fullmatch("[0-9a-f]{40}",sha),"INVALID_COMMIT")
    return sha,result["commit"]["message"].splitlines()[0]

def publisher():
    item=POLICY["publisher"]
    repo=item["repo"]
    tag=item["tag"]
    entry=api(repo,"/git/ref/tags/"+tag)["object"]
    if entry["type"]=="tag":
        entry=api(repo,"/git/tags/"+entry["sha"])["object"]
    need(entry["type"]=="commit" and entry["sha"]==item["commit"],"PUBLISHER_PIN_CHANGED")
    for path,pin in item["hashes"].items():
        body=get(f"https://raw.githubusercontent.com/{repo}/{entry['sha']}/{path}")
        need(digest(body)==pin,"PUBLISHER_FILE_CHANGED: "+path)
        if path=="action.yml":
            txt=body.decode()
            fields=re.findall(r"^  ([\w-]+):\s*$",txt.split("inputs:\n",1)[1].split("\nruns:",1)[0],re.M)
            need(set(fields)=={"files","tag","release-title","tag-prefix","keep-releases","prune","dry-run"}
                 and "\noutputs:" not in txt and "using: composite" in txt,"PUBLISHER_INTERFACE_CHANGED")
    print("Verified publisher", tag, entry["sha"], "seven inputs, no outputs")

def tree_files(tree):
    need(not tree.get("truncated"),"SOURCE_TREE_TRUNCATED")
    blobs={t["path"]:t for t in tree["tree"] if t["type"]=="blob" and t["mode"] in ("100644","100755")}
    for path in blobs:
        if re.fullmatch(r"(?i)(requirements.*\.txt|pipfile|pyproject\.toml|poetry\.lock|uv\.lock|setup\.py|environment\.yml)",
                        path.split("/")[-1]):
            raise ValueError("NEW_DEPENDENCY_MANIFEST: "+path)
    def unique(names):
        paths=[p for p in blobs if p.split("/")[-1].lower() in names]
        need(len(paths)==1,"SOURCE_LAYOUT: expected one "+str(names)+" got "+str(paths))
        return paths[0]
    mapping={"SwiftSlate.pyw":unique(["swiftslate.pyw","swiftslate.py"]),
             "commands.json":unique(["commands.json"]), "install.ps1":unique(["install.ps1"]),
             "LICENSE":unique(["license","license.md","license.txt"])}
    return {k:blobs[p] for k,p in mapping.items()}

def source_files(sha):
    lookup=tree_files(api(REPO,f"/git/trees/{sha}?recursive=1"))
    files={}
    for key,blob in lookup.items():
        path=urllib.parse.quote(blob["path"])
        data=get(f"https://raw.githubusercontent.com/{REPO}/{sha}/{path}")
        identity=hashlib.sha1(b"blob %d\0"%len(data)+data).hexdigest()
        need(identity==blob["sha"],"BLOB_MISMATCH: "+key)
        files[key]=data
    return files,lookup

def manifest(files,tag):
    ps=files["install.ps1"].decode("utf-8-sig")
    def value(key):
        found=re.findall(r'(?im)^\s*\$'+key+r'\s*=\s*"([^"]+)"\s*$',ps)
        need(len(found)==1,"MISSING_OR_DUPLICATE: "+key)
        return found[0]
    version=value("appVersion")
    py=value("pythonVersion")
    need(re.fullmatch(r"\d+\.\d+\.\d+",version) and int(version.split('.')[0])==POLICY["major"],
         "APP_VERSION_REVIEW: "+version)
    if tag:
        need(tuple(map(int,STABLE.fullmatch(tag).groups()))==tuple(map(int,version.split("."))),"TAG_VERSION_MISMATCH")
    need(re.fullmatch(r"\d+\.\d+\.\d+",py),"PYTHON_VERSION_FORMAT")
    parts=list(map(int,py.split(".")))
    need(parts>=POLICY["python_min"] and parts[:2]<=POLICY["python_max_minor"],
         "PYTHON_API_REVIEW: "+py)
    pins={}
    for key in ("commands.json","SwiftSlate.pyw","python.zip"):
        entries=re.findall(r'(?im)^\s*"'+re.escape(key)+r'"\s*=\s*"([0-9a-f]{64})"\s*$',ps)
        need(len(entries)==1,"MANIFEST_PIN: "+key)
        pins[key]=entries[0].lower()
        if key!="python.zip":
            need(pins[key]==digest(files[key]),"SOURCE_PIN_MISMATCH: "+key)
    need(digest(files["LICENSE"].replace(b"\r\n",b"\n"))==POLICY["license_sha256"],"LICENSE_REVIEW")
    commands=json.loads(files["commands.json"].decode("utf-8-sig"))
    need(isinstance(commands,list) and commands and all(isinstance(c,dict) and
         c.get("type","ai") in ("ai","replacer-shell","replacer-text") and c.get("trigger")
         for c in commands),"COMMAND_SCHEMA")
    shell=[c for c in commands if c.get("type")=="replacer-shell"]
    need(digest(json.dumps(shell,sort_keys=True).encode())==POLICY["shell_defaults_sha256"],
         "SHELL_DEFAULTS_CHANGED: review new executable commands before shipping")
    return version,py,pins

def runtime(py,pin):
    url=f"https://www.python.org/ftp/python/{py}/python-{py}-embed-amd64.zip"
    raw=get(url,limit=60*1024*1024)
    need(digest(raw)==pin,"RUNTIME_INTEGRITY")
    return raw

def resolve():
    kind,tag=choose(pages("releases"),pages("tags"))
    ref=tag or api(REPO)["default_branch"]
    sha,title=commit(REPO,ref)
    if not tag:
        need(not PRE.search(title),"PRERELEASE_COMMIT")
    files,lookup=source_files(sha)
    version,py,pins=manifest(files,tag)
    raw=files["SwiftSlate.pyw"].decode("utf-8-sig").replace("\r\n","\n")
    adapted=patch(raw,version,POLICY)
    need(patch(adapted,version,POLICY)==adapted,"NON_IDEMPOTENT_ADAPTER")
    info=dict(product=PRODUCT,version=version,revision=POLICY["revision"],profile=POLICY["profile"],
              upstream=REPO,selection=kind,ref=ref,commit=sha,python=py,pins=pins,
              inputs={k:{"path":v["path"],"sha256":digest(files[k]),"blob":v["sha"]} for k,v in lookup.items()},
              imports=imports(ast.parse(raw)),patched_sha256=digest(adapted.encode()),
              publisher=POLICY["publisher"])
    print(f"Selected {kind} {ref} @ {sha}, SwiftSlate {version}, CPython {py}")
    return info,files,adapted

def existing(repo,tag,filename):
    """Do not trust tag existence alone. Confirm marker, checksum and asset digest."""
    r=api(repo,"/releases/tags/"+tag,True)
    if not r:
        need(api(repo,"/git/ref/tags/"+tag,True) is None,"RESERVED_TAG: existing git tag, no release")
        return False
    need(not r["draft"] and not r["prerelease"] and "<!-- portable-release-publisher:managed:v2 -->" in
         (r["body"] or ""),"RESERVED_TAG: manual or draft release")
    assets={a["name"]:a for a in r["assets"]}
    need(set(assets)=={filename,"SHA256SUMS.txt"} and all(a["state"]=="uploaded" for a in assets.values()),
         "PREVIOUS_ASSET_SET_INCOMPLETE")
    need(all(re.fullmatch("sha256:[0-9a-f]{64}",a.get("digest") or "") for a in assets.values()),"MISSING_ASSET_DIGEST")
    line=assets[filename]["digest"][7:]+"  "+filename+"\n"
    need(digest(line.encode())==assets["SHA256SUMS.txt"]["digest"][7:],"PREVIOUS_CHECKSUM_MISMATCH")
    return True
