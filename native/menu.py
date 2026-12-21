"""Management only. Never invoked by SwiftSlate.exe."""
import subprocess
import time

HERE=Path(sys.executable).absolute().parent

# Read a known shortcut using Windows Script Host. No execution of its target.
# Never touch even a same-named shortcut with an unexpected target or arguments.
SHORTCUT = r"""
$ErrorActionPreference='Stop'
$startup=[Environment]::GetFolderPath('Startup')
if (!$startup) { throw 'Windows Startup folder unavailable.' }
$link=Join-Path $startup 'SwiftSlate Desktop.lnk'
if (!(Test-Path -LiteralPath $link -PathType Leaf)) { 'No original Startup shortcut found.'; exit 0 }
$legacy=Join-Path ([Environment]::GetFolderPath('UserProfile')) '.swiftslate'
$script=Join-Path $legacy 'SwiftSlate.pyw'
if ((Get-Item -LiteralPath $link -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked shortcut refused.' }
$ws=New-Object -ComObject WScript.Shell
$sc=$ws.CreateShortcut($link)
$target=$sc.TargetPath
$argsText=$sc.Arguments.Trim()
"Shortcut $link"; "Target $target"
if (!(Test-Path -LiteralPath $script -PathType Leaf) -or
    ([IO.Path]::GetFileName($target) -notin @('python.exe','pythonw.exe')) -or
    ($argsText -notin @($script,('"' + $script + '"'))) -or
    ($sc.WorkingDirectory -and ($sc.WorkingDirectory.TrimEnd('\') -ne $legacy))) {
    throw 'Unrecognised shortcut. No action taken.'
}
if ($env:SS_REMOVE -eq 'yes') {
    $before=(Get-FileHash -LiteralPath $link -Algorithm SHA256).Hash
    $dst=Join-Path $env:SS_BACKUP 'SwiftSlate Desktop.lnk.disabled'
    [IO.File]::Copy($link,$dst,$false)
    if (((Get-FileHash -LiteralPath $dst).Hash -ne $before) -or
        ((Get-FileHash -LiteralPath $link).Hash -ne $before)) { throw 'Shortcut changed. No removal.' }
    [IO.File]::Delete($link)
    "Shortcut removed. Backup $dst"
} else { 'Verified original login shortcut.' }
"""

def shortcut(remove=False):
    ps=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    env=dict(os.environ,SS_REMOVE="yes" if remove else "no",SS_BACKUP=str(new_checkpoint(HERE)) if remove else "")
    subprocess.run([str(ps),"-NonInteractive","-NoProfile","-Command",SHORTCUT],env=env,timeout=35,check=True)

def stop():
    # Send WM_CLOSE only to the hidden window belonging to this exact executable.
    import ctypes as c
    from ctypes import wintypes as wt
    user=c.WinDLL("user32")
    kernel=c.WinDLL("kernel32")
    kernel.OpenProcess.restype=wt.HANDLE
    kernel.OpenProcess.argtypes=(wt.DWORD,wt.BOOL,wt.DWORD)
    kernel.CloseHandle.argtypes=(wt.HANDLE,)
    kernel.QueryFullProcessImageNameW.argtypes=(wt.HANDLE,wt.DWORD,wt.LPWSTR,c.POINTER(wt.DWORD))
    user.GetWindowThreadProcessId.argtypes=(wt.HWND,c.POINTER(wt.DWORD))
    user.GetClassNameW.argtypes=(wt.HWND,wt.LPWSTR,c.c_int)
    user.PostMessageW.argtypes=(wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM)
    closed=[]
    @c.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    def visit(hwnd,_):
        cls=c.create_unicode_buffer(128)
        user.GetClassNameW(hwnd,cls,len(cls))
        if cls.value!="SwiftSlateDesktop":
            return True
        pid=wt.DWORD()
        user.GetWindowThreadProcessId(hwnd,c.byref(pid))
        proc=kernel.OpenProcess(0x1000,False,pid.value)
        if proc:
            try:
                buf=c.create_unicode_buffer(32768)
                size=wt.DWORD(len(buf))
                if kernel.QueryFullProcessImageNameW(proc,0,buf,c.byref(size)) and Path(buf.value)==HERE/"SwiftSlate.exe":
                    if user.PostMessageW(hwnd,0x10,0,0):
                        closed.append(pid.value)
            finally:
                kernel.CloseHandle(proc)
        return True
    user.EnumWindows(visit,0)
    print("Close requested. Wait until the tray icon disappears." if closed else "No matching running copy found.")

