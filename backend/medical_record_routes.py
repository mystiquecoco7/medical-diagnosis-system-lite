import logging
from contextlib import closing
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from database import get_db
from auth import current_doctor, current_user
from clinical_workflow import PATIENT_ACCESS, doctor_patient

router = APIRouter(prefix="/api", tags=["Medical records"])


def record_summary(row):
    return {
        "medrecId": row["medrec_id"], "reportId": row["report_id"],
        "patientId": row["patient_id"], "patientName": row["patient_name"] or "临时就诊",
        "doctorId": row["doctor_id"], "doctorName": row["doctor_name"] or row["doctor_id"],
        "medrecAbstract": row["medrec_abstract"], "medrecState": row["medrec_state"],
        "medrecCreateTime": row["created_at"], "medrecModifyTime": row["updated_at"],
        "linked": bool(row["linked"]),
    }


@router.post("/getMedicalRecords")
async def get_medical_records(data: dict, viewer=Depends(current_user)):
    user_id = viewer["user_id"]
    role = viewer["role"]
    if role not in ("doctor", "patient"):
        raise HTTPException(403, "无病历访问权限")
    scope = "mr.doctor_id=:doctor_id" if role == "doctor" else """
        mr.patient_id=:viewer AND (mr.medrec_id NOT LIKE 'MR-RPT-%' OR EXISTS (
            SELECT 1 FROM diagnosis_publications pub WHERE 'MR-' || pub.report_id=mr.medrec_id
              AND pub.patient_id=mr.patient_id))
    """
    linked = f"p.role='patient' AND p.status=0 AND {PATIENT_ACCESS}" if role == "doctor" else "1"
    args = {"doctor_id": user_id, "viewer": user_id}
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN")
        records = conn.execute(f"""
            SELECT mr.medrec_id, mr.patient_id, mr.doctor_id, mr.medrec_abstract, mr.medrec_state,
                   COALESCE(r.created_at, mr.created_at) AS created_at, mr.updated_at, r.report_id,
                   COALESCE(pp.full_name,p.user_name,mr.patient_id) AS patient_name,
                   COALESCE(dp.full_name,d.user_name,mr.doctor_id) AS doctor_name, ({linked}) AS linked
            FROM medical_records mr
            LEFT JOIN diagnosis_reports r ON r.report_id=substr(mr.medrec_id,4) AND r.user_id=mr.doctor_id
              AND mr.medrec_id LIKE 'MR-RPT-%'
            LEFT JOIN users p ON p.user_id=mr.patient_id
            LEFT JOIN users d ON d.user_id=mr.doctor_id
            LEFT JOIN patient_profiles pp ON pp.patient_id=mr.patient_id
            LEFT JOIN doctor_profiles dp ON dp.doctor_id=mr.doctor_id
            WHERE {scope} ORDER BY mr.updated_at DESC
        """, args).fetchall()
        result = {"code": 0, "medicalRecords": [record_summary(row) for row in records]}
        if role == "doctor" and data.get("includeScreening") is True:
            rows = conn.execute(f"""
                SELECT NULL AS medrec_id, r.report_id, p.user_id AS patient_id, r.user_id AS doctor_id,
                       COALESCE(NULLIF(pp.full_name,''),p.user_name,r.patient_name) AS patient_name,
                       r.doctor_name, COALESCE(pub.conclusion,r.final_diagnosis) AS medrec_abstract,
                       CASE WHEN pub.version IS NOT NULL THEN 'temporary'
                            WHEN r.draft_content IS NOT NULL THEN 'draft' ELSE 'archive' END AS medrec_state,
                       r.created_at, COALESCE(pub.published_at,r.created_at) AS updated_at, ({linked}) AS linked
                FROM diagnosis_reports r
                LEFT JOIN screening_requests s ON s.report_id=r.report_id AND s.doctor_id=r.user_id
                LEFT JOIN users p ON p.user_id=COALESCE(NULLIF(r.assigned_patient_id,''),s.patient_id)
                LEFT JOIN patient_profiles pp ON pp.patient_id=p.user_id
                LEFT JOIN diagnosis_publications pub ON pub.report_id=r.report_id AND pub.version=(
                    SELECT MAX(v.version) FROM diagnosis_publications v WHERE v.report_id=r.report_id
                )
                WHERE r.user_id=:doctor_id AND NOT EXISTS (
                    SELECT 1 FROM medical_records m WHERE m.medrec_id='MR-' || r.report_id AND m.doctor_id=r.user_id
                ) ORDER BY r.created_at DESC
            """, args).fetchall()
            result["screeningReports"] = [record_summary(row) for row in rows]
    return result


