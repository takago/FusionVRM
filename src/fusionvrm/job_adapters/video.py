"""VideoAdapter executor declarations."""
from .media_common import MediaAdapter


class VideoAdapter(MediaAdapter):
    executors = (('video', '動画生成'), ('import_video', '動画取り込み'))
