# -*- coding: utf-8 -*-
import sys
import os
import re
import sqlite3
from asyncio import sleep
from collections.abc import AsyncIterable
from urllib.parse import quote
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import List, Literal
from time import perf_counter


# 添加项目根目录到 Python 路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, Field
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from database import LEGACY_ADMIN_HASH, get_db, init_db, hash_password, verify_password
from auth import bearer_token, create_session, current_admin, current_doctor, current_user, token_digest
from review_jobs import claim_review, finish_review, get_review_job, review_job_state, update_job_stage
from clinical_workflow import (router as clinical_router, audit, doctor_patient, owned_request,
                               allow_cloud, publish_report, latest_publication, publication_metadata,
                               publication_snapshot, profile_for, profile_needs_completion, clinical_profile_for)
from utils.image_reader import ImageValidationError, prepare_screening_image
from utils.pdf_generator import build_screening_pdf

# ===== 系统日志配置 =====
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "system.log")

# 根 logger 配置
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s %(message)s',
    datefmt='%m-%d %H:%M:%S',
    handlers=[
        # 文件输出（按大小轮转：最大 5MB，保留 3 个备份）
        RotatingFileHandler(
            LOG_FILE,
            maxBytes=5 * 1024 * 1024,  # 5 MB
            backupCount=3,
            encoding='utf-8'
        )
    ]
)

# 抑制噪音 logger
logging.getLogger("watchfiles").setLevel(logging.WARNING)
logging.getLogger("uvicorn").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("PIL").setLevel(logging.WARNING)
logging.getLogger("matplotlib").setLevel(logging.WARNING)

logging.info(">>> MMADS 系统启动完成")


# 导入诊断模块
from modules.text_analysis.clinical_text_analyzer import ClinicalTextAnalyzer
from modules.diagnosis_engine.agents import MedicalAgentBrain
from modules.diagnosis_engine.workflow import MultimodalDiagnosisWorkflow
import base64
import uuid
import json

# ===== 初始化 =====
rule_analyzer = ClinicalTextAnalyzer()
llm_brain = MedicalAgentBrain()
workflow = MultimodalDiagnosisWorkflow()

