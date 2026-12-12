"""Session media references and quota, synchronized with job registration."""
from pathlib import Path
from .client import MediaError


class MediaCatalog:
    def __init__(self, lock):
        self._lock = lock
        self._refs = {}
        self._order = []
        self._current_board = None
        self._import_bytes = 0

    @property
    def current_board(self):
        with self._lock:
            return self._current_board

    def track(self, ident):
        with self._lock:
            self._order.append(ident)

    def publish(self, ident, *, path, name, kind, imported, reference_path=None):
        with self._lock:
            ref = dict(path=path, name=name, kind=kind, imported=imported)
            if reference_path is not None:
                ref['reference_path'] = reference_path
            self._refs[ident] = ref

    def reserve_import(self, size, active_imports):
        with self._lock:
            if self._import_bytes + size > 2*1024**3 or active_imports >= 64:
                raise MediaError('参照素材のセッション上限（2 GiB / 64件）に達しました')
            self._import_bytes += size

    def release_import(self, size):
        with self._lock:
            self._import_bytes -= size

    def restore(self, rows):
        for row in rows:
            try:
                if row['state'] != 'completed' or row['kind'] not in ('image', 'edit', 'video') or not row.get('result'):
                    continue
                path = Path(row['result'])
                ident = row['id']
                kind = 'video' if row['kind'] == 'video' else 'image'
                suffix = '.webm' if kind == 'video' else '.webp'
                # Only the program's own history naming scheme; no arbitrary model paths.
                if (not path.is_absolute() or path.is_symlink() or path.suffix != suffix
                        or not path.stem.endswith('_'+ident[:12]) or path.parent.name not in ('images', 'videos')
                        or not path.is_file()):
                    continue
                with self._lock:
                    self.publish(ident, path=path, name=path.name, kind=kind, imported=False)
                    self.track(ident)
            except (TypeError, OSError, ValueError):
                continue

    def list_media(self):
        with self._lock:
            return [dict(id=ident, number=index+1, name=self._refs[ident]['name'],
                         kind=self._refs[ident]['kind'],
                         source='reference' if self._refs[ident]['imported'] else 'generated',
                         current_board=(ident == self._current_board))
                    for index, ident in enumerate(self._order) if ident in self._refs]

    def resolve(self, ident, kind=None):
        with self._lock:
            if ident == 'current_board':
                ident = self._current_board
            if ident == 'latest_image':
                ident = next((i for i in reversed(self._order) if i in self._refs and self._refs[i]['kind'] == 'image'), None)
            if ident not in self._refs:
                raise MediaError('参照素材が見つかりません．list_media で確認してください')
            ref = self._refs[ident]
            if kind and ref['kind'] != kind:
                raise MediaError('画像を指定してください')
            return ident, dict(ref)

    def set_board(self, ident):
        with self._lock:
            self._current_board = ident if ident in self._refs else None
