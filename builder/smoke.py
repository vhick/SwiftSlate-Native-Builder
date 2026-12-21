"""Unattended, key-free Windows acceptance tests on disposable extracted copies."""
import ctypes
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from builder.adapter import need
from builder.package import jsonfile, run
from native.startup import LoginShortcut, ShellLinks, startup_folder, PORTABLE_LINK, LEGACY_LINK
from native.maintenance import (extract, verify, read_json, sha, prepare, switch, inventory,
                                exclusive, payload)

def child_env():
    allowed = ("PATH","SystemRoot","WINDIR","SYSTEMDRIVE","COMSPEC","USERPROFILE","HOMEDRIVE",
               "HOMEPATH","USERNAME","APPDATA","LOCALAPPDATA","ProgramFiles","ProgramFiles(x86)",
               "ProgramW6432","ProgramData","TEMP","TMP","PATHEXT","NUMBER_OF_PROCESSORS",
               "PROCESSOR_ARCHITECTURE","PUBLIC","ALLUSERSPROFILE","OS")
    return {k:os.environ[k] for k in allowed if k in os.environ}

def host_state():
    profile=Path(os.environ["USERPROFILE"])
    startup=startup_folder()
    candidates=[profile/".swiftslate",
                startup/LEGACY_LINK, startup/PORTABLE_LINK]
    for name in ("APPDATA","LOCALAPPDATA","PROGRAMDATA","TEMP"):
        for folder in ("SwiftSlate","SwiftSlate Desktop",".swiftslate"):
            candidates.append(Path(os.environ[name])/folder)
    return {str(p):inventory(p) if p.is_dir() else sha(p) if p.is_file() else None for p in candidates}

def boot(root,cwd,mode):
    """Observe real Win32 registration and graceful close. Never interact with the keyboard."""
    from ctypes import wintypes as wt
    user=ctypes.WinDLL("user32",use_last_error=True)
    user.FindWindowW.argtypes=[wt.LPCWSTR,wt.LPCWSTR]
    user.FindWindowW.restype=wt.HWND
    user.GetWindowThreadProcessId.argtypes=[wt.HWND,ctypes.POINTER(wt.DWORD)]
    user.PostMessageW.argtypes=[wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM]
    ready=root/"Data"/".ready.json"
    ready.unlink(missing_ok=True)
    args=[str(root/"SwiftSlate.exe")]
    if mode!="normal":
        args+=["--portable-smoke","--debug"]
    proc=subprocess.Popen(args,cwd=cwd,env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            need(proc.poll() is None,"EXE_EXITED before creating SwiftSlate window")
            hwnd=user.FindWindowW("SwiftSlateDesktop","SwiftSlate")
            pid=wt.DWORD()
            if hwnd:
                user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if pid.value==proc.pid and (mode=="normal" or ready.exists()):
                break
            time.sleep(.1)
        else:
            raise RuntimeError("WINDOW_TIMEOUT: check embedded paths, raw input or hidden startup dialog")
        time.sleep(.35)
        need(proc.poll() is None,"EARLY_EXIT")
        if mode!="normal":
            need(read_json(ready)["pid"]==proc.pid and (root/"Data"/"stats.json").is_file(),"NO_STATS")
        try:
            with exclusive(root):
                raise RuntimeError("INSTANCE_GUARD_MISSING")
        except OSError as exc:
            need(exc.errno in (13,11,36),"UNEXPECTED_LOCK_ERROR")
        if mode=="crash":
            proc.kill()  # only the process started above, in a disposable tree
            proc.wait(timeout=8)
        else:
            need(user.PostMessageW(hwnd,0x10,0,0),"WM_CLOSE_FAILED")
            need(proc.wait(timeout=15)==0,"UNCLEAN_EXIT")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=8)

def check(root,cwd,info,prefix):
    run([str(root/"SwiftSlate.exe"),"--portable-check"],cwd,child_env(),30)
    data=root/"Data"
    result=read_json(data/".selfcheck.json")
    need(Path(result["data"]).samefile(data) and Path(result["exe"]).samefile(root/"SwiftSlate.exe")
         and Path(result["temp"]).samefile(data/"Temp") and result["prefix"]==prefix and
         result["isolated"] and result["runtime"]==info["python"] and result["version"]==info["version"],
         "PORTABLE_CHECK_FAILED: "+str(result))
    run([str(root/"SwiftSlateManager.exe"),"--verify"],cwd,child_env(),20)
    run([str(root/"SwiftSlateManager.exe"),"--startup-status"],cwd,child_env(),20)

