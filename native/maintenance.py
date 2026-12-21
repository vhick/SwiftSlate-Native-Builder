"""Shared, offline package validation and non-destructive maintenance operations."""
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import uuid
import zipfile
from pathlib import Path

FIXED = ("SwiftSlate.exe", "SwiftSlateManager.exe", "Build.json", "Files.json", "Runtime")
PRODUCT = "Musheer360/SwiftSlate-Desktop:native:x64"
PROFILE = 1

def require(value, message):
    if not value:
        raise ValueError(message)

def sha(path):
    if path.name == ".lock" and path.stat().st_size == 0:
        return hashlib.sha256(b"").hexdigest()
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def ordinary(path):
    if not path.exists() and not path.is_symlink():
        return
    st = path.lstat()
    require(not (getattr(st, "st_file_attributes", 0) & 1024 or path.is_symlink()
                 or (path.is_file() and st.st_nlink > 1)), "Linked file or directory: "+str(path))

def inventory(folder):
    result = {}
    def walk(p):
        ordinary(p)
        for item in p.iterdir():
            ordinary(item)
            key = item.relative_to(folder).as_posix()
            if item.is_dir():
                result[key + "/"] = None
                walk(item)
            else:
                result[key] = sha(item)
    if folder.exists():
        walk(folder)
    return result

def payload(root):
    ordinary(root)
    for name in FIXED:
        ordinary(root/name)
    result = {x:sha(root/x) for x in FIXED[:3]}
    result.update({"Runtime/"+k:v for k,v in inventory(root/"Runtime").items()})
    require("Runtime/commands.json" in result and "Runtime/LICENSE.txt" in result,
            "Missing runtime or defaults")
    return result

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def verify(root):
    files = payload(root)
    require(files == read_json(root/"Files.json"), "Payload changed or unrecognised files in Runtime. Preserve them first.")
    build = read_json(root/"Build.json")
    require(build["product"] == PRODUCT and build["profile"] == PROFILE, "Incompatible package or profile")
    require(re.fullmatch(r"[\w.-]+/[\w.-]+", build["repository"]) and
            re.fullmatch(r"\d+\.\d+\.\d+", build["version"]) and
            re.fullmatch(r"b\d+r\d+",build["revision"]), "Invalid build identity")
    return build

def check_profile(data):
    ordinary(data)
    for name, cls in (("config.json",dict), ("commands.json",list), ("stats.json",dict)):
        path = data/name
        ordinary(path)
        if path.exists():
            obj = read_json(path)
            require(isinstance(obj,cls), "Invalid JSON layout: "+name)
            if name=="config.json":
                require(isinstance(obj.get("api_keys",[]),list), "Invalid key list")
            if name=="commands.json":
                require(all(isinstance(c,dict) and isinstance(c.get("trigger"),str)
                            and c.get("type","ai") in ("ai","replacer-text","replacer-shell") for c in obj),
                        "Unrecognised commands format")

@contextlib.contextmanager
def exclusive(root):
    """Match the application's byte lock. Never stop another process by image name."""
    lock = root/"Data"/".lock"
    ordinary(root/"Data")
    ordinary(lock)
    if not lock.parent.exists():
        yield
        return
    with lock.open("a+b") as f:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

def make_dir(root, name):
    p = root/name
    ordinary(p)
    p.mkdir(exist_ok=True)
    return p

def new_checkpoint(root):
    base = make_dir(root,"Recovery")
    folder = base / (datetime.datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:8])
    folder.mkdir()
    return folder

def snapshot(root,folder):
    source = root/"Data"
    check_profile(source)
    before = inventory(source)
    if source.exists():
        def copy_item(src,dst):
            if Path(src).name==".lock" and Path(src).stat().st_size==0:
                Path(dst).touch(exist_ok=False)
                return dst
            return shutil.copy2(src,dst)
        shutil.copytree(source,folder/"Data",copy_function=copy_item)
    require(before == inventory(folder/"Data") == inventory(source), "Data changed during backup")
    return before

def checkpoint(root, folder):
    build = verify(root)
    for name in FIXED:
        src, dst = root/name, folder/name
        if src.is_dir():
            shutil.copytree(src,dst)
        else:
            shutil.copy2(src,dst)
    require(verify(folder)==build, "Checkpoint integrity error")
    snapshot(root,folder)

