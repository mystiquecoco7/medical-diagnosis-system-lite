# database.py
import sqlite3
import hashlib
import hmac
import os
import secrets
from datetime import datetime
from pathlib import Path

DB_PATH = os.getenv("MMADS_DB_PATH") or Path(__file__).with_name("medical_system.db")
PASSWORD_ROUNDS = 600_000
LEGACY_ADMIN_HASH = hashlib.md5(b"123456").hexdigest()

def get_db():
    """获取数据库连接"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PASSWORD_ROUNDS)
    return f"pbkdf2_sha256${PASSWORD_ROUNDS}${salt}${digest.hex()}"


def verify_password(password, stored):
    if not isinstance(password, str) or not isinstance(stored, str) or len(password) > 128:
        return False
    if len(stored) == 32:
        return hmac.compare_digest(hashlib.md5(password.encode()).hexdigest(), stored)
    try:
        algorithm, rounds, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256" or not 1 <= int(rounds) <= 2_000_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(actual, bytes.fromhex(digest))
    except ValueError:
        return False

def init_db():
    """初始化数据库表"""
    conn = get_db()
    cursor = conn.cursor()
    
    # 1. 先创建 users 表（包含所有字段）
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            user_name TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            user_type TEXT DEFAULT 'doctor',
            role TEXT DEFAULT 'doctor',
            user_sex TEXT DEFAULT '男',
            user_sex_permission INTEGER DEFAULT 1,
            user_age INTEGER DEFAULT 0,
            user_age_permission INTEGER DEFAULT 1,
            user_from TEXT DEFAULT '',
            user_from_permission INTEGER DEFAULT 1,
            user_contact TEXT DEFAULT '',
            user_contact_permission INTEGER DEFAULT 1,
            user_description TEXT DEFAULT '',
            user_important_info TEXT DEFAULT '',
            user_important_info_permission INTEGER DEFAULT 1,
            user_avatar TEXT DEFAULT '/images/null_avatar.jpg',
            department TEXT DEFAULT '',
            created_at INTEGER DEFAULT 0,
            status INTEGER DEFAULT 0
        )
    ''')

    # 尝试为旧表添加 status 列（如果表已存在但缺少该列）
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN status INTEGER DEFAULT 0")
    except:
        pass
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_sessions (
            token_digest TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            expires_at INTEGER NOT NULL
        )
    ''')
    # 不改动历史重复联系方式。新账号及联系方式修改均必须唯一。
    for operation in ("INSERT", "UPDATE OF user_contact"):
        trigger = "contact_insert_guard" if operation == "INSERT" else "contact_update_guard"
        changed = "1" if operation == "INSERT" else "lower(trim(coalesce(OLD.user_contact, ''))) <> lower(trim(coalesce(NEW.user_contact, '')))"
        cursor.execute(f'''
            CREATE TRIGGER IF NOT EXISTS {trigger} BEFORE {operation} ON users
            WHEN {changed} AND trim(coalesce(NEW.user_contact, '')) <> '' AND EXISTS (
                SELECT 1 FROM users WHERE trim(user_contact) = trim(NEW.user_contact) COLLATE NOCASE
                  AND user_id <> NEW.user_id
            ) BEGIN SELECT RAISE(ABORT, 'duplicate_contact'); END
        ''')
    cursor.execute("UPDATE users SET user_avatar = '/images/null_avatar.jpg' WHERE user_avatar = '/images/default_avatar.jpg'")

    # 管理员只在明确配置后创建。旧版内置账号若仍使用原密码，则须先配置新密码。
    admin_name = os.getenv("MMADS_ADMIN_USERNAME", "").strip()
    admin_password = os.getenv("MMADS_ADMIN_PASSWORD", "")
    if admin_name and 10 <= len(admin_password) <= 128:
        cursor.execute('''
            INSERT INTO users (user_id, user_name, password, user_type, role, created_at)
            SELECT ?, ?, ?, ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM users WHERE role = 'admin')
            ON CONFLICT(user_name) DO NOTHING
        ''', ('admin-' + secrets.token_hex(8), admin_name, hash_password(admin_password), 'admin', 'admin', int(datetime.now().timestamp())))
        legacy = cursor.execute("SELECT password FROM users WHERE user_id = 'admin1' AND role = 'admin'").fetchone()
        if legacy and legacy['password'] == LEGACY_ADMIN_HASH:
            cursor.execute("UPDATE users SET password = ? WHERE user_id = 'admin1'", (hash_password(admin_password),))

    patient_name = os.getenv("MMADS_DEMO_PATIENT_USERNAME", "").strip()
    patient_password = os.getenv("MMADS_DEMO_PATIENT_PASSWORD", "")
    if patient_name and 8 <= len(patient_password) <= 128:
        exists = cursor.execute("SELECT 1 FROM users WHERE user_id = ? OR user_name = ?", ("demo-patient", patient_name)).fetchone()
        if not exists:
            cursor.execute('''
                INSERT INTO users (user_id, user_name, password, user_type, role, user_sex, user_avatar, created_at)
                VALUES (?, ?, ?, 'patient', 'patient', '', '/images/null_avatar.jpg', ?)
            ''', ("demo-patient", patient_name, hash_password(patient_password), int(datetime.now().timestamp())))
    
    # 论坛表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS forums (
            forum_id INTEGER PRIMARY KEY AUTOINCREMENT,
            forum_name TEXT NOT NULL,
            forum_type INTEGER DEFAULT 0,
            forum_permission INTEGER DEFAULT 0,
            forum_creator TEXT,
            forum_create_time INTEGER DEFAULT 0,
            review_status TEXT DEFAULT 'approved'
        )
    ''')

    # 论坛帖子表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS forum_posts (
            post_id INTEGER PRIMARY KEY AUTOINCREMENT,
            forum_id INTEGER NOT NULL,
            post_poster_id TEXT NOT NULL,
            post_content TEXT DEFAULT '',
            post_images TEXT DEFAULT '',
            post_praise_number INTEGER DEFAULT 0,
            post_create_time INTEGER DEFAULT 0,
            review_status TEXT DEFAULT 'approved'
        )
    ''')

    # Existing pending posts become visible under direct publishing.
    # Rejected posts remain under their previous moderation outcome.
    cursor.execute("UPDATE forum_posts SET review_status='approved' WHERE review_status='pending'")

    # 个人信息修改审核表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS profile_change_requests (
            request_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            request_data TEXT NOT NULL,
            request_status TEXT DEFAULT 'pending',
            created_at INTEGER DEFAULT 0,
            reviewed_by TEXT DEFAULT '',
            reviewed_at INTEGER DEFAULT 0
        )
    ''')

    # 系统日志表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS system_logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            user_name TEXT,
            role TEXT,
            operation TEXT,
            details TEXT,
            timestamp INTEGER,
            datetime TEXT
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS diagnosis_reports (
            report_id TEXT PRIMARY KEY,
            user_id TEXT,
            patient_name TEXT,
            patient_sex TEXT,
            patient_age TEXT,
            doctor_name TEXT,
            image_type TEXT,
            resnet_score REAL,
            lesion_location TEXT,
            image_findings TEXT,
            symptoms_text TEXT,
            extracted_symptoms TEXT,
            initial_diagnosis TEXT,
            final_diagnosis TEXT,
            severity TEXT,
            reasoning TEXT,
            advice TEXT,
            heatmap_image TEXT,
            chart_data TEXT,
            created_at INTEGER
        )
    ''')

    report_columns = {row[1] for row in cursor.execute("PRAGMA table_info(diagnosis_reports)")}
    for column in ("draft_content", "analysis_details"):
        if column not in report_columns:
            cursor.execute(f"ALTER TABLE diagnosis_reports ADD COLUMN {column} TEXT")
    if "assigned_patient_id" not in report_columns:
        cursor.execute("ALTER TABLE diagnosis_reports ADD COLUMN assigned_patient_id TEXT")
        cursor.execute("""UPDATE diagnosis_reports SET assigned_patient_id=json_extract(
            CASE WHEN json_valid(analysis_details) THEN analysis_details ELSE '{}' END, '$.assigned_patient_id')
            WHERE analysis_details IS NOT NULL""")
    cursor.execute("CREATE INDEX IF NOT EXISTS diagnosis_reports_patient_history ON diagnosis_reports(user_id,assigned_patient_id,created_at DESC)")
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS diagnosis_reports_history
        ON diagnosis_reports (user_id, created_at DESC, report_id DESC)
    """)

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS diagnosis_reviews (
            report_id TEXT NOT NULL,
            mode TEXT NOT NULL,
            result_json TEXT NOT NULL,
            PRIMARY KEY (report_id, mode)
        )
    ''')
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS diagnosis_review_jobs (
            report_id TEXT NOT NULL,
            mode TEXT NOT NULL,
            attempt_id TEXT NOT NULL,
            status TEXT NOT NULL,
            stage TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            result_json TEXT,
            PRIMARY KEY (report_id, mode)
        )
    """)

    # 诊断记录表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS diagnosis_records (
            task_id TEXT PRIMARY KEY,
            user_id TEXT,
            symptoms TEXT,
            diagnosis TEXT,
            risk_level TEXT,
            advice TEXT,
            image_score REAL DEFAULT 0,
            created_at INTEGER
        )
    ''')
    
    # 病历表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS medical_records (
            medrec_id TEXT PRIMARY KEY,
            patient_id TEXT,
            doctor_id TEXT,
            medrec_abstract TEXT,
            medrec_state TEXT,
            medrec_content TEXT,
            created_at INTEGER,
            updated_at INTEGER
        )
    ''')
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS medical_records_doctor_patient
        ON medical_records(doctor_id, patient_id)
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS patient_profiles (
            patient_id TEXT PRIMARY KEY, full_name TEXT NOT NULL,
            sex TEXT NOT NULL DEFAULT '', age TEXT NOT NULL DEFAULT '',
            history TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS doctor_profiles (
            doctor_id TEXT PRIMARY KEY, full_name TEXT NOT NULL,
            hospital TEXT NOT NULL, department TEXT NOT NULL,
            professional_title TEXT NOT NULL, license_number TEXT NOT NULL,
            updated_at INTEGER NOT NULL, verified_at INTEGER
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS screening_requests (
            request_id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, doctor_id TEXT NOT NULL,
            profile_json TEXT NOT NULL, complaint TEXT NOT NULL, image_payload TEXT NOT NULL DEFAULT '',
            cloud_consent INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'submitted',
            report_id TEXT UNIQUE, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS screening_request_doctor ON screening_requests(doctor_id, state, updated_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS screening_request_patient ON screening_requests(patient_id, updated_at)")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS patient_links (
            link_id TEXT PRIMARY KEY, doctor_id TEXT NOT NULL, patient_id TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending', created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
            UNIQUE(doctor_id, patient_id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS patient_link_revocations (
            revocation_id TEXT PRIMARY KEY, link_id TEXT NOT NULL,
            reason TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
            requested_at INTEGER NOT NULL, decided_at INTEGER, decided_by TEXT
        )
    """)
    cursor.execute("""CREATE UNIQUE INDEX IF NOT EXISTS pending_patient_link_revocation
        ON patient_link_revocations(link_id) WHERE state='pending'""")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS diagnosis_publications (
            report_id TEXT NOT NULL, version INTEGER NOT NULL, patient_id TEXT NOT NULL,
            doctor_id TEXT NOT NULL, conclusion TEXT NOT NULL, advice TEXT NOT NULL,
            snapshot_json TEXT NOT NULL, published_at INTEGER NOT NULL,
            PRIMARY KEY (report_id, version)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS published_patient_history ON diagnosis_publications(patient_id, published_at)")
    publication_columns = {row[1] for row in cursor.execute("PRAGMA table_info(diagnosis_publications)")}
    if "guideline_sources" not in publication_columns:
        cursor.execute("ALTER TABLE diagnosis_publications ADD COLUMN guideline_sources TEXT NOT NULL DEFAULT '[]'")
    if "patient_explanation" not in publication_columns:
        cursor.execute("ALTER TABLE diagnosis_publications ADD COLUMN patient_explanation TEXT NOT NULL DEFAULT '{}'")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS diagnosis_care_drafts (
            report_id TEXT PRIMARY KEY REFERENCES diagnosis_reports(report_id) ON DELETE CASCADE,
            report_version INTEGER NOT NULL, conclusion TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS clinical_audit (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT NOT NULL,
            action TEXT NOT NULL, object_id TEXT NOT NULL, created_at INTEGER NOT NULL
        )
    """)
    
    # 诊疗事项表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS important_items (
            item_id TEXT PRIMARY KEY,
            user_id TEXT,
            content TEXT,
            time_mode INTEGER DEFAULT 0,
            time_week INTEGER DEFAULT 0,
            start_time INTEGER DEFAULT 0,
            end_time INTEGER DEFAULT 0,
            priority INTEGER DEFAULT 0,
            is_finished INTEGER DEFAULT 0,
            created_at INTEGER
        )
    ''')
    
    # 知识实体表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS knowledge_entities (
            ke_id TEXT PRIMARY KEY,
            ke_name TEXT NOT NULL,
            ke_abstract TEXT DEFAULT '',
            file_content TEXT DEFAULT '',
            file_type TEXT DEFAULT '',
            uploaded_by TEXT,
            created_at INTEGER DEFAULT 0
        )
    ''')

    # 知识收藏表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS knowledge_favorites (
            favorite_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            ke_id TEXT NOT NULL,
            created_at INTEGER DEFAULT 0,
            UNIQUE(user_id, ke_id)
        )
    ''')

    conn.commit()
    conn.close()
    print("✅ 数据库初始化完成")
