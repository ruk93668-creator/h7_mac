"""实际 Windows 命令行拆分与只读临时头文件取证。"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tir.legacy_header_sitecustomize import parse_argv,observe


class LegacyHeaderObserverTests(unittest.TestCase):
    def test_real_windows_serialized_argv_roundtrip(self):
        values=[r"D:\32\ARM\ARMCC\Bin\armcc.exe","--cpu","Cortex-M7","-O2","-I",r"C:\folder with spaces\input","-DNAME=\"value with spaces\"","-c","source.c"]
        self.assertEqual(parse_argv(subprocess.list2cmdline(values)),values)
        self.assertEqual(parse_argv(values),values)

    def test_external_header_bytes_preserved_from_string_event(self):
        with tempfile.TemporaryDirectory(prefix="tir-header-observer-") as temp:
            root=Path(temp);include=root/"external include";include.mkdir();raw=b"#define PRIVATE_TEST 17\n";(include/"bsp_sdram.h").write_bytes(raw)
            output=root/"audit";output.mkdir()
            command=[r"D:\32\ARM\ARMCC\Bin\armcc.exe","-O0","-I",str(include),"-c","input.c","-o","out.o"]
            with patch.dict(os.environ,{"TIR_LEGACY_HEADER_AUDIT":str(output),"TIR_LEGACY_CONTROL_ROOTS":"[]"}):
                observe("subprocess.Popen",(command[0],subprocess.list2cmdline(command),str(root),{}))
            records=list(output.glob("*.json"));self.assertEqual(len(records),1)
            result=json.loads(records[0].read_bytes());self.assertEqual(result["errors"],[]);self.assertEqual(result["argv"],command)
            self.assertEqual(len(result["inputs"]),1);row=result["inputs"][0]
            self.assertEqual(row["sha256"],hashlib.sha256(raw).hexdigest());self.assertEqual(Path(row["snapshot_path"]).read_bytes(),raw)
            self.assertEqual((include/"bsp_sdram.h").read_bytes(),raw)
