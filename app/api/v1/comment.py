from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.params import Query
from typing import Optional

from app.core.database import get_db
from app.api.dependencies import get_current_user, get_current_user_optional
from app.models.user import User
from app.schemas import comment_schema
from app.repositories.comment_repo import CommentRepository
from app.services.comment_service import CommentService

router = APIRouter(prefix="/posts/single/{post_id}/comments", tags=["comments"])

comment_repo = CommentRepository()
comment_service = CommentService(comment_repo)

# 创建评论
@router.post("/", response_model=comment_schema.CommentResponse)
async def create_comment(
    comment_in: comment_schema.CommentCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> comment_schema.CommentResponse | None:
    try:
        comment = await comment_service.create_comment(db, current_user.id, comment_in)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return comment_schema.CommentResponse.model_validate(comment)

# 评论列表
@router.get("/", response_model=comment_schema.CommentList)
async def get_comments(
    post_id: int,
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=0, description="当前页面"),
    limit: int = Query(10, ge=1, le=100, description="每页记录数"),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    skip = (page - 1) * limit
    try:
        commentlist = await comment_service.get_post_comments(db, post_id, skip, limit, current_user)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    result = comment_schema.CommentList.model_validate(commentlist)
    return result

# 子评论列表
@router.get("/{root_id}/replies", response_model=comment_schema.CommentList)
async def get_sub_comments(
    root_id: int,
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=0, description="当前页面"),
    limit: int = Query(5, ge=1, le=100, description="每页记录数"),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    skip = (page - 1) * limit
    commentlist = await comment_service.get_sub_comments(db, root_id, skip, limit, current_user)
    return commentlist

# 修改评论
@router.put("/{comment_id}", response_model=comment_schema.CommentResponse)
async def update_comment(
    comment_id: int,
    comment_in: comment_schema.CommentUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> comment_schema.CommentResponse | None:
    try:
        updated_comment = await comment_service.update_comment(db, comment_id, current_user.id, comment_in)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return comment_schema.CommentResponse.model_validate(updated_comment)

# 用户删除评论
@router.delete("/{comment_id}")
async def delete_comment(
    comment_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        await comment_service.delete_comment(db, current_user.id, comment_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"message": f"用户删除评论，评论ID为：{comment_id}" }

# 管理员隐藏评论
@router.delete("admin/{comment_id}")
async def admin_hide_comment(
    comment_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        await comment_service.hide_comment(db, current_user, comment_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"message": f"管理员隐藏评论，评论ID为：{comment_id}" }

# 管理员取消隐藏评论
@router.put("admin/{comment_id}")
async def admin_cancel_hide_comment(
    comment_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        await comment_service.cancel_hide_comment(db, current_user, comment_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"message": f"管理员恢复隐藏评论，评论ID为：{comment_id}" }