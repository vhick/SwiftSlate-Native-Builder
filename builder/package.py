"""Build two ordinary Win32 processes. Only SwiftSlate.exe contains the SwiftSlate app."""
import ast
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path
from builder.adapter import ROOT, digest, need
from builder.source import POLICY
from native.maintenance import payload, verify, sha, extract

def jsonfile(path, obj):
    path.write_bytes((json.dumps(obj,indent=2,sort_keys=True)+"\n").encode())

def run(args,cwd,env=None,timeout=90):
    return subprocess.run(args,cwd=cwd,env=env,check=True,timeout=timeout)

def toolchain():
    vswhere=Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio/Installer/vswhere.exe"
    need(vswhere.is_file(),"VSWHERE_MISSING: use Windows 2025 with Desktop C++")
    output=subprocess.check_output([str(vswhere),"-latest","-products","*","-requires",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64","-property","installationPath","-utf8"],
        encoding="utf-8",timeout=30).strip()
    setup=Path(output)/"VC/Auxiliary/Build/vcvars64.bat"
    need(bool(output) and setup.exists(),"MSVC_MISSING: Desktop C++ x64 workload required")
    cmd=os.environ['COMSPEC']
    text=subprocess.check_output(f'"{cmd}" /d /u /s /c ""{setup}" >nul && set"',encoding="utf-16-le",
                                 env=dict(os.environ,VSCMD_SKIP_SENDTELEMETRY="1"),timeout=60)
    env={k.upper():v for line in text.splitlines() if "=" in line and not line.startswith("=")
         for k,v in [line.split("=",1)]}
    tools={}
    for name in ("cl.exe","link.exe","rc.exe"):
        path=shutil.which(name,path=env["PATH"])
        need(path and ("microsoft visual studio" in path.lower() or "windows kits" in path.lower()),
             "COMPILER_NOT_FOUND: "+name)
        tools[name]=sha(Path(path))
    sdk=env.get("WINDOWSSDKVERSION","").rstrip("\\")
    msvc=env.get("VCTOOLSVERSION","")
    need(msvc.startswith("14.") and sdk.startswith("10."),"TOOLCHAIN_REVIEW: "+msvc+" "+sdk)
    return env,dict(msvc=msvc,sdk=sdk,tools=tools,builder_python=sys.version.split()[0],zlib=zlib.ZLIB_RUNTIME_VERSION)

def pe(path,subsystem):
    raw=path.read_bytes()
    need(len(raw)>4096 and raw[:2]==b"MZ","PE_INVALID: "+path.name)
    offset=struct.unpack_from("<I",raw,60)[0]
    need(raw[offset:offset+6]==b"PE\x00\x00\x64\x86" and
         struct.unpack_from("<H",raw,offset+24)[0]==0x20b and
         struct.unpack_from("<H",raw,offset+24+68)[0]==subsystem, "PE_ARCH_OR_SUBSYSTEM: "+path.name)

def prepare_runtime(root,files,raw,info):
    rt=root/"Runtime"
    rt.mkdir(parents=True)
    need(digest(raw)==info["pins"]["python.zip"],"RUNTIME_PIN")
    tag="python"+"".join(info["python"].split(".")[:2])
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        need(len(z.infolist())<128 and sum(i.file_size for i in z.infolist())<100*1024*1024,"RUNTIME_SIZE")
        for item in z.infolist():
            name=item.filename
            need(re.fullmatch("[A-Za-z0-9_.-]+",name) and not name.startswith("."),"RUNTIME_LAYOUT")
            if name in ("python.exe","pythonw.exe","python.cat"):
                continue
            need(name.endswith((".pyd",".dll",".txt",".zip","._pth")),"RUNTIME_MEMBER_REVIEW: "+name)
            with (rt/name).open("xb") as f:
                f.write(z.read(item))
    for name in (tag+".dll",tag+".zip",tag+"._pth","vcruntime140.dll","_ctypes.pyd","_ssl.pyd","LICENSE.txt"):
        need((rt/name).is_file(),"RUNTIME_FILE_MISSING: "+name)
    dll=(rt/(tag+".dll")).read_bytes()
    for name in ("Py_SetProgramName","Py_InitializeEx","PySys_SetArgvEx","PyRun_SimpleStringFlags",
                 "Py_FinalizeEx","Py_IsolatedFlag","Py_DontWriteBytecodeFlag"):
        need(name.encode()+b"\0" in dll,"RUNTIME_API: "+name)
    (rt/(tag+"._pth")).write_bytes((tag+".zip\n.\n").encode())
    (rt/"commands.json").write_bytes(files["commands.json"])
    (rt/"SwiftSlate-LICENSE.txt").write_bytes(files["LICENSE"])
    shutil.copyfile(ROOT/"docs/Portable.txt",rt/"Portable.txt")
    shutil.copyfile(ROOT/"LICENSE",rt/"Builder-LICENSE.txt")
    return tag

def render_code(source):
    functions={"_dist_seg","_star_sd","_render_app_icon_png","_get_app_icon_ico"}
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in functions]
    need(len(nodes)==4,"ICON_ADAPTER_CHANGED")
    return "\n\n".join(ast.get_source_segment(source,n).replace("\r\n","\n") for n in nodes)