def smoke(archive,checksum,work):
    need(os.name=="nt","WINDOWS_REQUIRED")
    before=host_state()
    cwd=work/"unrelated"
    cwd.mkdir()
    root=work/"First copy"
    info=extract(archive,checksum,root)
    boot(root,cwd,"normal")  # no argument, no pre-created Data or injected portable variables
    data=root/"Data"
    check(root,cwd,info,"?")
    settings=read_json(data/"config.json")
    settings.update(prefix="!",auto_update=True,portable_sentinel="preserve me")
    jsonfile(data/"config.json",settings)
    (data/"empty"/"nested").mkdir(parents=True)
    (data/"personal.txt").write_bytes(b"not shipped")
    saved=sha(data/"config.json"),sha(data/"commands.json")
    boot(root,cwd,"crash")
    boot(root,cwd,"restart")
    need("Raw Input registered" in (data/"debug.log").read_text(encoding="utf-8"),"RAW_INPUT_NOT_READY")
    # Exercise real Shell Links using an isolated folder, never the runner's Startup.
    simulated = work / "Test startup"
    simulated.mkdir()
    actual = startup_folder()
    need(not actual.is_dir() or not simulated.samefile(actual), "Unsafe test location")
    login = LoginShortcut(root, simulated)
    need(login.status().kind == "off" and not login.token.exists(), "STARTUP_NOT_OPT_IN")
    login.change("enable", login.status())
    need(login.status().kind == "registered", "STARTUP_CREATE")
    fields = ShellLinks().read(login.path)
    need(Path(fields.target) == root/"SwiftSlate.exe" and not fields.args and
         Path(fields.working) == root, "STARTUP_TARGET")
    login.change("disable",login.status())
    need(not login.path.exists(), "STARTUP_DISABLE")
    login.change("enable",login.status())
    marker = sha(login.token)
    target=work/"Drive"/"Moved copy"
    target.parent.mkdir()
    root.rename(target)
    login = LoginShortcut(target, simulated)
    need(login.status().kind == "moved", "STARTUP_MOVED")
    login.change("repair", login.status())
    need(login.status().kind == "registered" and sha(login.token) == marker, "STARTUP_REPAIR")
    shortcut_bytes = sha(login.path)
    subst=str(Path(os.environ["SystemRoot"])/"System32/subst.exe")
    drive=next(c+":" for c in "VUTSRQPNMLKJIH" if not Path(c+":/").exists())
    run([subst,drive,str(target.parent)],cwd)
    try:
        check(Path(drive+"/Moved copy"),cwd,info,"!")
    finally:
        run([subst,drive,"/D"],cwd)
    need(saved==(sha(target/"Data/config.json"),sha(target/"Data/commands.json")),"RELOCATION_CHANGED_DATA")
    verify(target)
    # Deliberately vary only the fixture's build identity, never the candidate ZIP.
    fixture=dict(info,identity="same-schema-upgrade-fixture")
    jsonfile(target/"Build.json",fixture)
    jsonfile(target/"Files.json",payload(target))
    state=inventory(target/"Data")
    backup=prepare(target,archive,checksum)
    switch(target,backup)
    need(sha(login.path) == shortcut_bytes and login.status().kind == "registered","STARTUP_UPDATE")
    need(verify(target)==info and inventory(target/"Data")==state==inventory(backup/"Data"),"UPGRADE_LOSS")
    check(target,cwd,info,"!")
    state=inventory(target/"Data")
    checkpoint=prepare(target)
    switch(target,checkpoint,startup=(login,login.status()))
    need(not login.path.exists() and sha(checkpoint/"SwiftSlate Portable.lnk.disabled") == shortcut_bytes,
         "STARTUP_UNINSTALL")
    need(not (target/"SwiftSlate.exe").exists() and inventory(target/"Data")==state and
         verify(checkpoint)==info,"REMOVAL_MISMATCH")
    need(not list(cwd.iterdir()) and before==host_state(),"EXTERNAL_WRITE: review known storage locations")
    print("PASS no-argument startup, storage, lock, crash/restart, relocation, drive, update and removal")
    return ["shell-link-create-disable-repair-update-remove-fixture","direct-exe","data","known-host-paths","instance-lock","raw-input-registration","wm-close",
            "crash-restart","drive-relocation","same-schema-update-fixture","uninstall-fixture"]