def extract(archive, expected, dest):
    """Extract exactly the native package format. No user content or subtrees under Runtime."""
    require(re.fullmatch("[0-9a-fA-F]{64}", expected) and sha(archive) == expected.lower(),
            "Wrong SHA-256. No update installed.")
    require(not dest.exists(), "Staging already exists")
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        require(0 < len(entries) <= 128 and sum(i.file_size for i in entries) <= 160*1024*1024, "Unexpected archive size")
        seen=set()
        for i in entries:
            key=i.filename
            require(key.startswith("SwiftSlate/") and key.lower() not in seen, "Wrong root or duplicate")
            seen.add(key.lower())
            rel=key[len("SwiftSlate/"):]
            require(rel in FIXED[:4] or re.fullmatch(r"Runtime/[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,110}[a-zA-Z0-9]",rel),
                    "Unexpected ZIP path: "+key)
            require(not ((i.external_attr >> 16) & 0o170000 == 0o120000) and
                    not re.match(r"(?i)(CON|AUX|PRN|NUL|LPT[0-9]|COM[0-9])(\.|$)",rel.split("/")[-1]),
                    "Link or device in ZIP")
        (dest/"Runtime").mkdir(parents=True)
        for i in entries:
            with z.open(i) as src, (dest/i.filename[len("SwiftSlate/"):]).open("xb") as out:
                shutil.copyfileobj(src,out)
    return verify(dest)

def compatible(old, new):
    require(old["repository"].casefold()==new["repository"].casefold(), "Different builder repository")
    require(old["profile"]==new["profile"]==PROFILE, "Profile migration requires review")
    def number(b):
        return tuple(map(int,b["version"].split(".")+re.findall(r"\d+",b["revision"])))
    require(number(new)>=number(old) and old["version"].split(".")[0]==new["version"].split(".")[0],
            "Downgrade or incompatible version. Use the matching backup instead.")

def prepare(root, archive=None, expected=None):
    old=verify(root)
    with exclusive(root):
        folder=new_checkpoint(root)
        if archive is not None:
            new=extract(archive,expected,folder/"Next")
            compatible(old,new)
            require(new["identity"] != old["identity"], "This build is already installed")
        checkpoint(root,folder)
        (folder/"operation.json").write_text(json.dumps({
            "operation":"update" if archive else "remove", "old":sha(root/"Files.json"),
            "next":sha(folder/"Next"/"Files.json") if archive else None}),encoding="utf-8")
    return folder

def switch(root,folder,move=os.rename,*,startup=None):
    """Executed from the verified copy, after the original console exits."""
    require(folder.parent==root/"Recovery" and re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}",folder.name),
            "Unexpected checkpoint location")
    for p in (root,folder.parent,folder,folder/"operation.json"):
        ordinary(p)
    plan=read_json(folder/"operation.json")
    require(plan["operation"] in ("update","remove"),"Invalid transaction")
    update=plan["operation"]=="update"
    stage=folder/"Next"
    retired=folder/"Retired"
    old=verify(root)
    require(old==verify(folder) and sha(root/"Files.json")==sha(folder/"Files.json")==plan["old"],
            "Original changed after snapshot")
    if update:
        compatible(old,verify(stage))
        require(sha(stage/"Files.json")==plan["next"],"Staging changed")
    with exclusive(root):
        before=inventory(root/"Data")
        require(before==inventory(folder/"Data"),"Data changed after snapshot. Close SwiftSlate and retry.")
        retired.mkdir()
        moved=[]
        def step(src,dst):
            require(not dst.exists() and not dst.is_symlink(), "Destination exists")
            move(src,dst)
            moved.append((dst,src))
        guard = contextlib.nullcontext()
        if startup is not None:
            item, state = startup
            require(not update and root == item.root, "Wrong startup transaction")
            guard = item.detached(state, folder)
        # Back up the verified shortcut before removal. A failed file move restores it.
        with guard:
            try:
                for name in FIXED:
                    step(root/name,retired/name)
                if update:
                    for name in reversed(FIXED):
                        step(stage/name,root/name)
                    verify(root)
                require(inventory(root/"Data")==before,"Unexpected Data change")
                require(verify(retired)==old,"Retired copy failed verification")
                (folder/"operation.json").rename(folder/"completed.json")
            except BaseException:
                for src,dst in reversed(moved):
                    if not dst.exists() and not dst.is_symlink():
                        os.rename(src,dst)
                raise
        # Remove only redundant, byte-identical package files. The full checkpoint stays usable.
        for key,val in read_json(folder/"Files.json").items():
            if val is not None and (retired/key).is_file() and sha(retired/key)==val:
                (retired/key).unlink()
        (retired/"Files.json").unlink()
        (retired/"Runtime").rmdir()
        retired.rmdir()
        if update:
            stage.rmdir()

def migrate(source,root):
    target=root/"Data"
    ordinary(source)
    ordinary(target)
    require(not target.exists(), "Import before first launch into a fresh folder. Existing Data was untouched.")
    require((source/"SwiftSlate.pyw").is_file() and (source/"config.json").is_file(),
            "No matching original installation found")
    check_profile(source)
    dest=new_checkpoint(root)/"Import"
    dest.mkdir()
    for name in ("config.json","commands.json","stats.json"):
        if (source/name).is_file():
            shutil.copy2(source/name,dest/name)
            require(sha(source/name)==sha(dest/name),"Imported file differs")
    check_profile(dest)
    require(not target.exists(),"Data already exists")
    dest.rename(target)
