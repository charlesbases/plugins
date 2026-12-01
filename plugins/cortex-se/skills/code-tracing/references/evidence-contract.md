# Lightweight evidence checkpoints

Use this contract for claims about repository behavior, defects, root causes,
or necessary changes. It does not apply to ordinary naming, translation, or
questions that make no repository claim. It supplements the user's requested scope
and resolved material decisions; it never grants implementation authority.

## Minimal workflow

1. State the claim and its necessary conditions. Resolve known symbols with
   an available language-aware index under code-tracing's tool rules.
2. Replace ordinary source-range reads with one useful batch through the
   evidence helper. SessionStart supplies the actual script path, data directory,
   and session id; append the command read and send a JSON object on stdin.
3. Reuse receipts whose files are unchanged. After investigation, append check
   to that same command prefix and send claims on stdin. Check once before a
   conclusion or source-based proposal, not after every tool.
4. If a check identifies a gap, read just that range or classify the claim as
   inferred/unresolved. Do not start another model review by default.

The helper uses Python 3.10 or newer and only its standard library. Installed
hooks provide PLUGIN_DATA; source-based tests may pass an explicit isolated
data directory. Do not use a different directory/session id to bypass a failed
checkpoint. Records contain paths, ranges, fingerprints and declared claims;
they do not retain source contents or send data to another service.

Example read input:

~~~json
{
  "turn_id": "<current host turn_id>",
  "scope": "Determine whether the missing-table branch is reachable",
  "files": [
    {"path": "table.py", "start": 1, "end": 35},
    {"path": "startup.py", "start": 1, "end": 24}
  ]
}
~~~

Use at most 4 KiB per range and 16 KiB of source per batch. Leave enough tool
output budget for the returned content and metadata; truncated output must not
be treated as inspected evidence. A receipt proves that the helper read and
returned a range, not that the model understood it.

The response supplies receipt ids, exact paths, line ranges, whole-file hashes,
and the source text. A new scope clears earlier scope receipts; additional
batches in the same scope preserve existing receipts. A batch failure leaves
the investigation pending and registers no partial batch.

## Claims

Each claim declares an id, text, kind, status, checks, and gaps.

| Kind | Required checks for confirmed/refuted status |
| --- | --- |
| behavior | entry, flow, boundary |
| defect | entry, preconditions, failure_path |
| root_cause | entry, failure_path, symptom |
| necessity | current_contract, caller, alternatives |

Each check contains a non-empty reason and receipt ids. One range may support
multiple checks only when its actual content does so. Do not collect unrelated
files, repeat ids, or fill explanations merely to satisfy the schema.

Example analysis input, replacing receipt ids with actual returned ids:

~~~json
{
  "purpose": "analysis",
  "turn_id": "<current host turn_id>",
  "claims": [{
    "id": "C1",
    "text": "The current project requires a missing-table recovery branch",
    "kind": "necessity",
    "status": "unresolved",
    "checks": {
      "current_contract": {
        "reason": "The lookup API reports whether a table exists.",
        "receipts": ["actual-receipt-id"]
      }
    },
    "gaps": ["No current-project deletion path has been established."]
  }]
}
~~~

Confirmed and refuted claims require all their declared kind's checks and no
gaps. Inferred and unresolved claims require a specific gap; they may pass an
analysis checkpoint because reporting uncertainty is a valid outcome.
Passing that checkpoint does not promote them to confirmed.

For a proposal or impending write, use purpose change and identify confirmed
claim ids in basis. For a new feature based solely on an explicit user request,
user_requirement may quote that request instead. The program cannot establish
that this quotation is authentic or that a material choice was resolved. Recover
the actual user request and subsequent explicit decisions from the conversation
or existing authorized records. Use context.md only to reconcile current
requirements and constraints, not to establish implementation authority. Do not
fabricate a defect or requirement to obtain a passing check.

When a previously established design choice applies, include constraints:

~~~json
{
  "name": "configuration-format",
  "source": "The user's identified instruction establishing YAML",
  "expected": "YAML",
  "proposed": "YAML"
}
~~~

