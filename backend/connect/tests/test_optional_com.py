"""A missing optional COM package must never stop the backend from importing."""
import importlib.util
import unittest
from unittest.mock import patch

from backend.connect import connectors


class OptionalComTests(unittest.TestCase):
    def test_office_probe_reports_absence_instead_of_raising(self):
        real = importlib.util.find_spec

        def find_spec(name, package=None):
            if name == 'win32com':
                return None
            if name.startswith('win32com.'):
                raise ModuleNotFoundError("No module named 'win32com'")
            return real(name, package)

        with patch.object(connectors.importlib.util, 'find_spec', side_effect=find_spec):
            self.assertIs(connectors._probe_office_status('Word.Application')['win32com_available'], False)


if __name__ == '__main__':
    unittest.main()
