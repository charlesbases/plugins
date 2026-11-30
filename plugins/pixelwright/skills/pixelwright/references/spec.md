# Pixelwright native contract v1

Pixelwright 26.1130.1 uses a host Python 3.11+ with venv and ensurepip, plus a user-provided Aseprite with scripting. The portable entry `python -B ${PLUGIN_ROOT}/scripts/launch.py` can serve the SDK's packaged discovery catalog using the standard library. The first `doctor(project_root=..., aseprite_path=...)` or `create_asset(project_root=..., ...)` selects a game. The launcher serializes setup in that game's `.venv`, installs the pinned `requirements.txt` there as needed, then forwards this connection to the official SDK server under that interpreter. Setup messages go to stderr. Existing compatible packages are reused offline. A failed setup returns a tool error and can be retried on the same connection. An occupied non-venv directory is preserved.

Use a separate MCP connection for each game. When resuming an asset, the launcher reads its ownership marker to locate an existing project environment. For an older asset without an environment, pass its game root to doctor explicitly. A stand-alone doctor without a project can still inspect a preconfigured host Python. After creating an asset, `doctor(asset_path=...)` verifies its recorded Aseprite executable and runtime profile. `ASEPRITE_BIN`/PATH remains available when the host forwards it. Select the game's existing art directory independently of Python setup.

Cold installation uses pip's configured index, certificate, proxy and local wheel sources. Pixelwright selects the project's interpreter explicitly. If a pip configuration file points `target`, `prefix` or `root` elsewhere, setup reports the option before installing. Cancelling the activating request or closing the client before handoff stops that setup and skips its asset operation. A later call can resume environment preparation.

## Paths and files

`create_asset(project_root, resource_dir, asset_name, config, planner_id, aseprite_path=None)` takes native absolute project_root and the project's explicit resource convention. `resource_dir` is either a relative path beneath that project or an absolute contained resource path. The resource directory must be a strict project descendant. `asset_name` and all design IDs use `[A-Za-z][A-Za-z0-9_-]{0,63}`. An occupied asset directory is rejected. An explicit `aseprite_path` must be a native absolute existing file and is validated before any asset/resource write; invalid explicit paths never fall back to environment/PATH. The normalized optional path is stored as `aseprite_path` in the existing hashed `.pixelwright.json` marker, without changing the canvas/config hash or creating another configuration file. It is fixed at creation for this version; no rebind operation is provided. Subsequent tools load the returned `asset_path` and its recorded binding across sessions, validating marker and resource boundaries. A missing bound binary does not prevent status/recovery reads, but actual Aseprite actions fail until that recorded path is available. Markers without the optional field retain default env/PATH behavior. No arbitrary extra marker fields or plugin-install resource writes are allowed.

Permanent files are `.pixelwright.json` (frozen config, ownership, source/version provenance), `state.json` (one current planbook, accepted plans, pending revision and bounded evidence), `asset.aseprite` (one multilayer editable master), `composite.png`, and finally `atlas.png` / `atlas.json`. `.work` holds at most one candidate ASE plus necessary review/inspection exports. Committing or publishing cleans it. Failed Aseprite jobs remove their own outputs. Submitting a revision or re-exporting discards only pending atlas work/receipts: current published files and metadata remain while the accepted master is unchanged. Committing a revised master invalidates its old atlas; accepting a replacement atlas replaces the current exports. No permanent per-layer ASE/PNG or obsolete design archives are made.

State/marker envelopes carry SHA-256 fingerprints. Every receipt binds config, plan/spec, candidate/export and relevant master hashes. These are accidental-staleness checks, not security signatures. A single-writer `.lock` provides a clear busy error and is removed in `finally`. A crash may leave a lock; inspect its PID and remove it only after confirming the process stopped. A multi-file commit records `committing` / `publishing` before replacing artifacts; interruption is surfaced and never silently advances. Restore a consistent recorded version after manual inspection. Current-state hashes and receipt hashes are not adversarial tamper-proof storage.

## Frozen config and full plan

Input models reject unsupported fields, coercive integers, duplicate IDs, missing coverage, unknown colors and invalid rectangles. JSON file input also rejects duplicate object keys. Canvas and atlas axes are 1..2048; maximum is 4,194,304 pixels. Assets are static with one frame, normal blend and opacity 255. Atlas state/direction names do not imply animation.

Config example:

```json
{
  "contract_version": 1,
  "width": 4,
  "height": 4,
  "palette": {"clear": [0,0,0,0], "ink": [32,40,56,255]},
  "layers": ["base", "detail"],
  "requirements": [{"id":"silhouette","text":"A centered two-pixel-wide solid square, clean edges.","targets":["layer","composite","atlas"]}],
  "guides": {"points":{},"lines":{},"parallel":[]}
}
```