@router.post("/getMedicalRecord")
async def get_medical_record(data: dict, viewer=Depends(current_user)):
    """获取单个病历详情"""
    if viewer["role"] not in ("doctor", "patient"):
        raise HTTPException(403, "无病历访问权限")
    medrec_id = data.get("medrecId", "")
    if not medrec_id:
        return {"code": 1, "msg": "病历ID不能为空"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT mr.*, r.report_id, "
        "COALESCE(pp.full_name, p.user_name, mr.patient_id) as patient_name, "
        "COALESCE(dp.full_name, d.user_name, mr.doctor_id) as doctor_name "
        "FROM medical_records mr "
        "LEFT JOIN users p ON mr.patient_id = p.user_id "
        "LEFT JOIN users d ON mr.doctor_id = d.user_id "
        "LEFT JOIN patient_profiles pp ON mr.patient_id=pp.patient_id "
        "LEFT JOIN doctor_profiles dp ON mr.doctor_id=dp.doctor_id "
        "LEFT JOIN diagnosis_reports r ON r.report_id=substr(mr.medrec_id,4) AND r.user_id=mr.doctor_id "
        "AND mr.medrec_id LIKE 'MR-RPT-%' "
        "WHERE mr.medrec_id = ? AND (mr.doctor_id = ? OR mr.patient_id = ?)",
        (medrec_id, viewer["user_id"], viewer["user_id"])
    )
    record = cursor.fetchone()
    if record and viewer["role"] == "patient" and medrec_id.startswith("MR-RPT-"):
        if not cursor.execute("SELECT 1 FROM diagnosis_publications WHERE 'MR-' || report_id=? AND patient_id=? LIMIT 1", (medrec_id, viewer["user_id"])).fetchone():
            record = None
    conn.close()

    if not record:
        return {"code": 1, "msg": "病历不存在"}

    return {
        "code": 0,
        "medicalRecord": {
            "medrecId": record["medrec_id"],
            "reportId": record["report_id"],
            "patientId": record["patient_id"],
            "patientName": record["patient_name"] or record["patient_id"],
            "doctorId": record["doctor_id"],
            "doctorName": record["doctor_name"] or record["doctor_id"],
            "medrecAbstract": record["medrec_abstract"],
            "medrecState": record["medrec_state"],
            "medrecContent": record["medrec_content"],
            "medrecCreateTime": record["created_at"],
            "medrecModifyTime": record["updated_at"]
        }
    }


def record_fields(data):
    abstract = data.get("medrecAbstract", "")
    state = str(data.get("medrecState", "0"))
    content = data.get("medrecContent", "")
    if not isinstance(abstract, str) or not abstract.strip():
        raise HTTPException(422, "病历概要不能为空")
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(422, "病历内容不能为空")
    if state not in ("0", "1", "2"):
        raise HTTPException(422, "病历状态无效")
    return abstract.strip(), state, content


@router.post("/createMedicalRecord")
async def create_medical_record(data: dict, viewer=Depends(current_doctor)):
    import uuid

    patient_id = data.get("medrecPatientId", "")
    if not isinstance(patient_id, str) or not patient_id.strip():
        return {"code": 1, "msg": "请选择患者"}
    patient_id = patient_id.strip()
    user_id = viewer["user_id"]
    fields = record_fields(data)
    medrec_id = f"MR-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:12]}"
    now = int(datetime.now().timestamp())
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        doctor_patient(conn, user_id, patient_id)
        conn.execute(
            """INSERT INTO medical_records
               (medrec_id, patient_id, doctor_id, medrec_abstract, medrec_state, medrec_content, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (medrec_id, patient_id, user_id, *fields, now, now),
        )
    logging.info("医生 %s 创建病历 %s", user_id, medrec_id)
    return {"code": 0, "msg": "病历创建成功", "medrecId": medrec_id}


def editable_record(conn, medrec_id, doctor_id):
    if not conn.execute(
        "SELECT 1 FROM medical_records WHERE medrec_id=? AND doctor_id=?", (medrec_id, doctor_id)
    ).fetchone():
        raise HTTPException(404, "未找到可修改的病历")
    if conn.execute(
        "SELECT 1 FROM diagnosis_publications WHERE 'MR-' || report_id=? LIMIT 1", (medrec_id,)
    ).fetchone():
        raise HTTPException(409, "已发布报告需通过新的复核版本修改")


@router.post("/updateMedicalRecord")
async def update_medical_record(data: dict, viewer=Depends(current_doctor)):
    medrec_id = data.get("medrecId", "")
    if not isinstance(medrec_id, str) or not medrec_id:
        return {"code": 1, "msg": "病历ID不能为空"}
    user_id = viewer["user_id"]
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        editable_record(conn, medrec_id, user_id)
        fields = record_fields(data)
        conn.execute(
            """UPDATE medical_records SET medrec_abstract=?, medrec_state=?, medrec_content=?, updated_at=?
               WHERE medrec_id=? AND doctor_id=?""",
            (*fields, int(datetime.now().timestamp()), medrec_id, user_id),
        )
    return {"code": 0, "msg": "病历更新成功"}


@router.post("/deleteMedicalRecord")
async def delete_medical_record(data: dict, viewer=Depends(current_doctor)):
    medrec_id = data.get("medrecId", "")
    if not isinstance(medrec_id, str) or not medrec_id:
        return {"code": 1, "msg": "病历ID不能为空"}
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        editable_record(conn, medrec_id, viewer["user_id"])
        conn.execute("DELETE FROM medical_records WHERE medrec_id=? AND doctor_id=?", (medrec_id, viewer["user_id"]))
    return {"code": 0, "msg": "病历已删除"}
