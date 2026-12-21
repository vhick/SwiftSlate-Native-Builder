"""Version 2 adapter. Structural changes need review, ordinary releases use the same rules."""
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARK = "# SwiftSlate native storage v1\n"

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def imports(tree):
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            names.update(a.name.split('.')[0] for a in n.names)
        if isinstance(n, ast.ImportFrom):
            need(not n.level and n.module, "RELATIVE_IMPORT: review new modules")
            names.add(n.module.split('.')[0])
    need(not names - sys.stdlib_module_names, "DEPENDENCY_CHANGE: " + str(names - sys.stdlib_module_names))
    return sorted(names)

def sensitive(tree):
    """Count sensitive calls and include their argument expressions, independent of spacing."""
    events = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        name = ast.unparse(n.func)
        if (name in ("open", "eval", "exec", "compile", "getattr.__call__") or
                name.startswith(("subprocess.", "tempfile.", "os.", "webbrowser.", "winreg.", "shutil.")) or
                re.search(r"(?i)(write_text|write_bytes|mkdir|unlink|CreateFile|RegSet|RegCreate|ShellExecute|"
                          r"CreateProcess|WinExec|MoveFile|DeleteFile|GetKnownFolder|GetFolderPath|SetValue|"
                          r"StartService|RegisterTask|expanduser|\.home$|\.open$)", name)):
            events.append(ast.unparse(n))
    return sorted(events)

def check_surface(tree, policy):
    events = sensitive(tree)
    if events != policy["sensitive_calls"]:
        from collections import Counter
        plus = Counter(events) - Counter(policy["sensitive_calls"])
        minus = Counter(policy["sensitive_calls"]) - Counter(events)
        raise ValueError(f"STORAGE_REVIEW: new or changed calls {list(plus)[:5]}, removed {list(minus)[:5]}")
    need(not any(isinstance(n, ast.Name) and n.id == "__file__" for n in ast.walk(tree)),
         "SOURCE_RELATIVE_PATH: review remaining __file__")
    need(not any(isinstance(n, ast.Constant) and isinstance(n.value, str)
                 and re.search(r"(?i)USERPROFILE|^APPDATA$|ProgramData|SwiftSlate Desktop\.lnk|CurrentVersion\\Run", n.value)
                 for n in ast.walk(tree)), "HOST_STORAGE: new host reference")

