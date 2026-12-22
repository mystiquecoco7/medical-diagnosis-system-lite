"""Patient-initiated screening requests and immutable physician-published reports."""

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from time import time
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_admin, current_doctor, current_patient, current_user
from database import get_db
from utils.image_reader import ImageValidationError, decode_upload, inspect_upload, make_preview


router = APIRouter(prefix="/api/clinical", tags=["Clinical workflow"])


def audit(conn, actor, action, object_id):
    conn.execute(
        "INSERT INTO clinical_audit(actor_id, action, object_id, created_at) VALUES (?, ?, ?, ?)",
        (actor, action, object_id, int(time())),
    )


def profile_for(conn, patient_id):
    row = conn.execute(
        """SELECT u.user_id AS patient_id, COALESCE(p.full_name, u.user_name) AS full_name,
           COALESCE(p.sex, u.user_sex, '') AS sex,
           COALESCE(p.age, CASE WHEN u.user_age > 0 THEN CAST(u.user_age AS TEXT) ELSE '' END, '') AS age,
           COALESCE(p.history, '') AS history
           FROM users u LEFT JOIN patient_profiles p ON p.patient_id = u.user_id
           WHERE u.user_id = ? AND u.role = 'patient' AND u.status = 0""", (patient_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "未找到可用患者")
    profile = dict(row)
    profile['sex'] = {'0': '男', '1': '女'}.get(str(profile['sex']), profile['sex'])
    if profile['sex'] not in ('男','女'):
        profile['sex'] = ''
    return profile


def doctor_patient(conn, doctor_id, patient_id):
    if not conn.execute(
        """SELECT 1 FROM screening_requests WHERE doctor_id = ? AND patient_id = ? AND state <> 'cancelled'
           UNION SELECT 1 FROM medical_records WHERE doctor_id = ? AND patient_id = ?
           UNION SELECT 1 FROM patient_links WHERE doctor_id=? AND patient_id=? AND state='approved' LIMIT 1""",
        (doctor_id, patient_id, doctor_id, patient_id, doctor_id, patient_id),
    ).fetchone():
        raise HTTPException(403, "请先建立患者授权的检查关系")
    return profile_for(conn, patient_id)


class AccountProfile(BaseModel):
    contact: str | None = Field(default=None, max_length=120)
    region: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=1000)
    sex: str | None = Field(default=None, max_length=20)
    age: str | None = Field(default=None, max_length=3)
    contact_private: bool | None = None
    region_private: bool | None = None
    sex_private: bool | None = None
    age_private: bool | None = None
    note_private: bool | None = None


def account_for(conn, user_id):
    user = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    return {
        "username": user['user_name'], "contact": user['user_contact'] or '', "region": user['user_from'] or '',
        "description": user['user_description'] or '', "note": user['user_important_info'] or '',
        "sex": {'0': '男', '1': '女', '男':'男', '女':'女'}.get(str(user['user_sex']), ''),
        "age": str(user['user_age']) if user['user_age'] and str(user['user_age']).isdigit() else '',
        **{f'{field}_private': bool(user[column]) for field, column in (
            ('contact','user_contact_permission'), ('region','user_from_permission'), ('sex','user_sex_permission'),
            ('age','user_age_permission'), ('note','user_important_info_permission'))},
    }


def save_account(conn, user_id, role, account):
    if account is None:
        return
    values = account.model_dump(exclude_none=True)
    mapping = {'contact':'user_contact', 'region':'user_from', 'description':'user_description', 'note':'user_important_info',
               'contact_private':'user_contact_permission', 'region_private':'user_from_permission', 'sex_private':'user_sex_permission',
               'age_private':'user_age_permission', 'note_private':'user_important_info_permission'}
    if role != 'patient':
        mapping.update(sex='user_sex', age='user_age')
    if 'sex' in values and role != 'patient' and values['sex'] not in ('', '男', '女'):
        raise HTTPException(422, '性别选项无效')
    if 'age' in values and role != 'patient':
        age = values['age'].strip()
        if age and (not age.isdigit() or not 0 <= int(age) <= 130):
            raise HTTPException(422, '请填写有效年龄')
        values['age'] = int(age) if age else 0
    if 'contact' in values:
        contact = values['contact'].strip().lower()
        if contact and not re.fullmatch(r'(?:[^\s@]+@[^\s@]+\.[^\s@]+|\+?[0-9]{6,20})', contact):
            raise HTTPException(422, '请输入有效的邮箱或联系电话')
        values['contact'] = contact
    updates = {mapping[key]: (value.strip() if isinstance(value, str) else value) for key, value in values.items() if key in mapping}
    if updates:
        try:
            conn.execute(f"UPDATE users SET {', '.join(column+'=?' for column in updates)} WHERE user_id=?", (*updates.values(), user_id))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, '该联系方式已经被其他账号使用') from exc
        audit(conn, user_id, 'account_profile_updated', user_id)


