from sqlalchemy import Integer, String
from sqlalchemy.orm import relationship, Mapped, mapped_column

from app.core.database import Base

class Tag(Base):
    # 表名
    __tablename__ = "tags"

    # 字段
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)

    # 关系
    posts = relationship("Post", secondary="post_tag", back_populates="tags")