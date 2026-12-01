"""Review inbox, supervisor decisions and elapsed time for old and new runs."""
JOIN = """FROM kiosk_runs r LEFT JOIN run_approvals a ON a.run_id=r.id
          LEFT JOIN triage_log t ON t.run_id=r.id"""
HUMAN = """(COALESCE(t.disposition, '') IN ('사용자 승인','학습 제외','평가 완료')
            OR (t.disposition IS NULL AND a.run_id IS NOT NULL)
            OR COALESCE(json_extract(a.example, '$.authority'), '')='human')"""
RERUN_PASSED = """(r.status IN ('실패','검토','오류') AND EXISTS (
    WITH RECURSIVE retries(id,status) AS (
        SELECT id,status FROM kiosk_runs WHERE parent=r.id
        UNION ALL
        SELECT child.id,child.status FROM kiosk_runs child JOIN retries ON child.parent=retries.id
    )
    SELECT 1 FROM retries WHERE status='통과'))"""
COMPLETED_ATTEMPT = """((attempts.status='통과' AND (
        json_extract(attempts.detail, '$.trial_kind') IS NULL
        OR decision.disposition IN ('자동 승인','기존 승인 유지','사용자 승인')))
       OR decision.disposition IN ('사용자 승인','학습 제외','평가 완료')
       OR (decision.disposition IS NULL AND approval.run_id IS NOT NULL)
       OR json_extract(approval.example, '$.authority')='human')"""
CASE_COMPLETED = f"""(r.status IN ('실패','검토','오류') AND EXISTS (
    WITH RECURSIVE ancestors(id,parent) AS (
        SELECT r.id,r.parent
        UNION ALL
        SELECT original.id,original.parent FROM kiosk_runs original JOIN ancestors ON original.id=ancestors.parent
    ), attempts(id,status,detail) AS (
        SELECT root.id,root.status,root.detail FROM kiosk_runs root
        JOIN ancestors ON root.id=ancestors.id WHERE ancestors.parent IS NULL
        UNION ALL
        SELECT child.id,child.status,child.detail FROM kiosk_runs child JOIN attempts ON child.parent=attempts.id
    )
    SELECT 1 FROM attempts
    LEFT JOIN triage_log decision ON decision.run_id=attempts.id
    LEFT JOIN run_approvals approval ON approval.run_id=attempts.id
    WHERE {COMPLETED_ATTEMPT}
))"""
PENDING_ATTEMPT = f"""(r.status IN ('실패','검토','오류') AND NOT {HUMAN}
    AND json_extract(r.detail, '$.trial_kind') IS NULL
    AND NOT EXISTS (SELECT 1 FROM kiosk_runs revised
        WHERE revised.parent=r.id AND revised.status<>'진행 중'
        AND CAST(json_extract(revised.detail, '$.reused_action') AS TEXT) IN ('1','true')))"""
PENDING = f"({PENDING_ATTEMPT} AND NOT {CASE_COMPLETED})"

