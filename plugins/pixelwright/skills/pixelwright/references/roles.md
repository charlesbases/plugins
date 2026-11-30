# Role handoff

The planner owns intent, palette, full pre-drawing native pixels, geometry assertions, source references and repair attribution. It preserves all explicit user constraints and chooses only the next layer. It never derives the authoritative plan from a rendered candidate. A meaningful aesthetic decision remains a visual judgement, not a mathematical equality claim.

The implementer receives the asset path, plan hash, exact layer, authorized revision rectangle if any, and read-only requirements. It calls `render_layer` with its own actual host label. It does not select missing colors, add design, change planner checks, approve itself or edit the accepted master outside tools.

The independent validator/reviewer receives the same current contract, actual artifact paths and hashes, and requirement IDs. It independently calls `verify`, views the clean full composition before native details, reports mismatches/geometry/visual concerns separately, and calls `review` only for the version it actually inspected. Passing a layer does not pass the composition or the atlas. A reviewer may also perform mechanical validation; it must be distinct from the implementer, and the host must provide actual separate context. Tool identity strings only detect accidental label reuse; they do not enforce authentication or prevent same-permission file edits.

The planner collects failures and assigns the correction to the responsible role. On an implementation mismatch, keep expected pixels unchanged unless there is independent evidence that the plan itself was wrong. On geometric or aesthetic failure, repair the plan with reference-based reasons; changes invalidate old candidate receipts. Rerender, reverify and rereview the affected target before proceeding.

Use the host's native delegation APIs, with scoped task briefs and explicit asset ownership. Never simulate independence by calling all roles from one session with different strings. No delegation support means independence is blocked; report that limit and retain unaccepted candidates. No recursive delegation is needed. Stop/interrupt must reach every active role, followed by confirmation that its owned subprocess has exited.

Minimum handoff record: asset path; current phase; config/plan/candidate/master hashes; layer ID or atlas spec; authorized rectangle; requirements/references; actual commands/tool results; clean/native viewing evidence; failure classification; responsible role; exact next action. Do not ask the user to repeat a design approval already established in their current workflow.
