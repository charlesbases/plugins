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

The controller uses the host session and the actual `turn_id` supplied by UserPromptSubmit. A permitted implementation write through PreToolUse in a registered investigation registers that turn. For an explicitly requested plan-only file, include its exact path as `plan_file` and the current `turn_id` in the usual source change check. Only a single-file add or update to that path in that turn skips implementation registration. Other writes retain their ordinary checks. A proposal's change check alone does not. For Bash implementation, delegated writes, an unregistered write or resumed delivery with no new edit, run the existing helper prefix with **begin** and input `{"turn_id":"<host turn_id>"}` before doing that work. Begin is idempotent within the turn and preserves existing evidence and write checks. If a previous turn still owns a pending delivery, the controller uses `begin` with its current turn before a new or resumed implementation write. The hook prompts for it on a conflicting write. A host-identified worker can write under the controller’s registration and never rebinds or submits it. Supply the current `turn_id` on source read/check inputs so independent investigations in later turns retain their normal evidence checks.

After the final change, finish the usual source check with fresh claims. Submit **check** with the following shape, substituting observations from the actual work. The helper revalidates the current source checkpoint. Include its returned `report` lines in the delivery reply; store no report in the requirements file. The structured `ok` covers the submission. `acceptance` distinguishes passed, incomplete and not_delivered.

~~~json
{
  "purpose": "completion", "turn_id": "<host turn_id>",
  "requirements": {"status":"passed","detail":"The requested save case ran and passed."},
  "complexity": {"status":"passed","detail":"The final save path adds no branch or stored value."},
  "impact": {"status":"insufficient","detail":"The old client was unavailable for the agreed integration check."},
  "issues":[{"issue":"Duplicate save","status":"fixed","retest":"The original failing case and affected save case both passed."}]
}
~~~

Use passed, failed, not_run or insufficient for each assessment. A failed assessment requires a corresponding open or unverified issue and its reason. A fixed issue requires the actual successful retest. Use an empty issues list when there are no known failures. The helper derives incomplete for any unmet or unverified assessment or outstanding issue. The controller evaluates the semantic evidence.

The helper renders the overall result, each assessment status and each issue disposition with its evidence. Use the returned conclusion lines in the requested reply layout. Labels default to Chinese. Use `"presentation":"en"` for English. For other languages, `presentation` can map the labels used in this report to translations: requirements, complexity, impact, passed, failed, not_run, insufficient, issue, fixed, unverified, open, acceptance_passed, acceptance_incomplete, no_known_failures and not_delivered. The computed status selects its label. Omit the optional turn_id on ordinary source read/check only if unavailable; such investigations keep the original session-wide source gate.

For a failed write, user pause or material user choice awaiting an answer, submit `{"purpose":"completion","turn_id":"<host turn_id>","not_delivered":"<reason, partial changes and checks so far>"}` and include its report. A pause does not satisfy implementation acceptance. If a source investigation is outstanding, resolve its evidence or identify its gaps in an analysis check. Resume authorized work under its new host turn. Further edits require fresh final evidence and a new report. Use a fresh read/check before further Bash edits; shell writes are outside the write hook.

Stop rechecks source freshness and whether the report is present in the host's final message for the registered turn. Missing or unavailable visible text is an explicit gap. An honest incomplete report can end the turn with that result. Missing evidence or a missing report uses the existing one-continuation limit. The hook cannot certify business correctness or retract already visible prose. Pure questions, read-only analysis, proposals and context-only maintenance do not require delivery reports.

## Lightweight hooks

- SessionStart exposes the helper prefix and pending scope, including on resume.
- PreToolUse checks registered investigations before apply_patch/Edit/Write.
  It requires a current change checkpoint, except for a recognizable
  `apply_patch` that only adds or updates this session's
  `$HOME/.sessions/<session_id>/context.md`. Mixed-file patches, other sessions,
  deletion, moves, redirected context paths and unrecognized inputs retain the
  existing checks. This exception neither updates evidence state nor grants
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
