"""User-requested login shortcut management. Included in the manager only."""
import ctypes as ct
import contextlib
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import tempfile
from typing import NamedTuple
import uuid

# In the EXE maintenance.py precedes this module in the same resource.
if __name__ != "__main__":
    from native.maintenance import make_dir, new_checkpoint, ordinary, require, sha

PORTABLE_LINK = "SwiftSlate Portable.lnk"
LEGACY_LINK = "SwiftSlate Desktop.lnk"
OWNER_FILE = "SwiftSlateStartup.id"
LOGIN_ACTIONS = {"off": ("enable",), "registered": ("disable",), "moved": ("repair","disable"),
                 "other-copy": (), "uncertain": (), "unmanaged": ()}

def _guid(value):
    return (ct.c_ubyte * 16).from_buffer_copy(uuid.UUID(value).bytes_le)

def _ok(hr, what):
    if hr < 0:
        raise OSError(f"{what} failed (HRESULT 0x{hr & 0xffffffff:08X})")

def startup_folder():
    """Current user's Known Folder, including redirected profiles. Never request creation."""
    folder = _guid("b97d20bb-f46a-4c97-ba10-5e3608430854")
    result = ct.c_void_p()
    get = ct.WinDLL("shell32").SHGetKnownFolderPath
    get.argtypes = [ct.c_void_p, ct.c_uint32, ct.c_void_p, ct.POINTER(ct.c_void_p)]
    get.restype = ct.c_long
    free = ct.WinDLL("ole32").CoTaskMemFree
    free.argtypes = [ct.c_void_p]
    free.restype = None
    try:
        _ok(get(ct.byref(folder), 0x4000, None, ct.byref(result)), "Locate shell:startup")
        require(result.value, "Windows returned no Startup folder")
        path = Path(ct.wstring_at(result))
        require(path.is_absolute(), "Startup folder unavailable")
        return path
    finally:
        free(result)

class LinkFields(NamedTuple):
    target: str
    working: str
    description: str
    args: str = ""