app = FastAPI()
app.include_router(clinical_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8092", "http://127.0.0.1:8092"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup():
    init_db()


# ===== 定义请求模型 =====
class DiagnosisTaskRequest(BaseModel):
    language: Literal["zh", "en"] = "zh"
    texts: List[str] = Field(default_factory=list)
    imageBase64: str = ""
    patient_name: str = ""
    patient_sex: str = ""
    patient_age: str = ""
    patient_history: str = Field(default="", max_length=2000)
    patientId: str = ""
    requestId: str = ""
    confirmedChestXray: bool = False


class RegistrationRequest(BaseModel):
    userName: str = Field(min_length=2, max_length=60)
    userPassword: str = Field(min_length=8, max_length=128)
    consentAccepted: bool = False
    userContact: str = Field(default="", max_length=120)
    department: str = Field(default="", max_length=80)
    role: Literal["doctor", "patient"]


class EvidenceReviewRequest(BaseModel):
    reportId: str
    mode: Literal["quick", "deep"]
    consentAccepted: bool = False


# ===== 工具函数 =====
IMAGE_TEMP_ROOT = Path(__file__).resolve().parent / "data"


# ==========================================
# 用户相关接口
# ==========================================

@app.get("/api/registrationCapabilities")
def registration_capabilities():
    return {"code": 0, "roles": ["patient", "doctor"], "doctorRequiresApproval": True, "profileSetupRequired": True}


@app.post("/api/register")
def register(data: RegistrationRequest):
    """患者可主动注册，医生权限需管理员核验后开通。"""
    user_name = data.userName.strip()
    contact = data.userContact.strip().lower()
    if len(user_name) < 2:
        return {"code": 1, "msg": "用户名至少需要两个字符"}
    if not data.consentAccepted:
        return {"code": 1, "msg": "请阅读并同意注册须知"}
    if not data.userPassword.strip():
        return {"code": 1, "msg": "密码不能只有空白字符"}
    if contact and not re.fullmatch(r"(?:[^\s@]+@[^\s@]+\.[^\s@]+|\+?[0-9]{6,20})", contact):
        return {"code": 1, "msg": "请输入有效的邮箱或联系电话"}

    user_id = "user-" + uuid.uuid4().hex
    password = hash_password(data.userPassword)
    assigned_role = "doctor_pending" if data.role == "doctor" else "patient"
    try:
        with closing(get_db()) as conn, conn:
            conn.execute('''
                INSERT INTO users (user_id, user_name, password, user_type, role, user_sex,
                                   user_contact, user_avatar, department, created_at)
                VALUES (?, ?, ?, ?, ?, '', ?, '/images/null_avatar.jpg', ?, ?)
            ''', (user_id, user_name, password, data.role, assigned_role, contact, data.department.strip(), int(datetime.now().timestamp())))
    except sqlite3.IntegrityError as exc:
        msg = "该联系方式已被使用" if "duplicate_contact" in str(exc) else "用户名已存在"
        return {"code": 1, "msg": msg}
    return {"code": 0, "msg": "注册成功", "userId": user_id, "username": user_name, "role": assigned_role}

@app.post("/api/loginVerification")
def login_verification(data: dict):
    """用户登录"""
    if "userLoginKey" in data and isinstance(data["userLoginKey"], dict):
        actual_data = data["userLoginKey"]
    else:
        actual_data = data
    
    account = actual_data.get("userLoginKey") or actual_data.get("username", "")
    password = actual_data.get("password") or actual_data.get("userPassword", "")
    
    if not isinstance(account, str) or not isinstance(password, str) or not account.strip() or not password:
        return {"code": 1, "msg": "用户名和密码不能为空"}
    account = account.strip()
    mode = actual_data.get("userLoginKeyType", actual_data.get("userLoginKeyTypeNumber"))
    with closing(get_db()) as conn, conn:
        if mode in (1, "1", "contact"):
            rows = conn.execute(
                "SELECT * FROM users WHERE trim(user_contact) = ? COLLATE NOCASE LIMIT 2",
                (account,),
            ).fetchall()
            if len(rows) > 1:
                return {"code": 1, "msg": "该联系方式关联多个历史账号，请使用用户名登录"}
            user = rows[0] if rows else None
        else:
            user = conn.execute("SELECT * FROM users WHERE user_name = ?", (account,)).fetchone()
            if user is None:
                user = conn.execute("SELECT * FROM users WHERE user_id = ?", (account,)).fetchone()
        if not user or not verify_password(password, user["password"]):
            return {"code": 1, "msg": "账号或密码不正确"}
        if user["status"] != 0:
            return {"code": 1, "msg": "您的账户已被管理员封禁，请联系管理员"}
        if user["user_id"] == "admin1" and user["password"] == LEGACY_ADMIN_HASH:
            return {"code": 1, "msg": "旧版管理员须先由部署者配置新密码"}
        if len(user["password"]) == 32:
            conn.execute("UPDATE users SET password = ? WHERE user_id = ?", (hash_password(password), user["user_id"]))
        token = create_session(conn, user["user_id"])
        needs_profile = profile_needs_completion(conn, user["user_id"], user["role"])
    
    return {
        "code": 0,
        "msg": "登录成功",
        "data": {
            "accessToken": token,
            "userId": user["user_id"],
            "role": user["role"],
            "userRole": user["role"],
            "needsProfile": needs_profile,
            "username": user["user_name"]
        }
    }


@app.post("/api/getUserInfo")
async def get_user_info(data: dict, viewer=Depends(current_user)):
    """获取用户信息"""
    try:
        user_id = data.get("userId", "")
        if not user_id:
            return {"code": 1, "msg": "用户ID不能为空"}
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        user = cursor.fetchone()
        needs_profile = profile_needs_completion(conn, user_id, user['role']) if user and viewer['user_id'] == user_id else False
        private_view = viewer['user_id'] == user_id
        clinical = clinical_profile_for(conn, user_id, user['role']) if user and private_view else {}
        patient_fields = clinical if user and private_view and user['role'] == 'patient' else {}
        if user and not private_view and user['role'] == 'patient' and user['status'] == 0:
            patient_fields = profile_for(conn, user_id)
        if user and not private_view and user['role'] == 'doctor':
            doctor = clinical_profile_for(conn, user_id, user['role'])
            clinical = {key: doctor[key] for key in ('full_name','hospital','department','professional_title') if key in doctor}
        conn.close()
        
        if not user:
            return {"code": 1, "msg": "用户不存在"}
        
        def visible(column, flag):
            return user[column] if private_view or not user[flag] else None
        return {
            "code": 0,
            "userInfo": {
                "userId": user["user_id"],
                "userName": user["user_name"],
                "displayName": clinical.get('full_name') or user['user_name'],
                "clinicalProfile": clinical,
                "userType": 'doctor' if user['role'] == 'doctor_pending' else user['role'],
                "role": user["role"],
                "needsProfile": needs_profile,
                "userSex": patient_fields.get('sex') if patient_fields and (private_view or not user['user_sex_permission']) else visible("user_sex", "user_sex_permission"),
                "userSexPermission": user["user_sex_permission"],
                "userAge": patient_fields.get('age') if patient_fields and (private_view or not user['user_age_permission']) else visible("user_age", "user_age_permission"),
                "userAgePermission": user["user_age_permission"],
                "userFrom": visible("user_from", "user_from_permission"),
                "userFromPermission": user["user_from_permission"],
                "userContact": visible("user_contact", "user_contact_permission"),
                "userContactPermission": user["user_contact_permission"],
                "userDescription": user["user_description"],
                "userImportantInfo": visible("user_important_info", "user_important_info_permission"),
                "userImportantInfoPermission": user["user_important_info_permission"],
                "userRegisterTime": user["created_at"],
                "userAvatar": user["user_avatar"],
                "department": clinical.get('department') if user['role'] in ('doctor', 'doctor_pending') and clinical else user['department'] or ''
            }
        }
    except Exception as e:
        logging.error(f"❌ getUserInfo 报错: {str(e)}")
        return {"code": 1, "msg": f"服务器错误: {str(e)}"}


@app.post("/api/getUserAvatar")
async def get_user_avatar(data: dict, _viewer=Depends(current_user)):
    """获取用户头像"""
    user_id = data.get("userId", "")
    
    if not user_id:
        return {"code": 1, "msg": "用户不存在"}
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT user_avatar FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    conn.close()
    
    if not user:
        return {"code": 1, "msg": "用户不存在"}
    
    return {
        "code": 0,
        "userAvatar": user["user_avatar"]
    }


@app.post("/api/logout")
def logout(request: Request):
    token = bearer_token(request)
    if token:
        with closing(get_db()) as conn, conn:
            conn.execute("DELETE FROM user_sessions WHERE token_digest = ?", (token_digest(token),))
    return {"code": 0}


@app.post("/api/modifyUserInfo")
async def modify_user_info(data: dict, viewer=Depends(current_user)):
    """修改用户信息（非管理员需管理员审核）"""
    user_id = viewer["user_id"]

    if not user_id:
        return {"code": 1, "msg": "用户ID不能为空"}

    conn = get_db()
    cursor = conn.cursor()

    # 检查用户角色
    cursor.execute("SELECT role, status FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    if not user:
        conn.close()
        return {"code": 1, "msg": "用户不存在"}

    is_admin = (user["role"] == "admin")
    conn.close()

    # 提取要修改的字段数据
    fields = [
        "userName", "userSex", "userSexPermission", "userAge", "userAgePermission",
        "userFrom", "userFromPermission", "userContact", "userContactPermission",
        "userDescription", "userImportantInfo", "userImportantInfoPermission",
        "department"
    ]
    request_data = {}
    for key in fields:
        if key in data:
            request_data[key] = data[key]

    if not request_data:
        return {"code": 1, "msg": "没有要更新的字段"}

    # 管理员直接修改，非管理员提交审核
    if is_admin:
        conn = get_db()
        cursor = conn.cursor()

        field_map = {
            "userName": "user_name",
            "userSex": "user_sex",
            "userSexPermission": "user_sex_permission",
            "userAge": "user_age",
            "userAgePermission": "user_age_permission",
            "userFrom": "user_from",
            "userFromPermission": "user_from_permission",
            "userContact": "user_contact",
            "userContactPermission": "user_contact_permission",
            "userDescription": "user_description",
            "userImportantInfo": "user_important_info",
            "userImportantInfoPermission": "user_important_info_permission",
            "department": "department"
        }

        updates = []
        params = []
        for key, db_field in field_map.items():
            if key in data:
                updates.append(f"{db_field} = ?")
                params.append(data[key])

        params.append(user_id)
        cursor.execute(f"UPDATE users SET {', '.join(updates)} WHERE user_id = ?", params)
        conn.commit()
        conn.close()
        return {"code": 0, "msg": "修改成功"}
    else:
        # 非管理员提交修改请求到审核表
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO profile_change_requests (user_id, request_data, request_status, created_at)
            VALUES (?, ?, ?, ?)
        ''', (user_id, json.dumps(request_data, ensure_ascii=False), 'pending', int(datetime.now().timestamp())))
        conn.commit()
        conn.close()
        logging.info(f"📝 用户 {user_id} 提交了个人信息修改请求，等待管理员审核")
        return {"code": 0, "msg": "修改请求已提交，等待管理员审核"}


@app.post("/api/modifyUserAvatar")
async def modify_user_avatar(data: dict, viewer=Depends(current_user)):
    """修改用户头像"""
    user_id = viewer["user_id"]
    avatar = data.get("userAvatar", "")
    
    if not user_id:
        return {"code": 1, "msg": "用户ID不能为空"}
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET user_avatar = ? WHERE user_id = ?", (avatar, user_id))
    conn.commit()
    conn.close()
    
    return {"code": 0, "msg": "头像更新成功"}


@app.post("/api/modifyUserPassword")
def modify_user_password(data: dict, viewer=Depends(current_user)):
    """修改密码"""
    user_id = viewer["user_id"]
    old_password = data.get("userOldPassword", "")
    new_password = data.get("userNewPassword", "")
    
    if not user_id:
        return {"code": 1, "msg": "用户ID不能为空"}
    
    if not isinstance(new_password, str) or not 8 <= len(new_password) <= 128 or not new_password.strip():
        return {"code": 1, "msg": "新密码长度须为 8–128 个字符"}
    
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("SELECT password FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    
    if not user:
        conn.close()
        return {"code": 1, "msg": "用户不存在"}
    
    if not verify_password(old_password, user["password"]):
        conn.close()
        return {"code": 1, "msg": "原密码错误"}
    
    cursor.execute("UPDATE users SET password = ? WHERE user_id = ?", (hash_password(new_password), user_id))
    cursor.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

    logging.info(f"🔐 用户 {user_id} 修改了密码")
    return {"code": 0, "msg": "密码修改成功"}


# ==========================================
# 诊疗事项接口
# ==========================================

@app.post("/api/getImportantList")
async def get_important_list(data: dict, viewer=Depends(current_user)):
    """获取诊疗事项列表"""
    user_id = viewer["user_id"]
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM important_items WHERE user_id = ? ORDER BY priority DESC, created_at DESC",
        (user_id,)
    )
    items = cursor.fetchall()
    conn.close()

    result = []
    for item in items:
        result.append({
            "listItemId": item["item_id"],
            "listItemContent": item["content"],
            "listItemTimeMode": item["time_mode"],
            "listItemTimeWeek": item["time_week"],
            "listItemStartTime": item["start_time"],
            "listItemEndTime": item["end_time"],
            "listItemPriority": item["priority"],
            "listItemIsFinished": item["is_finished"],
            "createdAt": item["created_at"]
        })

    return {"code": 0, "importantList": result}


@app.post("/api/addImportantItem")
async def add_important_item(data: dict, viewer=Depends(current_user)):
    """添加诊疗事项"""
    user_id = viewer["user_id"]
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    list_item_content = data.get("listItemContent", "")
    list_item_time_mode = data.get("listItemTimeMode", 0)
    list_item_time_week = data.get("listItemTimeWeek", 0)
    list_item_start_time = data.get("listItemStartTime", 0)
    list_item_end_time = data.get("listItemEndTime", 0)
    list_item_priority = data.get("listItemPriority", 0)
    list_item_is_finished = data.get("listItemIsFinished", 0)

    if not list_item_content.strip():
        return {"code": 1, "msg": "事项内容不能为空"}

    item_id = f"ITEM-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    now = int(datetime.now().timestamp())

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO important_items (item_id, user_id, content, time_mode, time_week,
            start_time, end_time, priority, is_finished, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        item_id, user_id, list_item_content, list_item_time_mode, list_item_time_week,
        list_item_start_time, list_item_end_time, list_item_priority, list_item_is_finished, now
    ))
    conn.commit()
    conn.close()

    logging.info(f"✅ 诊疗事项已添加: {item_id} by {user_id}")
    return {"code": 0, "msg": "添加成功", "itemId": item_id}


@app.post("/api/deleteImportantItem")
async def delete_important_item(data: dict, viewer=Depends(current_user)):
    """删除诊疗事项"""
    user_id = viewer["user_id"]
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    list_item_id = data.get("listItemId", "")
    if not list_item_id:
        return {"code": 1, "msg": "事项ID不能为空"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM important_items WHERE item_id = ? AND user_id = ?",
        (list_item_id, user_id)
    )
    if not cursor.fetchone():
        conn.close()
        return {"code": 1, "msg": "事项不存在或无权删除"}

    cursor.execute("DELETE FROM important_items WHERE item_id = ?", (list_item_id,))
    conn.commit()
    conn.close()

    logging.info(f"🗑️ 诊疗事项已删除: {list_item_id}")
    return {"code": 0, "msg": "删除成功"}


@app.post("/api/finishImportantItem")
async def finish_important_item(data: dict, viewer=Depends(current_user)):
    """标记诊疗事项完成状态"""
    user_id = viewer["user_id"]
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    list_item_id = data.get("listItemId", "")
    list_item_is_finished = data.get("listItemIsFinished", 1)

    if not list_item_id:
        return {"code": 1, "msg": "事项ID不能为空"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM important_items WHERE item_id = ? AND user_id = ?",
        (list_item_id, user_id)
    )
    if not cursor.fetchone():
        conn.close()
        return {"code": 1, "msg": "事项不存在或无权修改"}

    cursor.execute(
        "UPDATE important_items SET is_finished = ? WHERE item_id = ?",
        (list_item_is_finished, list_item_id)
    )
    conn.commit()
    conn.close()

    status_text = "已完成" if list_item_is_finished == 1 else "未完成"
    logging.info(f"✅ 诊疗事项 {list_item_id} 已标记为{status_text}")
    return {"code": 0, "msg": f"事项已标记为{status_text}"}


# ==========================================
# 多模态诊断接口
# ==========================================

@app.post("/api/multimodalDiagnosisSubmitTask")
def multimodal_diagnosis_submit_task(task: DiagnosisTaskRequest, viewer=Depends(current_doctor)):
    """多模态诊断 - 完整工作流 + 保存报告"""
    started = perf_counter()
    task_id = f"RPT-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex}"
    
    input_text = " ".join(text.strip() for text in task.texts if text.strip())
    has_image = bool(task.imageBase64.strip())
    if not input_text and not has_image:
        return {"code": 1, "msg": "请填写主诉或上传胸片"}
    input_text = input_text or "未填写主诉"
    
    # 患者信息
    patient_name = task.patient_name or "待填写"
    patient_sex = task.patient_sex or "待填写"
    patient_age = task.patient_age or "待填写"
    patient_history = task.patient_history.strip()
    
    logging.info(f"🚀 [{task_id}] 开始诊断...")
    
    user_id = viewer["user_id"]
    
    conn = None
    try:
        assigned_patient = task.patientId.strip() or None
        request_id = task.requestId.strip() or None
        patient_profile = None
        with closing(get_db()) as lookup:
            if request_id:
                request_row = owned_request(lookup, request_id, user_id)
                if request_row["state"] != "submitted":
                    raise HTTPException(409, "该检查请求已处理或撤回")
                if assigned_patient and assigned_patient != request_row["patient_id"]:
                    raise HTTPException(409, "检查请求与患者编号不一致")
                assigned_patient = request_row["patient_id"]
            if assigned_patient:
                patient_profile = doctor_patient(lookup, user_id, assigned_patient)
                patient_name = patient_profile["full_name"]
                patient_sex = patient_profile["sex"] or patient_sex
                patient_age = patient_profile["age"] or patient_age
                patient_history = patient_profile["history"]

        doctor_name = "医生"
        doctor_hospital = "未填写"
        doctor_department = "未填写"
        doctor_phone = "未填写"
        
        # 从数据库获取医生信息
        with closing(get_db()) as doctor_db:
            user = doctor_db.execute(
                """SELECT COALESCE(p.full_name,u.user_name) AS user_name, COALESCE(p.hospital,u.user_from) AS user_from,
                   u.user_contact, COALESCE(p.department,u.department) AS department
                   FROM users u LEFT JOIN doctor_profiles p ON p.doctor_id=u.user_id WHERE u.user_id=?""",
                (user_id,),
            ).fetchone()
            if user:
                doctor_name = user["user_name"] or "医生"
                doctor_hospital = user["user_from"] or "未填写"
                doctor_phone = user["user_contact"] or "未填写"
                doctor_department = user["department"] or "未填写"
        
        image_type = "胸部X光片" if has_image else "未上传胸片"
        image_status = "analyzed" if has_image else "not_provided"
        resnet_score_num = None
        resnet_score = None
        heatmap_base64 = ""
        candidate_image = ""
        attention_image = ""
        candidate_boxes = []
        image_info = None
        image_preview = ""
        lesion_location = "未分析"
        image_findings = "未上传胸片，未进行影像分析"
        pneumonia_detected = None
        yolo_status = "not_provided"
        yolo_boxes_count = 0
        yolo_boxes = []
        model_versions = {}
        
        if has_image:
            IMAGE_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix="diagnosis-", dir=IMAGE_TEMP_ROOT) as directory:
                image_path, image_info, image_preview = prepare_screening_image(
                    task.imageBase64.strip(), directory, task.confirmedChestXray
                )
                try:
                    result = workflow.execute_workflow(image_path, input_text)
                    image_layer = result["image_ai_layer"]
                    reported_score = str(image_layer["resnet18_pneumonia_probability"])
                    resnet_score_num = float(reported_score[:-1] if reported_score.endswith("%") else reported_score)
                    if not 0 <= resnet_score_num <= 100:
                        raise ValueError("ResNet score must be in the range 0 to 100")
                except Exception:
                    logging.exception("影像分析失败 [%s]", task_id)
                    return {"code": 1, "msg": "影像分析失败，未生成报告", "image_status": "failed"}

            rule_report = result["rule_based_nlp_layer"]
            resnet_score = f"{resnet_score_num:g}%"
            heatmap_base64 = image_layer.get("heatmap_base64", "")
            attention_image = image_layer.get("attention_image", "")
            yolo_layer = result.get("yolo_layer", {})
            yolo_status = yolo_layer.get("status", "unavailable")
            yolo_boxes_count = yolo_layer.get("boxes_count", 0) if yolo_status == "completed" else 0
            yolo_boxes = yolo_layer.get("boxes", []) if yolo_status == "completed" else []
            candidate_boxes = yolo_layer.get("candidate_boxes", []) if yolo_status == "completed" else []
            candidate_image = yolo_layer.get("candidate_image", "") if candidate_boxes else ""
            model_versions = result.get("metadata", {}).get("model_versions", {})
            image_type = "胸部X光片（DICOM 转换）" if image_info["format"] == "DICOM" else "胸部X光片（医师核对）"
            pneumonia_detected = resnet_score_num >= 50.0 or yolo_boxes_count > 0
            if pneumonia_detected:
                image_findings = "模型分数或定位结果达到当前筛查规则，需人工复核"
            else:
                image_findings = "当前筛查规则未提示肺炎特征，不能据此排除肺炎"
            if yolo_status != "completed":
                lesion_location = "定位模型未提供结果"
            elif yolo_boxes_count:
                lesion_location = f"定位模型标出 {yolo_boxes_count} 个待复核区域"
            else:
                lesion_location = "定位模型未标出可疑区域"
            if candidate_boxes:
                lesion_location += f"；另有 {len(candidate_boxes)} 个低置信候选区域"
        else:
            rule_report = rule_analyzer.analyze_symptoms(input_text)

        vitals = rule_report.get("extracted_vitals", {})
        symptoms = vitals.get("detected_symptoms", [])
        extracted_symptoms_str = ", ".join(symptoms)
        suggested_disease = ""
        summary_parts = []
        if image_info:
            summary_parts.append(f"影像模型分数 {resnet_score_num:g}%，{lesion_location}")
        if symptoms:
            summary_parts.append(f"主诉匹配词：{'、'.join(symptoms)}")
        elif has_image:
            summary_parts.append("主诉未匹配到肯定症状词")
        else:
            summary_parts.append("主诉未匹配到肯定症状词；未上传胸片")
        final_diagnosis = "；".join(summary_parts) + "。待人工复核。"
        severity = "UNKNOWN"
        reasoning = "此草稿记录本地影像模型与文本规则的输出，尚未完成临床复核。"
        triage_advice = "请核对胸片、主诉和模型提示，再决定是否关联病历。"

        evidence = [
            {"id": "I1", "kind": "image", "title": "ResNet18 · 整图模型分数",
             "value": resnet_score or "未分析", "detail": "模型分数，不能用作临床风险概率。"},
            {"id": "I2", "kind": "image", "title": "YOLO · 定位结果",
             "value": lesion_location, "detail": "标注表示待复核区域；没有框也不能排除异常。"},
        ]
        if image_info:
            quality = image_info["quality"]
            evidence.append({"id": "IQ", "kind": "image", "title": "技术质量检查",
                             "value": "；".join(quality["warnings"]) or "未发现明显技术异常",
                             "detail": "启发式检查，影像类型和临床可判读性仍须医师复核。"})
            for index, box in enumerate(yolo_boxes[:20], start=3):
                evidence.append({"id": f"I{index}", "kind": "image", "title": "定位模型区域",
                                 "value": f"坐标 [{box['x1']}, {box['y1']}, {box['x2']}, {box['y2']}]",
                                 "detail": f"检测模型置信分数 {box['confidence']:.3f}，单位为原始解码像素。"})
            for index, box in enumerate(candidate_boxes[:10], start=1):
                evidence.append({"id": f"C{index}", "kind": "image", "title": "YOLO 低置信候选",
                                 "value": f"置信分数 {box['confidence']:.3f}",
                                 "detail": f"候选坐标 [{box['x1']}, {box['y1']}, {box['x2']}, {box['y2']}]；低于当前正式筛查阈值，需医师核对。"})
            if attention_image:
                evidence.append({"id": "IA", "kind": "image", "title": "ResNet18 分类关注图",
                                 "value": "可查看 Grad-CAM 关注区域",
                                 "detail": "展示影响分类分数的区域，不提供病变边界或精确定位。"})
        mentions = vitals.get("symptom_mentions", [])
        if not mentions:
            evidence.append({"id": "T0", "kind": "text", "title": "主诉规则",
                             "value": "未提取到匹配词", "detail": "不代表患者没有症状。"})
        for index, mention in enumerate(mentions[:40], start=1):
            status = "疑似否认" if mention["status"] == "negated" else "主诉中提到"
            evidence.append({"id": f"T{index}", "kind": "text", "title": mention["term"],
                             "value": status, "detail": "由关键词规则提取，请复核原文。",
                             "span": [mention["start"], mention["end"]]})
        for evidence_id, title, value in (
            ("V1", "体温记录", vitals.get("body_temperature")),
            ("V2", "持续时间", vitals.get("duration")),
        ):
            if value and value not in ("未知", "未提及"):
                evidence.append({"id": evidence_id, "kind": "text", "title": title, "value": value,
                                 "detail": "由主诉规则提取，需与测量或临床记录核对。"})
        warnings = []
        if has_image and yolo_status == "completed" and (resnet_score_num >= 50) != bool(yolo_boxes_count):
            warnings.append(model_disagreement_notice(resnet_score_num, lesion_location))
        if has_image and yolo_status != "completed":
            warnings.append("定位模型未提供有效结果。")
        if image_info and image_info["quality"]["warnings"]:
            warnings.extend(image_info["quality"]["warnings"])
        warning = " ".join(warnings)

        severity_map = {"HIGH": "高", "MEDIUM": "中", "LOW": "低", "UNKNOWN": "未评估"}
        if severity not in severity_map:
            severity = "UNKNOWN"
        severity_display = severity_map[severity]

        # 这里只展示规则的相对匹配分数，无匹配时没有可绘制的数据。
        disease_scores = rule_report.get("disease_matching_scores", {})
        positive_scores = {name: score for name, score in disease_scores.items() if score > 0}
        max_score = max(positive_scores.values(), default=1)
        chart_data = [
            {"value": round(score / max_score, 2), "name": name[:12]}
            for name, score in positive_scores.items()
        ]
        
        # 解析建议列表
        advice_list = []
        if isinstance(triage_advice, str):
            advice_list = [a.strip() for a in triage_advice.split("\n") if a.strip()]
        elif isinstance(triage_advice, dict):
            # 处理字典类型的建议
            for key, value in triage_advice.items():
                if isinstance(value, list):
                    for item in value:
                        advice_list.append(f"• {item}")
                else:
                    advice_list.append(f"• {key}: {value}")
        else:
            advice_list = ["建议进一步检查"]

        if not advice_list:
            advice_list = ["建议进一步检查"]
        
        # 保存诊断报告到数据库
        conn = get_db()
        cursor = conn.cursor()
        created_at = int(datetime.now().timestamp())
        cursor.execute('''
            INSERT INTO diagnosis_reports (
                report_id, user_id, patient_name, patient_sex, patient_age, doctor_name,
                image_type, resnet_score, lesion_location, image_findings,
                symptoms_text, extracted_symptoms, initial_diagnosis,
                final_diagnosis, severity, reasoning, advice,
                heatmap_image, chart_data, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            task_id,
            user_id,
            patient_name,
            patient_sex,
            patient_age,
            doctor_name,
            image_type,
            resnet_score_num,
            lesion_location,
            image_findings,
            input_text,
            extracted_symptoms_str,
            suggested_disease,
            final_diagnosis,
            severity,
            reasoning,
            json.dumps(advice_list, ensure_ascii=False),  # ← 改成存 advice_list
            heatmap_base64,
            json.dumps(chart_data, ensure_ascii=False, default=str),
            created_at
        ))

        # 上传信息只有患者姓名，没有用于合并就诊记录的稳定患者 ID。
        content_lines = [
            f"# 智能辅助诊断病历",
            f"",
            f"## 患者基本信息",
            f"- 姓名：{patient_name}",
            f"- 性别：{patient_sex}",
            f"- 年龄：{patient_age}",
            f"",
            f"## 主诉",
            f"{input_text}",
            f"",
            f"## 检测到症状",
            f"{extracted_symptoms_str or '未匹配到肯定症状词'}",
            f"",
            f"## 影像分析",
            f"- 影像类型：{image_type}",
            f"- ResNet18 肺炎模型分数：{resnet_score if resnet_score is not None else '未分析'}",
            f"- 病灶定位：{lesion_location}",
            f"- 影像发现：{image_findings}",
            f"",
            f"## 诊断结论",
            f"- 初步诊断：{suggested_disease or '待确认'}",
            f"- 本地证据摘要：**{final_diagnosis}**",
            f"- 风险等级：**{severity_display}**",
            f"",
            f"## 诊断依据",
            f"{reasoning}",
            f"",
            f"## 处理建议",
        ]
        for adv in advice_list:
            content_lines.append(f"- {adv}")
        content_lines.append(f"")
        content_lines.append(f"---")
        content_lines.append(f"*本报告由 AI 智能辅诊系统自动生成，仅供参考，请以临床医生诊断为准。*")
        content_lines.append(f"*报告编号：{task_id} | 生成时间：{report_datetime(created_at)}*")
        medrec_content = "\n".join(content_lines)
        doctor_profile = {
            "doctor_hospital": doctor_hospital,
            "doctor_department": doctor_department,
            "doctor_phone": doctor_phone,
        }
        analysis = {
            "evidence": evidence, "evidence_warning": warning,
            "elapsed_ms": round((perf_counter() - started) * 1000),
            "assigned_patient_id": assigned_patient, "request_id": request_id,
            "vitals": vitals, "yolo_boxes": yolo_boxes, "model_versions": model_versions,
            "yolo_status": yolo_status,
            "candidate_boxes": candidate_boxes, "candidate_image": candidate_image, "attention_image": attention_image,
            "patient_profile": patient_profile,
            "patient_history": patient_history,
        }
        cursor.execute("UPDATE diagnosis_reports SET draft_content = ?, analysis_details = ? WHERE report_id = ?",
                       (medrec_content, json.dumps({
                           **analysis, "doctor_profile": doctor_profile,
                           "image_info": image_info, "image_preview": image_preview,
                       }, ensure_ascii=False), task_id))
        if request_id:
            updated = conn.execute("""UPDATE screening_requests SET state='draft',report_id=?,image_payload='',updated_at=?
                WHERE request_id=? AND doctor_id=? AND state='submitted'""", (task_id, created_at, request_id, user_id))
            if not updated.rowcount:
                raise HTTPException(409, "检查请求状态已改变，请重新打开")
        cloud_authorized = allow_cloud(conn, task_id, assigned_patient)
        audit(conn, user_id, "screening_draft_created", task_id)

        conn.commit()

        logging.info("筛查报告草稿已保存 [%s]", task_id)
        
        return {
            "code": 0,
            "msg": "诊断完成",
            "taskId": task_id,
            "data": {
                "conclusion": final_diagnosis,
                "severity": severity,
                "severity_display": severity_display,
                "reasoning": reasoning,
                "advice": triage_advice,
                "symptoms": symptoms,
                "resnet_score": resnet_score,
                "heatmap_image": heatmap_base64,
                "pneumonia_detected": pneumonia_detected,
                "image_status": image_status,
                "yolo_status": yolo_status,
                **analysis,
                "cloud_available": bool(llm_brain.api_key and cloud_authorized),
                "cloud_configured": bool(llm_brain.api_key),
                "cloud_authorized": cloud_authorized,
                "detail": [
                    {"label": "检测到症状", "value": extracted_symptoms_str or "无"},
                    {"label": "风险等级", "value": severity_display},
                    {"label": "诊断结论", "value": final_diagnosis},
                    {"label": "处理建议", "value": triage_advice}
                ],
                "chart_data": chart_data,
                "report_data": {
                    "report_id": task_id,
                    "patient_name": patient_name,
                    "patient_sex": patient_sex,
                    "patient_age": patient_age,
                    "patient_history": patient_history,
                    "doctor_name": doctor_name,
                    **doctor_profile,
                    "created_at": report_datetime(created_at),
                    "image_type": image_type,
                    "resnet_score": resnet_score,
                    "lesion_location": lesion_location,
                    "image_findings": image_findings,
                    "symptoms_text": input_text,
                    "extracted_symptoms": extracted_symptoms_str,
                    "initial_diagnosis": suggested_disease,
                    "final_diagnosis": final_diagnosis,
                    "severity": severity,
                    "severity_display": severity_display,
                    "reasoning": reasoning,
                    "advice_list": advice_list,
                    "image_info": image_info,
                    "model_versions": model_versions,
                    "assigned_patient_id": assigned_patient,
                    "image_preview": image_preview,
                    "candidate_image": candidate_image,
                    "attention_image": attention_image,
                    "candidate_boxes": candidate_boxes,
                    "heatmap_image": heatmap_base64
                }
            }
        }
        
    except ImageValidationError as exc:
        return {"code": 1, "msg": str(exc), "taskId": task_id, "image_status": "invalid", "data": None}
    except HTTPException:
        raise
    except Exception:
        logging.exception("生成筛查报告失败 [%s]", task_id)
        return {
            "code": 1,
            "msg": "未能生成筛查报告，请重试或联系管理员",
            "taskId": task_id,
            "data": None
        }
    finally:
        if conn is not None:
            conn.close()


class ReportHistoryRequest(BaseModel):
    query: str = Field(default="", max_length=100)
    state: Literal["all", "pending", "linked"] = "all"
    page: int = Field(default=1, ge=1, le=100000)
    limit: int = Field(default=20, ge=1, le=100)


REPORT_RECORD_JOIN = """
    LEFT JOIN medical_records AS m
        ON m.medrec_id = 'MR-' || r.report_id AND m.doctor_id = r.user_id
"""


def report_datetime(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S") if timestamp else ""


def model_disagreement_notice(score, location):
    return (f"两种模型提示不同。ResNet18 整图分数为 {score:g}%（当前筛查参考线为 50%），"
            f"YOLO {location.removeprefix('定位模型')}。整图分类与局部定位的任务不同，"
            "请医生结合原片和主诉分别核对，低分或没有定位框均不能排除异常。")


def load_diagnosis_report(report_id, doctor_id):
    if not isinstance(report_id, str) or not report_id:
        raise HTTPException(422, "请选择报告")
    with closing(get_db()) as conn:
        report = conn.execute(f"""
            SELECT r.*, m.medrec_id, m.patient_id, m.created_at AS linked_at
            FROM diagnosis_reports AS r {REPORT_RECORD_JOIN}
            WHERE r.report_id = ? AND r.user_id = ?
        """, (report_id, doctor_id)).fetchone()
        if not report:
            raise HTTPException(404, "报告不存在")
        reviews = {
            row["mode"]: {**json.loads(row["result_json"]), "cached": True}
            for row in conn.execute(
                "SELECT mode, result_json FROM diagnosis_reviews WHERE report_id = ?", (report_id,)
            )
        }
        jobs = {
            row["mode"]: review_job_state(row)
            for row in conn.execute(
                "SELECT * FROM diagnosis_review_jobs WHERE report_id = ? AND status != 'completed'", (report_id,)
            )
        }
        publication = latest_publication(conn, report_id)
        analysis = json.loads(report["analysis_details"] or "{}")
        cloud_authorized = allow_cloud(conn, report_id, analysis.get("assigned_patient_id"))

    try:
        advice = json.loads(report["advice"] or "[]")
    except ValueError:
        advice = report["advice"]
    advice_list = advice if isinstance(advice, list) else [str(advice)] if advice else []
    fields = (
        "report_id", "patient_name", "patient_sex", "patient_age", "doctor_name", "image_type",
        "lesion_location", "image_findings", "symptoms_text", "extracted_symptoms",
        "initial_diagnosis", "final_diagnosis", "severity", "reasoning", "heatmap_image",
    )
    score = report["resnet_score"]
    warning = analysis.get("evidence_warning", "")
    old_warning = "整图分类和定位模型提示不一致，请分别复核两种证据。"
    if score is not None and old_warning in warning:
        warning = warning.replace(old_warning, model_disagreement_notice(score, report["lesion_location"] or "定位结果未记录"))
    return {
        "report_data": {
            **{field: report[field] or "" for field in fields},
            **analysis.get("doctor_profile", {}),
            "created_at": report_datetime(report["created_at"]),
            "resnet_score": f"{score:.2f}%" if score is not None else None,
            "severity_display": {"HIGH": "高", "MEDIUM": "中", "LOW": "低"}.get(report["severity"], "未评估"),
            "advice_list": advice_list,
            "image_info": analysis.get("image_info"),
            "image_preview": analysis.get("image_preview", ""),
            "candidate_image": analysis.get("candidate_image", ""),
            "attention_image": analysis.get("attention_image", ""),
            "candidate_boxes": analysis.get("candidate_boxes", []),
            "model_versions": analysis.get("model_versions", {}),
            "assigned_patient_id": analysis.get("assigned_patient_id"),
            "patient_history": analysis.get("patient_history", (analysis.get("patient_profile") or {}).get("history", "")),
        },
        "evidence": analysis.get("evidence", []),
        "evidence_warning": warning,
        "elapsed_ms": analysis.get("elapsed_ms"),
        "review_available": bool(report["analysis_details"]),
        "can_associate": bool(report["draft_content"]),
        "linked_record": {
            "medrec_id": report["medrec_id"],
            "patient_id": report["patient_id"],
            "created_at": report_datetime(report["linked_at"]),
        } if report["medrec_id"] else None,
        "reviews": reviews,
        "review_jobs": jobs,
        "assigned_patient_id": analysis.get("assigned_patient_id"),
        "cloud_authorized": cloud_authorized,
        "publication": publication_metadata(publication) if publication else None,
    }


@app.post("/api/getDiagnosisReports")
def get_diagnosis_reports(task: ReportHistoryRequest, viewer=Depends(current_doctor)):
    query = task.query.strip()
    conditions = ["r.user_id = ?"]
    values = [viewer["user_id"]]
    if query:
        conditions.append("(instr(lower(r.report_id), lower(?)) > 0 OR instr(lower(r.patient_name), lower(?)) > 0)")
        values.extend([query, query])
    if task.state == "pending":
        conditions.append("m.medrec_id IS NULL AND r.draft_content IS NOT NULL")
    elif task.state == "linked":
        conditions.append("m.medrec_id IS NOT NULL")
    scope = f"FROM diagnosis_reports AS r {REPORT_RECORD_JOIN} WHERE " + " AND ".join(conditions)
    with closing(get_db()) as conn:
        total = conn.execute(f"SELECT COUNT(*) {scope}", values).fetchone()[0]
        rows = conn.execute(f"""
            SELECT r.report_id, r.patient_name, r.final_diagnosis, r.severity, r.created_at,
                   m.medrec_id, r.draft_content IS NOT NULL AS has_draft
            {scope}
            ORDER BY r.created_at DESC, r.report_id DESC LIMIT ? OFFSET ?
        """, (*values, task.limit, (task.page - 1) * task.limit)).fetchall()
    return {"code": 0, "data": [
        {
            **dict(row),
            "created_at": report_datetime(row["created_at"]),
            "state": "linked" if row["medrec_id"] else "pending" if row["has_draft"] else "archive",
        }
        for row in rows
    ], "total": total}


@app.post("/api/getDiagnosisReportEvidence")
def get_diagnosis_report_evidence(data: dict, viewer=Depends(current_doctor)):
    report_id = data.get("reportId", "")
    snapshot = load_diagnosis_report(report_id, viewer["user_id"])
    return {"code": 0, "data": {
        **snapshot,
        "reportId": report_id,
        "heatmap_image": snapshot["report_data"]["heatmap_image"],
        "symptoms_text": snapshot["report_data"]["symptoms_text"],
        "cloud_available": bool(llm_brain.api_key and snapshot["review_available"] and snapshot["cloud_authorized"]),
        "cloud_configured": bool(llm_brain.api_key),
        "review": snapshot["reviews"].get("deep") or snapshot["reviews"].get("quick"),
    }}


def execute_evidence_review(report_id, mode, attempt, evidence):
    try:
        with closing(get_db()) as conn:
            report = conn.execute("SELECT analysis_details FROM diagnosis_reports WHERE report_id=?", (report_id,)).fetchone()
            if not report or not allow_cloud(conn, report_id, json.loads(report["analysis_details"]).get("assigned_patient_id")):
                result = {"status": "unavailable", "results": [], "elapsed_ms": 0, "calls": 0}
                finish_review(report_id, mode, attempt, result)
                return {**result, "cached": False}
        result = llm_brain.review_evidence(
            evidence, mode, progress=lambda stage: update_job_stage(report_id, mode, attempt, stage),
        )
    except Exception:
        logging.exception("辅助复核任务执行失败 [%s]", report_id)
        result = {"status": "unavailable", "results": [], "elapsed_ms": 0, "calls": 0}
    finish_review(report_id, mode, attempt, result)
    return {**result, "cached": False}


def begin_evidence_review(task, viewer):
    if not task.consentAccepted:
        raise HTTPException(422, "请确认允许发送本地结构化证据")
    snapshot = load_diagnosis_report(task.reportId, viewer["user_id"])
    if not snapshot["cloud_authorized"]:
        raise HTTPException(403, "患者尚未授权本次云端处理或已撤回")
    return claim_review(task.reportId, task.mode, viewer["user_id"])


@app.post("/api/reviewDiagnosisReport")
def review_diagnosis_report(task: EvidenceReviewRequest, viewer=Depends(current_doctor)):
    state, job = begin_evidence_review(task, viewer)
    if job:
        result = execute_evidence_review(*job)
    elif state["status"] == "completed":
        result = state["result"]
    else:
        raise HTTPException(409, "该报告正在复核")
    return {"code": 0, "data": result}


@app.post("/api/diagnosisReviewJobs", status_code=202)
def queue_diagnosis_review(task: EvidenceReviewRequest, background: BackgroundTasks, viewer=Depends(current_doctor)):
    state, job = begin_evidence_review(task, viewer)
    if job:
        background.add_task(execute_evidence_review, *job)
    return {"code": 0, "data": state}


def owned_review_job(report_id: str, mode: Literal["quick", "deep"], viewer=Depends(current_doctor)):
    return get_review_job(report_id, mode, viewer["user_id"]), viewer["user_id"]


@app.get("/api/diagnosisReviewJobs/{report_id}/{mode}/events", response_class=EventSourceResponse)
async def stream_diagnosis_review(
    report_id: str, mode: Literal["quick", "deep"], job=Depends(owned_review_job)
) -> AsyncIterable[dict]:
    current, doctor_id = job
    previous = None
    while True:
        if current != previous:
            yield current
            previous = current
        if current["status"] != "running":
            return
        await sleep(0.6)
        current = await run_in_threadpool(get_review_job, report_id, mode, doctor_id)


@app.post("/api/associateDiagnosisReport")
def associate_diagnosis_report(data: dict, viewer=Depends(current_doctor)):
    report_id = data.get("reportId")
    doctor_id = viewer["user_id"]
    snapshot = load_diagnosis_report(report_id, doctor_id)
    if not snapshot["can_associate"]:
        raise HTTPException(409, "存档报告不能发布")
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        return publish_report(conn, snapshot, data, doctor_id)


@app.post("/api/searchKnownPatients")
def search_known_patients(data: dict, viewer=Depends(current_doctor)):
    query = data.get("query", "")
    if not isinstance(query, str) or len(query.strip()) > 100:
        return {"code": 0, "data": []}
    query = query.strip()
    with closing(get_db()) as conn:
        patients = conn.execute("""
            SELECT p.user_id AS patient_id, p.user_name AS username, COALESCE(f.full_name, p.user_name) AS patient_name
            FROM users p LEFT JOIN patient_profiles f ON f.patient_id=p.user_id
            WHERE p.role='patient' AND p.status=0
              AND (EXISTS (SELECT 1 FROM medical_records m WHERE m.doctor_id=? AND m.patient_id=p.user_id)
                   OR EXISTS (SELECT 1 FROM screening_requests r WHERE r.doctor_id=? AND r.patient_id=p.user_id AND r.state<>'cancelled')
                   OR EXISTS (SELECT 1 FROM patient_links l WHERE l.doctor_id=? AND l.patient_id=p.user_id AND l.state='approved'))
              AND (?='' OR instr(lower(COALESCE(f.full_name,p.user_name)), lower(?))>0 OR instr(lower(p.user_id), lower(?))>0 OR instr(lower(p.user_name), lower(?))>0)
            ORDER BY patient_name LIMIT 30
        """, (viewer["user_id"], viewer["user_id"], viewer["user_id"], query, query, query, query)).fetchall()
        result = [dict(patient) | profile_for(conn, patient["patient_id"]) for patient in patients]
    return {"code": 0, "data": result}


@app.post("/api/multimodalDiagnosisGetStatus", deprecated=True)
async def multimodal_diagnosis_get_status(data: dict):
    """当前诊断接口同步返回报告，没有独立的状态查询。"""
    return {
        "code": 1,
        "msg": "请使用提交诊断接口直接返回的结果",
        "taskStatus": None,
        "taskResult": None,
    }


# ==========================================
# LLM 大模型推理接口（异步任务模式）
# ==========================================

@app.post("/api/llmInferenceSubmitTask", deprecated=True)
async def llm_inference_submit_task(data: dict, _viewer=Depends(current_doctor)):
    """旧通用会诊已迁移至患者授权的证据复核工作台。"""
    raise HTTPException(410, "通用会诊接口已停用，请使用筛查报告的授权云端复核")


@app.post("/api/llmInferenceGetStatus", deprecated=True)
async def llm_inference_get_status(data: dict, _viewer=Depends(current_doctor)):
    """旧通用会诊状态已停用。"""
    raise HTTPException(410, "通用会诊接口已停用")


# ==========================================
# AI 辅助诊断 & 药物推荐接口
# ==========================================

@app.post("/api/aiDiagnosis", deprecated=True)
async def ai_diagnosis(data: dict, _viewer=Depends(current_doctor)):
    raise HTTPException(410, "请通过筛查报告的结构化证据复核功能提交云端请求")


@app.post("/api/drugRecommendation", deprecated=True)
async def drug_recommendation(data: dict, _viewer=Depends(current_doctor)):
    raise HTTPException(410, "用药建议由医师复核后填写并发布")


# ==========================================
# 工具接口
# ==========================================

@app.post("/api/getCurrentTime")
async def get_current_time():
    """获取当前时间"""
    now_ts = int(datetime.now().timestamp())
    return {
        "code": 0,
        "currentTime": now_ts,
        "timestamp": now_ts,
        "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


@app.post("/api/sendEmail")
async def send_email(data: dict, viewer=Depends(current_user)):
    """发送邮件（医患互联）"""
    user_id = viewer["user_id"]
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    content = data.get("content", "")
    receiver = data.get("receiver", "")
    subject = data.get("subject", "诊疗事项通知")

    if not receiver.strip():
        return {"code": 1, "msg": "收件人邮箱不能为空"}
    if not content.strip():
        return {"code": 1, "msg": "邮件内容不能为空"}

    # 加载邮件配置
    import json as json_module
    config_path = os.path.join(os.path.dirname(__file__), "..", "config", "email_config.json")
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            email_config = json_module.load(f)
    except Exception:
        return {"code": 1, "msg": "邮件配置加载失败，请联系管理员检查 config/email_config.json"}

    smtp_host = email_config.get("smtp_host", "")
    smtp_port = email_config.get("smtp_port", 587)
    smtp_user = email_config.get("smtp_user", "")
    smtp_password = email_config.get("smtp_password", "")
    smtp_use_tls = email_config.get("smtp_use_tls", True)
    sender_name = email_config.get("sender_name", "智能医疗辅助诊断系统")

    if not smtp_host or not smtp_user or not smtp_password:
        return {"code": 1, "msg": "邮件服务器未配置，请联系管理员配置 SMTP 信息"}

    # 获取发件人姓名（医生姓名）
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT user_name FROM users WHERE user_id = ?", (user_id,))
        user = cursor.fetchone()
        conn.close()
        if user:
            sender_name = f"{user['user_name']}（通过{sender_name}）"
    except Exception:
        pass

    # 构建邮件
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    import smtplib

    msg = MIMEMultipart("alternative")
    msg["From"] = f"{sender_name} <{smtp_user}>"
    msg["To"] = receiver
    msg["Subject"] = subject

    # 如果 content 已经是完整的 HTML（以 <html> 开头），直接使用；否则包装为 HTML
    if content.strip().lower().startswith("<html"):
        html_content = content
    else:
        html_content = f"""<html>
<head><meta charset="utf-8"></head>
<body style="font-family: 'Microsoft YaHei', sans-serif; padding: 20px;">
{content}
</body>
</html>"""

    msg.attach(MIMEText(html_content, "html", "utf-8"))

    try:
        if smtp_use_tls:
            server = smtplib.SMTP(smtp_host, smtp_port, timeout=30)
            server.starttls()
        else:
            server = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30)

        server.login(smtp_user, smtp_password)
        server.sendmail(smtp_user, receiver, msg.as_string())
        server.quit()

        logging.info(f"📧 邮件已发送: {user_id} -> {receiver}, 主题: {subject}")
        return {"code": 0, "msg": "邮件发送成功"}
    except smtplib.SMTPAuthenticationError:
        logging.error("邮件发送失败: SMTP 认证失败")
        return {"code": 1, "msg": "邮件发送失败：SMTP 认证失败，请检查邮箱账号和授权码"}
    except smtplib.SMTPConnectError:
        logging.error(f"邮件发送失败: 无法连接 SMTP 服务器 {smtp_host}:{smtp_port}")
        return {"code": 1, "msg": f"邮件发送失败：无法连接邮件服务器 {smtp_host}:{smtp_port}"}
    except smtplib.SMTPException as e:
        logging.error(f"邮件发送失败: {str(e)}")
        return {"code": 1, "msg": f"邮件发送失败：{str(e)}"}
    except Exception as e:
        logging.error(f"邮件发送异常: {str(e)}")
        return {"code": 1, "msg": f"邮件发送异常：{str(e)}"}

@app.post("/api/exportReportPDF")
def export_report_pdf(data: dict, viewer=Depends(current_user)):
    report_id = data.get("reportId", "")
    version = data.get("version")
    if viewer["role"] not in ("doctor", "patient"):
        raise HTTPException(403, "无报告访问权限")
    with closing(get_db()) as conn:
        if version is not None:
            publication = conn.execute("SELECT * FROM diagnosis_publications WHERE report_id=? AND version=?", (report_id, version)).fetchone()
            if not publication:
                raise HTTPException(404, "报告版本不存在")
        else:
            publication = latest_publication(conn, report_id)
        if publication:
            owner = "patient_id" if viewer["role"] == "patient" else "doctor_id"
            if publication[owner] != viewer["user_id"]:
                raise HTTPException(404, "报告不存在")
            snapshot = publication_snapshot(publication)
            audit(conn, viewer["user_id"], "published_report_export", f"{report_id}:v{publication['version']}")
            conn.commit()
        elif viewer["role"] == "doctor":
            snapshot = load_diagnosis_report(report_id, viewer["user_id"])
        else:
            raise HTTPException(404, "尚无正式发布的报告")
    return Response(
        build_screening_pdf(snapshot, patient_only=viewer["role"] == "patient"),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'report_{report_id}.pdf', safe='')}",
            "Cache-Control": "no-store",
        },
    )


