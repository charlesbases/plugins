"""官方 portable schema、技能检查器及来源引用校验。"""

import importlib.metadata
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

import jsonschema

from support import PLUGIN, REPOSITORY, SCRATCH, sha, write_json


class PackageTests(unittest.TestCase):
    def test_exact_official_agent_plugins_schemas(self):
        evidence = []
        for name in ("plugin", "mcp"):
            schema_path = SCRATCH / (name + ".schema.json")
            self.assertTrue(schema_path.is_file(), "Prepare exact official schemas in the validation scratch directory.")
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            document = json.loads((PLUGIN / (name + ".json")).read_text(encoding="utf-8"))
            expected = f"https://agent-plugins.org/schemas/1.0.0/{name}.schema.json"
            self.assertEqual(schema["$id"], expected)
            self.assertEqual(document["$schema"], expected)
            jsonschema.Draft202012Validator.check_schema(schema)
            jsonschema.Draft202012Validator(schema).validate(document)
            evidence.append({"schema": expected, "sha256": sha(schema_path), "bytes": schema_path.stat().st_size})
        write_json(SCRATCH / "package-schema-evidence.json", evidence)

    def test_skill_creator_and_official_skills_ref(self):
        skill = PLUGIN / "skills/pixelwright"
        checker = Path(os.environ.get("SKILL_QUICK_VALIDATE", "D:/Codex/skills/.system/skill-creator/scripts/quick_validate.py"))
        self.assertTrue(checker.is_file())
        reference = SCRATCH / "skills-ref/src"
        self.assertTrue((reference / "skills_ref/cli.py").is_file())
        commands = [[sys.executable, "-B", str(checker), str(skill)],
                    [sys.executable, "-B", "-c", "import sys;sys.path.insert(0,sys.argv[1]);from skills_ref.cli import main;main(['validate',sys.argv[2]])", str(reference), str(skill)]]
        results = []
        for command in commands:
            result = subprocess.run(command, text=True, encoding="utf-8", capture_output=True, timeout=30)
            results.append({"command": command, "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        write_json(SCRATCH / "skill-validation-evidence.json", results)

    def test_entrypoints_references_and_source_only_portability(self):
        drive_path = re.compile(r"(?<![A-Za-z])[A-Za-z]:/")
        for value in ("https://agent-plugins.org/", "pixelwright://contract"):
            self.assertIsNone(drive_path.search(value))
        for value in ("D:/local/path", "C:" + chr(92) + "Users" + chr(92) + "person"):
            self.assertIsNotNone(drive_path.search(value.replace(chr(92), "/")))
        document = json.loads((PLUGIN / "mcp.json").read_text())
        server = document["mcpServers"]["pixelwright"]
        self.assertEqual(server["type"], "stdio")
        self.assertEqual(server["command"], "python")
        self.assertEqual(server["args"][0], "-B")
        self.assertTrue((PLUGIN / server["args"][1].replace("${PLUGIN_ROOT}/", "")).is_file())
        for markdown in (PLUGIN / "skills").rglob("*.md"):
            for destination in re.findall(r"\]\(([^)]+)\)", markdown.read_text(encoding="utf-8")):
                if "://" not in destination and not destination.startswith("#"):
                    self.assertTrue((markdown.parent / destination.split("#")[0]).is_file(), destination)
        self.assertEqual(list(PLUGIN.rglob("*.pyc")), [])
        self.assertEqual(list(PLUGIN.rglob("__pycache__")), [])
        for path in [PLUGIN / "plugin.json", PLUGIN / "mcp.json", *list((PLUGIN / "src").rglob("*.py"))]:
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(drive_path.search(text.replace(chr(92), "/")), str(path))
        marketplace = json.loads((REPOSITORY / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
        self.assertIn("pixelwright", json.dumps(marketplace))
        versions = {name: importlib.metadata.version(name) for name in ("mcp", "Pillow", "jsonschema", "PyYAML", "strictyaml", "python-dateutil", "six")}
        self.assertEqual(versions["mcp"], "2.3.0")
        self.assertEqual(versions["Pillow"], "13.0.0")
        write_json(SCRATCH / "tool-versions.json", {"python": sys.version, "packages": versions,
                                                  "skills_ref_commit": (SCRATCH / "skills-ref-commit.txt").read_text()})
