from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.dependencies import get_current_user
from app.models.user import User, UserRole

router = APIRouter(prefix="/devtest", tags=["devtest"])

# 更改用户权限测试
@router.put("/users/{user_id}/permissions")
async def update_user_role(
    user_id: int,
    new_role: UserRole,
    db: AsyncSession = Depends(get_db)
):
    try:
        result = await db.execute(
            update(User)
            .where(User.id == user_id)
            .values(role=new_role)
            .returning(User)
        )
        user = result.scalar_one_or_none()
        await db.commit()
        await db.refresh(user)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return user

# 更新文章评论数
@router.put("/posts/{post_id}/comments")
async def update_post_comments(
    post_id: int,
    db: AsyncSession = Depends(get_db)
):
    try:
        from app.services.comment_service import CommentService
        from app.repositories.comment_repo import CommentRepository
        comment_repo = CommentRepository()
        comment_service = CommentService(comment_repo)
        count = await comment_service.refresh_post_comments_count(db, post_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"post_id": f"{post_id}", "comments_count": f"{count}"}