def patch(raw, version, policy):
    boot = (ROOT/"native/bootstrap.py").read_text(encoding="utf-8")
    prefix = MARK + boot + "\n# Upstream module\n"
    if raw.startswith(MARK):
        need(raw.startswith(prefix), "ADAPTER_MISMATCH")
        result = raw[len(prefix):]
    else:
        tree = ast.parse(raw)
        imports(tree)
        fs = {n.name:n for n in tree.body if isinstance(n, ast.FunctionDef)}
        need(len(fs) == sum(isinstance(n, ast.FunctionDef) for n in tree.body), "DUPLICATE_DEFINITION")
        need("portable" not in " ".join(fs).lower() and "portable_mode" not in raw.lower(),
             "UPSTREAM_PORTABLE: inspect upstream storage before enabling a new adapter")
        assigns = {n.targets[0].id:n for n in tree.body if isinstance(n, ast.Assign)
                   and isinstance(n.targets[0], ast.Name)}
        need("script_dir" in assigns and ast.unparse(assigns["script_dir"].value)
             == "os.path.dirname(os.path.abspath(__file__))", "STORAGE_ROOT_CHANGED")
        edits = []
        def func(name, body=None):
            need(name in fs, f"ADAPTER_FUNCTION_MISSING: {name}")
            fn = fs[name]
            need(not fn.decorator_list, "ADAPTER_DECORATOR: "+name)
            if body is not None:
                edits.append((fn.lineno, fn.end_lineno, body))
            return fn
        lines = raw.splitlines(keepends=True)
        def change(name, action):
            f = func(name)
            edits.append((f.lineno, f.end_lineno, action(''.join(lines[f.lineno-1:f.end_lineno]))))
        def one(s, before, after):
            need(s.count(before) == 1, "ADAPTER_ANCHOR: "+before[:70])
            return s.replace(before, after, 1)
        def sub(s, pat, after):
            need(len(re.findall(pat, s, re.M | re.S)) == 1, "ADAPTER_PATTERN: "+pat[:65])
            return re.sub(pat, lambda m: after, s, count=1, flags=re.M | re.S)
        for name in ("UPDATE_REPO_RAW","UPDATE_REPO_CDN","UPDATE_CHECK_INTERVAL","script_dir"):
            n = assigns[name]
            edits.append((n.lineno, n.end_lineno, 'script_dir = str(_DATA)' if name == "script_dir" else ''))
        func("_startup_shortcut_path", "")
        func("_get_startup_enabled", "def _get_startup_enabled():\n    return False")
        func("_set_startup_enabled", 'def _set_startup_enabled(enabled):\n    return False, "Manage Windows startup in SwiftSlateManager.exe, option 8."')
        for name in ("_get_local_script_sha256", "_parse_installer_manifest", "_is_remote_newer",
                     "_format_remote_label", "_parse_version_tuple", "_fetch_text_from_sources",
                     "_fetch_latest_commit_summary", "_restart_after_update",
                     "_start_update_checker", "_stop_update_checker"):
            func(name, "")
        func("check_for_updates", '''def check_for_updates(notify_if_available=False, auto_apply=False, notify_if_current=False):
    message = "Use SwiftSlateManager.exe for verified ZIP updates."
    with _update_lock:
        _update_state.update(status="error", error=message, available=False)
    if notify_if_current or notify_if_available:
        notify("SwiftSlate Portable", message, NIIF_INFO)
    return _get_update_snapshot()''')
        func("apply_update", '''def apply_update(reopen_ui=True, target_path=None, restart=True):
    return False, "Use SwiftSlateManager.exe for verified ZIP updates."''')
        def loader(s):
            s = one(s, '    if not parsed_keys:',
                    '    if not parsed_keys and not (not api_keys and new_config.get("portable_setup") is True and new_config.get("api_keys") == []):')
            s = one(s, 'new_auto_update = bool(new_config.get("auto_update", False))', 'new_auto_update = False')
            return one(s, 'Create it in .swiftslate folder.', 'Check your Data folder.')
        change("load_config", loader)
        change("_ui_add_key", lambda s:one(s, '    cur_keys.append(trimmed)',
                         '    cfg.pop("portable_setup", None)\n    cur_keys.append(trimmed)'))
        change("_write_json_atomic", lambda s:one(s, '    tmp = f"{path}.',
                         '    _validate_before_write(path)\n    tmp = f"{path}.'))
        change("_ui_update_settings", lambda s:one(s, 'cfg["auto_update"] = bool(payload["auto_update"])',
                                                  'cfg["auto_update"] = False'))
        change("_apply_win32_ui_window_identity", lambda s:sub(s, r"^            py_dir = os\.path\.dirname\(sys\.executable\).*?^            _set_str\(_PKEY_AUM_RELAUNCH_CMD, [^\n]+",
                         """            _set_str(_PKEY_AUM_RELAUNCH_CMD, f'"{sys.executable}" --ui')"""))
        def browser(s):
            s = one(s, '    import webbrowser\n', '')
            s = one(s, '[browser, f"--app={url}", "--window-size=840,620"]', '_browser_args(browser, url)')
            return one(s, '            webbrowser.open(url)\n            log("Launched UI in default browser")',
                       '            _notify_debounced("Settings requires Edge, Chrome or Brave.", NIIF_ERROR)')
        change("_open_ui", browser)
        change("_find_chromium_app_browser", lambda s:one(s, "if path and os.path.exists(path):",
                                                       "if os.path.isabs(path) and os.path.isfile(path) and _allowed_browser(path):"))
        def main(s):
            s = one(s, '    _start_update_checker()\n', '')
            s = one(s, '    _stop_update_checker()\n', '')
            s = one(s, '    if not load_config():', '    _defaults()\n    if not load_config():')

            s = one(s, '    _ensure_notify_icon()\n', '''    _ensure_notify_icon()
    if "--portable-smoke" in sys.argv:
        _record_stat("portable-self-test")
        _write_json_atomic(str(_DATA / ".ready.json"), {"hwnd": int(hwnd_main), "pid": os.getpid()})
''')
            return one(s, 'open(log_path, "w",', 'open(log_path, "a",')
        change("main", main)
        change("acquire_singleton", lambda s:one(s, 'open(lock_path, "w")','open(lock_path, "a+")\n            _mutex_handle.seek(0)'))
        change("wnd_proc", lambda s:one(s, 'else "Check for Updates"', 'else "Portable update instructions"'))
        n = assigns["_UI_HTML"]
        ui = "".join(lines[n.lineno-1:n.end_lineno])
        for ident in ("set-startup", "set-autoupdate"):
            ui = one(ui, 'id="'+ident+'" type="checkbox"', 'id="'+ident+'" type="checkbox" disabled')
        ui = one(ui, '>Start on Windows login<', '>Windows startup<')
        ui = one(ui, '<label class="switch"><input id="set-startup" type="checkbox" disabled><span class="switch-track"></span></label>',
                 '<span class="caption">SwiftSlateManager.exe &middot; Option 8</span><input id="set-startup" type="hidden" disabled>')
        ui = one(ui, '>Auto-update in background<', '>Updates via SwiftSlateManager.exe<')
        ui = sub(ui, r'      const resp = await fetch\("/api/commands/export".*?^      .*?"Commands exported\."[^\n]*',
                 '''      const res = await api("/api/portable-export", {});
      $("backup-msg").className = "msg ok"; $("backup-msg").textContent = res.message; $("backup-msg").style.display = "block";''')
        edits.append((n.lineno,n.end_lineno,ui))
        change("_start_ui_server", lambda s:one(s, '                    elif path == "/api/commands/import":',
              '''                    elif path == "/api/portable-export":
                        saved = _export_commands(_read_commands_file_list())
                        ok, res = True, {"message": "Saved in Data/Exports/" + saved}
                    elif path == "/api/commands/import":'''))
        for a,b,v in sorted(edits, reverse=True):
            lines[a-1:b] = [v.rstrip()+"\n"]
        result = one("".join(lines), '        main()\n    finally:\n        _close_log_file()',
                     '''        if "--portable-check" in sys.argv:
            _portable_check()
        else:
            main()
    finally:
        _close_log_file()''')
    t = ast.parse(result)
    need(any(isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=="APP_VERSION" and
             ast.literal_eval(n.value)==version for n in t.body), "SOURCE_VERSION_MISMATCH")
    need("script_dir = str(_DATA)" in result and "_browser_args(browser, url)" in result
         and '_defaults()' in result and 'webbrowser.open' not in result and
         'install.ps1"' not in result and '_start_update_checker(' not in result, "ADAPTER_POSTCONDITION")
    if policy is not None:
        check_surface(t, policy)
    compile(prefix + result, "SwiftSlate", "exec")
    return prefix + result
