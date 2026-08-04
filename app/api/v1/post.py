from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.params import Query
from typing import Optional, Literal

from app.core.database import get_db
from app.api.dependencies import get_current_user
from app.models.user import User
from app.schemas import post_schema
from app.repositories.post_repo import PostRepository
from app.services.post_service import PostService

router = APIRouter(prefix="/posts", tags=["posts"])

post_repo = PostRepository()
post_service = PostService(post_repo)

# 创建文章
@router.post("/", response_model=post_schema.PostResponse)
async def create_post(post_in: post_schema.PostCreate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        post = await post_service.create_post(db, current_user, post_in)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return post

# 获取文章列表
@router.get("/")#, response_model=list[post_schema.PostResponse])
async def get_posts(
     
    db: AsyncSession = Depends(get_db),
    section: Optional[post_schema.PostSection] = Query(None, description="文章分类"),
    author_id: Optional[int] = Query(None, description="作者ID"),
    search_type: Literal["general", "author", "title", "content"] = "general",
    keyword: Optional[str] = Query(None, description="搜索关键词"),
    page: int = Query(1, ge=1, description="当前页码"),
    limit: int = Query(20, ge=1, le=100, description="每页记录数"),
    sorted_by: Literal["revelance", "created_at", "last_comment_time"] = "revelance",
    sorted_order: Literal["asc", "desc"] = "desc"
):
    skip = (page - 1) * limit
    try:
        postlist = await post_service.get_posts(db, section, author_id, search_type, keyword, skip, limit, sorted_by, sorted_order)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return post_schema.PostList.model_validate(postlist)

# 获取文章详情
@router.get("/single/{post_id}", response_model=post_schema.PostResponse)
async def get_post(post_id: int, db: AsyncSession = Depends(get_db)):
    # 获取文章详情
    try:
        post = await post_service.get_post(db, post_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return post_schema.PostResponse.model_validate(post)

# 修改文章
@router.put("/single/{post_id}", response_model=post_schema.PostResponse)
async def update_post(post_id: int, post_in: post_schema.PostUpdate, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        post = await post_service.update_post(db, post_id, post_in, current_user)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return post_schema.PostResponse.model_validate(post)

# 删除文章
@router.delete("/admin/{post_id}")
async def admin_delete_post(post_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        await post_service.admin_delete_post(db, post_id, current_user)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"message": f"管理员删除文章，文章ID为：{post_id}" }

@router.delete("/author/{post_id}")
async def author_delete_post(post_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        await post_service.author_delete_post(db, post_id, current_user)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"message": f"作者删除文章，文章ID为：{post_id}" }