from arq.connections import RedisSettings
from arq import cron

from app.core.config import settings
from app.workers.feed_worker import push_feed_task, clean_old_feeds_task
from app.workers.email_worker import send_verification_email_task
from app.workers.interactions_worker import batch_delete_user_follow_task
from app.workers.user_cron import (
    recalc_users_posts_count_task, 
    recalc_users_bookmarks_count_task, 
    recalc_users_followers_count_task, 
    recalc_users_followings_count_task
)
from app.workers.notif_worker import create_notification_task
from app.workers.post_cron import sync_view_counts
from app.workers.hot_worker import recalc_hot_posts_task, rebuild_hot_posts_task

class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(
        settings.redis_url
    )
    functions = [
        send_verification_email_task,
        push_feed_task,
        batch_delete_user_follow_task,
        create_notification_task,
        ]
    cron_jobs = [
        # 每天执行一次，校准用户字段
        cron(recalc_users_posts_count_task, hour=3, minute=0),
        cron(recalc_users_bookmarks_count_task, hour=3, minute=10),
        cron(recalc_users_followers_count_task, hour=3, minute=20),
        cron(recalc_users_followings_count_task, hour=3, minute=30),
        # 每天执行一次，校准文章浏览量
        cron(sync_view_counts, hour=3, minute=40),
        # 定期清理过期的 redis
        cron(clean_old_feeds_task, hour=4, minute=0),
        # 每小时重算有互动的帖子热度
        cron(recalc_hot_posts_task, minute=5),
        # 每天全量重建一次，修正时间衰减漂移
        cron(rebuild_hot_posts_task, hour=4, minute=10),
    ]
    max_jobs = 10
    job_timeout = 60