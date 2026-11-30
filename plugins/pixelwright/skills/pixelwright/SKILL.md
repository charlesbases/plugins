---
name: pixelwright
description: Plan complete native pixel colors before drawing in Aseprite, delegate exact layer implementation and independent validation/review, revise bounded regions, and deliver one editable multi-layer ASE with a usable atlas. Use for authored pixel assets and deterministic native-pixel production; not photo generation, vector editing, animation or retrospective pixel plans derived from finished artwork.
---

# Pixelwright

Use this workflow when the user asks to create or revise pixel art whose complete pixel colors should be planned first and drawn exactly through Aseprite. Preserve the user's design, style, resource location and viewing instructions. Explicit user instructions take precedence; never substitute a generated image, resize painted source or invent missing colors to make progress.

Read [the native contract and tool specification](references/spec.md) before the first tool call and [the role handoff](references/roles.md) before delegating. `pixelwright://contract` exposes the same specification. Supply the selected game's absolute root on first use. Pixelwright prepares the project's `.venv` and starts the official Python MCP SDK with that environment's interpreter. Aseprite is supplied by the user.

## Establish the asset

1. Recover the current project, existing resource-directory convention, asset goal, canvas, palette, required bottom-to-top layer IDs, design requirements, references and applicable constraints. Resolve only missing outcome-affecting choices. Explicit project/resource paths are required; the server cwd is never a project locator.
2. In Godot, use the directory containing `project.godot` as `project_root`. Recover the user's native absolute Aseprite executable path. Call `doctor(project_root=..., aseprite_path=...)` to prepare the project's Python dependencies and check that file. If a cold download hits the host's first-call timeout, run the installed [launcher](../../scripts/launch.py) using `python -B <launcher> --prepare-project "<absolute game root>"`, then repeat doctor. Use `create_asset` with the same project and its existing art subdirectory, then `doctor(asset_path=...)` to verify the asset's isolated Aseprite profile. A fresh connection can resume from an existing asset's marker and project environment. An explicit executable binding stays fixed for that asset.
3. Keep one current `asset.aseprite` per asset, plus its current owned marker/state, composite and accepted atlas. Temporary candidate/inspection exports belong only in the asset's `.work`. Never create a permanent ASE or PNG per layer. Do not place project files in the plugin installation or a global resource repository.

## Plan, draw and validate one layer

1. The planner specifies the **entire native color map before implementation**: every row contains ordered lossless `[run_length, palette_id]` pairs summing to canvas width, including every transparent pixel. Write rationale and separate geometry checks from the intended design/reference. A program may calculate authored coordinates or expand an algorithmic design into this plan; it must not inspect an already painted result to reverse-engineer the plan.
2. Freeze only the next required layer with `submit_plan`. For a large plan, write the JSON into the invoking resources (prefer the owned asset's `.work/plan-input.json`) and pass `plan_file` instead of huge inline arguments. Submission absorbs it into the single current state and cleans `.work`; no per-layer plan archive is needed.
3. Delegate a scoped implementer through the host's actual subagent mechanism. Give asset path, current plan hash, authorized layer and immutable requirements. The implementer calls `render_layer` using its real audit label. Aseprite starts a blank Image, paints exactly the frozen colors, and preserves other layers in one candidate.
4. Delegate a separate validator/reviewer. It calls `verify(target="layer")`; Python independently decodes the plan and reopens the actual ASE through Aseprite to inspect layer names/order, cel positions, raw pixels and composite. It then views the **clean full composition first**, followed by native details/crops. Use `preview(include_image=true)` only after respecting the 500 KB image limit. Mechanical matches do not establish aesthetics or semantic correctness.
5. The independent reviewer records `review(target="layer")` with specific observations, its host session identity, and every applicable frozen requirement. Never claim separate-agent review from multiple invented role strings in one session. Role strings are audit labels, not authenticated isolation. If the host cannot delegate, report that independence is unavailable and leave review/acceptance pending; do not self-approve.
6. After layer verification and review accept, call `compose`, then independent `verify(target="composite")` and independent visual `review(target="composite")`. Acceptance atomically replaces the single master, retains the current plan, removes temporary per-layer exports and unlocks the next layer. A failed gate never advances.

## Attribute failure and repair its owner

- `plan_incomplete` / `plan_invalid`: planner repairs missing pixels, invalid contracts or unbounded changes before another render.
- `implementation_mismatch`: implementer/tool owner repairs drawing, offsets, layer preservation or export behavior to match the unchanged plan. Do not rewrite expected colors to bless output.
- `plan_geometry_failure`: pixels match but independently stated geometry is wrong. Planner corrects the design and the relevant requirement checks from the original intent; record the reason. Do not weaken checks after seeing output.
- `visual_design_failure`: planner repairs the design using the review's concrete observations and original requirements. This is distinct from exact pixel matching.
- `tool_error` / `stale_evidence`: stop the affected gate, inspect `status`, repair dependency/process/state or rerender from the frozen plan. Never reuse a receipt after any bound source/candidate changes.

For an accepted layer revision, supply `revision.rect` and `revision.reason` to `submit_plan`. Pixels outside the declared rectangle must remain unchanged. Keep geometry-check identities/kinds; changes require `revision.geometry_reason`, and replacement of pending check definitions additionally requires `geometry_reason`. Other actual layers and composite pixels outside the rectangle are independently checked. Later layers remain content-preserved; the new composite must pass both gates again. Keep the current published atlas while the revision is pending; committing the accepted revised master invalidates that old atlas. A full-canvas rectangle is an explicit full-asset revision, not an implicit waiver.

## Finish and deliver

After all required layers and the composition are accepted, specify named atlas entries with approved layer subsets, native crops/anchors, state/direction labels, row width and padding. Call `export_atlas`, independent `verify(target="atlas")`, then independent `review(target="atlas")`. Keep any current published atlas and its metadata while a replacement is rendered, checked or rejected. Only acceptance replaces `atlas.png` and `atlas.json`. Layout uses integer shelves without rotation or scaling; validation includes every padding pixel and source digest.

On Windows, the runner creates Aseprite suspended, associates the exact owned process with its cleanup Job, then resumes its unique primary thread through documented Windows APIs. Ownership must precede application execution. Any association or resume failure stops only the owned process; no unrelated process is resumed or terminated.

Deliver the current editable ASE, usable atlas/metadata, composite, and ownership/state provenance. Report actual checks, exact reviewed version, remaining issues and geometry coverage. Respect stop requests immediately and stop owned jobs. Never label pixel equality, file existence or a script exit as aesthetic acceptance. Do not permanently install, publish, upload or execute unrequested account actions.