Palette entries are explicit integer RGBA bytes; alpha is exactly 0 or 255. Every transparent color is exactly `[0,0,0,0]`. Semi-transparency is rejected, never quantized. Layers are ordered bottom-to-top. Requirements have ID/text and applicable targets (default all three). Canvas, palette, layer list, requirements and guides remain frozen; changing them requires a newly planned asset, not mutation of an accepted contract.

`submit_plan(asset_path, planner_id, plan?, plan_file?, revision?, geometry_reason?)` requires exactly one inline `plan` or an absolute JSON `plan_file` in the invoking resource directory. A convenient transient input is `<asset_path>/.work/plan-input.json`; it is read before work cleanup. Larger plans can be authored by a reusable program, but must precede drawing and must not be extracted from a painted image. `scripts/example_plan.py` prints a small authored demonstration plan to stdout.

```json
{
  "id":"base",
  "rows":[[[4,"clear"]],[[1,"clear"],[2,"ink"],[1,"clear"]],[[1,"clear"],[2,"ink"],[1,"clear"]],[[4,"clear"]]],
  "rationale":"The two-by-two opaque square is centered on the four-by-four canvas.",
  "checks":[
    {"kind":"bounds","id":"bounds","rect":{"x":1,"y":1,"width":2,"height":2}},
    {"kind":"probe","id":"center","point":{"x":1,"y":1},"palette_id":"ink"},
    {"kind":"line","id":"top","start":{"x":1,"y":1},"end":{"x":2,"y":1},"palette_id":"ink"}
  ]
}
```

There must be exactly `height` rows, each an ordered list of `[positive_integer_length, palette_id]` runs covering exactly `width`. Every transparent pixel is explicit. One bounds check and at least one color probe are required. An entirely transparent layer is valid with `rect:null` and a transparent probe; Aseprite may omit its empty cel, which the inspector interprets as transparent without dropping the layer identity.

Geometry checks are separate authored assertions:

- `bounds`: exact opaque bounding rectangle, or null for fully transparent.
- `probe`: exact native point and palette color.
- `line`: `start` / `end` as points or named guide point IDs, with color. Integer Bresenham samples are checked.
- `edge`: the same line plus `outside:{x,y}` equal to one cardinal pixel and `outside_palette_id`; both edge and neighboring samples are checked.
- `guide_line`: named `guide` and color. `guides.points` owns shared endpoints; `guides.lines` maps IDs to `{start:point_id,end:point_id}`. `guides.parallel` contains `{first:line_id,second:line_id}`; integer vector cross products must be zero.

These prove only the declared pixel/bounds/line/edge/parallel constraints. Unchecked geometry, architectural coherence, semantics and taste remain visual-review obligations. Pixel equality never constitutes aesthetic approval.

## Ten tools and lifecycle

| Tool | Inputs and result |
| --- | --- |
| `doctor` | Pass project_root on first use. Optional asset_path or aseprite_path, never both (`plan_invalid`). Standalone reports the interpreter and package versions and checks the executable file. With asset_path it runs the owned profile probe and checks `app.fs.userConfigPath`. |
| `create_asset` | Explicit project/resource/name/config/planner, optional aseprite_path validated before writes; persists an optional fixed executable binding in existing frozen owned state, phase `awaiting_plan`. |
| `submit_plan` | Full plan or resource-contained JSON file; only next layer, or bounded accepted revision; phase `planned`. |
| `render_layer` | asset_path and implementer_id; real Aseprite blank-image painting; phase `rendered`. |
| `verify` | asset_path, target (`layer`, `composite`, `atlas`), verifier_id; independent Python pixels/geometry/metadata report. |
| `review` | asset_path, target, reviewer_id, verdict (`accept`/`reject`), observations, requirement_checks, clean_viewed, native_viewed, independent_session. |
| `compose` | asset_path; requires current accepted layer review; phase `composed`. |
| `export_atlas` | asset_path, spec, implementer_id; requires all layers/composite accepted; phase `atlas_exported`. |
| `status` | asset_path; phase, next action, last error, integrity/lock status, hashes and recent evidence. |
| `preview` | asset_path, target, optional crop, diagnostic scale and include_image; owned native metadata, path and optional <=500 KB image content. |

Sequence: create → submit only next layer → render → independent layer verify → independent layer review → compose → independent composite verify → independent composite review/commit → next layer. After all layers: export → independent atlas verify → independent atlas review/publish. Mechanical failures retain the gate; visual rejects do not advance it. No manual boolean can replace a current passing receipt.

