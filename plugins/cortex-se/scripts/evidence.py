#!/usr/bin/env python3
"""Save source code credentials by investigation batch and check the evidentiary obligations of the claims in key locations."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import sys
import time


OBLIGATIONS = {
    "behavior": ("entry", "flow", "boundary"),
    "defect": ("entry", "preconditions", "failure_path"),
    "root_cause": ("entry", "failure_path", "symptom"),
    "necessity": ("current_contract", "caller", "alternatives"),
}
STATUSES = {"confirmed", "refuted", "inferred", "unresolved"}
UNIT_BYTES = 4096
BATCH_BYTES = 16384
PATCH_TOOLS = {"apply_patch", "Edit", "Write"}


class EvidenceError(ValueError):
    """This indicates that the external input or evidence status does not meet the inspection conditions."""


def require_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise EvidenceError(f"{name} must be a non-empty string")
    return value


def require_list(value, name):
    if not isinstance(value, list):
        raise EvidenceError(f"{name} must be a list")
    return value


def load_input():
    raw = sys.stdin.read(131073)
    if len(raw.encode("utf-8")) > 131072:
        raise EvidenceError("Input exceeds 128 KiB")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise EvidenceError("Input must be a JSON object")
    return value


def database_path(data_dir, session_id):
    require_text(session_id, "session_id")
    key = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
    return Path(data_dir).resolve() / "evidence" / f"{key}.sqlite3"


def validate_stored_state(state):
    if not isinstance(state, dict) or state.get("schema_version") != 1:
        raise EvidenceError("Unsupported evidence state schema")
    if not isinstance(state.get("receipts"), dict):
        raise EvidenceError("Invalid persisted receipts")
    for field in ("active", "hook_seen"):
        if type(state.get(field)) is not bool:
            raise EvidenceError(f"Invalid persisted {field}")
    require_text(state.get("workspace"), "stored workspace")
    if not Path(state["workspace"]).is_absolute() or not isinstance(state.get("scope"), str):
        raise EvidenceError("Invalid persisted workspace/scope")
    if "checkpoint" not in state or (
        state["checkpoint"] is not None and not isinstance(state["checkpoint"], dict)
    ):
        raise EvidenceError("Invalid persisted checkpoint")
    if "continued_turn" not in state or (
        state["continued_turn"] is not None and not isinstance(state["continued_turn"], str)
    ):
        raise EvidenceError("Invalid persisted continuation")
    if "delivery" in state:
        delivery = state["delivery"]
        if not isinstance(delivery, dict):
            raise EvidenceError("Invalid pending delivery")
        require_text(delivery.get("turn_id"), "stored delivery turn_id")
        if delivery.get("source_turn") is not None:
            require_text(delivery["source_turn"], "stored source turn_id")
        if "report" in delivery:
            require_text(delivery["report"], "stored delivery report")
    for receipt_id, receipt in state["receipts"].items():
        if not isinstance(receipt, dict) or receipt.get("id") != receipt_id:
            raise EvidenceError("Invalid persisted receipt identity")
        path = require_text(receipt.get("path"), "stored receipt path")
        digest = require_text(receipt.get("sha256"), "stored receipt hash")
        if not Path(path).is_absolute() or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise EvidenceError("Invalid persisted receipt path/hash")
        start, end = receipt.get("start"), receipt.get("end")
        if type(start) is not int or type(end) is not int or start < 1 or end < start:
            raise EvidenceError("Invalid persisted receipt range")


def open_store(path, workspace):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute("SELECT payload FROM state WHERE id = 1").fetchone()
    if row:
        try:
            state = json.loads(row[0])
            validate_stored_state(state)
        except (ValueError, EvidenceError):
            conn.close()
            raise
        root = Path(state["workspace"])
        if Path(workspace).resolve() != root:
            conn.close()
            raise EvidenceError("Session workspace does not match stored evidence")
    else:
        state = {
            "schema_version": 1,
            "workspace": str(Path(workspace).resolve()),
            "scope": "",
            "active": False,
            "receipts": {},
            "checkpoint": None,
            "continued_turn": None,
            "hook_seen": False,
        }
    return conn, state


def save_state(conn, state):
    conn.execute(
        "INSERT OR REPLACE INTO state (id, payload) VALUES (1, ?)",
        (json.dumps(state, ensure_ascii=False),),
    )
    conn.commit()


def read_batch(state, document):
    if not isinstance(document, dict):
        raise EvidenceError("Read input must be an object")
    scope = require_text(document.get("scope"), "scope")
    files = require_list(document.get("files"), "files")
    if not files:
        raise EvidenceError("files must not be empty")
    if scope != state["scope"]:
        state["receipts"] = {}
    state.update(scope=scope, active=True, checkpoint=None)
    if "delivery" not in state:
        state["continued_turn"] = None
    output = []
    total = 0
    for item in files:
        if not isinstance(item, dict):
            raise EvidenceError("Each file range must be an object")
        path = Path(require_text(item.get("path"), "path"))
        if not path.is_absolute():
            path = Path(state["workspace"]) / path
        path = path.resolve(strict=True)
        start, end = item.get("start"), item.get("end")
        if type(start) is not int or type(end) is not int or start < 1 or end < start:
            raise EvidenceError("start/end must be positive, ordered line numbers")
        raw = path.read_bytes()
        lines = raw.decode("utf-8-sig").splitlines(keepends=True)
        if end > len(lines):
            raise EvidenceError(f"Range exceeds file length: {path}")
        content = "".join(lines[start - 1:end])
        size = len(content.encode("utf-8"))
        if size > UNIT_BYTES or total + size > BATCH_BYTES:
            raise EvidenceError("Use ranges <= 4 KiB and batches <= 16 KiB")
        total += size
        digest = hashlib.sha256(raw).hexdigest()
        identity = f"{path}\0{start}\0{end}\0{digest}"
        receipt_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        receipt = {
            "id": receipt_id, "path": str(path), "start": start, "end": end,
            "sha256": digest, "read_at": time.time(),
        }
        output.append({**receipt, "content": content})
    # 完整批次读取成功后才登记凭据，失败批次不产生部分成功。
    for receipt in output:
        state["receipts"][receipt["id"]] = {
            key: value for key, value in receipt.items() if key != "content"
        }
    return {"scope": scope, "receipts": output, "source_bytes": total}


def validate_checkpoint(state, document):
    if not isinstance(document, dict):
        raise EvidenceError("Checkpoint input must be an object")
    if require_text(document.get("purpose"), "purpose") not in {"analysis", "change"}:
        raise EvidenceError("purpose must be analysis or change")
    if "plan_file" in document:
        require_text(document["plan_file"], "plan_file")
        require_text(document.get("turn_id"), "turn_id")
    claims = require_list(document.get("claims"), "claims")
    if not claims:
        raise EvidenceError("claims must not be empty")
    errors, statuses, referenced = [], {}, set()
    for claim in claims:
        if not isinstance(claim, dict):
            raise EvidenceError("Each claim must be an object")
        claim_id = require_text(claim.get("id"), "claim.id")
        require_text(claim.get("text"), "claim.text")
        if claim_id in statuses:
            raise EvidenceError(f"Duplicate claim id: {claim_id}")
        kind = require_text(claim.get("kind"), "claim.kind")
        status = require_text(claim.get("status"), "claim.status")
        if kind not in OBLIGATIONS or status not in STATUSES:
            raise EvidenceError(f"Invalid claim kind/status: {claim_id}")
        statuses[claim_id] = status
        gaps = require_list(claim.get("gaps"), "claim.gaps")
        for gap in gaps:
            require_text(gap, "gap")
        checks = claim.get("checks")
        if not isinstance(checks, dict) or set(checks) - set(OBLIGATIONS[kind]):
            raise EvidenceError(f"Invalid checks for {claim_id}")
        if status in {"confirmed", "refuted"} and gaps:
            errors.append(f"{claim_id}: established claim still has evidence gaps")
        if status in {"inferred", "unresolved"} and not gaps:
            errors.append(f"{claim_id}: uncertain claim must identify its evidence gap")
        for obligation in OBLIGATIONS[kind]:
            check = checks.get(obligation)
            if check is None:
                if status in {"confirmed", "refuted"}:
                    errors.append(f"{claim_id}: missing {obligation}")
                continue
            if not isinstance(check, dict):
                raise EvidenceError(f"{claim_id}.{obligation} must be an object")
            require_text(check.get("reason"), "check.reason")
            receipt_ids = require_list(check.get("receipts"), "check.receipts")
            if not receipt_ids:
                errors.append(f"{claim_id}.{obligation}: no source receipts")
            for receipt_id in receipt_ids:
                require_text(receipt_id, "receipt id")
                referenced.add(receipt_id)
    digests = {}
    for receipt_id in sorted(referenced):
        receipt = state["receipts"].get(receipt_id)
        if receipt is None:
            errors.append(f"Unknown receipt: {receipt_id}")
            continue
        path = receipt["path"]
        if path not in digests:
            try:
                digests[path] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            except OSError:
                digests[path] = None
        if digests[path] != receipt["sha256"]:
            errors.append(f"Stale receipt: {receipt_id} ({path})")
    constraints = require_list(document.get("constraints", []), "constraints")
    for constraint in constraints:
        if not isinstance(constraint, dict):
            raise EvidenceError("Each constraint must be an object")
        name = require_text(constraint.get("name"), "constraint.name")
        require_text(constraint.get("source"), "constraint.source")
        if "expected" not in constraint or "proposed" not in constraint:
            raise EvidenceError("Constraint requires expected and proposed values")
        expected = json.dumps(constraint["expected"], sort_keys=True, ensure_ascii=False)
        proposed = json.dumps(constraint["proposed"], sort_keys=True, ensure_ascii=False)
        if expected != proposed:
            errors.append(f"Changed declared constraint: {name}")
    if document["purpose"] == "change":
        basis = require_list(document.get("basis", []), "basis")
        requirement = document.get("user_requirement", "")
        if not basis and not (isinstance(requirement, str) and requirement.strip()):
            errors.append("Change requires established basis or an explicit user requirement")
        for claim_id in basis:
            if not isinstance(claim_id, str) or statuses.get(claim_id) != "confirmed":
                errors.append(f"Change basis is not confirmed: {claim_id}")
    return {
        "ok": not errors,
        "purpose": document["purpose"],
        "claims": statuses,
        "errors": errors,
        "meaning": "Structural evidence checks only; not proof of semantic correctness or approval.",
    }


def source_checkpoint(state):
    if not state["active"]:
        return {"ok": True, "errors": []}
    if state["checkpoint"] is None:
        return {"ok": False, "errors": ["No evidence checkpoint for the active investigation"]}
    return validate_checkpoint(state, state["checkpoint"])


def register_delivery(state, turn_id, *, controller=False):
    delivery = state.get("delivery")
    if not delivery or delivery.get("ended") or (controller and delivery["turn_id"] != turn_id):
        state["delivery"] = {"turn_id": turn_id, "source_turn": turn_id}
    else:
        # 新的写入意图使已准备的报告失效；子任务不能接管正在交付的轮次。
        delivery.pop("report", None)


def completion_report(document):
    labels = {
        "requirements": "需求覆盖", "complexity": "实际复杂度", "impact": "既有业务影响",
        "passed": "通过", "failed": "失败", "not_run": "未验证", "insufficient": "证据不足",
        "issue": "问题", "fixed": "已修且复验通过", "unverified": "已修待复验", "open": "未解决",
        "acceptance_passed": "验收通过", "acceptance_incomplete": "验收未完成",
        "no_known_failures": "问题处置：无已知失败项。", "not_delivered": "本轮未交付",
    }
    if "presentation" in document:
        presentation = document["presentation"]
        if presentation == "en":
            labels = {key: key.replace("_", " ") for key in labels}
        elif isinstance(presentation, dict) and not (presentation.keys() - labels.keys()):
            for key, value in presentation.items():
                labels[key] = require_text(value, f"presentation.{key}").strip()
        else:
            raise EvidenceError("presentation must be en or a mapping of report labels")
    if "not_delivered" in document:
        reason = require_text(document["not_delivered"], "not_delivered").strip()
        return "not_delivered", f"{labels['not_delivered']}: {reason}"

    lines = []
    assessment_statuses = set()
    for field in ("requirements", "complexity", "impact"):
        assessment = document.get(field)
        if not isinstance(assessment, dict):
            raise EvidenceError(f"{field} requires status and detail")
        status = require_text(assessment.get("status"), f"{field}.status")
        if status not in ("passed", "failed", "not_run", "insufficient"):
            raise EvidenceError(f"Invalid {field}.status: {status}")
        detail = require_text(assessment.get("detail"), f"{field}.detail").strip()
        lines.append(f"{labels[field]} [{labels[status]}]: {detail}")
        assessment_statuses.add(status)

    issues = require_list(document.get("issues"), "issues")
    has_unresolved_issue = False
    for issue in issues:
        if not isinstance(issue, dict):
            raise EvidenceError("Each verification issue must be an object")
        text = require_text(issue.get("issue"), "issue").strip()
        status = require_text(issue.get("status"), "issue.status")
        if status not in ("fixed", "unverified", "open"):
            raise EvidenceError(f"Invalid issue.status: {status}")
        field = "retest" if status == "fixed" else "reason"
        detail = require_text(issue.get(field), f"issue.{field}").strip()
        lines.append(f"{labels['issue']} [{labels[status]}]: {text} — {detail}")
        if status != "fixed":
            has_unresolved_issue = True
    if "failed" in assessment_statuses and not has_unresolved_issue:
        raise EvidenceError("A failed assessment requires an open or unverified issue and its reason")
    if not issues:
        lines.append(labels["no_known_failures"])
    passed = assessment_statuses == {"passed"} and not has_unresolved_issue
    lines.insert(0, labels["acceptance_passed" if passed else "acceptance_incomplete"])
    return ("passed" if passed else "incomplete"), "\n".join(lines)


def submit_completion(state, document):
    turn_id = require_text(document.get("turn_id"), "turn_id")
    delivery = state.get("delivery")
    if not delivery or delivery.get("ended") or delivery["turn_id"] != turn_id:
        raise EvidenceError("No pending implementation delivery for this turn")
    # 无效的重交不能回退到本轮上一份报告，也不能改变原有写权限。
    delivery.pop("report", None)
    acceptance, report = completion_report(document)
    source = source_checkpoint(state)
    if not source["ok"]:
        return {"ok": False, "errors": source["errors"]}
    if state["active"] and delivery.get("source_turn") not in (None, turn_id):
        raise EvidenceError("Submit the final source evidence for the delivery turn")
    delivery["report"] = report
    return {"ok": True, "acceptance": acceptance, "report": report}


def stop_result(state, event):
    turn_id = event.get("turn_id")
    delivery = state.get("delivery")
    due = delivery is not None and not delivery.get("ended") and delivery["turn_id"] == turn_id
    # 中断前属于另一轮的证据不能阻塞本轮纯问答；新调查仍走原证据门槛。
    check_source = state["active"] and (not delivery or delivery.get("source_turn") in (None, turn_id))
    errors = source_checkpoint(state)["errors"] if check_source else []
    if due:
        report = delivery.get("report")
        message = event.get("last_assistant_message")
        if not report:
            errors.append("Missing implementation acceptance report for this turn")
        elif not isinstance(message, str) or not message.strip():
            errors.append("报告可见性未核实：宿主未提供本轮回复")
        elif not all(line in message for line in report.splitlines() if line):
            errors.append("The delivery reply is missing the submitted verification conclusions")
    if not errors:
        if check_source:
            state["active"] = False
        if due:
            del state["delivery"]
        return {}

    turn_id = require_text(turn_id, "turn_id")
    reason = "; ".join(errors)
    if event.get("stop_hook_active") or state["continued_turn"] == turn_id:
        if due:
            # 保留未通过的源码调查归属，下一轮获准的写入可以重新登记。
            delivery["ended"] = True
        label = "Cortex SE 验收未完成" if due else "Cortex SE evidence remains incomplete"
        return {"continue": False, "systemMessage": f"{label}: {reason}"}
    state["continued_turn"] = turn_id
    instruction = (
        "Submit check(purpose=completion) and include its report in the delivery reply; "
        "for an interrupted delivery give not_delivered and its reason."
        if due else
        "Read only the missing ranges, or submit an analysis checkpoint "
        "with explicit unresolved claims and report the limitation."
    )
    return {"decision": "block", "reason": (
        f"Cortex SE evidence checkpoint failed: {reason}. {instruction} "
        "Do not treat this continuation as permission to edit."
    )}


def single_patch_filename(patch):
    if not isinstance(patch, str):
        return None
    # 与宿主补丁的 LF/CRLF 分行一致，不能把文件名中的 Unicode 分隔符当换行。
    lines = patch.strip(" \t\r\n").replace("\r\n", "\n").split("\n")
    if len(lines) < 3 or lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
        return None
    operation = next((prefix for prefix in ("*** Add File: ", "*** Update File: ")
                      if lines[1].startswith(prefix)), None)
    if operation is None:
        return None
    filename = lines[1][len(operation):]
    if not filename or filename != filename.strip():
        return None
    body = lines[2:-1]
    if operation == "*** Add File: ":
        if any(not line.startswith("+") for line in body):
            return None
    else:
        if not body:
            return None
        for index, line in enumerate(body):
            if line == "*** End of File" and index == len(body) - 1:
                continue
            if not line.startswith(("@@", " ", "+", "-")):
                return None
    return filename


def writes_only(event, expected):
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return False
    if event.get("tool_name") == "apply_patch":
        filename = single_patch_filename(tool_input.get("command"))
    elif event.get("tool_name") in ("Edit", "Write"):
        filename = tool_input.get("file_path")
    else:
        return False
    if not isinstance(filename, str) or not filename.strip():
        return False
    try:
        cwd = Path(event["cwd"])
        if not cwd.is_absolute():
            return False
        return (cwd / filename).resolve() == (cwd / expected).resolve()
    except (OSError, ValueError, RuntimeError):
        return False


def is_context_only_patch(event):
    """仅识别当前会话需求文件的新增或更新，不执行补丁。"""
    if event.get("tool_name") != "apply_patch":
        return False
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", session_id):
        return False
    try:
        home = Path(os.environ.get("HOME") or Path.home())
        if not home.is_absolute():
            return False
        expected = home.resolve() / ".sessions" / session_id / "context.md"
        # 需求文件或其下级目录若重定向到别处，不扩大豁免范围。
        if expected.resolve() != expected:
            return False
        return writes_only(event, expected)
    except (OSError, ValueError, RuntimeError):
        return False


def handle_hook(event, data_dir):
    name = event.get("hook_event_name")
    if name not in {"SessionStart", "PreToolUse", "Stop"}:
        return {}
    if name == "PreToolUse" and event.get("tool_name") not in PATCH_TOOLS:
        return {}
    session_id = require_text(event.get("session_id"), "session_id")
    workspace = require_text(event.get("cwd"), "cwd")
    if name == "PreToolUse" and is_context_only_patch(event):
        # 仅免除实施证据检查；宿主权限、用户禁写及调查状态保持不变。
        return {}
    path = database_path(data_dir, session_id)
    if name != "SessionStart" and not path.exists():
        return {}
    conn, state = open_store(path, workspace)
    try:
        if name == "SessionStart":
            state["hook_seen"] = True
            script = Path(__file__).resolve().as_posix()
            command = shlex.join([
                Path(sys.executable).as_posix(), script, "--data-dir", Path(data_dir).resolve().as_posix(),
                "--session-id", session_id, "--workspace", Path(state["workspace"]).as_posix(),
            ])
            result = {"hookSpecificOutput": {
                "hookEventName": name,
                "additionalContext": (
                    "Cortex SE lightweight evidence is available. For repository conclusions, "
                    "follow code-tracing/references/evidence-contract.md. Batch necessary "
                    f"ranges with: {command} read. Check claims with: {command} check. "
                    "Commands accept JSON on stdin. Include the current host turn_id on source reads/checks "
                    "when available. Reuse fresh receipts. For a requested implementation "
                    f"turn the controller can register explicitly with: {command} begin. "
                    "At delivery use check with purpose=completion and include its report in the reply. "
                    "No per-command monitoring; only registered investigations are checked. "
                    f"Registered scope: {state['scope'] or '(none)'}. "
                    f"Pending investigation: {state['active']}."
                ),
            }}
        elif name == "Stop":
            result = stop_result(state, event)
        elif not state["active"]:
            if "delivery" in state:
                state["delivery"].pop("report", None)
            result = {}
        else:
            checkpoint = state["checkpoint"]
            report = source_checkpoint(state)
            reason = "; ".join(report["errors"])
            if report["ok"] and checkpoint["purpose"] == "change":
                turn_id = require_text(event.get("turn_id"), "turn_id")
                plan_file = checkpoint.get("plan_file")
                plan_only = (plan_file and checkpoint.get("turn_id") == turn_id
                             and writes_only(event, plan_file))
                if not plan_only:
                    delivery = state.get("delivery")
                    if (delivery and not delivery.get("ended") and delivery["turn_id"] != turn_id
                            and not event.get("agent_id")):
                        reason = ("Another turn owns the pending delivery. The controller must run begin "
                                  "with its current turn_id before a new or resumed implementation write.")
                    else:
                        register_delivery(state, turn_id)
            elif not reason:
                reason = "Run a change checkpoint before writing"
            result = {}
            if reason:
                result = {"hookSpecificOutput": {
                    "hookEventName": name, "permissionDecision": "deny",
                    "permissionDecisionReason": f"Cortex SE evidence: {reason}",
                }}
        save_state(conn, state)
        return result
    finally:
        conn.close()


def run_cli(args, document=None):
    path = database_path(args.data_dir, args.session_id)
    conn, state = open_store(path, args.workspace)
    try:
        delivery = state.get("delivery")
        if document is None:
            try:
                document = load_input()
            except (ValueError, OSError):
                if args.command != "begin":
                    state.update(active=True, checkpoint=None)
                    if delivery:
                        delivery.pop("report", None)
                        delivery["source_turn"] = None
                raise
        if args.command == "begin":
            turn_id = require_text(document.get("turn_id"), "turn_id")
            register_delivery(state, turn_id, controller=True)
            result = {"ok": True, "delivery_turn": turn_id}
        elif args.command == "check" and document.get("purpose") == "completion":
            result = submit_completion(state, document)
        else:
            state.update(active=True, checkpoint=None)
            if delivery:
                delivery.pop("report", None)
                # 未标注的调查沿用原会话证据门槛，不推定它属于之前中断的交付。
                delivery["source_turn"] = None
                if "turn_id" in document:
                    delivery["source_turn"] = require_text(document["turn_id"], "turn_id")
            if args.command == "read":
                result = read_batch(state, document)
            else:
                result = validate_checkpoint(state, document)
                state["checkpoint"] = document
                result["hook_observed"] = state["hook_seen"]
        save_state(conn, state)
        return result, 0 if result.get("ok", True) else 1
    except Exception:
        # 保存已发生的失效操作；登记或提交报告不会取得新的写权限。
        save_state(conn, state)
        raise
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("read", "check", "begin", "hook"))
    parser.add_argument("--data-dir", default=os.environ.get("PLUGIN_DATA"))
    parser.add_argument("--session-id", default=os.environ.get("CODEX_THREAD_ID"))
    parser.add_argument("--workspace", default=os.getcwd())
    args = parser.parse_args()
    event = {}
    try:
        if not args.data_dir:
            raise EvidenceError("Use --data-dir from SessionStart, or set PLUGIN_DATA")
        if args.command == "hook":
            event = load_input()
            result, status = handle_hook(event, args.data_dir), 0
        else:
            result, status = run_cli(args)
        print(json.dumps(result, ensure_ascii=False))
        return status
    except (EvidenceError, OSError, UnicodeError, json.JSONDecodeError, sqlite3.Error) as error:
        message = f"Cortex SE evidence error: {error}"
        if args.command == "hook":
            if event.get("hook_event_name") == "Stop" and event.get("stop_hook_active"):
                # 持久化异常发生在重试保护之前，使用宿主标志结束重复续跑。
                print(json.dumps({"continue": False, "systemMessage": message}, ensure_ascii=False))
                return 0
            # 不把故障静默视为通过；exit 2 使用宿主定义的阻断/续跑行为。
            print(message, file=sys.stderr)
            return 2
        print(json.dumps({"ok": False, "error": message}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    # Hook 与命令输入均为 UTF-8 JSON，不能采用 Windows 的默认 GBK 管道编码。
    sys.stdin.reconfigure(encoding="utf-8", errors="strict")
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
