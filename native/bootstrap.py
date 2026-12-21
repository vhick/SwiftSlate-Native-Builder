"""Storage policy loaded before any SwiftSlate imports or application globals."""
import os as _os
import sys as _sys
import tempfile as _temp
import json as _json
from pathlib import Path as _Path

_ROOT = _Path(_sys.executable).absolute().parent
_DATA = _ROOT / "Data"
_RUNTIME = _ROOT / "Runtime"

def _ordinary(p):
    try:
        s = p.lstat()
    except FileNotFoundError:
        return
    if getattr(s, "st_file_attributes", 0) & 1024 or p.is_symlink() or (p.is_file() and s.st_nlink > 1):
        raise OSError("Linked storage is unsafe here: " + str(p))

def _storage():
    _sys.dont_write_bytecode = True
    for p in (_DATA, _DATA / "Temp", _DATA / "Browser", _DATA / "Cache"):
        _ordinary(p)
        p.mkdir(exist_ok=True)
    for p in _DATA.iterdir():
        _ordinary(p)
    _temp.tempdir = str(_DATA / "Temp")
    _os.environ["TEMP"] = _os.environ["TMP"] = _temp.tempdir
    _os.chdir(_ROOT)
    if _os.name == 'nt':
        if not _sys.flags.isolated or any(not _Path(s).resolve().is_relative_to(_RUNTIME.resolve())
                                         for s in _sys.path):
            raise OSError("Embedded Python paths are not isolated")
    # A future file API cannot accidentally write to a second profile.
    def check(path):
        if isinstance(path, int) or path is None:
            return
        dest = _Path(_os.fsdecode(path)).resolve()
        if not dest.is_relative_to(_DATA.resolve()):
            raise PermissionError("SwiftSlate write outside Data was refused")
        _ordinary(dest)
    def guard(event, args):
        if event == "open" and args[2] & (_os.O_WRONLY | _os.O_RDWR | _os.O_CREAT | _os.O_TRUNC | _os.O_APPEND):
            check(args[0])
        elif event in ("os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.truncate", "os.utime"):
            check(args[0])
        elif event == "os.rename":
            check(args[0])
            check(args[1])
        elif event in ("os.symlink", "os.link", "winreg.CreateKey", "winreg.SetValue",
                       "winreg.DeleteValue", "winreg.DeleteKey"):
            raise PermissionError("Unsupported storage operation")
    _sys.addaudithook(guard)

def _defaults():
    # Windows rename never replaces an existing file. Keep previous settings byte-for-byte.
    for name, content in (("config.json", b'{"provider":"gemini","portable_setup":true,"api_keys":[],"auto_update":false}\n'),
                          ("commands.json", (_RUNTIME / "commands.json").read_bytes())):
        path = _DATA / name
        if path.exists():
            continue
        with _temp.NamedTemporaryFile(dir=_DATA, prefix=".seed-", delete=False) as f:
            f.write(content)
            f.flush()
            _os.fsync(f.fileno())
        try:
            if not path.exists():
                _os.rename(f.name, path)
        except FileExistsError:
            pass
        finally:
            _Path(f.name).unlink(missing_ok=True)

def _validate_before_write(path):
    # An invalid file must be repaired or restored explicitly.
    dest = _Path(path)
    cls = {"config.json":dict, "commands.json":list, "stats.json":dict}.get(dest.name)
    if cls and dest.exists():
        old = _json.loads(dest.read_text(encoding="utf-8-sig"))
        if not isinstance(old, cls):
            raise ValueError("Refusing to overwrite damaged " + dest.name)

def _export_commands(commands):
    folder = _DATA / "Exports"
    _ordinary(folder)
    folder.mkdir(exist_ok=True)
    with _temp.NamedTemporaryFile("w", dir=folder, encoding="utf-8", delete=False,
                                  prefix="commands-",suffix=".json") as f:
        _json.dump(commands, f, indent=2, ensure_ascii=False)
    return _Path(f.name).name

def _allowed_browser(browser):
    import winreg
    policy = {"msedge.exe":r"Microsoft\Edge", "chrome.exe":r"Google\Chrome",
              "brave.exe":r"BraveSoftware\Brave"}.get(_Path(browser).name.lower())
    if not policy:
        return False
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive,"SOFTWARE\\Policies\\" + policy, 0, winreg.KEY_READ | view) as key:
                    for name in ("UserDataDir","DiskCacheDir"):
                        try:
                            winreg.QueryValueEx(key,name)
                            return False
                        except FileNotFoundError:
                            pass
            except FileNotFoundError:
                continue
            except OSError:
                return False
    return True

def _browser_args(browser, url):
    if not browser or not _Path(browser).is_absolute() or not _Path(browser).is_file():
        raise OSError("An installed Edge, Chrome or Brave browser is required for Settings")
    return [browser, "--app=" + url, "--window-size=840,620", "--no-first-run",
            "--no-default-browser-check", "--disable-background-mode", "--disable-sync",
            "--user-data-dir=" + str(_DATA / "Browser"), "--disk-cache-dir=" + str(_DATA / "Cache")]

def _portable_check():
    # Exercise real application functions without watching input, starting a browser or contacting a provider.
    if not acquire_singleton():
        raise RuntimeError("Profile busy")
    try:
        _defaults()
        if not load_config() or not _ensure_icon_file() or not commands:
            raise RuntimeError("Cannot initialise SwiftSlate")
        if _get_startup_enabled() or auto_update:
            raise RuntimeError("Host integration enabled")
        if _Path(_stats_path()) != _DATA / "stats.json":
            raise RuntimeError("Wrong stats path")
        if not (_DATA / "Exports" / _export_commands(_read_commands_file_list())).is_file():
            raise RuntimeError("Portable export failed")
        with _temp.TemporaryFile() as f:
            f.write(b"portable")
        try:
            (_ROOT / "disallowed.tmp").write_bytes(b"x")
        except PermissionError:
            pass
        else:
            raise RuntimeError("Storage policy failed")
        _write_json_atomic(str(_DATA / ".selfcheck.json"), {
            "data": str(_DATA), "exe": _sys.executable, "temp": _temp.gettempdir(),
            "version": APP_VERSION, "commands": len(commands), "prefix": prefix,
            "isolated": bool(_sys.flags.isolated), "runtime": _sys.version.split()[0]})
    finally:
        _release_singleton()

_storage()
