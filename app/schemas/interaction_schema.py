from pydantic import BaseModel, Field

class PostInteraction(BaseModel):
    is_liked: bool = Field(..., description="是否点赞")
    is_bookmarked: bool = Field(..., description="是否收藏")