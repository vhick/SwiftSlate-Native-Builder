"""Windows build and publication preflight. The token is scoped to the planning step."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from builder.adapter import ROOT, digest, need
from builder.package import (compile_native, jsonfile, package, prepare_runtime, record, resources, toolchain)
from builder.source import POLICY, REPO, api, existing, publisher, resolve, runtime
from builder.smoke import smoke, boot, check
from native.maintenance import extract, read_json, sha, verify

WORK=ROOT/"work"
DIST=ROOT/"dist"

def fingerprint():
    files=[ROOT/"policy.json",ROOT/"LICENSE",ROOT/"docs/Portable.txt"]
    for group in ("builder","native","tests",".github/workflows"):
        files.extend(p for p in (ROOT/group).rglob("*") if p.suffix in (".py",".c",".yml"))
    return digest(json.dumps({p.relative_to(ROOT).as_posix():sha(p) for p in files},sort_keys=True).encode())

def identity(info):
    components=["inputs","python","pins","revision","toolchain","builder_sha256","profile","repository","publisher"]
    key=digest(json.dumps({k:info[k] for k in components},sort_keys=True).encode())[:16]
    return f"portable-v{info['version']}-{info['revision']}-native-{key}"

def output(**pairs):
    with open(os.environ['GITHUB_OUTPUT'],"a",encoding="utf-8") as f:
        for name,value in pairs.items():
            need("\n" not in value and "\r" not in value,"Unsafe workflow output")
            print(f"{name}={value}",file=f)

def summary(text):
    print(text)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as f:
            print(text,file=f)

def plan():
    production=os.environ["PUBLISH"]=="true"
    repo=os.environ["GITHUB_REPOSITORY"]
    need(repo.lower() not in (REPO.lower(),POLICY["publisher"]["repo"].lower()),"Use an independent repository")
    if production:
        need(shutil.which("gh"),"GH_CLI_REQUIRED")
        publisher()
    info,files,program=resolve()
    _,tools=toolchain()
    info.update(repository=repo,builder_commit=os.environ["GITHUB_SHA"],builder_sha256=fingerprint(),
                toolchain=tools,runner=os.getenv("ImageVersion","unknown"))
    tag=identity(info)
    name="SwiftSlate-"+tag.removeprefix("portable-")+"-x64.zip"
    info["identity"]=tag
    summary(f"SwiftSlate {info['version']} from {info['commit']}\n\nBuild {tag}\n\nPython {info['python']} / MSVC {tools['msvc']} / SDK {tools['sdk']}")
    skip=production and existing(repo,tag,name)
    output(skip=str(skip).lower(),tag=tag,filename=name,
           title=f"SwiftSlate {info['version']} Native x64 ({info['revision']}, {tag[-16:]})")
    if skip:
        summary("Existing managed release and asset digests matched. Compilation skipped.")
        return
    WORK.mkdir()
    jsonfile(WORK/"plan.json",info)
    for name in ("commands.json","LICENSE"):
        (WORK/name).write_bytes(files[name])
    (WORK/"adapted.py").write_bytes(program.encode())
    (WORK/"python.zip").write_bytes(runtime(info["python"],info["pins"]["python.zip"]))

def build():
    info=read_json(WORK/"plan.json")
    env,details=toolchain()
    need(details==info["toolchain"] and info["identity"]==identity(info) and fingerprint()==info["builder_sha256"],
         "BUILD_INPUT_DRIFT")
    files={k:(WORK/k).read_bytes() for k in ("commands.json","LICENSE")}
    for k,v in files.items():
        need(digest(v)==info["inputs"][k]["sha256"],"PLAN_DATA_CHANGED")
    src=(WORK/"adapted.py").read_bytes()
    need(digest(src)==info["patched_sha256"],"PLAN_SOURCE_CHANGED")
    root=WORK/"SwiftSlate"
    compiler=WORK/"compiler"
    tag=prepare_runtime(root,files,(WORK/"python.zip").read_bytes(),info)
    resources(compiler,info,src.decode(),tag)
    compile_native(compiler,root,env)
    record(root,info)
    candidate=WORK/"candidate.zip"
    checks=smoke(candidate,package(root,candidate),WORK)
    info["passed_on_windows"]=checks
    info["manual_checks"]=["provider calls","tray appearance","browser under local policies","legacy shortcut removal","Windows login and UWF persistence","cross-version profile"]
    record(root,info)
    name="SwiftSlate-"+info["identity"].removeprefix("portable-")+"-x64.zip"
    final=WORK/name
    checksum=package(root,final)
    clean=WORK/"final"
    need(extract(final,checksum,clean)==info,"FINAL_MANIFEST_MISMATCH")
    boot(clean,WORK/"unrelated","normal")
    check(clean,WORK/"unrelated",info,"?")
    need(sha(final)==checksum and verify(clean)==info,"FINAL_PACKAGE_CHANGED")
    DIST.mkdir()
    final.rename(DIST/name)
    (DIST/"SHA256SUMS.txt").write_bytes(f"{checksum}  {name}\n".encode())
    summary(f"Validated {name}\n\nSHA-256 {checksum}\n\nPassed on Windows: "+", ".join(checks)+".\n\nManual checks remain in docs/Acceptance.md.")

def maintenance():
    info,_,_=resolve()
    publisher()
    latest=api(POLICY["publisher"]["repo"],"/tags?per_page=30")
    summary("Compatible upstream "+info["version"]+" @ "+info["commit"]+
            ". Pinned runtime "+info["python"]+". Publisher tags to review "+
            ", ".join(i["name"] for i in latest if re.fullmatch(r"v\d+\.\d+\.\d+",i["name"]))+
            ". No versions changed.")

if __name__=="__main__":
    {"plan":plan,"build":build,"review":maintenance}[sys.argv[1]]()