Review checks contain `{id, passed, observation}` for exactly the relevant frozen requirements. Acceptance requires all to pass plus concrete observations. The reviewer must first inspect a clean full composition and then native details. `review` records those attestations; software cannot establish whether an agent truly looked or that aesthetic judgement was sound. Implementer and verifier/reviewer labels must differ. Host delegation must provide actual separate contexts; labels are not authenticated isolation.

`render_layer` can rerender the current plan and clears old candidate evidence. Re-submitting a pending plan also invalidates candidate evidence. `submit_plan` for an accepted layer needs `revision:{rect,reason,geometry_reason?}`; compare old/new planned pixels before render and reject any outside-rectangle change. Existing geometry check IDs/kinds must remain; changed definitions need planner geometry reasons. Later layers are preserved. Reopened actual layer pixels/metadata and composite pixels outside the rectangle are independently compared against the master. The full new composite must be reverified/reviewed. Current published exports remain through failed/rejected/stopped candidate work, and are removed only when an accepted revised master supersedes their source; hash/error summaries remain.

## Atlas

```json
{
  "max_width": 12,
  "padding": 1,
  "entries": [{"name":"idle_front","layer_ids":["base","detail"],"crop":{"x":0,"y":0,"width":4,"height":4},"anchor":{"x":2,"y":4},"state":"idle","direction":"front"}]
}
```

Selections retain frozen bottom-to-top order. Crops are native canvas rectangles; anchors are integer coordinates from the crop's top-left, within its inclusive edges. The deterministic shelf algorithm starts at padding, advances each entry by width+padding, wraps before exceeding max_width-padding, and advances rows by their tallest item+padding. Atlas width is max_width; height is the final row end plus padding. No rotation or scaling. Metadata records actual atlas rectangles, original crop/canvas sizes, anchors, selected layers, state/direction labels, source master/plan/spec hashes, scale 1 and rotation false. Python independently reconstructs selected planned regions, layout, metadata, bounds/nonoverlap and every padding pixel. Only approved master content may enter export; atlas itself remains a candidate until verified/reviewed.

## Errors, previews and process boundary

Tool results provide structured `ok`, phase/next action, and reports. Known errors use MCP `isError` and `{error:{code,message,details}}`. Mechanical reports distinguish `plan_incomplete`, `plan_invalid`, `implementation_mismatch`, `plan_geometry_failure`, `visual_design_failure`, `tool_error`, `stale_evidence`; phase/path/identity/busy/interruption errors are explicit. Failures retain source digests and up to 16 example coordinates, with full mismatch counts. No silent success or substituted render occurs.

Preview content is checked by actual encoded PNG byte count, maximum 500,000 bytes per call. Native image data stays unchanged. Diagnostic crops/scaling use nearest-neighbor and are labeled. `scale` is greater than zero and at most 16; scale 0.5 provides a half-size composition preview, while 1 preserves native pixels. The reported preview_size gives rounded actual dimensions. Large images require a smaller diagnostic preview or native crop; never present a diagnostic as the clean original. Check source_bytes before separately loading a returned source path. A call returns at most one image, and host-side aggregate image budgets still apply.

Aseprite is launched by argv with `shell=False`, bounded timeout and owned-PID cleanup. On Windows, `CREATE_SUSPENDED` prevents application code from running before `AssignProcessToJobObject` succeeds. Documented Toolhelp/OpenThread APIs identify the exact owned process's single primary thread, verify its owner, and `ResumeThread` must report a previous suspend count of one. Any ambiguity or failure aborts only the owned process. Thread/snapshot/process handles are closed, and the owned Job closes on completion/error/timeout. POSIX uses the existing owned process group. It only executes fixed packaged Lua actions with JSON inputs. stdout is reserved for MCP; runtime logs use stderr. Each job sets ASEPRITE_USER_FOLDER, APPDATA, LOCALAPPDATA, XDG_CONFIG_HOME, cache and temp under owned `.work` and verifies actual `app.fs.userConfigPath` before drawing. HOME, USERPROFILE and CODEX_HOME are inherited unchanged. Even an Aseprite version invocation can initialize its crash database, so no-asset doctor deliberately does not launch it.

Official contracts: [Agent Plugins 1.0](https://agent-plugins.org/), [MCP Python SDK v2](https://py.sdk.modelcontextprotocol.io/v2/), [Aseprite CLI](https://aseprite.org/docs/cli/), [Aseprite Image](https://aseprite.org/api/image), [Aseprite Sprite](https://aseprite.org/api/sprite).
