#!/usr/bin/env python3
"""Save source code credentials by investigation batch and check the evidentiary obligations of the claims in key locations."""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import sys
import tempfile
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


def session_file(session_id, filename):
    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", session_id):
        raise EvidenceError("A valid host session_id is required")
    home = Path(os.environ.get("HOME") or Path.home())
    if not home.is_absolute():
        raise EvidenceError("The user home directory must be absolute")
    target = home.resolve() / ".sessions" / session_id / filename
    if target.resolve() != target:
        raise EvidenceError(f"Redirected session file: {target}")
    return target


def report_labels(presentation):
    labels = {
        "passed": "通过", "failed": "失败", "not_run": "未验证", "insufficient": "证据不足",
        "pending": "待验证", "issue": "问题", "fixed": "已修且复验通过",
        "unverified": "已修待复验", "open": "未解决", "acceptance_passed": "验收通过",
        "acceptance_incomplete": "验收未完成", "not_delivered": "本轮未交付",
        "method": "验证方法", "result": "验证结果", "fix": "修正", "retest": "复验", "previous_retest": "上次复验",
        "observed": "首次观察",
    }
    if presentation is None:
        return labels
    if presentation == "en":
        return {key: key.replace("_", " ") for key in labels}
    if not isinstance(presentation, dict) or presentation.keys() - labels.keys():
        raise EvidenceError("presentation must be en or a mapping of report labels")
    return {key: require_text(presentation.get(key, value), key).strip() for key, value in labels.items()}


def task_outcome(task):
    if task.get("pause"):
        return "not_delivered"
    if all(point.get("status") == "passed" for point in task["items"].values()):
        return "passed"
    return "incomplete"


def status_link(path, labels, outcome):
    key = "not_delivered" if outcome == "not_delivered" else "acceptance_" + outcome
    target = path.as_posix()
    if re.search(r"\s|[()]", target):
        target = f"<{target}>"
    return f"[{labels[key]}]({target})"


def render_checklist(task):
    labels = report_labels(task.get("presentation"))
    outcome = task_outcome(task)
    key = "not_delivered" if outcome == "not_delivered" else "acceptance_" + outcome
    lines = [f"# {task['title']}", "", labels[key], ""]
    if task.get("pause"):
        lines.extend([task["pause"], ""])
    for item_id, point in task["items"].items():
        status = point.get("status", "pending")
        mark = "x" if status == "passed" else " "
        lines.append(f"- [{mark}] {item_id}　{point['criterion']}")
        lines.append(f"  - {labels['method']}　{point['method']}")
        result = labels[status]
        if point.get("evidence"):
            result += "　" + point["evidence"]
        lines.append(f"  - {labels['result']}　{result}")
        for name, issue in point.get("issues", {}).items():
            lines.append(f"  - {labels['issue']} [{labels[issue['status']]}]　{name}")
            if issue.get("observed"):
                lines.append(f"    - {labels['observed']}　{issue['observed']}")
            if issue.get("fix"):
                lines.append(f"    - {labels['fix']}　{issue['fix']}")
            if issue.get("retest"):
                key = "retest" if issue["status"] == "fixed" else "previous_retest"
                lines.append(f"    - {labels[key]}　{issue['retest']}")
            if issue["status"] != "fixed":
                lines.append("    - " + issue["reason"])
    return ("\n".join(" ".join(line.splitlines()) for line in lines) + "\n").encode("utf-8")


def publish_checklist(path, task):
    content = render_checklist(task)
    digest = hashlib.sha256(content).hexdigest()
    if not path.is_file() or path.read_bytes() != content:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".acceptance-", delete=False) as stream:
            temporary = Path(stream.name)
        try:
            temporary.write_bytes(content)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    task["sha256"] = digest


def checklist_items(rows, previous):
    items = {}
    for row in require_list(rows, "items"):
        if not isinstance(row, dict):
            raise EvidenceError("Each checklist item must be an object")
        item_id = require_text(row.get("id"), "item.id")
        if not re.fullmatch(r"[FCV][1-9][0-9]*", item_id) or item_id in items:
            raise EvidenceError(f"Invalid or duplicate checklist ID: {item_id}")
        point = {key: require_text(row.get(key), "item." + key).strip() for key in ("criterion", "method")}
        saved = copy.deepcopy(previous.get(item_id, {}))
        if any(saved.get(key) != value for key, value in point.items()):
            invalidate_point(saved)
        saved.update(point)
        items[item_id] = saved
    if not items:
        raise EvidenceError("The authorized checklist must contain at least one item")
    return items


