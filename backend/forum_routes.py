import logging
from contextlib import closing
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from database import get_db
from auth import current_admin, current_user

router = APIRouter(prefix="/api", tags=["Forum"])


ROLE_PERMISSION = {"doctor": 1, "patient": 2, "admin": None}


def forum_user(viewer=Depends(current_user)):
    if viewer["role"] not in ROLE_PERMISSION:
        raise HTTPException(403, "当前身份没有论坛访问权限")
    return viewer


def accessible_forum(conn, forum_id, viewer):
    forum = conn.execute(
        "SELECT * FROM forums WHERE forum_id=? AND review_status='approved'", (forum_id,)
    ).fetchone()
    if not forum:
        raise HTTPException(404, "论坛不存在")
    if viewer["role"] != "admin" and forum["forum_permission"] not in (0, ROLE_PERMISSION[viewer["role"]]):
        raise HTTPException(403, "没有该论坛的访问权限")
    return forum


def accessible_post(conn, post_id, viewer):
    post = conn.execute(
        "SELECT * FROM forum_posts WHERE post_id=? AND review_status='approved'", (post_id,)
    ).fetchone()
    if not post:
        raise HTTPException(404, "帖子不存在或尚未公开")
    accessible_forum(conn, post["forum_id"], viewer)
    return post


def forum_info(forum):
    return {
        "forumId": forum["forum_id"],
        "forumName": forum["forum_name"],
        "forumType": forum["forum_type"],
        "forumPermission": forum["forum_permission"],
        "forumCreator": forum["forum_creator"],
        "forumCreateTime": forum["forum_create_time"],
    }


@router.post("/addForum")
async def add_forum(data: dict, viewer=Depends(forum_user)):
    name = data.get("forumName", "")
    forum_type = data.get("forumType", 0)
    permission = data.get("forumPermission", 0)
    if not isinstance(name, str) or not name.strip():
        return {"code": 1, "msg": "论坛名称不能为空"}
    if forum_type not in (0, 1) or permission not in (0, 1, 2):
        raise HTTPException(422, "论坛类型或权限无效")
    if viewer["role"] != "admin" and permission not in (0, ROLE_PERMISSION[viewer["role"]]):
        raise HTTPException(403, "不能创建其他身份的专属论坛")
    with closing(get_db()) as conn, conn:
        cursor = conn.execute(
            """INSERT INTO forums (forum_name, forum_type, forum_permission, forum_creator, forum_create_time, review_status)
               VALUES (?, ?, ?, ?, ?, 'approved')""",
            (name.strip(), forum_type, permission, viewer["user_id"], int(datetime.now().timestamp())),
        )
        forum_id = cursor.lastrowid
    return {"code": 0, "msg": "创建成功", "forumId": forum_id}


@router.post("/getForumList")
async def get_forum_list(data: dict, viewer=Depends(forum_user)):
    forum_type = data.get("forumType", 2)
    permission = data.get("forumPermission", 3)
    query = "SELECT * FROM forums WHERE review_status='approved'"
    params = []
    if viewer["role"] != "admin":
        query += " AND forum_permission IN (0, ?)"
        params.append(ROLE_PERMISSION[viewer["role"]])
    if forum_type != 2:
        query += " AND forum_type=?"
        params.append(forum_type)
    if permission != 3:
        query += " AND forum_permission=?"
        params.append(permission)
    with closing(get_db()) as conn:
        forums = conn.execute(query + " ORDER BY forum_create_time DESC", params).fetchall()
    return {"code": 0, "forumList": [forum_info(forum) for forum in forums]}


@router.post("/modifyForumType")
async def modify_forum_type(data: dict, _admin=Depends(current_admin)):
    forum_type = data.get("forumType", 0)
    if forum_type not in (0, 1):
        raise HTTPException(422, "论坛类型无效")
    with closing(get_db()) as conn, conn:
        updated = conn.execute("UPDATE forums SET forum_type=? WHERE forum_id=?", (forum_type, data.get("forumId"))).rowcount
        if not updated:
            raise HTTPException(404, "论坛不存在")
    return {"code": 0, "msg": "修改成功"}


@router.post("/deleteForum")
async def delete_forum(data: dict, _admin=Depends(current_admin)):
    forum_id = data.get("forumId")
    with closing(get_db()) as conn, conn:
        conn.execute("DELETE FROM forum_posts WHERE forum_id=?", (forum_id,))
        deleted = conn.execute("DELETE FROM forums WHERE forum_id=?", (forum_id,)).rowcount
        if not deleted:
            raise HTTPException(404, "论坛不存在")
    return {"code": 0, "msg": "删除成功"}