def render(source):
    code=render_code(source)
    need(digest(code.encode())==POLICY["icon_renderer_sha256"],"ICON_RENDERER_REVIEW")
    scope=dict(math=math,struct=struct,zlib=zlib,_app_icon_png_cache={},_app_icon_ico_bytes=None)
    exec(compile(code,"audited_icon_functions","exec"),scope)
    icon=scope["_get_app_icon_ico"]()
    need(icon[:6]==b"\x00\x00\x01\x00\x09\x00","ICON_INVALID")
    return icon

def resources(build,info,source,tag):
    build.mkdir(parents=True,exist_ok=True)
    (build/"app.ico").write_bytes(render(source))
    shutil.copyfile(ROOT/"native/entry.c",build/"entry.c")
    (build/"runtime.h").write_text('#define PY_DLL L"\\\\'+tag+'.dll"\n',encoding="ascii")
    manager="\n".join((ROOT/"native"/s).read_text(encoding="utf-8") for s in ("maintenance.py","startup.py","startup_menu.py","menu.py"))
    for base,program in [("SwiftSlate",source),("SwiftSlateManager",manager)]:
        compile(program,base,"exec")
        need("\x00" not in program,"EMBEDDED_NUL")
        (build/(base+".src")).write_bytes(program.encode()+b"\0")
        ver=info["version"].replace(".",",")+",0"
        rc=f'''1 ICON "app.ico"
101 RCDATA "{base}.src"
1 VERSIONINFO
FILEVERSION {ver}
PRODUCTVERSION {ver}
FILEOS 0x40004
FILETYPE 1
BEGIN
 BLOCK "StringFileInfo"
 BEGIN
  BLOCK "040904b0"
  BEGIN
   VALUE "FileDescription", "{base} Native Portable\\0"
   VALUE "ProductName", "SwiftSlate Desktop (independent build)\\0"
   VALUE "ProductVersion", "{info['version']} {info['revision']}\\0"
   VALUE "OriginalFilename", "{base}.exe\\0"
   VALUE "FileVersion", "{info['version']}\\0"
  END
 END
 BLOCK "VarFileInfo"
 BEGIN
  VALUE "Translation", 0x409, 1200
 END
END
'''
        (build/(base+".rc")).write_bytes(rc.encode("ascii"))

def compile_native(build,root,env):
    # On Windows CreateProcess searches the calling process PATH before the child's env.
    rc = shutil.which("rc.exe", path=env["PATH"])
    cl = shutil.which("cl.exe", path=env["PATH"])
    need(rc and cl, "MSVC_SDK_PATH")
    for name,sub in (("SwiftSlate","WINDOWS"),("SwiftSlateManager","CONSOLE")):
        run([rc,"/nologo","/fo"+name+".res",name+".rc"],build,env)
        flags=["/DMANAGER"] if sub=="CONSOLE" else []
        run([cl,"/nologo","/utf-8","/O2","/W3","/MT","/GS","/guard:cf","/std:c17",
             *flags,"entry.c",name+".res","user32.lib","shell32.lib","/Fe:"+name+".exe",
             "/link","/Brepro","/DYNAMICBASE","/NXCOMPAT","/HIGHENTROPYVA","/SUBSYSTEM:"+sub,
             "/MANIFEST:EMBED","/MANIFESTUAC:level='asInvoker' uiAccess='false'"],build,env)
        shutil.copy2(build/(name+".exe"),root/(name+".exe"))
    check_exes(root)

def check_exes(root):
    for name,sub in [("SwiftSlate.exe",2),("SwiftSlateManager.exe",3)]:
        pe(root/name,sub)
        binary=(root/name).read_bytes()
        need(b"PyRun_SimpleStringFlags" in binary and b"\x89PNG\r\n\x1a\n" in binary,
             "MISSING_EMBEDDED_COMPONENT: "+name)
        if sub==2:
            need(b"def load_config(" in binary and b"def _storage(" in binary and
                 b"def _start_update_checker(" not in binary and b"class LoginShortcut" not in binary,"APPLICATION_RESOURCE")
        else:
            need(b"def switch(" in binary and b"def menu(" in binary and b"class LoginShortcut" in binary and b"def login_menu(" in binary,"MANAGER_RESOURCE")

def record(root,info):
    jsonfile(root/"Build.json",info)
    jsonfile(root/"Files.json",payload(root))
    verify(root)

def package(root,out):
    verify(root)
    check_exes(root)
    with zipfile.ZipFile(out,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for key in sorted([*payload(root),"Files.json"]):
            spec=zipfile.ZipInfo("SwiftSlate/"+key,(2000,1,1,0,0,0))
            spec.create_system=0
            spec.external_attr=32
            z.writestr(spec,(root/key).read_bytes(),compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(out) as z:
        need(z.testzip() is None,"ZIP_CRC_FAILURE")
    return sha(out)
