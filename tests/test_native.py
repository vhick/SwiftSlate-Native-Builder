import copy
import hashlib
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch as mock
from builder.adapter import ROOT, patch, check_surface, imports, digest
from builder.package import jsonfile
from builder.pipeline import identity
from builder.source import POLICY, choose, manifest, tree_files, existing
from native import maintenance as m
import ast

class Source(unittest.TestCase):
    def test_ordering(self):
        releases=[dict(draft=False,prerelease=False,tag_name=v,name=v) for v in ("v1.8.0","v1.10.0","v1.9.9","v2.0.0-beta")]
        releases.append(dict(draft=False,prerelease=True,tag_name="v7.0.0",name="Preview"))
        self.assertEqual(choose(releases,[{"name":"v7.0.0"}]),("release","v1.10.0"))
        self.assertEqual(choose([],[]),("manifest",None))
        self.assertEqual(choose([], [{"name":"v2.0.1"}]),("tag","v2.0.1"))
        with self.assertRaises(ValueError):
            choose([], [{"name":"v2.0.1-rc1"}])

    def test_layout(self):
        tree={"tree":[dict(path="pkg/new/"+x,type="blob",mode="100644")
                      for x in ("SwiftSlate.pyw","commands.json","LICENSE","install.ps1")]}
        self.assertEqual(len(tree_files(tree)),4)
        tree["tree"].append(dict(path="requirements.txt",type="blob",mode="100644"))
        with self.assertRaisesRegex(ValueError,"DEPENDENCY"):
            tree_files(tree)
        tree["tree"][-1]["path"]="another/SwiftSlate.pyw"
        with self.assertRaisesRegex(ValueError,"LAYOUT"):
            tree_files(tree)

    def test_runtime_manifest(self):
        files={"commands.json":b'[{"type":"ai","trigger":"fix"}]', "SwiftSlate.pyw":b"source",
               "LICENSE":b"license"}
        def make(py):
            return (f'$appVersion = "2.1.0"\n$pythonVersion = "{py}"\n'
                + "".join(f'"{k}" = "{digest(v)}"\n' for k,v in files.items() if k in ("SwiftSlate.pyw","commands.json"))
                + '"python.zip" = "'+"1"*64+'"\n').encode()
        with mock.dict(POLICY,license_sha256=digest(files["LICENSE"]),shell_defaults_sha256=digest(b"[]")):
            files["install.ps1"]=make("3.13.17")
            self.assertEqual(manifest(files,"v2.1.0")[1],"3.13.17")
            files["install.ps1"]=make("3.14.1")
            with self.assertRaisesRegex(ValueError,"PYTHON_API"):
                manifest(files,None)
            files["install.ps1"]=make("3.13.17")
            files["SwiftSlate.pyw"]=b"modified"
            with self.assertRaisesRegex(ValueError,"PIN_MISMATCH"):
                manifest(files,None)

    def test_version_review(self):
        with self.assertRaisesRegex(ValueError,"UPSTREAM_PORTABLE"):
            patch("def portable_mode(): pass","2.0.1",POLICY)
        with self.assertRaisesRegex(ValueError,"STORAGE_ROOT"):
            patch("script_dir = 'elsewhere'","2.0.0",POLICY)
        with self.assertRaisesRegex(ValueError,"DEPENDENCY"):
            imports(ast.parse("import not_a_standard_dependency"))
        with self.assertRaisesRegex(ValueError,"STORAGE_REVIEW"):
            check_surface(ast.parse("open('file','w')"),{"sensitive_calls":[]})

    def test_build_inputs(self):
        a=dict(inputs={},python="3.13.15",pins={},revision="b1r1",toolchain={},builder_sha256="a",
               profile=1,repository="test/user",publisher={},version="2.0.0")
        for k in ("inputs","python","pins","revision","toolchain","builder_sha256","publisher","version"):
            self.assertNotEqual(identity(a),identity(dict(a,**{k:"changed"})))
        self.assertEqual(identity(a),identity(dict(a,runner="changed")))

    def test_immutable_release(self):
        name="test.zip"
        line="f"*64+"  test.zip\n"
        obj={"body":"<!-- portable-release-publisher:managed:v2 -->","draft":False,"prerelease":False,
             "assets":[{"name":n,"state":"uploaded","digest":"sha256:"+v}
                       for n,v in ((name,"f"*64),("SHA256SUMS.txt",digest(line.encode())))]}
        with mock("builder.source.api",return_value=obj):
            self.assertTrue(existing("owner/repo","test",name))
            obj["assets"][0]["digest"]="sha256:"+"e"*64
            with self.assertRaisesRegex(ValueError,"CHECKSUM_MISMATCH"):
                existing("owner/repo","test",name)
            obj["body"]="manually created"
            with self.assertRaisesRegex(ValueError,"RESERVED_TAG"):
                existing("owner/repo","test",name)

    def test_workflow(self):
        workflows=list((ROOT/".github/workflows").glob("*.yml"))
        self.assertEqual(len(workflows),2)
        text="\n".join(p.read_text(encoding="utf-8") for p in workflows)
        for bad in ("installer"+"-engine","portable"+"-package-builder","appinfo"+".ini","launch"+"er.exe","mode: choice"):
            self.assertNotIn(bad,text.lower())
        self.assertEqual(text.count("portable-release-publisher@"+POLICY["publisher"]["commit"]),2)
        self.assertLess(text.index("dry-run: 'true'"),text.index("dry-run: 'false'"))
        self.assertIn("workflow_dispatch:",text)
        self.assertNotIn("pull_request:",text)