# ==========================================
# 病历管理接口
# ==========================================

@app.post("/api/getMedicalRecords")
async def get_medical_records(data: dict, viewer=Depends(current_user)):
    """获取当前用户的病历列表"""
    user_id = viewer["user_id"]
    if viewer["role"] not in ("doctor", "patient"):
        raise HTTPException(403, "无病历访问权限")
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    conn = get_db()
    cursor = conn.cursor()

    # 先查角色：医生看自己创建的，患者看自己的
    cursor.execute("SELECT role FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    if not user:
        conn.close()
        return {"code": 1, "msg": "用户不存在"}

    if user["role"] == "doctor":
        cursor.execute(
            "SELECT mr.*, "
            "COALESCE(pp.full_name, p.user_name, mr.patient_id) as patient_name, "
            "COALESCE(dp.full_name, d.user_name, mr.doctor_id) as doctor_name "
            "FROM medical_records mr "
            "LEFT JOIN users p ON mr.patient_id = p.user_id "
            "LEFT JOIN users d ON mr.doctor_id = d.user_id "
            "LEFT JOIN patient_profiles pp ON mr.patient_id=pp.patient_id "
            "LEFT JOIN doctor_profiles dp ON mr.doctor_id=dp.doctor_id "
            "WHERE mr.doctor_id = ? ORDER BY mr.updated_at DESC",
            (user_id,)
        )
    else:
        cursor.execute(
            "SELECT mr.*, "
            "COALESCE(pp.full_name, p.user_name, mr.patient_id) as patient_name, "
            "COALESCE(dp.full_name, d.user_name, mr.doctor_id) as doctor_name "
            "FROM medical_records mr "
            "LEFT JOIN users p ON mr.patient_id = p.user_id "
            "LEFT JOIN users d ON mr.doctor_id = d.user_id "
            "LEFT JOIN patient_profiles pp ON mr.patient_id=pp.patient_id "
            "LEFT JOIN doctor_profiles dp ON mr.doctor_id=dp.doctor_id "
            "WHERE mr.patient_id = ? AND (mr.medrec_id NOT LIKE 'MR-RPT-%' OR EXISTS "
            "(SELECT 1 FROM diagnosis_publications p WHERE 'MR-' || p.report_id=mr.medrec_id AND p.patient_id=mr.patient_id)) "
            "ORDER BY mr.updated_at DESC",
            (user_id,)
        )

    records = cursor.fetchall()
    conn.close()

    result = []
    for r in records:
        result.append({
            "medrecId": r["medrec_id"],
            "patientId": r["patient_id"],
            "patientName": r["patient_name"] or r["patient_id"],
            "doctorId": r["doctor_id"],
            "doctorName": r["doctor_name"] or r["doctor_id"],
            "medrecAbstract": r["medrec_abstract"],
            "medrecState": r["medrec_state"],
            "medrecCreateTime": r["created_at"],
            "medrecModifyTime": r["updated_at"]
        })

    return {"code": 0, "medicalRecords": result}


@app.post("/api/getMedicalRecord")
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
        "SELECT mr.*, "
        "COALESCE(pp.full_name, p.user_name, mr.patient_id) as patient_name, "
        "COALESCE(dp.full_name, d.user_name, mr.doctor_id) as doctor_name "
        "FROM medical_records mr "
        "LEFT JOIN users p ON mr.patient_id = p.user_id "
        "LEFT JOIN users d ON mr.doctor_id = d.user_id "
        "LEFT JOIN patient_profiles pp ON mr.patient_id=pp.patient_id "
        "LEFT JOIN doctor_profiles dp ON mr.doctor_id=dp.doctor_id "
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


@app.post("/api/createMedicalRecord")
async def create_medical_record(data: dict, viewer=Depends(current_doctor)):
    """创建病历（仅医师可用）"""
    user_id = viewer["user_id"]
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    patient_id = str(data.get("medrecPatientId", "")).strip()
    medrec_abstract = data.get("medrecAbstract", "")
    medrec_state = str(data.get("medrecState", "0"))
    medrec_content = data.get("medrecContent", "")

    if not patient_id:
        return {"code": 1, "msg": "患者ID不能为空"}

    import uuid
    medrec_id = f"MR-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    now = int(datetime.now().timestamp())

    conn = get_db()
    cursor = conn.cursor()
    try:
        doctor_patient(conn, user_id, patient_id)
    except HTTPException:
        conn.close()
        raise
    cursor.execute('''
        INSERT INTO medical_records (medrec_id, patient_id, doctor_id, medrec_abstract, medrec_state, medrec_content, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (medrec_id, patient_id, user_id, medrec_abstract, medrec_state, medrec_content, now, now))
    conn.commit()
    conn.close()

    logging.info(f"📋 医生 {user_id} 创建病历 {medrec_id} (患者: {patient_id})")
    return {"code": 0, "msg": "病历创建成功", "medrecId": medrec_id}


@app.post("/api/updateMedicalRecord")
async def update_medical_record(data: dict, viewer=Depends(current_doctor)):
    """更新病历"""
    user_id = viewer["user_id"]
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    medrec_id = data.get("medrecId", "")
    if not medrec_id:
        return {"code": 1, "msg": "病历ID不能为空"}

    conn = get_db()
    cursor = conn.cursor()
    if cursor.execute("SELECT 1 FROM diagnosis_publications WHERE ('MR-' || report_id)=? AND doctor_id=? LIMIT 1", (medrec_id, user_id)).fetchone():
        conn.close()
        raise HTTPException(409, "已发布报告需通过新的复核版本修改")
    medrec_abstract = data.get("medrecAbstract", "")
    medrec_state = str(data.get("medrecState", "0"))
    medrec_content = data.get("medrecContent", "")
    now = int(datetime.now().timestamp())

    cursor.execute('''
        UPDATE medical_records SET medrec_abstract = ?, medrec_state = ?, medrec_content = ?, updated_at = ?
        WHERE medrec_id = ? AND doctor_id = ?
    ''', (medrec_abstract, medrec_state, medrec_content, now, medrec_id, user_id))
    if not cursor.rowcount:
        conn.close()
        raise HTTPException(404, "未找到可修改的病历")
    conn.commit()
    conn.close()

    logging.info(f"📝 医生 {user_id} 更新了病历 {medrec_id}")
    return {"code": 0, "msg": "病历更新成功"}


@app.post("/api/deleteMedicalRecord")
async def delete_medical_record(data: dict, viewer=Depends(current_doctor)):
    """删除病历"""
    user_id = viewer["user_id"]
    if not user_id:
        return {"code": 1, "msg": "未登录"}

    medrec_id = data.get("medrecId", "")
    if not medrec_id:
        return {"code": 1, "msg": "病历ID不能为空"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM medical_records WHERE medrec_id = ?", (medrec_id,))
    record = cursor.fetchone()
    if not record:
        conn.close()
        return {"code": 1, "msg": "病历不存在"}

    # 管理员可以删除任何病历，医生只能删除自己创建的
    cursor.execute("SELECT role FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    if not user or (user["role"] != "admin" and record["doctor_id"] != user_id):
        conn.close()
        return {"code": 1, "msg": "无权限删除此病历"}
    if cursor.execute("SELECT 1 FROM diagnosis_publications WHERE ('MR-' || report_id)=? LIMIT 1", (medrec_id,)).fetchone():
        conn.close()
        raise HTTPException(409, "已发布病历须保留版本记录，不能直接删除")

    cursor.execute("DELETE FROM medical_records WHERE medrec_id = ?", (medrec_id,))
    conn.commit()
    conn.close()

    logging.info(f"🗑️ 用户 {user_id} 删除了病历 {medrec_id}")
    return {"code": 0, "msg": "病历已删除"}


# ==========================================
# 论坛相关接口
# ==========================================

@app.post("/api/addForum")
async def add_forum(data: dict, viewer=Depends(current_user)):
    """创建论坛"""
    forum_name = data.get("forumName", "")
    forum_type = data.get("forumType", 0)
    forum_permission = data.get("forumPermission", 0)
    user_id = viewer["user_id"]

    if not forum_name:
        return {"code": 1, "msg": "论坛名称不能为空"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO forums (forum_name, forum_type, forum_permission, forum_creator, forum_create_time, review_status)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (forum_name, forum_type, forum_permission, user_id, int(datetime.now().timestamp()), 'approved'))
    forum_id = cursor.lastrowid
    conn.commit()
    conn.close()

    logging.info(f"📢 用户 {user_id} 创建了论坛「{forum_name}」(ID: {forum_id})")
    return {"code": 0, "msg": "创建成功", "forumId": forum_id}


@app.post("/api/getForumList")
async def get_forum_list(data: dict):
    """获取论坛列表"""
    forum_type = data.get("forumType", 2)
    forum_permission = data.get("forumPermission", 3)

    conn = get_db()
    cursor = conn.cursor()
    query = "SELECT * FROM forums WHERE review_status = 'approved'"
    params = []

    if forum_type != 2:
        query += " AND forum_type = ?"
        params.append(forum_type)
    if forum_permission != 3:
        query += " AND forum_permission = ?"
        params.append(forum_permission)

    query += " ORDER BY forum_create_time DESC"
    cursor.execute(query, params)
    forums = cursor.fetchall()
    conn.close()

    result = []
    for f in forums:
        result.append({
            "forumId": f["forum_id"],
            "forumName": f["forum_name"],
            "forumType": f["forum_type"],
            "forumPermission": f["forum_permission"],
            "forumCreator": f["forum_creator"],
            "forumCreateTime": f["forum_create_time"]
        })

    return {"code": 0, "forumList": result}


@app.post("/api/modifyForumType")
async def modify_forum_type(data: dict, _admin=Depends(current_admin)):
    """修改论坛类型"""
    forum_id = data.get("forumId", 0)
    forum_type = data.get("forumType", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE forums SET forum_type = ? WHERE forum_id = ?", (forum_type, forum_id))
    conn.commit()
    conn.close()

    return {"code": 0, "msg": "修改成功"}


@app.post("/api/deleteForum")
async def delete_forum(data: dict, admin=Depends(current_admin)):
    """删除论坛（需要管理员权限）"""
    forum_id = data.get("forumId", 0)
    user_id = admin["user_id"]

    if not check_admin(user_id):
        return {"code": 1, "msg": "无管理员权限"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM forums WHERE forum_id = ?", (forum_id,))
    cursor.execute("DELETE FROM forum_posts WHERE forum_id = ?", (forum_id,))
    conn.commit()
    conn.close()

    return {"code": 0, "msg": "删除成功"}


@app.post("/api/getForumInfo")
async def get_forum_info(data: dict):
    """获取论坛信息"""
    forum_id = data.get("forumId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM forums WHERE forum_id = ?", (forum_id,))
    forum = cursor.fetchone()
    conn.close()

    if not forum:
        return {"code": 1, "msg": "论坛不存在"}

    return {
        "code": 0,
        "forumInfo": {
            "forumId": forum["forum_id"],
            "forumName": forum["forum_name"],
            "forumType": forum["forum_type"],
            "forumPermission": forum["forum_permission"],
            "forumCreator": forum["forum_creator"],
            "forumCreateTime": forum["forum_create_time"]
        }
    }


@app.post("/api/sendPost")
async def send_post(data: dict, viewer=Depends(current_user)):
    """发布帖子（非管理员需审核）"""
    forum_id = data.get("forumId", 0)
    post_content = data.get("postContent", "")
    post_images = data.get("postImagesBase64List", "")
    post_poster_id = viewer["user_id"]

    if not post_content.strip():
        return {"code": 1, "msg": "帖子内容不能为空"}

    # 检查用户角色，非管理员帖子需审核
    review_status = "approved"
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT role FROM users WHERE user_id = ?", (post_poster_id,))
    user = cursor.fetchone()
    if user and user["role"] != "admin":
        review_status = "pending"

    cursor.execute('''
        INSERT INTO forum_posts (forum_id, post_poster_id, post_content, post_images, post_create_time, review_status)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (forum_id, post_poster_id, post_content, post_images, int(datetime.now().timestamp()), review_status))
    post_id = cursor.lastrowid
    conn.commit()
    conn.close()

    status_text = "待审核" if review_status == "pending" else "已发布"
    logging.info(f"💬 用户 {post_poster_id} 在论坛 {forum_id} 发布了帖子 {post_id} ({status_text})")
    if review_status == "pending":
        return {"code": 0, "msg": "发布成功，等待管理员审核后显示", "postId": post_id}

    return {"code": 0, "msg": "发布成功", "postId": post_id}


@app.post("/api/getPostList")
async def get_post_list(data: dict):
    """获取帖子列表（仅显示已审核通过的）"""
    forum_id = data.get("forumId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT post_id FROM forum_posts WHERE forum_id = ? AND review_status = 'approved' ORDER BY post_create_time DESC",
        (forum_id,)
    )
    posts = cursor.fetchall()
    conn.close()

    return {"code": 0, "postList": [p["post_id"] for p in posts]}


@app.post("/api/getPostContent")
async def get_post_content(data: dict):
    """获取帖子内容"""
    post_id = data.get("postId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM forum_posts WHERE post_id = ?", (post_id,))
    post = cursor.fetchone()
    conn.close()

    if not post:
        return {"code": 1, "msg": "帖子不存在"}

    images = []
    if post["post_images"]:
        images = [img for img in post["post_images"].split("$^") if img]

    return {
        "code": 0,
        "postId": post["post_id"],
        "postPosterId": post["post_poster_id"],
        "postContent": {
            "content": post["post_content"],
            "images": images
        },
        "postPraiseNumber": post["post_praise_number"],
        "postCreateTime": post["post_create_time"]
    }


@app.post("/api/praisePost")
async def praise_post(data: dict):
    """点赞帖子"""
    post_id = data.get("postId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE forum_posts SET post_praise_number = post_praise_number + 1 WHERE post_id = ?", (post_id,))
    conn.commit()
    conn.close()

    return {"code": 0, "msg": "点赞成功"}


@app.post("/api/deletePost")
async def delete_post(data: dict, viewer=Depends(current_user)):
    """删除帖子"""
    post_id = data.get("postId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM forum_posts WHERE post_id = ? AND (post_poster_id = ? OR ? = 'admin')",
                   (post_id, viewer["user_id"], viewer["role"]))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()

    return {"code": 0, "msg": "删除成功"} if deleted else {"code": 1, "msg": "未找到可删除的帖子"}


# ==========================================
# 管理员接口
# ==========================================

def check_admin(user_id: str) -> bool:
    """检查用户是否为管理员"""
    if not user_id:
        return False
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT role FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    conn.close()
    return user and user["role"] == "admin"


@app.post("/api/admin/getUsers")
async def admin_get_users(data: dict, admin=Depends(current_admin)):
    """管理员获取所有用户列表"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    keyword = data.get("keyword", "")

    conn = get_db()
    cursor = conn.cursor()
    filter_sql = ""
    params = []
    if keyword:
        filter_sql = " AND (u.user_name LIKE ? OR u.user_contact LIKE ? OR COALESCE(dp.department,u.department) LIKE ? OR COALESCE(pp.full_name,dp.full_name,u.user_name) LIKE ?)"
        params = [f"%{keyword}%"] * 4
    cursor.execute(f"""SELECT u.user_id,u.user_name,u.role,
        COALESCE(pp.full_name,dp.full_name,u.user_name) AS display_name,
        COALESCE(pp.sex,u.user_sex) AS user_sex, COALESCE(pp.age,u.user_age) AS user_age,
        COALESCE(dp.hospital,u.user_from) AS user_from, u.user_contact,u.user_description,
        COALESCE(dp.department,u.department) AS department,u.created_at,u.status
        FROM users u LEFT JOIN patient_profiles pp ON u.user_id=pp.patient_id
        LEFT JOIN doctor_profiles dp ON u.user_id=dp.doctor_id
        WHERE u.role!='admin' {filter_sql} ORDER BY u.created_at DESC""", params)
    users = cursor.fetchall()
    conn.close()

    result = []
    for u in users:
        result.append({
            "userId": u["user_id"],
            "userName": u["user_name"],
            "displayName": u["display_name"],
            "userType": 'doctor' if u['role'] == 'doctor_pending' else u['role'],
            "role": u["role"],
            "userSex": u["user_sex"],
            "userAge": u["user_age"],
            "userFrom": u["user_from"],
            "userContact": u["user_contact"],
            "userDescription": u["user_description"],
            "department": u["department"],
            "createdAt": u["created_at"],
            "status": u["status"]
        })

    return {"code": 0, "userList": result, "total": len(result)}


@app.post("/api/admin/banUser")
async def admin_ban_user(data: dict, admin=Depends(current_admin)):
    """管理员封禁/解封用户"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    target_user_id = data.get("targetUserId", "")
    action = data.get("action", "ban")  # "ban" or "unban"

    if not target_user_id:
        return {"code": 1, "msg": "目标用户ID不能为空"}

    # 不能封禁管理员自己
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT role FROM users WHERE user_id = ?", (target_user_id,))
    user = cursor.fetchone()
    if not user:
        conn.close()
        return {"code": 1, "msg": "用户不存在"}
    if user["role"] == "admin":
        conn.close()
        return {"code": 1, "msg": "不能封禁管理员账户"}

    new_status = 1 if action == "ban" else 0
    cursor.execute("UPDATE users SET status = ? WHERE user_id = ?", (new_status, target_user_id))
    conn.commit()
    conn.close()

    action_text = "封禁" if action == "ban" else "解封"
    logging.info(f"🔒 管理员 {admin_id} {action_text}了用户 {target_user_id}")
    return {"code": 0, "msg": f"用户已{action_text}"}


@app.post("/api/admin/getPendingPosts")
async def admin_get_pending_posts(data: dict, admin=Depends(current_admin)):
    """管理员获取待审核帖子列表"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT fp.*, f.forum_name, u.user_name as poster_name "
        "FROM forum_posts fp "
        "LEFT JOIN forums f ON fp.forum_id = f.forum_id "
        "LEFT JOIN users u ON fp.post_poster_id = u.user_id "
        "WHERE fp.review_status = 'pending' "
        "ORDER BY fp.post_create_time DESC"
    )
    posts = cursor.fetchall()
    conn.close()

    result = []
    for p in posts:
        images = []
        if p["post_images"]:
            images = [img for img in p["post_images"].split("$^") if img]
        result.append({
            "postId": p["post_id"],
            "forumId": p["forum_id"],
            "forumName": p["forum_name"] or "未知论坛",
            "postPosterId": p["post_poster_id"],
            "posterName": p["poster_name"] or "未知用户",
            "postContent": p["post_content"],
            "postImages": images,
            "postCreateTime": p["post_create_time"],
            "reviewStatus": p["review_status"]
        })

    return {"code": 0, "pendingPosts": result, "total": len(result)}


@app.post("/api/admin/approvePost")
async def admin_approve_post(data: dict, admin=Depends(current_admin)):
    """管理员审核通过帖子"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    post_id = data.get("postId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE forum_posts SET review_status = 'approved' WHERE post_id = ?", (post_id,))
    conn.commit()
    conn.close()

    logging.info(f"✅ 管理员 {admin_id} 审核通过了帖子 {post_id}")
    return {"code": 0, "msg": "帖子已审核通过"}


@app.post("/api/admin/rejectPost")
async def admin_reject_post(data: dict, admin=Depends(current_admin)):
    """管理员拒绝帖子"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    post_id = data.get("postId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE forum_posts SET review_status = 'rejected' WHERE post_id = ?", (post_id,))
    conn.commit()
    conn.close()

    logging.info(f"❌ 管理员 {admin_id} 拒绝了帖子 {post_id}")
    return {"code": 0, "msg": "帖子已拒绝"}


@app.post("/api/admin/deletePostPermanently")
async def admin_delete_post(data: dict, admin=Depends(current_admin)):
    """管理员永久删除帖子"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    post_id = data.get("postId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM forum_posts WHERE post_id = ?", (post_id,))
    conn.commit()
    conn.close()

    logging.info(f"🗑️ 管理员 {admin_id} 永久删除了帖子 {post_id}")
    return {"code": 0, "msg": "帖子已永久删除"}


@app.post("/api/admin/getAllPosts")
async def admin_get_all_posts(data: dict, admin=Depends(current_admin)):
    """管理员获取所有帖子（含审核状态）"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT fp.*, f.forum_name, u.user_name as poster_name "
        "FROM forum_posts fp "
        "LEFT JOIN forums f ON fp.forum_id = f.forum_id "
        "LEFT JOIN users u ON fp.post_poster_id = u.user_id "
        "ORDER BY fp.post_create_time DESC"
    )
    posts = cursor.fetchall()
    conn.close()

    result = []
    for p in posts:
        result.append({
            "postId": p["post_id"],
            "forumId": p["forum_id"],
            "forumName": p["forum_name"] or "未知论坛",
            "postPosterId": p["post_poster_id"],
            "posterName": p["poster_name"] or "未知用户",
            "postContent": p["post_content"],
            "postPraiseNumber": p["post_praise_number"],
            "postCreateTime": p["post_create_time"],
            "reviewStatus": p["review_status"]
        })

    return {"code": 0, "allPosts": result, "total": len(result)}


@app.post("/api/admin/getAllForums")
async def admin_get_all_forums(data: dict, admin=Depends(current_admin)):
    """管理员获取所有论坛列表"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT f.*, u.user_name as creator_name "
        "FROM forums f "
        "LEFT JOIN users u ON f.forum_creator = u.user_id "
        "ORDER BY f.forum_create_time DESC"
    )
    forums = cursor.fetchall()
    conn.close()

    result = []
    for f in forums:
        result.append({
            "forumId": f["forum_id"],
            "forumName": f["forum_name"],
            "forumType": f["forum_type"],
            "forumPermission": f["forum_permission"],
            "forumCreator": f["forum_creator"],
            "forumCreatorName": f["creator_name"] or "未知用户",
            "forumCreateTime": f["forum_create_time"]
        })

    return {"code": 0, "allForums": result, "total": len(result)}


