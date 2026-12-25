import json
from contextlib import closing
from time import time
from uuid import uuid4

from fastapi import HTTPException

from database import get_db
from clinical_workflow import allow_cloud
from modules.diagnosis_engine.local_medgemma import EVIDENCE_ID as MEDGEMMA_EVIDENCE_ID, medgemma_evidence


# Deep review has at most two sequential model request stages.
LEASE_SECONDS = 120
MAX_RUNNING = 2
PATIENT_DRAFT_VERSION = 1


def structured_review_evidence(cards, local_medgemma):
    evidence = [
        {key: item[key] for key in ("id", "kind", "title", "value", "detail", "evidence_ids") if key in item}
        for item in cards if item["id"] not in {"IA", MEDGEMMA_EVIDENCE_ID}
    ]
    if card := medgemma_evidence(local_medgemma):
        evidence.append(card)
    return evidence


def review_job_state(row):
    status = row["status"]
    if status == "running" and row["expires_at"] <= time():
        status = "interrupted"
    return {
        "status": status,
        "stage": row["stage"] if status == "running" else "",
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
    }


def claim_review(report_id, mode, doctor_id):
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        report = conn.execute(
            "SELECT analysis_details FROM diagnosis_reports WHERE report_id = ? AND user_id = ?",
            (report_id, doctor_id),
        ).fetchone()
        if not report or not report["analysis_details"]:
            raise HTTPException(404, "未找到可复核的报告")
        analysis = json.loads(report["analysis_details"])
        if not allow_cloud(conn, report_id, doctor_id):
            raise HTTPException(403, "当前医师无权对这份报告发起会诊")
        evidence = structured_review_evidence(analysis["evidence"], analysis.get("local_medgemma"))
        result = conn.execute(
            "SELECT result_json FROM diagnosis_reviews WHERE report_id = ? AND mode = ?", (report_id, mode)
        ).fetchone()
        if result:
            saved = json.loads(result["result_json"])
            has_current_image_evidence = saved.get("medgemma_included") or all(
                card["id"] != MEDGEMMA_EVIDENCE_ID for card in evidence
            )
            has_current_patient_draft = mode != "deep" or saved.get("patient_draft_version") == PATIENT_DRAFT_VERSION
            if has_current_image_evidence and has_current_patient_draft:
                return {"status": "completed", "result": {**saved, "cached": True}}, None
        job = conn.execute(
            "SELECT * FROM diagnosis_review_jobs WHERE report_id = ? AND mode = ?", (report_id, mode)
        ).fetchone()
        if job and review_job_state(job)["status"] == "running":
            return review_job_state(job), None

        now = int(time())
        running = conn.execute(
            "SELECT COUNT(*) FROM diagnosis_review_jobs WHERE status = 'running' AND expires_at > ?", (now,),
        ).fetchone()[0]
        if running >= MAX_RUNNING:
            raise HTTPException(429, "会诊服务正在处理其他请求，请稍后再试")
        attempt = uuid4().hex
        stage = "summary" if mode == "quick" else "specialists"
        conn.execute("""
            INSERT INTO diagnosis_review_jobs (report_id, mode, attempt_id, status, stage, expires_at)
            VALUES (?, ?, ?, 'running', ?, ?)
            ON CONFLICT (report_id, mode) DO UPDATE SET attempt_id = excluded.attempt_id,
                status = 'running', stage = excluded.stage, expires_at = excluded.expires_at, result_json = NULL
        """, (report_id, mode, attempt, stage, now + LEASE_SECONDS))

    return {"status": "running", "stage": stage}, (report_id, mode, attempt, doctor_id, evidence)


def update_job_stage(report_id, mode, attempt, stage):
    with closing(get_db()) as conn, conn:
        conn.execute("""
            UPDATE diagnosis_review_jobs SET stage = ?
            WHERE report_id = ? AND mode = ? AND attempt_id = ?
        """, (stage, report_id, mode, attempt))


def finish_review(report_id, mode, attempt, result):
    stored = json.dumps({**result, "cached": False}, ensure_ascii=False)
    with closing(get_db()) as conn, conn:
        updated = conn.execute("""
            UPDATE diagnosis_review_jobs SET status = ?, stage = '', result_json = ?
            WHERE report_id = ? AND mode = ? AND attempt_id = ?
        """, (result["status"], stored, report_id, mode, attempt))
        if updated.rowcount and result["status"] == "completed":
            conn.execute("""INSERT INTO diagnosis_reviews (report_id, mode, result_json) VALUES (?, ?, ?)
                ON CONFLICT (report_id, mode) DO UPDATE SET result_json=excluded.result_json""", (report_id, mode, stored))


def get_review_job(report_id, mode, doctor_id):
    with closing(get_db()) as conn:
        job = conn.execute("""
            SELECT j.* FROM diagnosis_review_jobs AS j
            JOIN diagnosis_reports AS r ON r.report_id = j.report_id
            WHERE j.report_id = ? AND j.mode = ? AND r.user_id = ?
        """, (report_id, mode, doctor_id)).fetchone()
    if not job:
        raise HTTPException(404, "复核任务不存在")
    return review_job_state(job)
