"""Structural checks only: never import the snapshots or the project."""

import ast
import hashlib
import json
import re
import unittest
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit


DATA = Path(__file__).resolve().parents[1] / "evaluation" / "pr30" / "cases.json"
SHA256 = "54aabd2af5e15c582e9a8bdbd5d31f6ca49d26027b86ce225e6a369f900bcc5b"


class FrozenCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = DATA.read_bytes()
        cls.cases = json.loads(cls.raw)

    def test_freeze(self):
        self.assertEqual(hashlib.sha256(self.raw).hexdigest(), SHA256)
        self.assertIn(SHA256, DATA.with_suffix(".md").read_text(encoding="utf-8"))

    def test_population(self):
        self.assertIsInstance(self.cases, list)
        self.assertCountEqual([c["id"] for c in self.cases], [f"R{i:02}" for i in range(1, 31)])
        self.assertEqual(Counter(c["group"] for c in self.cases),
                         {"breaking": 10, "compatible": 10, "ambiguous": 10})
        self.assertEqual(len({c["input"]["host"] for c in self.cases}), 30)

    def test_snapshots(self):
        for case in self.cases:
            with self.subTest(case=case["id"]):
                self.assertEqual(set(case), {"id", "group", "reason", "input", "expected"})
                self.assertTrue(case["reason"].strip())
                data = case["input"]
                self.assertEqual(set(data), {"host", "before", "after", "peers"})
                self.assertNotEqual(data["before"], data["after"])
                self.assertTrue(data["peers"])
                self.assertNotIn(data["host"], data["peers"])
                for name in [data["host"], *data["peers"]]:
                    self.assertRegex(name, r"^[a-z][a-z0-9]*$")
                for files in [data["before"], data["after"], *data["peers"].values()]:
                    self.assertTrue(files)
                    for path, source in files.items():
                        self.assertRegex(path, r"^(?:\w+/)*\w+\.py$")
                        self.assertTrue(source.strip())
                        ast.parse(source, filename=path)

    def test_labels(self):
        for case in self.cases:
            with self.subTest(case=case["id"]):
                gold = case["expected"]
                self.assertEqual(set(gold), {"direct", "indirect", "abstain"})
                self.assertIs(gold["abstain"], case["group"] == "ambiguous")
                self.assertIsInstance(gold["direct"], list)
                self.assertIsInstance(gold["indirect"], list)
                self.assertEqual(bool(gold["direct"]), case["group"] == "breaking")
                if not gold["direct"]:
                    self.assertEqual(gold["indirect"], [])
                services = {d["service"] for d in gold["direct"]}
                self.assertEqual(len(set(gold["indirect"])), len(gold["indirect"]))
                self.assertTrue(set(gold["indirect"]) <= case["input"]["peers"].keys() - services)
                for direct in gold["direct"]:
                    self.check_reference(case["input"], direct)

    def check_reference(self, data, direct):
        self.assertEqual(set(direct), {"method", "route", "service", "route_path",
                                      "route_line", "caller_path", "caller_line"})
        self.assertRegex(direct["method"], r"^(GET|POST|PUT|DELETE|PATCH)$")
        self.assertTrue(direct["route"].startswith("/"))
        verb = direct["method"].lower()
        for key in ("route_line", "caller_line"):
            self.assertIs(type(direct[key]), int)
            self.assertGreater(direct[key], 0)

        old = data["before"][direct["route_path"]]
        decorators = [d for fn in ast.walk(ast.parse(old))
                      if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                      for d in fn.decorator_list if d.lineno == direct["route_line"]]
        self.assertEqual(len(decorators), 1)
        decorator = decorators[0]
        self.assertEqual(decorator.func.attr, verb)
        local_path = decorator.args[0].value
        self.assertTrue(direct["route"].endswith(local_path))
        if local_path != direct["route"]:
            self.assertIn('APIRouter(prefix="/valves")', old)
            self.assertIn('include_router(router, prefix="/north")', data["before"]["main.py"])
            self.assertEqual(direct["route"], "/north/valves" + local_path)

        peer = data["peers"][direct["service"]][direct["caller_path"]]
        calls = [node for node in ast.walk(ast.parse(peer))
                 if isinstance(node, ast.Call) and node.lineno == direct["caller_line"]
                 and isinstance(node.func, ast.Attribute) and node.func.attr == verb]
        self.assertEqual(len(calls), 1)
        arg = calls[0].args[0]
        # Compare f-string slots structurally, without evaluating expressions.
        url = arg.value if isinstance(arg, ast.Constant) else "".join(
            part.value if isinstance(part, ast.Constant) else "_" for part in arg.values
        )
        target = urlsplit(url)
        self.assertEqual((target.scheme, target.netloc), ("http", data["host"]))
        pattern = "/".join("[^/]+" if segment.startswith("{") else re.escape(segment)
                           for segment in direct["route"].split("/"))
        self.assertIsNotNone(re.fullmatch(pattern, target.path))