@app.post("/api/admin/deleteForum")
async def admin_delete_forum(data: dict, admin=Depends(current_admin)):
    """管理员删除论坛"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    forum_id = data.get("forumId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM forums WHERE forum_id = ?", (forum_id,))
    cursor.execute("DELETE FROM forum_posts WHERE forum_id = ?", (forum_id,))
    conn.commit()
    conn.close()

    logging.info(f"🗑️ 管理员 {admin_id} 删除了论坛 {forum_id}")
    return {"code": 0, "msg": "论坛已删除"}


# ==========================================
# 个人信息修改审核接口
# ==========================================

@app.post("/api/admin/getPendingProfileChanges")
async def admin_get_pending_profile_changes(data: dict, admin=Depends(current_admin)):
    """管理员获取待审核的个人信息修改请求"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT pcr.*, u.user_name "
        "FROM profile_change_requests pcr "
        "LEFT JOIN users u ON pcr.user_id = u.user_id "
        "WHERE pcr.request_status = 'pending' "
        "ORDER BY pcr.created_at DESC"
    )
    requests = cursor.fetchall()
    conn.close()

    result = []
    for r in requests:
        request_data = {}
        try:
            request_data = json.loads(r["request_data"])
        except:
            pass
        result.append({
            "requestId": r["request_id"],
            "userId": r["user_id"],
            "userName": r["user_name"] or "未知用户",
            "requestData": request_data,
            "requestStatus": r["request_status"],
            "createdAt": r["created_at"]
        })

    return {"code": 0, "pendingChanges": result, "total": len(result)}


