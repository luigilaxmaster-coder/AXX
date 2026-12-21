import sys
from unittest.mock import patch

from backend.feature_readiness import readiness


class _Pen:
    spatial_verified = {}
    def capabilities(self):
        return {'vision': [], 'codex_vision': []}


def _renderer(root):
    return next(r for r in readiness('spatial_intelligence', _Pen(), root)['requirements'] if r['id'] == 'local_renderer')


def test_source_checkout_without_three_js_needs_setup(tmp_path):
    assert _renderer(tmp_path)['status'] == 'setup_required'


def test_packaged_build_does_not_report_its_embedded_renderer_missing(tmp_path):
    # Installed builds serve Three.js from inside Axx.exe; the on-disk path never exists there.
    with patch.object(sys, 'frozen', True, create=True):
        row = _renderer(tmp_path)
    assert row['status'] == 'partial' and 'WebGL' in row['evidence']