class ShellLinks:
    """Windows IShellLinkW and IPersistFile. Never execute or resolve a target."""
    @staticmethod
    def _call(obj, index, types, *args):
        table = ct.cast(obj, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
        method = ct.WINFUNCTYPE(ct.c_long, ct.c_void_p, *types)(table[index])
        hr = method(obj, *args)
        if index != 2:  # IUnknown::Release returns a reference count
            _ok(hr, f"Shell Link method {index}")

    @contextlib.contextmanager
    def _interfaces(self):
        ole = ct.WinDLL("ole32")
        ptr, dword = ct.c_void_p, ct.c_uint32
        ole.CoInitializeEx.argtypes = [ptr, dword]
        ole.CoInitializeEx.restype = ct.c_long
        ole.CoUninitialize.argtypes = []
        ole.CoUninitialize.restype = None
        ole.CoCreateInstance.argtypes = [ptr, ptr, dword, ptr, ct.POINTER(ptr)]
        ole.CoCreateInstance.restype = ct.c_long
        clsid = _guid("00021401-0000-0000-c000-000000000046")
        iid_link = _guid("000214f9-0000-0000-c000-000000000046")
        iid_file = _guid("0000010b-0000-0000-c000-000000000046")
        link, file = ptr(), ptr()
        hr = ole.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
        if (hr & 0xffffffff) != 0x80010106:  # already initialised with another apartment model
            _ok(hr, "Initialise COM")
        try:
            _ok(ole.CoCreateInstance(ct.byref(clsid), None, 1, ct.byref(iid_link), ct.byref(link)),
                "Create Windows Shell Link")
            self._call(link, 0, [ptr, ct.POINTER(ptr)], ct.byref(iid_file), ct.byref(file))
            yield link, file
        finally:
            if file.value:
                self._call(file, 2, [])
            if link.value:
                self._call(link, 2, [])
            if hr >= 0:
                ole.CoUninitialize()

    def write(self, path, fields):
        require(not os.path.lexists(path), "Refusing to replace an existing shortcut")
        with self._interfaces() as (link, file):
            # SetPath, SetWorkingDirectory, SetDescription and SetArguments.
            for method, text in ((20, fields.target), (9, fields.working),
                                 (7, fields.description), (11, fields.args)):
                self._call(link, method, [ct.c_wchar_p], text)
            self._call(file, 6, [ct.c_wchar_p, ct.c_int], str(path), 1)

    def read(self, path):
        with self._interfaces() as (link, file):
            self._call(file, 5, [ct.c_wchar_p, ct.c_uint32], str(path), 0)
            def field(index):
                buf = ct.create_unicode_buffer(32768)
                types = [ct.c_wchar_p, ct.c_int]
                args = [buf, len(buf)]
                if index == 3:
                    # SLGP_RAWPATH also permits a missing target after a move.
                    types.extend([ct.c_void_p, ct.c_uint32])
                    args.extend([None, 4])
                self._call(link, index, types, *args)
                return buf.value
            return LinkFields(field(3), field(8), field(6), field(10))

class LoginState(NamedTuple):
    kind: str
    target: str = ""
    digest: str = ""

def _move_new(source, target):
    # Windows rename never replaces an existing destination. Tests on POSIX use link+unlink.
    if os.name == "nt":
        os.rename(source, target)
    else:
        os.link(source, target)
        os.unlink(source)

def _publish_new(path, raw):
    """Place a complete file without overwriting a concurrently created shortcut."""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix="SwiftSlate-",suffix=".tmp",
                                     delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        require(temp.read_bytes() == raw, "Staged shortcut changed")
        _move_new(temp, path)
    finally:
        temp.unlink(missing_ok=True)

class LoginShortcut:
    """Manage exactly one visible current-user shortcut, bound to the portable copy."""
    def __init__(self, root, folder, links=None):
        self.root = Path(root).absolute()
        self.folder = Path(folder).absolute()
        self.path = self.folder / PORTABLE_LINK
        self.target = self.root / "SwiftSlate.exe"
        self.token = self.root / "Data" / OWNER_FILE
        self.links = links or ShellLinks()
        ordinary(self.folder)
        ordinary(self.root)
        require(not os.path.lexists(self.folder) or self.folder.is_dir(), "Invalid Startup folder")

    def _key(self, create=False):
        ordinary(self.token.parent)
        ordinary(self.token)
        if not os.path.lexists(self.token):
            if not create:
                return None
            data_dir = make_dir(self.root, "Data")
            # Initialise the same empty sentinel used by SwiftSlate before a first launch.
            if not os.path.lexists(data_dir / ".lock"):
                (data_dir / ".lock").touch(exist_ok=False)
            _publish_new(self.token, secrets.token_hex(32).encode("ascii"))
        require(self.token.is_file() and self.token.stat().st_size == 64,
                "Invalid startup identity. Preserve Data and review shell:startup.")
        data = self.token.read_bytes()
        require(re.fullmatch(b"[0-9a-f]{64}", data), "Invalid startup identity")
        return bytes.fromhex(data.decode("ascii"))

    @staticmethod
    def _description(key, target):
        value = os.path.normcase(str(target)).encode("utf-8")
        return "SwiftSlate Portable [" + hmac.digest(key, value, "sha256").hex()[:32] + "]"

    def status(self):
        if not os.path.lexists(self.path):
            return LoginState("off")
        ordinary(self.path)
        require(self.path.is_file() and self.path.stat().st_size < 1024*1024,
                "Unexpected file at the Startup shortcut path")
        before = sha(self.path)
        key = self._key()
        if not key:
            return LoginState("unmanaged", digest=before)
        info = self.links.read(self.path)
        require(before == sha(self.path), "Shortcut changed while being read")
        dest = Path(info.target)
        if (not dest.is_absolute() or dest.name.casefold() != "swiftslate.exe"
                or info.args or Path(info.working) != dest.parent
                or info.description != self._description(key, dest)):
            return LoginState("unmanaged", digest=before)
        if dest == self.target:
            return LoginState("registered", str(dest), before)
        # A copied folder may share the same identity. Never steal another live copy's link.
        try:
            dest.lstat()
        except FileNotFoundError:
            return LoginState("moved", str(dest), before)
        except OSError:
            return LoginState("uncertain", str(dest), before)
        return LoginState("other-copy", str(dest), before)

    def conflicts(self):
        if not self.folder.exists():
            return []
        return sorted(p.name for p in self.folder.iterdir()
                      if p.name.casefold() != PORTABLE_LINK.casefold() and
                      "swiftslate" in p.name.casefold() and
                      p.suffix.lower() in (".lnk", ".url", ".exe", ".cmd", ".bat", ".vbs", ".ahk"))

    def _candidate(self):
        ordinary(self.target)
        require(self.target.is_file(), "SwiftSlate.exe is missing")
        require(len(str(self.target)) < 260, "Choose a shorter application path for Windows startup")
        clashes = self.conflicts()
        require(not clashes, "Review other SwiftSlate startup entries first: " + ", ".join(clashes))
        key = self._key(create=True)
        fields = LinkFields(str(self.target), str(self.root), self._description(key, self.target))
        with tempfile.TemporaryDirectory(dir=self.token.parent, prefix="link-") as scratch:
            path = Path(scratch) / PORTABLE_LINK
            self.links.write(path, fields)
            actual = self.links.read(path)
            require(Path(actual.target) == self.target and Path(actual.working) == self.root
                    and actual.description == fields.description and not actual.args,
                    "Windows did not preserve the requested shortcut settings")
            return path.read_bytes()

    @contextlib.contextmanager
    def detached(self, state, backup):
        """Back up the exact bytes and restore on a failed repair or uninstall."""
        require(state.kind in ("registered", "moved") and self.status() == state,
                "Shortcut is unowned, active elsewhere, or changed")
        ordinary(backup)
        copy = backup / "SwiftSlate Portable.lnk.disabled"
        data = self.path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == state.digest, "Shortcut was replaced")
        with copy.open("xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        require(sha(copy) == state.digest and self.status() == state,
                "Shortcut changed before removal")
        parked = self.folder / ("SwiftSlate-" + uuid.uuid4().hex + ".tmp")
        _move_new(self.path, parked)
        try:
            ordinary(parked)
            require(sha(parked) == state.digest, "Startup entry changed during removal")
            parked.unlink()
            yield copy
        except BaseException:
            if os.path.lexists(self.path):
                raise RuntimeError(f"Another shortcut appeared. Left it unchanged. Inspect {copy}.")
            if os.path.lexists(parked):
                _move_new(parked, self.path)
            else:
                _publish_new(self.path, data)
            raise

    def change(self, action, state):
        require(action in LOGIN_ACTIONS[state.kind] and self.status() == state,
                "Status changed or operation not allowed. Refresh startup status.")
        if action == "enable" and not self.folder.exists():
            require(self.folder.parent.is_dir(), "Open shell:startup once to initialise the Startup folder")
            self.folder.mkdir()
        new = self._candidate() if action != "disable" else None
        if state.kind == "off":
            guard = contextlib.nullcontext()
        else:
            guard = self.detached(state, new_checkpoint(self.root))
        with guard as backup:
            if new is not None:
                _publish_new(self.path, new)
                try:
                    require(self.status().kind == "registered", "Windows shortcut verification failed")
                except BaseException:
                    ordinary(self.path)
                    if self.path.read_bytes() == new:
                        self.path.unlink()
                    raise
        return backup