@app.post("/api/admin/approveProfileChange")
async def admin_approve_profile_change(data: dict, admin=Depends(current_admin)):
    """管理员审核通过个人信息修改"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    request_id = data.get("requestId", 0)

    conn = get_db()
    cursor = conn.cursor()

    # 获取修改请求
    cursor.execute("SELECT * FROM profile_change_requests WHERE request_id = ?", (request_id,))
    req = cursor.fetchone()
    if not req:
        conn.close()
        return {"code": 1, "msg": "修改请求不存在"}

    # 应用修改
    request_data = json.loads(req["request_data"])
    user_id = req["user_id"]

    fields = {
        "userName": "user_name",
        "userSex": "user_sex",
        "userSexPermission": "user_sex_permission",
        "userAge": "user_age",
        "userAgePermission": "user_age_permission",
        "userFrom": "user_from",
        "userFromPermission": "user_from_permission",
        "userContact": "user_contact",
        "userContactPermission": "user_contact_permission",
        "userDescription": "user_description",
        "userImportantInfo": "user_important_info",
        "userImportantInfoPermission": "user_important_info_permission",
        "department": "department"
    }

    updates = []
    params = []
    for key, db_field in fields.items():
        if key in request_data:
            updates.append(f"{db_field} = ?")
            params.append(request_data[key])

    if updates:
        params.append(user_id)
        cursor.execute(f"UPDATE users SET {', '.join(updates)} WHERE user_id = ?", params)

    # 更新请求状态
    cursor.execute(
        "UPDATE profile_change_requests SET request_status = 'approved', reviewed_by = ?, reviewed_at = ? WHERE request_id = ?",
        (admin_id, int(datetime.now().timestamp()), request_id)
    )
    conn.commit()
    conn.close()

    logging.info(f"✅ 管理员 {admin_id} 审核通过了用户 {user_id} 的信息修改")
    return {"code": 0, "msg": "个人信息修改已审核通过并应用"}


@app.post("/api/admin/rejectProfileChange")
async def admin_reject_profile_change(data: dict, admin=Depends(current_admin)):
    """管理员拒绝个人信息修改"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    request_id = data.get("requestId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE profile_change_requests SET request_status = 'rejected', reviewed_by = ?, reviewed_at = ? WHERE request_id = ?",
        (admin_id, int(datetime.now().timestamp()), request_id)
    )
    conn.commit()
    conn.close()

    logging.info(f"❌ 管理员 {admin_id} 拒绝了个人信息修改请求 {request_id}")
    return {"code": 0, "msg": "个人信息修改已拒绝"}


