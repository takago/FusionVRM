"""Automatic motion generation policy."""
class MotionPolicy:
    def generate_allowed(self,cfg):
        return bool(cfg['text_to_vrma']['enabled'])
