"""Automatic motion generation policy."""
class MotionPolicy:
    def generate_allowed(self,cfg):
        return bool(cfg['motion_api']['enabled'])
