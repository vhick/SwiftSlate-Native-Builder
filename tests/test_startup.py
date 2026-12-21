"""Portable startup transaction tests. No test changes the Windows login folder."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from native import maintenance as m
from native import startup as login
from builder.package import jsonfile, record
from builder.adapter import ROOT

class TestLinks:
    """Deterministic shortcut fields for portable transaction testing on any OS."""
    def write(self, path, fields):
        with path.open("x", encoding="utf-8") as f:
            json.dump(fields, f)

    def read(self, path):
        return login.LinkFields(*json.loads(path.read_bytes()))

class Startup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.folder = self.base / "Fixture startup"
        self.folder.mkdir()
        self.root = self.base / "Portable app & user (ü)"
        (self.root / "Runtime").mkdir(parents=True)
        for name in ("SwiftSlate.exe", "SwiftSlateManager.exe", "Runtime/commands.json", "Runtime/LICENSE.txt"):
            (self.root / name).write_bytes(b"unit fixture only")
        record(self.root,dict(product=m.PRODUCT, profile=1, version="2.0.0", revision="b1r2",
                              repository="example/repo",identity="r2"))
        self.item = login.LoginShortcut(self.root, self.folder, TestLinks())

    def enable(self):
        self.item.change("enable",self.item.status())
        self.assertEqual(self.item.status().kind, "registered")
        return self.item.path.read_bytes()

    def relocate(self, copy=False):
        target = self.base / "Relocated"
        if copy:
            shutil.copytree(self.root,target)
        else:
            self.root.rename(target)
        return login.LoginShortcut(target,self.folder,TestLinks())

    def test_read_only_by_default(self):
        self.assertEqual(self.item.status().kind, "off")
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertFalse((self.root/"Data").exists())
        self.assertFalse((self.root/"Recovery").exists())

    def test_direct_target_no_arguments_and_verified_backup(self):
        raw = self.enable()
        fields = self.item.links.read(self.item.path)
        self.assertEqual(fields.target,str(self.root/"SwiftSlate.exe"))
        self.assertEqual(fields.args,"")
        self.assertEqual(fields.working,str(self.root))
        self.assertNotIn(self.item.token.read_text(),fields.description)
        with self.assertRaises(ValueError):
            self.item.change("enable", self.item.status())
        backup = self.item.change("disable", self.item.status())
        self.assertEqual(backup.read_bytes(),raw)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_repair_moved_copy(self):
        original = self.enable()
        other = self.relocate()
        self.assertEqual(other.status().kind,"moved")
        backup = other.change("repair", other.status())
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(other.status().kind,"registered")
        self.assertEqual(other.status().target, str(other.target))
        self.assertEqual(list(self.folder.iterdir()),[other.path])

    def test_live_copy_cannot_be_claimed(self):
        original = self.enable()
        other = self.relocate(copy=True)
        self.assertEqual(other.status().kind, "other-copy")
        for action in ("repair","disable","enable"):
            with self.assertRaises(ValueError):
                other.change(action,other.status())
        self.assertEqual(self.item.path.read_bytes(), original)

    def test_manual_same_name(self):
        self.item.path.write_bytes(b"user shortcut")
        self.assertEqual(self.item.status().kind,"unmanaged")
        for action in ("disable","repair","enable"):
            with self.assertRaises(ValueError):
                self.item.change(action, self.item.status())
        self.assertEqual(self.item.path.read_bytes(),b"user shortcut")

    def test_editing_arguments_or_target_breaks_ownership(self):
        self.enable()
        fields = self.item.links.read(self.item.path)
        changes = [dict(target=str(self.base/"SwiftSlate.exe"),working=str(self.base)),
                   dict(args="--debug"),dict(working=str(self.base)),dict(description="manual")]
        for edit in changes:
            self.item.path.unlink()
            self.item.links.write(self.item.path, fields._replace(**edit))
            self.assertEqual(self.item.status().kind,"unmanaged")
            with self.assertRaises(ValueError):
                self.item.change("disable",self.item.status())

    def test_existing_legacy_or_named_manual_entry(self):
        for name in (login.LEGACY_LINK,"SwiftSlate.exe - Shortcut.lnk","Launch SwiftSlate.ahk"):
            path=self.folder/name
            path.write_bytes(b"original")
            with self.assertRaisesRegex(ValueError,"Review other"):
                self.item.change("enable",self.item.status())
            self.assertEqual(path.read_bytes(),b"original")
            self.assertFalse(self.item.token.exists())
            path.unlink()

    def test_changed_since_display(self):
        self.enable()
        state=self.item.status()
        self.item.path.write_bytes(json.dumps(["user","user","custom",""]).encode())
        with self.assertRaises(ValueError):
            self.item.change("disable",state)
        self.assertEqual(self.item.links.read(self.item.path).description,"custom")

    def test_identity_loss_fails_safe(self):
        raw=self.enable()
        self.item.token.unlink()
        self.assertEqual(self.item.status().kind,"unmanaged")
        self.assertEqual(self.item.path.read_bytes(),raw)

    def test_failed_repair_restores_link(self):
        original=self.enable()
        other=self.relocate()
        publish=login._publish_new
        def fail_new(path,data):
            if data!=original:
                raise OSError("test write failure")
            publish(path,data)
        with patch.object(login,"_publish_new",side_effect=fail_new):
            with self.assertRaisesRegex(OSError,"test write failure"):
                other.change("repair",other.status())
        self.assertEqual(other.path.read_bytes(),original)
        self.assertEqual(other.status().kind,"moved")

    def test_uninstall_keeps_unrelated_entry_and_profile(self):
        raw=self.enable()
        other=self.folder/"Unrelated.lnk"
        other.write_bytes(b"keep this")
        profile=m.inventory(self.root/"Data")
        checkpoint=m.prepare(self.root)
        m.switch(self.root,checkpoint,startup=(self.item,self.item.status()))
        self.assertFalse(self.item.path.exists())
        self.assertEqual(other.read_bytes(),b"keep this")
        self.assertEqual(profile,m.inventory(self.root/"Data"))
        self.assertEqual((checkpoint/"SwiftSlate Portable.lnk.disabled").read_bytes(),raw)

    def test_uninstall_failure_restores_exact_bytes(self):
        raw=self.enable()
        def fail(src,dest):
            if src.name=="Runtime":
                raise OSError("file locked")
            os.rename(src,dest)
        checkpoint=m.prepare(self.root)
        with self.assertRaisesRegex(OSError,"file locked"):
            m.switch(self.root,checkpoint,move=fail,startup=(self.item,self.item.status()))
        self.assertEqual(m.verify(self.root)["revision"],"b1r2")
        self.assertEqual(self.item.path.read_bytes(),raw)
        self.assertEqual(self.item.status().kind,"registered")

    def test_no_overwrite_even_when_other_entry_appears(self):
        self.item.path.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            login._publish_new(self.item.path,b"replacement")
        self.assertEqual(self.item.path.read_bytes(),b"keep")
        self.assertEqual(list(self.folder.iterdir()),[self.item.path])

    def test_console_choices_and_no_side_effect_on_cancel(self):
        # Exercise the manager exactly as concatenated for the C resource.
        context={"__name__":"__main__"}
        for part in ("maintenance.py","startup.py","startup_menu.py"):
            exec((ROOT/"native"/part).read_bytes(),context)
        context["startup_folder"]=lambda:self.folder
        context["ShellLinks"]=TestLinks
        with patch("builtins.print"),patch("builtins.input",side_effect=["1","cancel","0"]):
            context["login_menu"](self.root)
        self.assertFalse(self.item.path.exists())
        with patch("builtins.print"),patch("builtins.input",side_effect=["1","ENABLE","4","2","DISABLE","0"]):
            context["login_menu"](self.root)
        self.assertFalse(self.item.path.exists())
        self.assertTrue(self.item.token.exists())
