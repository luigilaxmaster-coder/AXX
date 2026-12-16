import hashlib
from pathlib import Path
import tempfile
import unittest

from backend.workspaces.spaces import PREVIEW_BYTES, resource_preview


class ResourcePreviewTests(unittest.TestCase):
    def test_text_is_bounded_and_bound_to_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'example.txt'
            data = b'a' * 7000
            path.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            preview = resource_preview(path, digest)
            self.assertEqual(preview['kind'], 'text')
            self.assertEqual(len(preview['text']), 6000)
            self.assertTrue(preview['truncated'])
            path.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                resource_preview(path, digest)

    def test_binary_and_large_files_are_not_embedded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'secret.env'
            data = b'private=value'
            path.write_bytes(data)
            self.assertEqual(resource_preview(path, hashlib.sha256(data).hexdigest())['kind'], 'metadata')
            path.write_bytes(b'x' * (PREVIEW_BYTES + 1))
            self.assertEqual(resource_preview(path, 'unused')['kind'], 'metadata')

    def test_directory_preview_uses_manifest_and_image_is_typed(self):
        manifest = {'entries': [{'path': str(n)} for n in range(25)]}
        self.assertEqual(len(resource_preview(Path('.'), '', manifest)['entries']), 20)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'image.png'
            data = b'\x89PNG\r\n\x1a\n' + b'fixture'
            path.write_bytes(data)
            self.assertEqual(resource_preview(path, hashlib.sha256(data).hexdigest())['mime'], 'image/png')


if __name__ == '__main__':
    unittest.main()
