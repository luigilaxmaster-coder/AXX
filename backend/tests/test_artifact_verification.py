import hashlib
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

from backend.actions.artifact_verification import ArtifactInspectTool, inspect_pdf, inspect_xlsx, run_inspector
from backend.actions.executor import ActionExecutor
from backend.commands import ApprovalRequired, CommandService


class ArtifactVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def pdf(self, name='sheet.pdf', encrypted=False):
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(width=841.89, height=1190.55)
        if encrypted:
            writer.encrypt('private')
        target = self.root / name
        with target.open('wb') as stream:
            writer.write(stream)
        return target

    def xlsx(self, name='workbook.xlsx'):
        target = self.root / name
        parts = {
            '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
            'xl/workbook.xml': ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                '<sheet name="Costs" sheetId="1" r:id="rId1"/></sheets></workbook>'),
            'xl/_rels/workbook.xml.rels': ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Target="worksheets/sheet1.xml" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/></Relationships>'),
            'xl/styles.xml': ('<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<numFmts count="1"><numFmt numFmtId="164" formatCode="0.00 &quot;kg&quot;"/></numFmts>'
                '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'),
            'xl/worksheets/sheet1.xml': ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<dimension ref="A1:B2"/><sheetData><row r="1">'
                '<c r="A1" t="inlineStr"><is><t>Weight</t></is></c>'
                '<c r="B1" t="inlineStr"><is><t>Total</t></is></c></row><row r="2">'
                '<c r="A2" s="1"><v>2.5</v></c><c r="B2" s="1"><f>SUM(A2:A2)</f><v>2.5</v></c>'
                '</row></sheetData></worksheet>'),
        }
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as package:
            for path, content in parts.items():
                package.writestr(path, content)
        return target

    def test_pdf_dimensions_hash_and_worker(self):
        path = self.pdf()
        result = run_inspector('pdf', str(path))
        self.assertEqual(result['page_count'], 1)
        self.assertAlmostEqual(result['pages'][0]['width_pt'], 841.89)
        self.assertEqual(len(result['sha256']), 64)
        self.assertFalse(result['visual_render_verified'])

    def test_executor_registers_real_pdf_evidence(self):
        with ActionExecutor(self.root / 'state.db', self.root) as executor:
            result = executor.execute_action('artifact_pdf', {'path': str(self.pdf())})
            self.assertTrue(result['postconditions_passed'], result)
            self.assertEqual(result['state'], 'succeeded')

    def test_encrypted_broken_and_non_pdf_rejected(self):
        with self.assertRaises(ValueError):
            inspect_pdf(str(self.pdf('locked.pdf', True)))
        target = self.root / 'bad.pdf'
        for data in (b'<html>login</html>', b'%PDF-1.7\nbroken'):
            target.write_bytes(data)
            self.assertFalse(ArtifactInspectTool('pdf').execute({'path': str(target)}).success)

    def test_cancelled_before_read_and_unknown_fields(self):
        event = threading.Event(); event.set()
        tool = ArtifactInspectTool('pdf')
        path = str(self.pdf())
        self.assertFalse(tool.execute_cancellable({'path': path}, self.root, event).success)
        self.assertFalse(tool.verify_preconditions({'path': path, 'script': 'x'})[0])

    def test_changed_file_invalidates_postcondition(self):
        path = self.pdf()
        tool = ArtifactInspectTool('pdf')
        result = tool.execute_cancellable({'path': str(path)}, self.root, threading.Event())
        self.assertTrue(result.success)
        path.write_bytes(b'changed')
        self.assertFalse(tool.verify_postconditions({'path': str(path)}, result)[0])

    def test_command_service_approval_exact_path_binding_and_executor_receipt(self):
        workspace = self.root / 'artifacts'
        workspace.mkdir()
        selected = workspace / 'approved.pdf'
        self.pdf().replace(selected)
        with ActionExecutor(self.root / 'state.db', workspace) as executor:
            commands = CommandService(executor)
            self.addCleanup(commands.close)
            prepared = commands.prepare('axx.artifact.pdf', {'path': str(selected)}, operation_id='artifact-read')
            self.assertTrue(prepared['requires_approval'])
            with self.assertRaises(ApprovalRequired):
                commands.execute('artifact-read')
            result = commands.execute('artifact-read', approved=True)
            self.assertEqual(result['state'], 'succeeded', result)
            self.assertTrue(result['postconditions_passed'])
            self.assertEqual(result['command_id'], 'axx.artifact.pdf')
            action = executor.get_operation('cmd-' + hashlib.sha256(b'artifact-read').hexdigest())
            self.assertEqual(action['state'], 'succeeded')
            self.assertEqual(action['evidence']['verification'], 'pdf_structure_and_content')
            self.assertEqual(action['output']['sha256'], result['output']['sha256'])
            outside = self.root / 'outside.pdf'
            self.pdf('outside-source.pdf').replace(outside)
            outside_read = commands.prepare('axx.artifact.pdf', {'path': str(outside)}, operation_id='outside-read')
            self.assertTrue(outside_read['requires_approval'])
            with self.assertRaises(ApprovalRequired):
                commands.execute('outside-read')

    def test_xlsx_worker_preserves_cells_formulas_units_and_command_receipt(self):
        workspace = self.root / 'artifacts'
        workspace.mkdir()
        selected = self.xlsx().replace(workspace / 'approved.xlsx')
        with ActionExecutor(self.root / 'xlsx-state.db', workspace) as executor:
            commands = CommandService(executor)
            self.addCleanup(commands.close)
            prepared = commands.prepare('axx.artifact.xlsx', {'path': str(selected)}, operation_id='xlsx-read')
            self.assertTrue(prepared['requires_approval'])
            with self.assertRaises(ApprovalRequired):
                commands.execute('xlsx-read')
            result = commands.execute('xlsx-read', approved=True)
            self.assertEqual(result['state'], 'succeeded', result)
            self.assertTrue(result['postconditions_passed'])
            self.assertEqual(result['output']['sheet_count'], 1)
            self.assertEqual(result['output']['formula_count'], 1)
            cells = result['output']['sheets'][0]['cells']
            weight = next(cell for cell in cells if cell['cell'] == 'A2')
            total = next(cell for cell in cells if cell['cell'] == 'B2')
            self.assertEqual(weight['number_format'], '0.00 "kg"')
            self.assertEqual(total['formula'], 'SUM(A2:A2)')
            self.assertEqual(total['value'], '2.5')
            self.assertEqual(total['formula_check'], {
                'status': 'verified', 'operation': 'SUM', 'range': 'A2:A2',
                'calculated_total': '2.5', 'cached_total': '2.5', 'unit': 'kg',
                'unit_status': 'verified', 'formula_executed': False})
            self.assertEqual(result['output']['formula_checks'],
                             {'verified': 1, 'mismatch': 0, 'unknown': 0, 'omitted': 0})
            self.assertFalse(result['output']['formulas_evaluated'])
            self.assertEqual(result['evidence']['verification'], 'ooxml_structure_and_bounded_sum_formula_checks')
            self.assertEqual(result['output']['sha256'], executor.get_operation(
                'cmd-' + hashlib.sha256(b'xlsx-read').hexdigest())['output']['sha256'])

    def test_xlsx_sum_checker_reports_cached_total_mismatch(self):
        source = self.xlsx()
        target = self.root / 'wrong-total.xlsx'
        with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as forged:
            for item in original.infolist():
                content = original.read(item.filename)
                if item.filename == 'xl/worksheets/sheet1.xml':
                    content = content.replace(b'<f>SUM(A2:A2)</f><v>2.5</v>',
                                              b'<f>SUM(A2:A2)</f><v>9.5</v>')
                forged.writestr(item.filename, content)
        result = inspect_xlsx(str(target))
        total = next(cell for cell in result['sheets'][0]['cells'] if cell['cell'] == 'B2')
        self.assertEqual(total['formula_check']['status'], 'mismatch')
        self.assertEqual(total['formula_check']['reason'], 'cached_total_differs')
        self.assertEqual(total['formula_check']['calculated_total'], '2.5')
        self.assertEqual(total['formula_check']['cached_total'], '9.5')

    def test_xlsx_formula_outside_safe_subset_is_unknown(self):
        source = self.xlsx()
        target = self.root / 'unsupported-formula.xlsx'
        with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as forged:
            for item in original.infolist():
                content = original.read(item.filename)
                if item.filename == 'xl/worksheets/sheet1.xml':
                    content = content.replace(b'<f>SUM(A2:A2)</f>', b'<f>SUM(A2:A2)+1</f>')
                forged.writestr(item.filename, content)
        result = inspect_xlsx(str(target))
        total = next(cell for cell in result['sheets'][0]['cells'] if cell['cell'] == 'B2')
        self.assertEqual(total['formula_check']['status'], 'unknown')
        self.assertEqual(total['formula_check']['reason'], 'formula_outside_safe_sum_subset')

    def test_xlsx_rejects_relationship_path_traversal(self):
        source = self.xlsx()
        target = self.root / 'traversal.xlsx'
        with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as forged:
            for item in original.infolist():
                content = original.read(item.filename)
                if item.filename == 'xl/_rels/workbook.xml.rels':
                    content = content.replace(b'worksheets/sheet1.xml', b'worksheets/../worksheets/sheet1.xml')
                forged.writestr(item.filename, content)
        with self.assertRaisesRegex(ValueError, 'relación no permitida'):
            inspect_xlsx(str(target))


if __name__ == '__main__':
    unittest.main()
