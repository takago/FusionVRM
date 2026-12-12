"""ImageAdapter executor declarations."""
from .media_common import MediaAdapter


class ImageAdapter(MediaAdapter):
    executors = (('image', '画像生成'), ('edit', '画像編集'), ('import_image', '画像取り込み'))