The constraints array belongs on the checkpoint object. A mismatch fails.
The helper compares declared values; it cannot extract or authenticate every
natural-language decision. A proposed constraint change must first follow brainstorming's revision
evidence workflow and enter the updated complete plan. Resolve material
unanswered user choices before affected work, without adding plan approval;
do not silently rewrite expected values.

## What the program does and does not establish

The helper checks schema, referenced receipts, current file hashes, missing
obligations, unresolved change bases, and declared constraint mismatches.
Its ok result means structural checks passed. It does not prove reachability,
exclude all dynamic calls, validate an explanation, certify runtime identity,
or establish user approval. The agent must still read the returned source and
reconcile prerequisites, caller/callee behavior, and relevant counterexamples.

If runtime state, external configuration, timing, or instance identity is
unknown, preserve that gap. An available API is not a current caller; a
downstream improvement is not proof that an upstream failure is repaired.

## Implementation delivery

The controller owns one current implementation checklist per session at `$HOME/.sessions/<session_id>/acceptance.md`, beside `context.md`. The fixed path always shows the current task. Keep the task name, outcome, known failures and important evidence in the delivery message for later reference. Questions, read-only reviews, snapshot maintenance and plan-only discussion leave the current report alone. To save a plan file explicitly requested by the user, declare its exact `plan_file` and current `turn_id` in the usual change check. A matching single-file plan write keeps the source gate and requires no implementation delivery. A mixed patch is an implementation write.

**Before implementation.** Present the authorized scope as a short checklist in the plan. Show the observable criterion and verification method for each function (F), constraint (C) and independent verification (V). Cover requirement fit, expected complexity and existing behavior. Reuse an established test or evidence reference where it covers more than one point. After a clear implementation request and concrete plan establish the scope, use the helper prefix from SessionStart with **begin** before the first implementation write, including Bash and delegated work. For example:

~~~json
{"turn_id":"<current turn>","task":"<first implementation turn>","title":"Save one order","items":[
  {"id":"F1","criterion":"One save creates one order.","method":"Run the existing save case and count stored orders."},
  {"id":"C1","criterion":"The existing client still receives its receipt.","method":"Compare its receipt with the baseline case."}
]}
~~~

The helper registers this task separately from its current delivery turn and writes the unchecked checklist. The request or approval comes from the conversation. A change checkpoint or a file on disk cannot supply it. Only the controller calls begin or submits completion; workers return evidence. The registered source gate still applies to writes. Include the host turn on source read/check inputs when available. Bash writes remain the controller's responsibility.

**Continue, revise or switch.** Resume the same task with `{"turn_id":"<current turn>","task":"<same task>"}`. Repeating a registration preserves the checklist and valid results. Before changing previously checked behavior, pass its `affected` IDs to begin. This marks those points pending and their previously fixed issues awaiting retest. List all affected IDs before a Bash edit. A hooked implementation write without a declared subset invalidates all recorded item results. Reads/checks invalidate the short delivery receipt while preserving applicable verification evidence. After the last implementation write in a registered investigation, submit a fresh source check for the delivering turn. Further writes can use the existing change checkpoint while its receipts are current.

For an authorized revision of the same task, send the complete current title and items with a nonempty `revision` describing the decision. A changed criterion or method starts pending. Keep known issues on the same ID, including their first observation and previous fix/retest. Use `affected` for other impacted items. Only revise or withdraw standards under the edition's usual authority. A result update can change only outcomes and evidence.

To start a distinct authorized task, supply a new task identifier and baseline, with `replaces` naming the preceding task. Finish the previous delivery or explain the authorized disposition of each unchecked item in the conversation. For unfinished items include those IDs in `handoff`, for example `{"C1":"The user withdrew the legacy-client requirement."}`. Use the key `delivery` for handoff of an otherwise pending delivery or an existing report without local registration. Keep the previous report while an independent plan is being discussed. After a switch, older conversation links resolve to the current report. Reports created before checklist registration require one fresh submission based on the original authorized plan, using evidence that still applies.