# ==========================================
# 系统日志接口（管理员专属）
# ==========================================

@app.post("/api/admin/getSystemLog")
async def admin_get_system_log(data: dict, admin=Depends(current_admin)):
    """管理员获取系统日志"""
    admin_id = admin["user_id"]
    if not check_admin(admin_id):
        return {"code": 1, "msg": "无管理员权限"}

    lines = data.get("lines", 200)
    # 限制最大读取行数
    if lines > 2000:
        lines = 2000
    if lines < 10:
        lines = 10

    log_file = LOG_FILE
    if not os.path.exists(log_file):
        return {"code": 0, "logContent": "暂无日志文件", "logFile": log_file, "totalLines": 0}

    try:
        # 读取最后 N 行（从文件末尾反向读取）
        with open(log_file, 'r', encoding='utf-8') as f:
            all_lines = f.readlines()

        total_lines = len(all_lines)
        recent_lines = all_lines[-lines:] if total_lines > lines else all_lines
        log_content = ''.join(recent_lines)

        # 获取日志文件大小
        file_size = os.path.getsize(log_file)
        file_size_mb = round(file_size / (1024 * 1024), 2)

        # 获取日志文件修改时间
        file_mtime = datetime.fromtimestamp(os.path.getmtime(log_file)).strftime('%Y-%m-%d %H:%M:%S')

        logging.info(f"📋 管理员 {admin_id} 查看了系统日志 (共 {total_lines} 行，返回 {len(recent_lines)} 行)")

        return {
            "code": 0,
            "logContent": log_content,
            "logFile": log_file,
            "totalLines": total_lines,
            "shownLines": len(recent_lines),
            "fileSizeMB": file_size_mb,
            "lastModified": file_mtime
        }
    except Exception as e:
        logging.error(f"读取系统日志失败: {str(e)}")
        return {"code": 1, "msg": f"读取日志失败: {str(e)}"}


