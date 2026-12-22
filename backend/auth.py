import hashlib
import secrets
import time
from contextlib import closing

from fastapi import Depends, HTTPException, Request

from database import get_db

SESSION_TTL = 8 * 60 * 60


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def bearer_token(request):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" and 32 <= len(token) <= 128 else ""


def create_session(connection, user_id):
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    connection.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (now,))
    connection.execute(
        "INSERT INTO user_sessions (token_digest, user_id, expires_at) VALUES (?, ?, ?)",
        (token_digest(token), user_id, now + SESSION_TTL),
    )
    return token


def current_user(request: Request):
    token = bearer_token(request)
    if not token:
        raise HTTPException(401, "请先登录")
    with closing(get_db()) as connection:
        user = connection.execute(
            """SELECT u.user_id, u.role FROM user_sessions AS s JOIN users AS u ON u.user_id = s.user_id
               WHERE s.token_digest = ? AND s.expires_at > ? AND u.status = 0""",
            (token_digest(token), int(time.time())),
        ).fetchone()
    if not user:
        raise HTTPException(401, "登录已失效，请重新登录")
    return user


def current_admin(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "无管理员权限")
    return user


def current_doctor(user=Depends(current_user)):
    if user["role"] != "doctor":
        raise HTTPException(403, "仅医师可以操作")
    return user


def current_patient(user=Depends(current_user)):
    if user["role"] != "patient":
        raise HTTPException(403, "仅患者可以操作")
    return user
