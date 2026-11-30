# Pixelwright validation tests

These tests exercise the source package, the official MCP SDK stdio client, and a licensed local Aseprite. Review labels in the tests are deliberately synthetic calibration labels; they do not establish authentic agent separation or aesthetic approval.

Use an isolated Python 3.11+ virtual environment with the package's pinned runtime dependencies. The validation-only packages are `jsonschema`, `PyYAML`, `strictyaml==1.7.3` and its `python-dateutil`/`six` dependencies. The process tests target Windows. A currently available Node executable is used only for the native junction test; it is not a plugin runtime dependency.

Set `ASEPRITE_BIN` to the native Aseprite executable and `PIXELWRIGHT_TEST_ROOT` to a fresh, owned scratch directory outside the plugin installation. Do not override HOME, USERPROFILE or CODEX_HOME. Every Python invocation should include `-B`. All terminal examples below use Bash.

The project startup tests launch the command in the shipped MCP manifest with the base Python. Download compatible wheels once with `python -m pip download --only-binary=:all: -r plugins/pixelwright/requirements.txt -d "$PIXELWRIGHT_TEST_ROOT/wheels"` and set `PIXELWRIGHT_TEST_WHEELHOUSE` to that directory. The tests cover both MCP handshakes, interrupted activation, concurrent retry, offline reuse, a file-configured wheel source and installation redirects. After changing tool schemas, regenerate the pre-project catalog with the prepared environment's command `python -B plugins/pixelwright/scripts/build_catalog.py`. The catalog parity test compares it with the live SDK.

Before running package tests, download these exact official schema URLs into that scratch directory as `plugin.schema.json` and `mcp.schema.json`:

- https://agent-plugins.org/schemas/1.0.0/plugin.schema.json
- https://agent-plugins.org/schemas/1.0.0/mcp.schema.json

Obtain the official Agent Skills reference checker from `https://github.com/agentskills/agentskills` at commit `83021e2be457a9b6679148719c1f6074f0ad975e`. Put its `skills-ref/src/skills_ref` directory at `$PIXELWRIGHT_TEST_ROOT/skills-ref/src/skills_ref`, and put the commit ID in `$PIXELWRIGHT_TEST_ROOT/skills-ref-commit.txt`. It is a demonstration checker, not a runtime dependency. Set `SKILL_QUICK_VALIDATE` to the installed skill-creator `scripts/quick_validate.py`; the current Windows validation default is `D:/Codex/skills/.system/skill-creator/scripts/quick_validate.py`.

Run from the repository root with the isolated interpreter:

```bash
python -B -m unittest discover -s plugins/pixelwright/tests -v
```

For a scoped rerun, choose the matching file or named method, for example:

```bash
python -B -m unittest discover -s plugins/pixelwright/tests -p test_process.py -v
```

The tests snapshot complete personal Aseprite profile contents and metadata before the first real Aseprite launch. Their own file reads can update access times on Windows. Only when content and every other captured field still match do they restore those read-induced access times. Any other change fails the check without blanket restoration. Use a fresh scratch directory for a new independent validation session; reusing a stale profile baseline could mistake unrelated later user edits for validation changes.

Temporary test cases clean themselves. The current original 48×40 architectural sample, compact logs, source schemas, checker, and profile snapshot remain under the chosen scratch directory for the controller's independent review. The sample has one multi-layer ASE, one composite and one current atlas/JSON. After review, stop owned processes, verify profile/source restoration and delete only that owned scratch directory. Do not retain profile snapshots as public or permanent artifacts. A skipped native symbolic-link test remains a coverage limitation even if the distinct NTFS junction escape test passes.