# ==========================================
# 知识中心接口
# ==========================================

@app.post("/api/knowledge/create")
async def knowledge_create(data: dict, viewer=Depends(current_user)):
    """创建知识实体"""
    ke_name = data.get("keName", "")
    ke_abstract = data.get("keAbstract", "")
    file_content = data.get("fileContent", "")
    file_type = data.get("fileType", "text/plain")

    if not ke_name or not file_content:
        return {"code": 1, "msg": "名称和文件内容不能为空"}

    user_id = viewer["user_id"]

    # 生成知识实体ID
    ke_id = f"KE-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    now = int(datetime.now().timestamp())

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO knowledge_entities (ke_id, ke_name, ke_abstract, file_content, file_type, uploaded_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (ke_id, ke_name, ke_abstract, file_content, file_type, user_id, now))
    conn.commit()
    conn.close()

    logging.info(f"📚 用户 {user_id} 创建了知识实体「{ke_name}」(ID: {ke_id})")
    return {"code": 0, "msg": "创建成功", "keId": ke_id}


@app.post("/api/knowledge/search")
async def knowledge_search(data: dict, _viewer=Depends(current_user)):
    """搜索知识实体"""
    keyword = data.get("keyword", "").strip()

    conn = get_db()
    cursor = conn.cursor()
    if keyword:
        cursor.execute(
            "SELECT ke_id, ke_name, ke_abstract, file_type, uploaded_by, created_at "
            "FROM knowledge_entities WHERE ke_name LIKE ? OR ke_abstract LIKE ? "
            "ORDER BY created_at DESC",
            (f"%{keyword}%", f"%{keyword}%")
        )
    else:
        cursor.execute(
            "SELECT ke_id, ke_name, ke_abstract, file_type, uploaded_by, created_at "
            "FROM knowledge_entities ORDER BY created_at DESC"
        )
    rows = cursor.fetchall()
    conn.close()

    entities = []
    for r in rows:
        entities.append({
            "keId": r["ke_id"],
            "keName": r["ke_name"],
            "keAbstract": r["ke_abstract"],
            "fileType": r["file_type"],
            "uploadedBy": r["uploaded_by"],
            "createdAt": r["created_at"]
        })

    return {"code": 0, "entities": entities, "total": len(entities)}


