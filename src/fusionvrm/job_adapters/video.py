"""Video generation/import adapters."""
from .media_common import MediaAdapter

class VideoAdapter(MediaAdapter):
    def register(self, jobs):
        for name,title in [('video','動画生成'),('import_video','動画取り込み')]:
            jobs.register_executor(name,self.execute,lane='media',title=title,prepare=self.prepare,cleanup=self.cleanup)