# Work out which run families are complete once for the dashboard, not once per row.
DASHBOARD_MEMBERSHIP = f"""WITH RECURSIVE families(id, root_id) AS (
    SELECT id,id FROM kiosk_runs WHERE parent IS NULL
    UNION ALL
    SELECT child.id,families.root_id FROM kiosk_runs child JOIN families ON child.parent=families.id
), completed_roots AS (
    SELECT DISTINCT families.root_id
    FROM families JOIN kiosk_runs attempts ON attempts.id=families.id
    LEFT JOIN triage_log decision ON decision.run_id=attempts.id
    LEFT JOIN run_approvals approval ON approval.run_id=attempts.id
    WHERE {COMPLETED_ATTEMPT}
), membership AS (
    SELECT r.id,r.status,r.rowid AS run_order,{HUMAN} AS human_reviewed,
           (r.status IN ('실패','검토','오류') AND completed_roots.root_id IS NOT NULL) AS case_completed,
           ({PENDING_ATTEMPT} AND completed_roots.root_id IS NULL) AS pending
    {JOIN}
    LEFT JOIN families ON families.id=r.id
    LEFT JOIN completed_roots ON completed_roots.root_id=families.root_id
), queue AS (
    SELECT *, (status='통과' OR human_reviewed OR case_completed) AS history FROM membership
) """
EVENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS supervisor_reviews(
    id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, decision TEXT NOT NULL,
    feedback TEXT NOT NULL, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_supervisor_reviews_run ON supervisor_reviews(run_id,id);
"""


def record_decision(con, rid, decision, feedback):
    rid = str(rid)
    last = con.execute("SELECT disposition,note FROM triage_log WHERE run_id=?", (rid,)).fetchone()
    if last and tuple(last) == (decision, feedback):
        return
    if last and last["disposition"] in ("사용자 승인","학습 제외","평가 완료"):
        con.execute("""INSERT INTO supervisor_reviews(run_id,decision,feedback,recorded_at)
            SELECT ?,?,?,NULL WHERE NOT EXISTS (SELECT 1 FROM supervisor_reviews WHERE run_id=?)""",
            (rid,last["disposition"],last["note"],rid))
    con.execute("INSERT INTO supervisor_reviews(run_id,decision,feedback) VALUES (?,?,?)",(rid,decision,feedback))
    con.execute("INSERT INTO triage_log VALUES (?,?,?) ON CONFLICT(run_id) DO UPDATE SET disposition=excluded.disposition,note=excluded.note",(rid,decision,feedback))


def review_events(con, runs):
    by_id = {row["id"]: row for row in runs}
    for row in runs:
        row["reviews"] = []
    if by_id:
        placeholders = ",".join("?" for _ in by_id)
        for event in con.execute(f"""SELECT run_id,decision,feedback,recorded_at FROM supervisor_reviews
                WHERE run_id IN ({placeholders}) ORDER BY id DESC""",tuple(by_id)):
            by_id[event["run_id"]]["reviews"].append(dict(event))
    for row in runs:
        if row["human_reviewed"] and not row["reviews"]:
            row["reviews"].append({"decision":row["disposition"] or "사용자 승인",
                                   "feedback":row["triage_note"] or row["feedback"] or "", "recorded_at":None})


def attention(run):
    detail = run["detail"]
    retry = run.get("auto_retry")
    status = run["status"]
    if run["case_completed"] or run["human_reviewed"]:
        return None
    if retry:
        result = retry["status"]
        if result == "진행 중":
            return {"label": "자동 재실행 중", "reason": "같은 상태에서 교정안을 검증하고 있습니다."}
        if result == "오류":
            label = "재평가 오류" if retry.get("after") is not None else "교정 실행 실패"
        elif result in ("실패", "검토"):
            label = "재평가 실패" if result == "실패" else "재평가 보류"
        else:
            label = "승인 보류"
        return {"label": label, "reason": retry.get("error") or retry.get("note") or retry.get("reason")}
    return detail.get("followup") or {
        "검토": {"label":"판단 보류", "reason":detail.get("reason")},
        "실패": {"label":"확인 필요", "reason":detail.get("reason")},
        "오류": {"label":"실행 오류", "reason":detail.get("error")},
    }.get(status)


def stage_times(run, receipts):
    detail = run["detail"]
    measured = detail.get("timings_ms", {})
    generation = detail.get("generation") or {}
    times = {}
    def interval(role, start, end):
        if role in measured:
            times[role] = {"ms":measured[role],"basis":"measured"}
        elif start is not None and end is not None and end >= start:
            times[role] = {"ms":(end-start)*1000,"basis":"receipts"}

    generated = receipts.get("question_generator")
    acted = receipts.get("action_generator")
    judged = receipts.get("supervisor")
    if run["parent"]:
        times["question"] = {"basis":"reused"}
    elif generation.get("elapsed_ms") is not None:
        times["question"] = {"ms":generation["elapsed_ms"],"basis":"measured",
                             "batch_size":generation.get("batch_size",1)}
    else:
        interval("question", run["started_epoch"], generated)
        if "question" not in times:
            times["question"] = {"basis":"batch_unknown" if generation else "provided"}
    if detail.get("reused_action"):
        times["action"] = {"basis":"reused"}
    else:
        interval("action", generated if generated is not None else run["started_epoch"], acted)
    interval("evaluation", acted, judged)
    interval("final", judged, receipts.get("final_evaluator"))
    if run["status"]=="오류" and "after" not in detail and judged is None and "evaluation" not in measured:
        times["evaluation"] = {"basis":"not_run"}
    if run["status"]=="오류" and "before" not in detail and acted is None and "action" not in measured:
        times["action"] = {"basis":"not_run"}
    return times