@app.get("/api/knowledge/download/{ke_id}")
async def knowledge_download(ke_id: str, _viewer=Depends(current_user)):
    """下载知识实体文件（由前端 window.open 调用）"""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM knowledge_entities WHERE ke_id = ?", (ke_id,))
    entity = cursor.fetchone()
    conn.close()

    if not entity:
        return Response(content="知识实体不存在", status_code=404)

    file_content = entity["file_content"] or ""
    file_type = entity["file_type"] or "text/plain"
    ke_name = entity["ke_name"] or "document"

    # 解码 base64
    try:
        file_bytes = base64.b64decode(file_content)
    except Exception as e:
        return Response(content=f"文件解码失败: {str(e)}", status_code=500)

    # 确定文件扩展名
    ext_map = {
        "text/plain": "txt",
        "application/pdf": "pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    }
    ext = ext_map.get(file_type, "bin")

    return Response(
        content=file_bytes,
        media_type=file_type,
        headers={"Content-Disposition": f'attachment; filename="document.{ext}"; filename*=UTF-8\'\'{quote(ke_name, safe="")}.{ext}'}
    )


@app.post("/api/knowledge/favorite")
async def knowledge_favorite(data: dict, viewer=Depends(current_user)):
    """收藏知识实体"""
    ke_id = data.get("keId", "")
    if not ke_id:
        return {"code": 1, "msg": "知识实体ID不能为空"}

    user_id = viewer["user_id"]

    conn = get_db()
    cursor = conn.cursor()

    # 检查是否已收藏
    cursor.execute(
        "SELECT favorite_id FROM knowledge_favorites WHERE user_id = ? AND ke_id = ?",
        (user_id, ke_id)
    )
    if cursor.fetchone():
        conn.close()
        return {"code": 1, "msg": "已收藏过该知识实体"}

    cursor.execute(
        "INSERT INTO knowledge_favorites (user_id, ke_id, created_at) VALUES (?, ?, ?)",
        (user_id, ke_id, int(datetime.now().timestamp()))
    )
    conn.commit()
    conn.close()

    logging.info(f"⭐ 用户 {user_id} 收藏了知识实体 {ke_id}")
    return {"code": 0, "msg": "收藏成功"}


@app.get("/api/knowledge/favorites")
async def knowledge_get_favorites(viewer=Depends(current_user)):
    """获取用户收藏的知识实体列表"""
    user_id = viewer["user_id"]

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT kf.favorite_id, kf.created_at as fav_created_at, "
        "ke.ke_id, ke.ke_name, ke.ke_abstract, ke.file_type, ke.uploaded_by, ke.created_at "
        "FROM knowledge_favorites kf "
        "JOIN knowledge_entities ke ON kf.ke_id = ke.ke_id "
        "WHERE kf.user_id = ? "
        "ORDER BY kf.created_at DESC",
        (user_id,)
    )
    rows = cursor.fetchall()
    conn.close()

    favorites = []
    for r in rows:
        favorites.append({
            "favoriteId": r["favorite_id"],
            "keId": r["ke_id"],
            "keName": r["ke_name"],
            "keAbstract": r["ke_abstract"],
            "fileType": r["file_type"],
            "uploadedBy": r["uploaded_by"],
            "createdAt": r["created_at"],
            "favCreatedAt": r["fav_created_at"]
        })

    return {"code": 0, "favorites": favorites, "total": len(favorites)}


@app.post("/api/knowledge/search_pieces")
async def knowledge_search_pieces(data: dict, _viewer=Depends(current_user)):
    """搜索知识实体内的相关片段（简易 RAG）"""
    ke_id = data.get("keId", "")
    query_text = data.get("queryText", "").strip()
    top_k = data.get("topK", 3)

    if not ke_id or not query_text:
        return {"code": 1, "msg": "知识实体ID和查询文本不能为空"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM knowledge_entities WHERE ke_id = ?", (ke_id,))
    entity = cursor.fetchone()
    conn.close()

    if not entity:
        return {"code": 1, "msg": "知识实体不存在"}

    # 从 base64 解码文件内容
    file_content = entity["file_content"] or ""
    try:
        decoded = base64.b64decode(file_content).decode("utf-8", errors="ignore")
    except Exception:
        decoded = file_content

    # 简易关键词匹配检索：按句子拆分，匹配相关片段
    import re
    sentences = re.split(r'[。.！!？?\n]', decoded)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 5]

    query_keywords = set(query_text.lower().split())
    scored = []
    for s in sentences:
        s_lower = s.lower()
        score = sum(1 for kw in query_keywords if kw in s_lower)
        if score > 0:
            scored.append((score, s[:500]))  # 每段最多 500 字

    scored.sort(key=lambda x: x[0], reverse=True)
    pieces = [{"content": s, "score": sc} for sc, s in scored[:top_k]]

    if not pieces:
        pieces = [{"content": "未找到与「" + query_text + "」相关的片段", "score": 0}]

    return {"code": 0, "pieces": pieces, "total": len(pieces)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
