"""Image generation/edit/import adapters."""
from .media_common import MediaAdapter

class ImageAdapter(MediaAdapter):
    def register(self, jobs):
        for name,title in [('image','画像生成'),('edit','画像編集'),('import_image','画像取り込み')]:
            jobs.register_executor(name,self.execute,lane='media',title=title,prepare=self.prepare,cleanup=self.cleanup)
