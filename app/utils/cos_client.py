from qcloud_cos import CosConfig
from qcloud_cos import CosS3Client
import os, sys, logging

from app.core.config import settings

# 正常情况日志级别使用 INFO，需要定位时可以修改为 DEBUG，此时 SDK 会打印和服务端的通信信息
logging.basicConfig(level=logging.INFO, stream=sys.stdout)

# 1.设置用户属性, 包括 secret_id, secret_key, region等。Appid 已在 CosConfig 中移除，请在参数 Bucket 中带上 Appid。Bucket 由 BucketName-Appid 组成
secret_id = settings.cos_secret_id
secret_key = settings.cos_secret_key
region = settings.cos_region

token = None
scheme = 'https'

config = CosConfig(Region=region, SecretId=secret_id, SecretKey=secret_key, Token=token, Scheme=scheme)

_cos_client = None # 全局缓存
def get_cos_client():
    global _cos_client
    if _cos_client is None:
        _cos_client = CosS3Client(config)

    return _cos_client