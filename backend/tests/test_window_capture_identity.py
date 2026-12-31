"""A capture of one window never shows the window that covers it (AXX once got Chrome's picture for its own window)."""
import base64
import io
import os
import tkinter
import unittest
from unittest.mock import patch

from PIL import Image

from backend.actions import native_capture, windows_automation as uia


@unittest.skipUnless(os.name == 'nt', 'Windows only')
class WindowCaptureIdentityTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tkinter.Tk()
        except tkinter.TclError as exc:
            self.skipTest(f'No interactive desktop: {exc}')
        self.addCleanup(self.root.destroy)
        user, _ = native_capture._win32_gdi()
        user.GetAncestor.restype = native_capture.W.HWND
        self.user = user
        self.below = self.window('#0000ff')
        self.cover = self.window('#ff0000')
        self.root.withdraw()
        self.pump()

    def window(self, color):
        top = tkinter.Toplevel(self.root, bg=color)
        top.overrideredirect(True)
        top.attributes('-topmost', True)
        top.geometry('120x80+40+40')
        return top

    def pump(self):
        for _ in range(15):
            self.root.update()
            self.root.after(10)

    def capture(self):
        hwnd = self.user.GetAncestor(self.below.winfo_id(), 2)
        shot = native_capture.capture_window_fast(hwnd, os.getpid(), uia.process_started(os.getpid()))
        pixel = Image.open(io.BytesIO(base64.b64decode(shot['jpeg']))).convert('RGB').getpixel((shot['width'] // 2, shot['height'] // 2))
        return shot['capture_method'], pixel

    def test_a_covered_window_is_refused_when_only_the_screen_could_be_copied(self):
        self.cover.lift()
        self.pump()
        with patch.object(self.user, 'PrintWindow', return_value=0):
            with self.assertRaisesRegex(ValueError, 'otra la tapa'):
                self.capture()
            self.cover.withdraw()
            self.pump()
            method, (red, _, blue) = self.capture()
        self.assertEqual(method, 'bitblt')
        self.assertTrue(blue > 200 and red < 60, (red, blue))


if __name__ == '__main__':
    unittest.main()