def invalidate_point(point):
    point.pop("status", None)
    point.pop("evidence", None)
    for issue in point.get("issues", {}).values():
        if issue["status"] == "fixed":
            issue.update(status="unverified", reason="Further changes require a new retest")


def invalidate_points(task, affected):
    for item_id in affected:
        if not isinstance(item_id, str) or item_id not in task["items"]:
            raise EvidenceError(f"Unknown affected checklist item: {item_id}")
        invalidate_point(task["items"][item_id])


def begin_delivery(state, document, path):
    turn_id = require_text(document.get("turn_id"), "turn_id")
    task_id = require_text(document.get("task"), "task")
    current = state.get("acceptance_task")
    resume = current is not None and current["id"] == task_id
    outstanding = []
    if current and not resume:
        if document.get("replaces") != current["id"]:
            raise EvidenceError(f"Starting a different task requires replaces={current['id']}")
        outstanding = [key for key, point in current["items"].items() if point.get("status") != "passed"]
        if not outstanding and (current.get("pause") or state.get("delivery")):
            outstanding = ["delivery"]
    elif not current and path.exists():
        # 外置文件尚无本会话的基线，需先交接，不能直接覆盖。
        outstanding = ["delivery"]
    if outstanding:
        handoff = document.get("handoff")
        missing = [key for key in outstanding
                   if not isinstance(handoff, dict) or not isinstance(handoff.get(key), str)
                   or not handoff[key].strip()]
        if missing:
            raise EvidenceError("Record the authorized handoff for: " + ", ".join(missing))
    task = copy.deepcopy(current) if resume else {"id": task_id, "items": {}}
    if "items" in document or not resume:
        title = require_text(document.get("title"), "title").strip()
        items = checklist_items(document.get("items"), task["items"])
        if resume and (items != task["items"] or title != task["title"]):
            require_text(document.get("revision"), "authorized revision")
        task.update(title=title, items=items)
    elif "title" in document or "revision" in document:
        raise EvidenceError("A revision requires the complete current items and title")
    if "presentation" in document:
        report_labels(document["presentation"])
        task["presentation"] = document["presentation"]
    affected = require_list(document.get("affected", []), "affected")
    invalidate_points(task, affected)
    task.pop("pause", None)
    publish_checklist(path, task)
    state["acceptance_task"] = task
    previous = state.get("delivery", {})
    if resume and previous.get("turn_id") == turn_id and "affected" not in document and "revision" not in document:
        affected = previous.get("affected", [])
    state["delivery"] = {"turn_id": turn_id, "source_turn": turn_id, "task": task_id}
    if resume and previous.get("needs_source_check"):
        state["delivery"]["needs_source_check"] = True
    if affected:
        state["delivery"]["affected"] = affected
    return {"ok": True, "task": task_id, "delivery_turn": turn_id, "path": path.as_posix()}


def update_results(task, document):
    seen = set()
    for row in require_list(document.get("results", []), "results"):
        if not isinstance(row, dict) or row.keys() - {"id", "status", "evidence"}:
            raise EvidenceError("A result accepts only id, status and evidence")
        item_id = require_text(row.get("id"), "result.id")
        if item_id not in task["items"] or item_id in seen:
            raise EvidenceError(f"Unknown or duplicate result ID: {item_id}")
        seen.add(item_id)
        status = require_text(row.get("status"), "result.status")
        if status not in {"passed", "failed", "not_run", "insufficient"}:
            raise EvidenceError(f"Invalid status for {item_id}: {status}")
        evidence = require_text(row.get("evidence"), f"{item_id}.evidence").strip()
        task["items"][item_id].update(status=status, evidence=evidence)

    named = set()
    for row in require_list(document.get("issues", []), "issues"):
        if not isinstance(row, dict):
            raise EvidenceError("Each issue must be an object")
        item_id = require_text(row.get("id"), "issue.id")
        name = require_text(row.get("issue"), "issue").strip()
        if item_id not in task["items"] or (item_id, name) in named:
            raise EvidenceError(f"Unknown item or duplicate issue: {item_id} / {name}")
        named.add((item_id, name))
        status = require_text(row.get("status"), "issue.status")
        if status not in {"fixed", "unverified", "open"}:
            raise EvidenceError(f"Invalid issue status for {item_id}: {status}")
        point = task["items"][item_id]
        issue = point.setdefault("issues", {}).setdefault(name, {})
        issue["status"] = status
        for key in (("fix", "retest") if status == "fixed" else ("reason",)):
            issue[key] = require_text(row.get(key), f"{item_id}.{name}.{key}").strip()
        if status == "fixed":
            issue.pop("reason", None)
        if "observed" not in issue and point.get("status") == "failed":
            issue["observed"] = point["evidence"]

    for item_id, point in task["items"].items():
        unresolved = any(issue["status"] != "fixed" for issue in point.get("issues", {}).values())
        if point.get("status") == "failed" and not unresolved:
            raise EvidenceError(f"{item_id}: failed result needs an open or unverified issue")
        if point.get("status") == "passed" and unresolved:
            raise EvidenceError(f"{item_id}: unresolved issue needs a disposition and successful retest before passing")


