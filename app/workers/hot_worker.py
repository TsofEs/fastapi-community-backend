from app.core.database import AsyncSessionLocal
from app.repositories.hot_repo import HotRepository
from app.services.hot_service import HotService


async def recalc_hot_posts_task(ctx):
    """每小时执行：只重算带 hot:dirty:{post_id} 标记的帖子"""
    hot_repo = HotRepository()
    hot_service = HotService(hot_repo=hot_repo)

    scan_cursor = 0
    processed = 0
    while True:
        scan_cursor, post_ids = await hot_repo.scan_dirty_post_ids(scan_cursor)
        if post_ids:
            async with AsyncSessionLocal() as db:
                processed += await hot_service.recalc_hot_posts(db, post_ids)
        # SCAN 游标回到 0 表示本轮扫描结束
        if scan_cursor == 0:
            break
    return f"热门贴增量重算完成，处理 {processed} 篇"


async def rebuild_hot_posts_task(ctx):
    """每天执行：全量重算，修正没有新互动的帖子的时间衰减漂移"""
    hot_repo = HotRepository()
    hot_service = HotService(hot_repo=hot_repo)
    async with AsyncSessionLocal() as db:
        total = await hot_service.rebuild_all_hot_posts(db)
    return f"热门贴全量重建完成，共 {total} 篇"