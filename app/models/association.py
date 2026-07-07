from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    String,
    Table,
   
)
from sqlalchemy.orm import mapped_column
from app.core import database

# =======中间表===========
# 中间表：用户关注
user_follows = Table(
    "user_follows",
    database.Base.metadata,
    Column("following_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("follower_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)

# 中间表：用户收藏帖子
user_bookmark = Table(
    "user_bookmark",
    database.Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("post_id", Integer, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True)
)

# 中间表：用户点赞帖子
post_like = Table(
    "post_like",
    database.Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("post_id", Integer, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True)
)

# 中间表：用户点赞评论
comment_like = Table(
    "comment_like",
    database.Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("comment_id", Integer, ForeignKey("comments.id", ondelete="CASCADE"), primary_key=True)
)

# 中间表：帖子标签
post_tag = Table(
    "post_tag",
    database.Base.metadata,
    Column("post_id", Integer, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)
)