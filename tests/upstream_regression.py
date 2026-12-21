"""Optional check on Linux using only the reviewed, hash-pinned upstream test modules.
Each execution is a new process. The source audit hook is process-wide.
"""
import ast
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from builder.adapter import patch, digest, need
from builder.source import get, POLICY, source_files, manifest

def cases(suite):
    for test in suite:
        if isinstance(test,unittest.TestSuite):
            yield from cases(test)
        elif ".test_updater_" not in test.id():
            yield test

def main():
    need(sys.platform.startswith("linux"),"Use Linux with Python 3.13 for this optional baseline check")
    record=json.loads((ROOT/"docs/Audited-source.json").read_bytes())
    sha=record["commit"]
    files,_=source_files(sha)
    version,_,pins=manifest(files,None)
    need(pins==record["pins"],"Baseline manifest changed")
    raw=files["SwiftSlate.pyw"].decode("utf-8-sig")
    src=patch(raw,version,POLICY)
    need(patch(src,version,POLICY)==src,"Patch is not idempotent")
    need(digest(src.encode())==record["patched_sha256"],"Audited adapter changed. Review and refresh the record.")
    # Verify a compatible source version change and refuse unreviewed writes.
    new="2.99.1"
    patch(raw.replace('APP_VERSION = "'+version+'"','APP_VERSION = "'+new+'"',1),new,POLICY)
    try:
        patch(raw+'\nopen("leak", "w")\n',version,POLICY)
    except ValueError as exc:
        need("STORAGE_REVIEW" in str(exc),"Wrong safety check")
    else:
        raise RuntimeError("Adapter missed an added write")
    work=Path(tempfile.mkdtemp(prefix="swiftslate-check-"))
    print("Disposable test directory",work)
    (work/"tests").mkdir()
    (work/"Runtime").mkdir()
    (work/"Runtime/commands.json").write_bytes(files["commands.json"])
    (work/"SwiftSlate.pyw").write_bytes(src.encode())
    for name,pin in record["test_hashes"].items():
        data=get(f"https://raw.githubusercontent.com/{POLICY['repo']}/{sha}/tests/{name}")
        need(digest(data)==pin,"Test integrity failed")
        (work/"tests"/name).write_bytes(data)
    sys.executable=str(work/"SwiftSlate.exe")
    sys.dont_write_bytecode=True
    suite=unittest.TestLoader().discover(str(work/"tests"))
    tests=unittest.TestSuite(cases(suite))
    need(tests.countTestCases()==43,"Baseline test count changed")
    result=unittest.TextTestRunner(verbosity=1).run(tests)
    need(result.wasSuccessful(),"Regression failure")
    app=sys.modules["test_core_logic"].SS
    app._defaults()
    need(app.load_config() and not app.api_keys,"First launch setup failed")
    need(not app._get_startup_enabled() and not app._set_startup_enabled(True)[0],"Autostart gate failed")
    need(not app.apply_update()[0],"Script replacement gate failed")
    app._record_stat("test")
    app._ensure_icon_file()
    app._export_commands(app._read_commands_file_list())
    for item in ("config.json","stats.json","commands.json","swiftslate.ico","Exports"):
        need((work/"Data"/item).exists(),"Missing "+item)
    try:
        (work/"outside.txt").write_bytes(b"test")
    except PermissionError:
        print("Storage, export, setup, disabled updater and write guard passed.")
    else:
        raise RuntimeError("Write escaped Data")

if __name__=="__main__":
    main()