def finish():
    # This executable was copied to a checkpoint before the parent console exited.
    root=HERE.parent.parent
    op=read_json(HERE/"operation.json")["operation"]
    require(op in ("update","remove"),"Unknown operation")
    print("Target", root, "\nComplete backup", HERE)
    startup = None
    if op=="update":
        print("New build",verify(HERE/"Next")["identity"])
    else:
        print("Managed program files will be removed. Data and backups stay.")
        item = LoginShortcut(root, startup_folder())
        state = show_login(item)
        if state.kind in ("registered", "moved"):
            print("This copy's login shortcut will be backed up and removed.")
            startup = (item, state)
        elif state.kind != "off":
            print("Unverified or other-copy shortcut retained. Check shell:startup manually.")
    if input("Type "+op.upper()+" to continue: ").strip()==op.upper():
        time.sleep(0.5)
        switch(root, HERE, startup=startup)
        print("Finished. Your Data folder was preserved.")
    else:
        print("Cancelled. Original files unchanged.")

def menu():
    while True:
        info=verify(HERE)
        print("\nSwiftSlate Native  "+info["version"]+"  "+info["revision"]+"\n"+str(HERE))
        print("Updates  https://github.com/"+info["repository"]+"/releases")
        print("1  Verify files and inspect original startup shortcut")
        print("2  Close this copy of SwiftSlate")
        print("3  Back up Data, including empty folders")
        print("4  Import original profile before first use")
        print("5  Back up and remove the original login shortcut")
        print("6  Update from a verified native ZIP")
        print("7  Uninstall this portable copy and keep Data")
        print("8  Windows startup for this portable copy (status, enable, disable, repair)")
        print("0  Quit")
        choice=input("> ").strip()
        try:
            if choice=="0":
                return
            if choice=="1":
                check_profile(HERE/"Data")
                print("Program files verified.")
                show_login(LoginShortcut(HERE, startup_folder()))
                shortcut()
            elif choice=="8":
                login_menu(HERE)
            elif choice=="2":
                stop()
            elif choice=="3":
                with exclusive(HERE):
                    folder=new_checkpoint(HERE)
                    snapshot(HERE,folder)
                    print("Backup verified",folder)
            elif choice=="4":
                print("Close the original app. Keys are plain text. Only import shell commands you trust.")
                if input("Type IMPORT to copy config, commands and stats: ")=="IMPORT":
                    migrate(Path(os.environ["USERPROFILE"])/".swiftslate",HERE)
                    print("Copied. Original files unchanged.")
            elif choice=="5":
                shortcut()
                if input("Type DISABLE to remove the verified shortcut: ")=="DISABLE":
                    shortcut(True)
            elif choice in ("6","7"):
                print("Close SwiftSlate and its Settings window before proceeding.")
                if input("Type BACKUP to prepare a complete checkpoint: ")!="BACKUP":
                    continue
                if choice=="6":
                    archive=Path(input("Full path of the downloaded application ZIP: ").strip().strip('"'))
                    checksum=input("Paste its 64-character SHA-256 from the trusted release: ").strip()
                    folder=prepare(HERE,archive,checksum)
                else:
                    folder=prepare(HERE)
                print("Checkpoint verified. Confirm the operation in the recovery console.")
                subprocess.Popen([str(folder/"SwiftSlateManager.exe"),"--finish"],cwd=folder)
                return
        except Exception as exc:
            print("Stopped:",exc,"\nClose active windows and check free space and file permissions.")

if __name__=="__main__":
    try:
        if sys.argv[1:]==["--verify"]:
            print(verify(HERE)["identity"])
        elif sys.argv[1:]==["--startup-status"]:
            verify(HERE)
            show_login(LoginShortcut(HERE, startup_folder()))
        elif sys.argv[1:]==["--finish"]:
            finish()
            input("Press Enter to close.")
        elif len(sys.argv)==1:
            menu()
        else:
            raise ValueError("Unknown manager option")
    except Exception as exc:
        print("Stopped:",exc)
        if sys.stdin and sys.stdin.isatty() and "--verify" not in sys.argv:
            input("Press Enter to close.")
        sys.exit(1)