def clinical_profile_for(conn, user_id, role):
    if role == 'patient':
        return profile_for(conn, user_id)
    if role in ('doctor', 'doctor_pending'):
        row = conn.execute('SELECT * FROM doctor_profiles WHERE doctor_id=?', (user_id,)).fetchone()
        user = conn.execute('SELECT user_name, department, user_from FROM users WHERE user_id=?', (user_id,)).fetchone()
        return dict(row) if row else {'full_name': user['user_name'], 'hospital': user['user_from'] or '',
            'department': user['department'] or '', 'professional_title': '', 'license_number': ''}
    return {}


class PatientProfile(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    sex: str = Field(default="", max_length=20)
    age: str = Field(default="", max_length=30)
    history: str = Field(default="", max_length=2000)
    account: AccountProfile | None = None


class DoctorProfile(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    hospital: str = Field(min_length=1, max_length=160)
    department: str = Field(min_length=1, max_length=80)
    professional_title: str = Field(min_length=1, max_length=80)
    license_number: str = Field(min_length=1, max_length=100)
    account: AccountProfile | None = None


def profile_needs_completion(conn, user_id, role):
    if role == 'patient':
        return not conn.execute("SELECT 1 FROM patient_profiles WHERE patient_id=? AND trim(full_name)<>'' AND sex IN ('男','女') AND trim(age)<>''", (user_id,)).fetchone()
    if role in ('doctor', 'doctor_pending'):
        return not conn.execute("SELECT 1 FROM doctor_profiles WHERE doctor_id=?", (user_id,)).fetchone()
    return False


@router.get('/onboarding')
def get_onboarding(viewer=Depends(current_user)):
    role, user_id = viewer['role'], viewer['user_id']
    with closing(get_db()) as conn:
        return {'code': 0, 'role': role, 'complete': not profile_needs_completion(conn, user_id, role),
                 'data': clinical_profile_for(conn, user_id, role), 'account': account_for(conn, user_id)}


@router.post('/account-profile')
def update_account_profile(data: AccountProfile, viewer=Depends(current_user)):
    with closing(get_db()) as conn, conn:
        save_account(conn, viewer['user_id'], viewer['role'], data)
    return {'code': 0}


@router.post('/doctor-profile')
def save_doctor_profile(data: DoctorProfile, viewer=Depends(current_user)):
    if viewer['role'] not in ('doctor', 'doctor_pending'):
        raise HTTPException(403, '仅医师账号可以填写医师资料')
    values = [data.full_name.strip(), data.hospital.strip(), data.department.strip(), data.professional_title.strip(), data.license_number.strip()]
    if not all(values):
        raise HTTPException(422, '请完整填写医师资料')
    user_id = viewer['user_id']
    with closing(get_db()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        existing = conn.execute('SELECT verified_at FROM doctor_profiles WHERE doctor_id=?', (user_id,)).fetchone()
        if existing and existing['verified_at'] is not None:
            raise HTTPException(409, '资质已审核，修改医师资料请联系管理员')
        conn.execute('''INSERT INTO doctor_profiles (doctor_id,full_name,hospital,department,professional_title,license_number,updated_at)
            VALUES (?,?,?,?,?,?,?) ON CONFLICT(doctor_id) DO UPDATE SET full_name=excluded.full_name,hospital=excluded.hospital,
            department=excluded.department,professional_title=excluded.professional_title,license_number=excluded.license_number,
            updated_at=MAX(doctor_profiles.updated_at+1,excluded.updated_at)''',
            (user_id, *values, int(time()*1000)))
        save_account(conn, user_id, viewer['role'], data.account)
        audit(conn, user_id, 'doctor_profile_submitted', user_id)
    return {'code': 0}


@router.get('/admin/doctor-profile/{user_id}')
def admin_doctor_profile(user_id: str, _viewer=Depends(current_admin)):
    with closing(get_db()) as conn:
        row = conn.execute('SELECT * FROM doctor_profiles WHERE doctor_id=?', (user_id,)).fetchone()
        if not row:
            raise HTTPException(404, '该医师尚未提交资质资料')
        return {'code': 0, 'data': dict(row)}


class ScreeningRequest(BaseModel):
    doctor_id: str = Field(min_length=1, max_length=128)
    complaint: str = Field(default="", max_length=10000)
    imageBase64: str = Field(default="", max_length=17_000_000)
    consentAccepted: bool = False
    cloudConsent: bool = False


@router.get("/profile")
def get_profile(viewer=Depends(current_patient)):
    with closing(get_db()) as conn:
        return {"code": 0, "data": profile_for(conn, viewer["user_id"])}


@router.post("/profile")
def update_profile(data: PatientProfile, viewer=Depends(current_patient)):
    name = data.full_name.strip()
    if not name:
        raise HTTPException(422, "请输入患者姓名")
    if data.sex.strip() not in ('男', '女') or not data.age.strip():
        raise HTTPException(422, '请填写性别与年龄')
    with closing(get_db()) as conn, conn:
        conn.execute("""INSERT INTO patient_profiles VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(patient_id) DO UPDATE SET full_name=excluded.full_name,
            sex=excluded.sex, age=excluded.age, history=excluded.history, updated_at=excluded.updated_at""",
            (viewer["user_id"], name, data.sex.strip(), data.age.strip(), data.history.strip(), int(time())))
        save_account(conn, viewer['user_id'], viewer['role'], data.account)
        audit(conn, viewer["user_id"], "profile_updated", viewer["user_id"])
    return {"code": 0}


@router.get("/doctors")
def list_doctors(_viewer=Depends(current_patient)):
    with closing(get_db()) as conn:
        rows = conn.execute("""SELECT u.user_id, COALESCE(p.full_name,u.user_name) AS user_name,
            COALESCE(p.department,u.department) AS department, COALESCE(p.hospital,u.user_from) AS hospital
            FROM users u LEFT JOIN doctor_profiles p ON p.doctor_id=u.user_id
            WHERE u.role='doctor' AND u.status=0 ORDER BY user_name LIMIT 200""").fetchall()
    return {"code": 0, "data": [dict(row) for row in rows]}


@router.post('/patient-links')
def request_patient_link(data: dict, viewer=Depends(current_doctor)):
    account = data.get('account')
    if not isinstance(account, str) or not account.strip() or len(account.strip()) > 128:
        raise HTTPException(422, '请输入患者登录账号或患者编号')
    with closing(get_db()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        patient = conn.execute("SELECT user_id FROM users WHERE role='patient' AND status=0 AND user_name=?", (account.strip(),)).fetchone()
        if not patient:
            patient = conn.execute("SELECT user_id FROM users WHERE role='patient' AND status=0 AND user_id=?", (account.strip(),)).fetchone()
        if not patient:
            raise HTTPException(404, '未找到该患者账号，请核对登录账号或编号')
        existing = conn.execute('SELECT * FROM patient_links WHERE doctor_id=? AND patient_id=?', (viewer['user_id'],patient['user_id'])).fetchone()
        if existing and existing['state'] in ('approved','pending'):
            return {'code':0,'state':existing['state'],'link_id':existing['link_id']}
        now = int(time())
        link_id = existing['link_id'] if existing else 'LINK-' + uuid4().hex
        conn.execute('''INSERT INTO patient_links VALUES (?,?,?,'pending',?,?)
            ON CONFLICT(doctor_id,patient_id) DO UPDATE SET state='pending',updated_at=excluded.updated_at''',
            (link_id,viewer['user_id'],patient['user_id'],now,now))
        audit(conn,viewer['user_id'],'patient_link_requested',link_id)
    return {'code':0,'state':'pending','link_id':link_id}


@router.get('/patient-links')
def list_patient_links(viewer=Depends(current_user)):
    if viewer['role'] not in ('doctor','patient'):
        raise HTTPException(403, '仅医生或患者可查看关联申请')
    column = 'doctor_id' if viewer['role']=='doctor' else 'patient_id'
    with closing(get_db()) as conn:
        rows = conn.execute(f'''SELECT l.link_id,l.state,l.updated_at,pu.user_name AS patient_username,
            COALESCE(dp.full_name,du.user_name) AS doctor_name,COALESCE(dp.hospital,du.user_from) AS hospital
            FROM patient_links l JOIN users pu ON pu.user_id=l.patient_id JOIN users du ON du.user_id=l.doctor_id
            LEFT JOIN doctor_profiles dp ON dp.doctor_id=l.doctor_id WHERE l.{column}=?
            ORDER BY l.updated_at DESC''',(viewer['user_id'],)).fetchall()
    return {'code':0,'data':[dict(row) for row in rows]}


@router.post('/patient-links/{link_id}/decision')
def decide_patient_link(link_id: str, data: dict, viewer=Depends(current_patient)):
    accepted = data.get('accepted')
    if not isinstance(accepted,bool):
        raise HTTPException(422, '请选择同意或拒绝')
    with closing(get_db()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        if accepted and profile_needs_completion(conn,viewer['user_id'],'patient'):
            raise HTTPException(422, '请先完善患者健康档案')
        state = 'approved' if accepted else 'declined'
        updated = conn.execute("UPDATE patient_links SET state=?,updated_at=? WHERE link_id=? AND patient_id=? AND state='pending'",(state,int(time()),link_id,viewer['user_id']))
        if not updated.rowcount:
            raise HTTPException(409, '该关联申请不存在或已处理')
        audit(conn,viewer['user_id'],'patient_link_'+state,link_id)
    return {'code':0,'state':state}


@router.post("/requests")
def create_request(data: ScreeningRequest, viewer=Depends(current_patient)):
    complaint = data.complaint.strip()
    image = data.imageBase64.strip()
    if not data.consentAccepted or not (complaint or image):
        raise HTTPException(422, "请提交主诉或影像，并确认向所选医师共享检查资料")
    if image:
        try:
            inspect_upload(decode_upload(image))
        except ImageValidationError as exc:
            raise HTTPException(422, str(exc)) from exc
    patient_id = viewer["user_id"]
    request_id = "REQ-" + uuid4().hex
    now = int(time())
    with closing(get_db()) as conn, conn:
        if profile_needs_completion(conn, patient_id, 'patient'):
            raise HTTPException(422, '请先完善个人健康档案')
        if not conn.execute("SELECT 1 FROM users WHERE user_id=? AND role='doctor' AND status=0", (data.doctor_id,)).fetchone():
            raise HTTPException(404, "所选医师不可用")
        profile = profile_for(conn, patient_id)
        conn.execute("""INSERT INTO screening_requests
            (request_id, patient_id, doctor_id, profile_json, complaint, image_payload, cloud_consent, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (request_id, patient_id, data.doctor_id, json.dumps(profile, ensure_ascii=False),
             complaint, image, int(data.cloudConsent), now, now))
        audit(conn, patient_id, "request_submitted", request_id)
    return {"code": 0, "request_id": request_id}


@router.get("/requests")
def list_requests(viewer=Depends(current_user)):
    role = viewer["role"]
    if role not in ("doctor", "patient"):
        raise HTTPException(403, "仅医生和患者可查看检查请求")
    column = "doctor_id" if role == "doctor" else "patient_id"
    with closing(get_db()) as conn:
        rows = conn.execute(f"""SELECT r.request_id, r.patient_id, r.doctor_id, r.profile_json,
            r.state, r.report_id, r.cloud_consent, r.created_at, r.updated_at,
            COALESCE(dp.full_name,u.user_name) AS doctor_name, length(r.image_payload) > 0 AS has_image
            FROM screening_requests r JOIN users u ON u.user_id=r.doctor_id
            LEFT JOIN doctor_profiles dp ON dp.doctor_id=r.doctor_id
            WHERE r.{column}=? ORDER BY r.created_at DESC LIMIT 100""", (viewer["user_id"],)).fetchall()
    return {"code": 0, "data": [
        {**{key: row[key] for key in row.keys() if key != "profile_json"},
         "patient_name": json.loads(row["profile_json"])["full_name"]} for row in rows
    ]}


def owned_request(conn, request_id, doctor_id):
    row = conn.execute("SELECT * FROM screening_requests WHERE request_id=? AND doctor_id=?",
                       (request_id, doctor_id)).fetchone()
    if not row:
        raise HTTPException(404, "未找到已分配的检查请求")
    return row


@router.get("/requests/{request_id}")
def get_request(request_id: str, viewer=Depends(current_doctor)):
    with closing(get_db()) as conn:
        row = owned_request(conn, request_id, viewer["user_id"])
        if row["state"] != "submitted":
            raise HTTPException(409, "检查请求已处理或撤回")
        return {"code": 0, "data": {
            "request_id": request_id, "patient": profile_for(conn, row['patient_id']),
            "complaint": row["complaint"], "imageBase64": row["image_payload"],
            "cloud_consent": bool(row["cloud_consent"]),
        }}


@router.post("/requests/{request_id}/consent")
def set_cloud_consent(request_id: str, data: dict, viewer=Depends(current_patient)):
    consent = data.get("cloudConsent")
    if not isinstance(consent, bool):
        raise HTTPException(422, "请明确选择云端授权")
    with closing(get_db()) as conn, conn:
        result = conn.execute(
            "UPDATE screening_requests SET cloud_consent=?, updated_at=? WHERE request_id=? AND patient_id=? AND state<>'cancelled'",
            (int(consent), int(time()), request_id, viewer["user_id"]),
        )
        if not result.rowcount:
            raise HTTPException(404, "检查请求不存在")
        audit(conn, viewer["user_id"], "cloud_consent_changed", request_id)
    return {"code": 0}


@router.post("/requests/{request_id}/cancel")
def cancel_request(request_id: str, viewer=Depends(current_patient)):
    with closing(get_db()) as conn, conn:
        result = conn.execute("""UPDATE screening_requests SET state='cancelled', image_payload='', complaint='', cloud_consent=0, updated_at=?
            WHERE request_id=? AND patient_id=? AND state='submitted'""", (int(time()), request_id, viewer["user_id"]))
        if not result.rowcount:
            raise HTTPException(409, "只能撤回尚未生成报告的本人请求")
        audit(conn, viewer["user_id"], "request_cancelled", request_id)
    return {"code": 0}


@router.post("/check-image")
def check_image(data: dict, _viewer=Depends(current_doctor)):
    try:
        image, info = inspect_upload(decode_upload(str(data.get("imageBase64", ""))))
    except ImageValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"code": 0, "data": {**info, "preview": make_preview(image)}}


def allow_cloud(conn, report_id, assigned_patient=None):
    request = conn.execute("SELECT cloud_consent FROM screening_requests WHERE report_id=?", (report_id,)).fetchone()
    if request:
        return bool(request["cloud_consent"])
    linked = conn.execute("SELECT 1 FROM medical_records WHERE medrec_id=?", ("MR-" + report_id,)).fetchone()
    return not assigned_patient and not linked


def publication_metadata(row):
    return {
        "version": row["version"], "patient_id": row["patient_id"], "doctor_id": row["doctor_id"],
        "conclusion": row["conclusion"], "advice": row["advice"],
        "published_at": datetime.fromtimestamp(row["published_at"]).strftime("%Y-%m-%d %H:%M:%S"),
    }


def latest_publication(conn, report_id):
    return conn.execute("SELECT * FROM diagnosis_publications WHERE report_id=? ORDER BY version DESC LIMIT 1", (report_id,)).fetchone()


def publication_snapshot(row):
    snapshot = json.loads(row["snapshot_json"])
    snapshot["publication"] = publication_metadata(row)
    return snapshot


def publish_report(conn, snapshot, data, doctor_id):
    """Publish exactly the reviewed snapshot and keep previous versions immutable."""
    if data.get("confirmed") is not True:
        raise HTTPException(422, "请确认已人工复核报告并核对患者")
    patient_id = data.get("patientId")
    conclusion, advice = data.get("conclusion"), data.get("advice")
    if not isinstance(patient_id, str) or not patient_id.strip():
        raise HTTPException(422, "请选择患者")
    if not isinstance(conclusion, str) or not conclusion.strip() or len(conclusion) > 4000:
        raise HTTPException(422, "请输入医师确认后的结论（最多4000字）")
    if not isinstance(advice, str) or len(advice) > 4000:
        raise HTTPException(422, "医师建议最多4000字")
    patient = doctor_patient(conn, doctor_id, patient_id.strip())
    report = snapshot["report_data"]
    assigned = snapshot.get("assigned_patient_id")
    report_id = report["report_id"]
    previous = latest_publication(conn, report_id)
    current_version = previous["version"] if previous else 0
    if data.get("expectedVersion", 0) != current_version:
        raise HTTPException(409, "报告已有新版本，请重新打开后复核")
    if (assigned and assigned != patient["patient_id"]) or (previous and previous["patient_id"] != patient["patient_id"]):
        raise HTTPException(409, "患者身份与报告不一致")
    if report["patient_name"] not in ("", "待填写") and report["patient_name"].strip() != patient["full_name"]:
        raise HTTPException(409, "报告姓名与患者档案不一致")
    version = current_version + 1
    now = int(time())
    medrec_id = "MR-" + report_id
    linked = conn.execute("SELECT patient_id,doctor_id FROM medical_records WHERE medrec_id=?", (medrec_id,)).fetchone()
    if linked and (linked["patient_id"] != patient["patient_id"] or linked["doctor_id"] != doctor_id):
        raise HTTPException(409, "关联病历归属不一致")
    snapshot["linked_record"] = {"medrec_id": medrec_id, "patient_id": patient["patient_id"],
                                "created_at": datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S")}
    snapshot["report_data"]["patient_name"] = patient["full_name"]
    final_content = (
        f"# 医师复核报告（第 {version} 版）\n\n"
        f"患者：{patient['full_name']}\n\n报告编号：{report_id}\n\n"
        f"## 医师确认结论\n{conclusion.strip()}\n\n## 医师建议\n{advice.strip() or '未填写'}"
    )
    conn.execute("""INSERT INTO diagnosis_publications VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                 (report_id, version, patient["patient_id"], doctor_id, conclusion.strip(), advice.strip(),
                  json.dumps(snapshot, ensure_ascii=False), now))
    conn.execute("""INSERT INTO medical_records (medrec_id,patient_id,doctor_id,medrec_abstract,medrec_state,medrec_content,created_at,updated_at)
        VALUES (?, ?, ?, ?, '0', ?, ?, ?)
        ON CONFLICT(medrec_id) DO UPDATE SET medrec_abstract=excluded.medrec_abstract,
        medrec_content=excluded.medrec_content, updated_at=excluded.updated_at""",
        (medrec_id, patient["patient_id"], doctor_id, conclusion.strip(), final_content, now, now))
    conn.execute("UPDATE screening_requests SET state='published', updated_at=? WHERE report_id=? AND doctor_id=?", (now, report_id, doctor_id))
    audit(conn, doctor_id, "report_published", f"{report_id}:v{version}")
    return {"code": 0, "medrecId": medrec_id, "version": version, "msg": "医师报告已发布并关联病历"}


@router.get("/published")
def list_publications(patient_id: str = "", viewer=Depends(current_user)):
    role = viewer["role"]
    with closing(get_db()) as conn:
        if role == "patient":
            condition, args = "p.patient_id=?", [viewer["user_id"]]
        elif role == "doctor" and patient_id:
            doctor_patient(conn, viewer["user_id"], patient_id)
            condition, args = "p.doctor_id=? AND p.patient_id=?", [viewer["user_id"], patient_id]
        else:
            raise HTTPException(403, "无权查看该报告")
        rows = conn.execute(f"""SELECT p.*, COALESCE(dp.full_name,u.user_name) AS doctor_name
            FROM diagnosis_publications p JOIN users u ON u.user_id=p.doctor_id
            LEFT JOIN doctor_profiles dp ON dp.doctor_id=p.doctor_id
            WHERE {condition} ORDER BY p.published_at DESC, p.version DESC LIMIT 100""", args).fetchall()
    result = []
    for row in rows:
        item = {"report_id": row["report_id"], "doctor_name": row["doctor_name"], **publication_metadata(row)}
        if role == "doctor":
            report = publication_snapshot(row)["report_data"]
            item.update(image_preview=report.get("image_preview"), resnet_score=report.get("resnet_score"),
                        image_info=report.get("image_info"), model_versions=report.get("model_versions"))
        result.append(item)
    return {"code": 0, "data": result}


@router.post("/admin/approve-doctor")
def approve_doctor(data: dict, viewer=Depends(current_admin)):
    user_id = data.get("userId")
    if data.get("verified") is not True or not isinstance(user_id, str):
        raise HTTPException(422, "请确认已核验医师资质")
    with closing(get_db()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        profile = conn.execute('SELECT updated_at FROM doctor_profiles WHERE doctor_id=?', (user_id,)).fetchone()
        if not profile or data.get('profileUpdatedAt') != profile['updated_at']:
            raise HTTPException(409, '医师资料缺失或已有更新，请重新核验')
        updated = conn.execute("UPDATE users SET role='doctor' WHERE user_id=? AND role='doctor_pending' AND status=0", (user_id,))
        if not updated.rowcount:
            raise HTTPException(409, "账号不是待审核医生或已封禁")
        conn.execute('UPDATE doctor_profiles SET verified_at=? WHERE doctor_id=?', (int(time()), user_id))
        audit(conn, viewer["user_id"], "doctor_approved", user_id)
    return {"code": 0, "msg": "医生权限已批准"}