class Maintenance(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        base=Path(t.name)
        self.root=base/"installed"
        self.pkg=base/"package.zip"
        self.dest=base/"new"
        for root,tag in [(self.root,"original"),(self.dest,"update")]:
            rt=root/"Runtime"
            rt.mkdir(parents=True)
            for name in ("SwiftSlate.exe","SwiftSlateManager.exe","Runtime/commands.json","Runtime/LICENSE.txt"):
                (root/name).write_text("unit fixture "+tag)
            jsonfile(root/"Build.json",dict(product=m.PRODUCT,profile=1,version="2.0.0",
                       revision="b1r1",repository="example/user",identity=tag))
            jsonfile(root/"Files.json",m.payload(root))
        with zipfile.ZipFile(self.pkg,"w") as z:
            for p in self.dest.rglob("*"):
                if p.is_file():
                    z.write(p,"SwiftSlate/"+p.relative_to(self.dest).as_posix())
        self.digest=m.sha(self.pkg)
        self.data=self.root/"Data"
        (self.data/"empty"/"nested").mkdir(parents=True)
        (self.data/".lock").touch()
        (self.data/"notes.txt").write_bytes(b"keep")
        (self.root/"user.txt").write_bytes(b"not managed")
        jsonfile(self.data/"config.json",{"api_keys":[],"prefix":"!"})
        jsonfile(self.data/"commands.json",[])
        self.state=m.inventory(self.data)

    def intact(self):
        self.assertEqual(m.inventory(self.data),self.state)
        self.assertEqual((self.root/"user.txt").read_bytes(),b"not managed")

    def test_replace_and_uninstall(self):
        folder=m.prepare(self.root,self.pkg,self.digest)
        m.switch(self.root,folder)
        self.assertEqual(m.verify(self.root)["identity"],"update")
        self.assertEqual(m.verify(folder)["identity"],"original")
        self.assertEqual(m.inventory(folder/"Data"),self.state)
        self.intact()
        recovery=m.prepare(self.root)
        m.switch(self.root,recovery)
        self.assertFalse((self.root/"SwiftSlate.exe").exists())
        self.assertEqual(m.verify(recovery)["identity"],"update")
        self.intact()

    def test_injected_failure_each_step(self):
        for at in range(1,11):
            folder=m.prepare(self.root,self.pkg,self.digest)
            count=0
            def fail(src,dst):
                nonlocal count
                count+=1
                if count==at:
                    raise OSError("simulated")
                os.rename(src,dst)
            with self.assertRaisesRegex(OSError,"simulated"):
                m.switch(self.root,folder,move=fail)
            self.assertEqual(m.verify(self.root)["identity"],"original")
            self.intact()

    def test_data_changed_after_checkpoint(self):
        folder=m.prepare(self.root,self.pkg,self.digest)
        (self.data/"notes.txt").write_bytes(b"new")
        with self.assertRaisesRegex(ValueError,"Data changed"):
            m.switch(self.root,folder)
        self.assertEqual((self.data/"notes.txt").read_bytes(),b"new")

    def test_no_clobber(self):
        (self.root/"Runtime/user.txt").write_bytes(b"owned by user")
        with self.assertRaisesRegex(ValueError,"Payload changed"):
            m.prepare(self.root)
        self.intact()

    def test_invalid_profile(self):
        (self.data/"commands.json").write_bytes(b"not json")
        with self.assertRaises(ValueError):
            m.prepare(self.root,self.pkg,self.digest)
        self.assertEqual(m.verify(self.root)["identity"],"original")

    def test_zip_safety(self):
        with self.assertRaisesRegex(ValueError,"SHA-256"):
            m.prepare(self.root,self.pkg,"f"*64)
        for bad in ("SwiftSlate/Data/config.json","SwiftSlate/../escape","SwiftSlate/Runtime/CON.txt",
                    "SwiftSlate/Runtime/C:file","SwiftSlate/Runtime/back\\path","SwiftSlate/BUILD.JSON"):
            with zipfile.ZipFile(self.pkg,"w") as z:
                z.writestr(bad,b"bad")
            with self.assertRaises(ValueError):
                m.prepare(self.root,self.pkg,m.sha(self.pkg))
        self.intact()

    def test_import_only_when_fresh(self):
        old=self.root/"original"
        old.mkdir()
        (old/"SwiftSlate.pyw").write_bytes(b"fixture")
        for name in ("config.json","commands.json"):
            shutil.copy2(self.data/name,old/name)
        m.migrate(old,self.dest)
        self.assertEqual((old/"config.json").read_bytes(),(self.dest/"Data/config.json").read_bytes())
        with self.assertRaises(ValueError):
            m.migrate(old,self.root)
        self.intact()

    def test_downgrade_or_other_repository(self):
        old=m.verify(self.root)
        for key,value in [("version","1.0.0"),("profile",2),("repository","alt/user")]:
            with self.assertRaises(ValueError):
                m.compatible(old,dict(old,**{key:value}))

    def test_broken_link_refused(self):
        try:
            (self.data/"link").symlink_to(self.root/"user.txt")
        except OSError:
            self.skipTest("No permission to create test symlink")
        with self.assertRaisesRegex(ValueError,"Linked"):
            m.prepare(self.root)

