"""Persist only a validated Director design beside its local music file."""
import json
from fusionvrm.core.config_store import write_config
from fusionvrm.media.music_library import music_path
from .scene import MAX_SCENE_BYTES, validate_scene


def save_music_scene(row, scene):
    path = music_path(row).with_name('director.json')
    scene = validate_scene(scene)
    if scene.get('music') != row['id']:
        raise ValueError('演出と楽曲のIDが一致しません．')
    write_config(path, scene)


def load_music_scene(row):
    path = music_path(row).with_name('director.json')
    if path.is_symlink():
        raise ValueError('保存済み演出が不正です．')
    if not path.exists():
        return None
    # write_config adds indentation; validate_scene enforces the canonical limit.
    if not path.is_file() or path.stat().st_size > MAX_SCENE_BYTES * 4:
        raise ValueError('保存済み演出ファイルが不正です．')
    scene = validate_scene(json.loads(path.read_text(encoding='utf-8')))
    if scene.get('music') != row['id']:
        raise ValueError('演出と楽曲のIDが一致しません．')
    return scene