@router.post("/getForumInfo")
async def get_forum_info(data: dict, viewer=Depends(forum_user)):
    with closing(get_db()) as conn:
        forum = accessible_forum(conn, data.get("forumId"), viewer)
    return {"code": 0, "forumInfo": forum_info(forum)}


@router.post("/sendPost")
async def send_post(data: dict, viewer=Depends(forum_user)):
    forum_id = data.get("forumId")
    content = data.get("postContent", "")
    images = data.get("postImagesBase64List", "")
    if not isinstance(content, str) or not content.strip():
        return {"code": 1, "msg": "帖子内容不能为空"}
    if not isinstance(images, str):
        raise HTTPException(422, "帖子图片格式无效")
    status = "approved"
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        accessible_forum(conn, forum_id, viewer)
        cursor = conn.execute(
            """INSERT INTO forum_posts (forum_id, post_poster_id, post_content, post_images, post_create_time, review_status)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (forum_id, viewer["user_id"], content, images, int(datetime.now().timestamp()), status),
        )
        post_id = cursor.lastrowid
    return {"code": 0, "msg": "发布成功", "postId": post_id}


@router.post("/getPostList")
async def get_post_list(data: dict, viewer=Depends(forum_user)):
    forum_id = data.get("forumId")
    with closing(get_db()) as conn:
        accessible_forum(conn, forum_id, viewer)
        posts = conn.execute(
            "SELECT post_id FROM forum_posts WHERE forum_id=? AND review_status='approved' ORDER BY post_create_time DESC",
            (forum_id,),
        ).fetchall()
    return {"code": 0, "postList": [post["post_id"] for post in posts]}


@router.post("/getPostContent")
async def get_post_content(data: dict, viewer=Depends(forum_user)):
    with closing(get_db()) as conn:
        post = accessible_post(conn, data.get("postId"), viewer)
    return {
        "code": 0,
        "postId": post["post_id"],
        "postPosterId": post["post_poster_id"],
        "postContent": {
            "content": post["post_content"],
            "images": [img for img in (post["post_images"] or "").split("$^") if img],
        },
        "postPraiseNumber": post["post_praise_number"],
        "postCreateTime": post["post_create_time"],
    }


@router.post("/praisePost")
async def praise_post(data: dict, viewer=Depends(forum_user)):
    post_id = data.get("postId")
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        accessible_post(conn, post_id, viewer)
        conn.execute("UPDATE forum_posts SET post_praise_number=post_praise_number+1 WHERE post_id=?", (post_id,))
    return {"code": 0, "msg": "点赞成功"}


@router.post("/deletePost")
async def delete_post(data: dict, viewer=Depends(forum_user)):
    with closing(get_db()) as conn, conn:
        deleted = conn.execute(
            "DELETE FROM forum_posts WHERE post_id=? AND (post_poster_id=? OR ?='admin')",
            (data.get("postId"), viewer["user_id"], viewer["role"]),
        ).rowcount
    return {"code": 0, "msg": "删除成功"} if deleted else {"code": 1, "msg": "未找到可删除的帖子"}


@router.post("/admin/deletePostPermanently")
async def admin_delete_post(data: dict, admin=Depends(current_admin)):
    """管理员永久删除帖子"""
    admin_id = admin["user_id"]
    post_id = data.get("postId", 0)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM forum_posts WHERE post_id = ?", (post_id,))
    conn.commit()
    conn.close()

    logging.info(f"🗑️ 管理员 {admin_id} 永久删除了帖子 {post_id}")
    return {"code": 0, "msg": "帖子已永久删除"}


@router.post("/admin/getAllPosts")
async def admin_get_all_posts(data: dict, admin=Depends(current_admin)):
    """管理员获取所有帖子（含审核状态）"""
    admin_id = admin["user_id"]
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


@router.post("/admin/getAllForums")
async def admin_get_all_forums(data: dict, admin=Depends(current_admin)):
    """管理员获取所有论坛列表"""
    admin_id = admin["user_id"]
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


@router.post("/admin/deleteForum")
async def admin_delete_forum(data: dict, admin=Depends(current_admin)):
    return await delete_forum(data, admin)