**Verify and deliver.** Run the actual scoped checks. After the final change and source checkpoint, use **check** with `purpose=completion`, the current host turn and the registered task. Submit item results and named issues, for example:

~~~json
{"purpose":"completion","turn_id":"<current turn>","task":"<same task>","results":[
  {"id":"F1","status":"passed","evidence":"The regression case stored exactly one order."},
  {"id":"C1","status":"insufficient","evidence":"The legacy client is unavailable for the agreed check."}
],"issues":[
  {"id":"F1","issue":"The original case stored two orders","status":"fixed","fix":"Removed the duplicate save.","retest":"The original case and the adjacent retry case each stored one order."}
]}
~~~

Only `passed` with supporting evidence is checked. Use `failed`, `not_run` or `insufficient` with the observed result or reason. A failed point requires a matching `open` or `unverified` issue and its `reason`. Update issues by item ID and full issue name. To mark an issue `fixed`, supply its `fix` and actual successful `retest`. A point with an unresolved issue cannot be marked passed. Diagnose unclear failures. Fix a proven deviation in scope, rerun failed and affected cases, and update the same point. Route changes to requirements, original business behavior or authorized scope through the existing revision process.

Updates merge by ID. Missing results leave the valid updates in the report and name the IDs still needed. A supplement can submit just those IDs. A partial submission keeps the declared edit scope. Duplicate or unknown IDs, contradictory states and missing evidence reject that submission. An honest incomplete delivery can end with `acceptance=incomplete`. For a pause use `not_delivered` with the reason, partial changes and checks so far; item results can accompany it. The controller evaluates the substance of evidence.

The helper writes the Markdown atomically and returns the overall outcome, exceptional IDs, path and a short clickable status link in `report`. Labels default to Chinese. Pass `presentation:"en"` on begin for English, or a mapping of displayed result labels for another language. The final response includes the **returned status link**, a short conclusion and any failure's disposition, retest or reason. A first-pass case can say that save and the legacy receipt passed. A fixed case can say the original case stored two orders and the retest stored one. The detailed checklist appears once in the file.

Stop rechecks current source evidence, task/turn ownership, the published file digest and the status link in the final reply. Ordinary prose can be reworded freely. A status link inside a code example is displayed as text. A missing link for a current valid report only needs that link in the continuation. If the file was edited or removed, reconcile it with the authorized baseline and resubmit. An outdated source check still needs fresh evidence. A second unsuccessful Stop ends with an explicit incomplete result. Completing a turn keeps the current task and its report available for later work.

## Lightweight hooks

- SessionStart exposes the helper prefix and pending scope, including on resume.
- PreToolUse checks registered investigations before apply_patch/Edit/Write.
  It requires a current change checkpoint, except for a recognizable
  `apply_patch` that only adds or updates this session's
  `$HOME/.sessions/<session_id>/context.md`. Mixed-file patches, other sessions,
  deletion, moves, redirected context paths and unrecognized inputs retain the
  existing checks. Implementation writes in an active investigation also require
  the controller’s registered checklist. The single named plan file follows
  the plan-only rule above. The context exception neither updates evidence state nor grants
  user or host permission. This is not a general filesystem security boundary
  and does not intercept shell writes.
- Stop checks registered investigations once. It asks for one continuation
  when evidence is incomplete. A second unsuccessful stop ends continuation
  with an explicit incomplete message rather than silently passing or looping.

There is no PostToolUse scan of every command and no automatic extra agent.
An unregistered investigation is outside programmatic coverage: routing still
requires registration. A hook cannot guarantee that unsupported tools or
already-visible prose were blocked. Records can also be modified by a process
with the user's filesystem permissions; this is an error-reduction workflow,
not an adversarial security boundary.

Hooks must be trusted in Codex after installation. A helper check reports
whether SessionStart was observed, but this alone does not prove every hook is
enabled. Verify actual event behavior when installing or testing the plugin.
If the host skips hooks, the helper fails, or evidence is unavailable, report
the enforcement/knowledge gap. Never claim the guard was active merely because
its configuration file exists.