def submit_completion(state, document, path):
    turn_id = require_text(document.get("turn_id"), "turn_id")
    delivery = state.get("delivery")
    if not delivery or delivery.get("ended") or delivery["turn_id"] != turn_id:
        raise EvidenceError("No pending implementation delivery for this turn")
    delivery.pop("report", None)
    current = state.get("acceptance_task")
    if not current or delivery.get("task") != current["id"]:
        raise EvidenceError("Recover the authorized checklist, run begin, and resubmit completion once")
    if document.get("task") != current["id"]:
        raise EvidenceError("Completion must identify the registered task")
    source = source_checkpoint(state)
    if not source["ok"]:
        return {"ok": False, "errors": source["errors"]}
    if delivery.get("needs_source_check"):
        raise EvidenceError("Submit the final source check after the last implementation write")
    if state["active"] and (delivery.get("source_turn") not in (None, turn_id)
                            or state["checkpoint"].get("turn_id") not in (None, turn_id)):
        raise EvidenceError("Submit the final source evidence for the delivery turn")
    task = copy.deepcopy(current)
    update_results(task, document)
    task.pop("pause", None)
    if "not_delivered" in document:
        task["pause"] = require_text(document["not_delivered"], "not_delivered").strip()
    publish_checklist(path, task)
    state["acceptance_task"] = task
    missing = [key for key, item in task["items"].items() if "status" not in item]
    if missing and not task.get("pause"):
        return {"ok": False, "missing": missing, "errors": ["Missing checklist results: " + ", ".join(missing)]}
    delivery.pop("affected", None)
    outcome = task_outcome(task)
    link = status_link(path, report_labels(task.get("presentation")), outcome)
    delivery["report"] = link
    exceptions = [key for key, point in task["items"].items()
                  if point.get("status") != "passed" or point.get("issues")]
    return {"ok": True, "acceptance": outcome, "report": link, "path": path.as_posix(), "exceptions": exceptions}


def visible_status_links(message, links):
    found = set()
    fence = None
    list_indents = []
    for line in message.expandtabs(4).splitlines():
        body = line.lstrip(" ")
        if not body:
            continue
        if fence:
            closing = body.rstrip()
            if closing.startswith(fence) and not closing.strip(fence[0]):
                fence = None
            continue
        indent = len(line) - len(body)
        while list_indents and indent < list_indents[-1]:
            list_indents.pop()
        if indent >= (list_indents[-1] if list_indents else 0) + 4:
            continue
        marker = re.match(r"(?:[-*+]|[0-9]{1,9}[.)]) +", body)
        if marker:
            list_indents.append(indent + marker.end())
            body = body[marker.end():]
        opening = re.match(r"`{3,}|~{3,}", body)
        if opening:
            fence = opening.group()
            continue
        # 只识别已生成的状态链接，跳过转义文字、行内代码及图片标记。
        prose = re.sub(r"\\[\\\[`!]", " ", body)
        prose = re.sub(r"(?<!`)(?P<span>`+)(?!`).*?(?<!`)(?P=span)(?!`)", "", prose)
        prose = prose.replace("![", "")
        found.update(link for link in links if link in prose)
    return found


def delivery_errors(state, event):
    delivery = state["delivery"]
    task = state.get("acceptance_task")
    if not task or delivery.get("task") != task["id"]:
        return ["Recover the authorized checklist, run begin, and resubmit completion once"]
    if not delivery.get("report"):
        missing = [key for key, point in task["items"].items() if "status" not in point]
        detail = ", ".join(missing) if missing else "submit fresh completion evidence"
        return ["Missing implementation acceptance report: " + detail]
    path = session_file(event["session_id"], "acceptance.md")
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != task["sha256"]:
        return ["acceptance.md is missing or has changed; reconcile and resubmit completion"]
    message = event.get("last_assistant_message")
    if not isinstance(message, str) or not message.strip():
        return ["报告可见性未核实：宿主未提供本轮回复"]
    labels = report_labels(task.get("presentation"))
    visible = {status_link(path, labels, result) for result in ("passed", "incomplete", "not_delivered")}
    if visible_status_links(message, visible) != {delivery["report"]}:
        return ["Include only the current acceptance status link: " + delivery["report"]]
    return []


def stop_result(state, event):
    turn_id = event.get("turn_id")
    delivery = state.get("delivery")
    due = delivery is not None and not delivery.get("ended") and delivery["turn_id"] == turn_id
    # 中断轮次的证据不阻塞后来纯问答；当前源码调查继续沿用原门禁。
    check_source = state["active"] and (not delivery or delivery.get("source_turn") in (None, turn_id))
    errors = source_checkpoint(state)["errors"] if check_source else []
    if due:
        errors.extend(delivery_errors(state, event))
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
            delivery["ended"] = True
        label = "Cortex SE 验收未完成" if due else "Cortex SE evidence remains incomplete"
        return {"continue": False, "systemMessage": f"{label}: {reason}"}
    state["continued_turn"] = turn_id
    if not due:
        reason += ". Read the missing ranges or submit an analysis checkpoint with explicit gaps"
    return {"decision": "block", "reason": f"Cortex SE evidence checkpoint failed: {reason}. "
            "This continuation does not grant permission to edit."}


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
        return writes_only(event, session_file(session_id, "context.md"))
    except (OSError, ValueError, RuntimeError):
        return False


def check_write(state, event):
    checkpoint = state["checkpoint"]
    source = source_checkpoint(state)
    reason = "; ".join(source["errors"])
    delivery = state.get("delivery")
    turn_id = event.get("turn_id")
    if state["active"] and not reason:
        if checkpoint["purpose"] != "change":
            reason = "Run a change checkpoint before writing"
        elif (checkpoint.get("plan_file") and checkpoint.get("turn_id") == turn_id
              and writes_only(event, checkpoint["plan_file"])):
            return {}
    if not reason and (state["active"] or delivery):
        task = state.get("acceptance_task")
        if not task or not delivery or delivery.get("ended") or delivery.get("task") != task["id"]:
            reason = "The controller must run begin with the authorized checklist before implementation"
        elif delivery["turn_id"] != turn_id and not event.get("agent_id"):
            reason = "The controller must run begin with its current turn_id before a new or resumed write"
        else:
            # 只有主控能界定本次修改影响的条目；未标注范围时原有通过项需重新核实。
            affected = delivery.get("affected", task["items"])
            if any("status" in task["items"][key] for key in affected):
                updated = copy.deepcopy(task)
                invalidate_points(updated, affected)
                publish_checklist(session_file(event["session_id"], "acceptance.md"), updated)
                state["acceptance_task"] = updated
            delivery.pop("report", None)
            if state["active"]:
                delivery["needs_source_check"] = True
    if not reason:
        return {}
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": f"Cortex SE evidence: {reason}",
    }}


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
                    "when available. Reuse fresh receipts. For a requested implementation, before "
                    f"writing, the controller registers the authorized checklist with: {command} begin. "
                    "See the implementation delivery contract. At delivery submit check(purpose=completion) "
                    "and include its short acceptance.md status link and key findings in your reply. "
                    "No per-command monitoring; only registered investigations are checked. "
                    f"Registered scope: {state['scope'] or '(none)'}. "
                    f"Pending investigation: {state['active']}."
                ),
            }}
        elif name == "Stop":
            result = stop_result(state, event)
        else:
            result = check_write(state, event)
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
            result = begin_delivery(state, document, session_file(args.session_id, "acceptance.md"))
        elif args.command == "check" and document.get("purpose") == "completion":
            result = submit_completion(state, document, session_file(args.session_id, "acceptance.md"))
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
                if result["ok"] and delivery and document.get("turn_id") in (None, delivery["turn_id"]):
                    delivery.pop("needs_source_check", None)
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
