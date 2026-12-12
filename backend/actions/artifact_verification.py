"""Bounded artifact inspection in a disposable worker, under the existing executor."""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import posixpath
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from decimal import Decimal, InvalidOperation
import xml.etree.ElementTree as ET
import zipfile

from .file_inspection import hash_file, validate_path

MAX_PDF_BYTES = 40 * 1024 * 1024
MAX_XLSX_BYTES = 40 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED = 32 * 1024 * 1024
MAX_XLSX_PREVIEW_CELLS = 160
BUILTIN_XLSX_FORMATS = {0: 'General', 1: '0', 2: '0.00', 3: '#,##0', 4: '#,##0.00',
                        9: '0%', 10: '0.00%', 14: 'mm-dd-yy', 20: 'h:mm',
                        21: 'h:mm:ss', 22: 'm/d/yy h:mm'}
XLSX_NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
           'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
           'p': 'http://schemas.openxmlformats.org/package/2006/relationships'}


def _xlsx_coordinate(ref):
    match = re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6})', str(ref or '').upper())
    if not match:
        raise ValueError('Referencia de celda XLSX inválida')
    column = 0
    for char in match.group(1):
        column = column * 26 + ord(char) - 64
    row = int(match.group(2))
    if column > 16384 or row > 1048576:
        raise ValueError('Referencia de celda fuera de límites XLSX')
    return match.group(1), row


def _xlsx_unit(number_format):
    if not isinstance(number_format, str):
        return None
    match = re.search(r'"([^"\r\n]{1,16})"\s*$', number_format)
    return match.group(1).strip() or None if match else None


def _xlsx_decimal(value):
    if value in ('', None) or len(str(value)) > 64:
        return None
    try:
        number = Decimal(str(value))
        return number if number.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _verify_xlsx_sum(formula, cached_value, formula_unit, numeric_cells, occupied_cells):
    """Verify only a single-column SUM range over literal numeric cells; never execute workbook code."""
    match = re.fullmatch(r'\s*SUM\(\$?([A-Z]{1,3})\$?([1-9][0-9]{0,6}):\$?\1\$?([1-9][0-9]{0,6})\)\s*',
                         str(formula or ''), re.IGNORECASE)
    if not match:
        return {'status': 'unknown', 'reason': 'formula_outside_safe_sum_subset'}
    column = match.group(1).upper()
    first, last = int(match.group(2)), int(match.group(3))
    try:
        _xlsx_coordinate(f'{column}{first}')
        _xlsx_coordinate(f'{column}{last}')
    except ValueError:
        return {'status': 'unknown', 'reason': 'formula_range_out_of_bounds'}
    if last < first:
        return {'status': 'unknown', 'reason': 'formula_range_reversed'}
    if last - first > 20000:
        return {'status': 'unknown', 'reason': 'formula_range_exceeds_verification_limit'}
    values, units, missing_unit = [], set(), False
    for row in range(first, last + 1):
        ref = f'{column}{row}'
        if ref in occupied_cells and ref not in numeric_cells:
            return {'status': 'unknown', 'reason': 'range_contains_non_numeric_or_formula_cell'}
        if ref in numeric_cells:
            number, unit = numeric_cells[ref]
            values.append(number)
            if unit:
                units.add(unit)
            else:
                missing_unit = True
    if len(units) > 1 or (units and formula_unit and next(iter(units)) != formula_unit):
        return {'status': 'mismatch', 'reason': 'unit_mismatch', 'source_units': sorted(units),
                'result_unit': formula_unit}
    calculated = sum(values, Decimal(0))
    cached = _xlsx_decimal(cached_value)
    if cached is None:
        return {'status': 'unknown', 'reason': 'missing_or_non_numeric_cached_value'}
    if calculated != cached:
        return {'status': 'mismatch', 'reason': 'cached_total_differs',
                'calculated_total': str(calculated), 'cached_total': str(cached), 'unit': formula_unit}
    unit_status = ('verified' if units and not missing_unit and formula_unit and next(iter(units)) == formula_unit
                   else 'unknown')
    return {'status': 'verified', 'operation': 'SUM', 'range': f'{column}{first}:{column}{last}',
            'calculated_total': str(calculated), 'cached_total': str(cached), 'unit': formula_unit,
            'unit_status': unit_status,
            'formula_executed': False}


def inspect_pdf(raw):
    from pypdf import PdfReader
    path = validate_path(raw)
    with path.open('rb') as stream:
        content = stream.read(MAX_PDF_BYTES + 1)
    if len(content) > MAX_PDF_BYTES or not content.startswith(b'%PDF-'):
        raise ValueError('PDF inválido o mayor de 40 MiB')
    reader = PdfReader(io.BytesIO(content), strict=True)
    if reader.is_encrypted:
        raise ValueError('PDF cifrado: requiere una ruta explícita de desbloqueo')
    if not 1 <= len(reader.pages) <= 300:
        raise ValueError('Se admiten PDF de 1 a 300 páginas')
    pages, snippets = [], []
    for page in reader.pages:
        box = page.mediabox
        width, height = float(box.width), float(box.height)
        if not all(math.isfinite(v) and 0 < v <= 20000 for v in (width, height)):
            raise ValueError('Geometría de página inválida')
        # Reading each content stream catches broken objects; worker bounds parser time.
        contents = page.get_contents()
        if contents is not None and len(contents.get_data()) > 8 * 1024 * 1024:
            raise ValueError('Contenido de página mayor de 8 MiB')
        text = page.extract_text() or ''
        snippets.append(text[:max(0, 10000 - sum(map(len, snippets)))])
        pages.append({'width_pt': width, 'height_pt': height, 'rotation': page.rotation})
    digest = hash_file(raw, threading.Event())
    if digest['sha256'] != hashlib.sha256(content).hexdigest():
        raise ValueError('El PDF cambió durante la inspección')
    return {**digest, 'page_count': len(pages), 'pages': pages, 'text_excerpt': '\n'.join(snippets),
            'verification': 'pdf_structure_and_content', 'visual_render_verified': False}


def inspect_media(raw):
    path = validate_path(raw)
    executable = shutil.which('ffprobe')
    if not executable or not Path(executable).is_absolute():
        raise ValueError('ffprobe no está disponible en PATH')
    before = hash_file(str(path), threading.Event())
    completed = subprocess.run([executable, '-v', 'error', '-protocol_whitelist', 'file',
        '-show_entries', 'format=duration,format_name:stream=index,codec_type,codec_name,width,height,sample_rate,channels,duration',
        '-of', 'json', str(path)], stdin=subprocess.DEVNULL, capture_output=True,
        timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if completed.returncode or len(completed.stdout) > 128 * 1024:
        raise ValueError('ffprobe no pudo comprobar el archivo multimedia')
    data = json.loads(completed.stdout)
    duration = float(data.get('format', {}).get('duration', 0))
    streams = data.get('streams', [])
    if not math.isfinite(duration) or duration <= 0 or not 1 <= len(streams) <= 64:
        raise ValueError('El archivo no tiene duración positiva y pistas comprobables')
    if not any(row.get('codec_type') in ('audio', 'video') for row in streams):
        raise ValueError('No hay pistas de audio o vídeo')
    after = hash_file(str(path), threading.Event())
    if before != after:
        raise ValueError('El archivo multimedia sigue cambiando')
    return {**after, 'duration_seconds': duration, 'streams': streams,
            'format': data['format'].get('format_name'), 'verification': 'ffprobe_metadata',
            'full_decode_verified': False}


def _xlsx_xml(package, name, *, limit=8 * 1024 * 1024):
    data = package.read(name)
    upper = data.upper()
    if len(data) > limit or b'<!DOCTYPE' in upper or b'<!ENTITY' in upper:
        raise ValueError('XML XLSX excede el límite o contiene declaraciones no admitidas')
    return ET.fromstring(data)


def inspect_xlsx(raw):
    """Read bounded OOXML structure and verify a narrow SUM subset without executing formulas."""
    path = validate_path(raw)
    if path.suffix.casefold() != '.xlsx' or path.stat().st_size > MAX_XLSX_BYTES:
        raise ValueError('Selecciona un XLSX local de hasta 40 MiB')
    before = hash_file(str(path), threading.Event())
    sheets, total_cells, total_formulas = [], 0, 0
    formula_checks = {'verified': 0, 'mismatch': 0, 'unknown': 0, 'omitted': 0}
    with zipfile.ZipFile(path) as package:
        infos = package.infolist()
        names = [row.filename for row in infos]
        active_parts = ('xl/vbaProject.bin', 'xl/embeddings/', 'xl/activeX/', 'xl/externalLinks/')
        if (len(infos) > 1000 or len(set(names)) != len(names)
                or sum(row.file_size for row in infos) > MAX_XLSX_UNCOMPRESSED
                or any(name.startswith(active_parts) for name in names)
                or any(name.startswith(('/', '\\')) or '\\' in name
                       or any(part in ('.', '..') for part in name.split('/')) for name in names)):
            raise ValueError('Paquete XLSX excede límites o contiene rutas no válidas')
        if not {'xl/workbook.xml', 'xl/_rels/workbook.xml.rels'}.issubset(set(names)):
            raise ValueError('Falta estructura XLSX requerida')
        workbook = _xlsx_xml(package, 'xl/workbook.xml')
        relationships = _xlsx_xml(package, 'xl/_rels/workbook.xml.rels')
        if any(row.attrib.get('TargetMode') == 'External'
               for row in relationships.findall('p:Relationship', XLSX_NS)):
            raise ValueError('Relaciones externas de XLSX no admitidas')
        targets = {row.attrib.get('Id'): row.attrib.get('Target', '')
                   for row in relationships.findall('p:Relationship', XLSX_NS)}
        strings = []
        if 'xl/sharedStrings.xml' in names:
            shared = _xlsx_xml(package, 'xl/sharedStrings.xml', limit=MAX_XLSX_UNCOMPRESSED)
            strings = [''.join(item.itertext()) for item in shared.findall('s:si', XLSX_NS)]
            if len(strings) > 20000 or any(len(value) > 8192 for value in strings):
                raise ValueError('Tabla XLSX de texto compartido excede límites')
        formats, style_indexes = {}, []
        if 'xl/styles.xml' in names:
            style = _xlsx_xml(package, 'xl/styles.xml')
            formats = {int(row.attrib['numFmtId']): row.attrib.get('formatCode', '')
                       for row in style.findall('s:numFmts/s:numFmt', XLSX_NS)}
            if any(len(value) > 256 for value in formats.values()):
                raise ValueError('Formato de celda XLSX demasiado extenso')
            xfs = style.findall('s:cellXfs/s:xf', XLSX_NS)
            if len(xfs) > 4096:
                raise ValueError('Demasiados formatos XLSX')
            style_indexes = [int(row.attrib.get('numFmtId', '0')) for row in xfs]
        declared = workbook.findall('s:sheets/s:sheet', XLSX_NS)
        if not 1 <= len(declared) <= 50:
            raise ValueError('El libro debe contener de 1 a 50 hojas')
        for sheet in declared:
            name = sheet.attrib.get('name', '')
            rel_id = sheet.attrib.get('{' + XLSX_NS['r'] + '}id')
            target = targets.get(rel_id, '')
            if '\\' in target or any(part == '..' for part in target.split('/')):
                raise ValueError('La hoja XLSX contiene una ruta de relación no permitida')
            target = posixpath.normpath(target.lstrip('/') if target.startswith('/') else posixpath.join('xl', target))
            if (not name or len(name) > 128 or not target.startswith('xl/worksheets/') or target not in names):
                raise ValueError('Referencia de hoja XLSX ausente o fuera de worksheets')
            root = _xlsx_xml(package, target)
            dimension = root.find('s:dimension', XLSX_NS)
            cells = root.findall('s:sheetData/s:row/s:c', XLSX_NS)
            total_cells += len(cells)
            if total_cells > 20000:
                raise ValueError('El libro supera 20000 celdas')
            preview, formulas, numeric_cells, occupied_cells = [], 0, {}, set()
            for cell in cells:
                value = cell.findtext('s:v', '', XLSX_NS)
                kind = cell.attrib.get('t', 'n')
                if kind == 's':
                    index = int(value)
                    if not 0 <= index < len(strings):
                        raise ValueError('Índice XLSX de texto compartido inválido')
                    value = strings[index]
                elif kind == 'inlineStr':
                    inline = cell.find('s:is', XLSX_NS)
                    value = ''.join(inline.itertext()) if inline is not None else ''
                elif kind == 'b':
                    value = value == '1'
                elif kind not in ('n', 'str', 'e'):
                    raise ValueError('Tipo de celda XLSX no admitido')
                formula = cell.findtext('s:f', None, XLSX_NS)
                if formula is not None:
                    if len(formula) > 512:
                        raise ValueError('Fórmula XLSX supera el límite de inspección')
                    formulas += 1
                style_id = int(cell.attrib.get('s', '0'))
                if style_id >= len(style_indexes) and style_id != 0:
                    raise ValueError('Índice XLSX de formato inválido')
                num_fmt = style_indexes[style_id] if style_indexes else 0
                record = {'cell': cell.attrib.get('r', ''), 'type': kind, 'value': value,
                          'formula': formula, 'number_format_id': num_fmt,
                          'number_format': formats.get(num_fmt, BUILTIN_XLSX_FORMATS.get(num_fmt))}
                if not record['cell'] or len(record['cell']) > 32 or len(str(value)) > 256:
                    raise ValueError('Celda XLSX inválida o demasiado grande')
                column, row = _xlsx_coordinate(record['cell'])
                occupied_cells.add(f'{column}{row}')
                if formula is None and kind == 'n':
                    number = _xlsx_decimal(value)
                    if number is not None:
                        numeric_cells[f'{column}{row}'] = (number, _xlsx_unit(record['number_format']))
                if len(preview) < min(20, MAX_XLSX_PREVIEW_CELLS - sum(len(item['cells']) for item in sheets)):
                    preview.append(record)
            for record in preview:
                if record['formula'] is None:
                    continue
                if formula_checks['verified'] + formula_checks['mismatch'] + formula_checks['unknown'] >= MAX_XLSX_PREVIEW_CELLS:
                    formula_checks['omitted'] += 1
                    continue
                check = _verify_xlsx_sum(record['formula'], record['value'], _xlsx_unit(record['number_format']),
                                         numeric_cells, occupied_cells)
                record['formula_check'] = check
                formula_checks[check['status']] += 1
            total_formulas += formulas
            sheets.append({'name': name, 'state': sheet.attrib.get('state', 'visible'),
                'range': dimension.attrib.get('ref') if dimension is not None else None,
                'cell_count': len(cells), 'formula_count': formulas, 'cells': preview,
                'preview_truncated': len(cells) > len(preview)})
    after = hash_file(str(path), threading.Event())
    if after != before:
        raise ValueError('El XLSX cambió durante la inspección')
    return {**after, 'sheet_count': len(sheets), 'cell_count': total_cells,
        'formula_count': total_formulas, 'formula_checks': formula_checks, 'sheets': sheets,
        'verification': 'ooxml_structure_and_bounded_sum_formula_checks',
        'formulas_evaluated': False, 'safe_subset_formula_verification': True,
        'semantic_accuracy_verified': False}


def run_inspector(kind, path, cancelled=None):
    from backend.inference.process_manager import spawn_managed_process, terminate_process_tree
    if kind not in ('pdf', 'media', 'ifc', 'ocr', 'xlsx'):
        raise ValueError('Inspección no registrada')
    cancelled = cancelled or threading.Event()
    validate_path(path)
    if cancelled.is_set():
        raise ValueError('Inspección cancelada')
    command = ([sys.executable, '--artifact-worker'] if getattr(sys, 'frozen', False)
               else [sys.executable, '-m', 'backend.actions.artifact_verification'])
    process, job = spawn_managed_process(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    payload = json.dumps({'kind': kind, 'path': path}).encode()
    deadline = time.monotonic() + 25
    try:
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            from backend.inference.process_manager import JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation
            kernel = ctypes.windll.kernel32
            kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
            inside = wintypes.BOOL()
            if not job or not job.handle or not kernel.IsProcessInJob(process._handle, job.handle, ctypes.byref(inside)) or not inside.value:
                raise ValueError('El inspector no está dentro de su proceso supervisado')
            limit = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            limit.BasicLimitInformation.LimitFlags = 0x2000 | 0x200  # kill-on-close, aggregate job memory
            limit.JobMemoryLimit = 1024 * 1024 * 1024
            if not kernel.SetInformationJobObject(job.handle, JobObjectExtendedLimitInformation, ctypes.byref(limit), ctypes.sizeof(limit)):
                raise ValueError('No se pudo limitar la memoria del inspector')
        while True:
            if cancelled.is_set() or time.monotonic() >= deadline:
                raise TimeoutError('Inspección cancelada o fuera de plazo')
            try:
                stdout, stderr = process.communicate(payload, timeout=.1)
                break
            except subprocess.TimeoutExpired:
                payload = None
        if len(stdout) > 256 * 1024 or len(stderr) > 256 * 1024:
            raise ValueError('La inspección excedió el límite de salida')
        result = json.loads(stdout)
        if process.returncode or not result.get('success'):
            raise ValueError(result.get('error', 'Fallo de inspección'))
        return result['output']
    finally:
        terminate_process_tree(process, job)


class ArtifactInspectTool:
    version = '1.0.0'

    def __init__(self, kind):
        if kind not in ('pdf', 'media', 'ocr', 'xlsx'):
            raise ValueError('Inspección no registrada')
        self.kind, self.name = kind, 'artifact_' + kind
        self.description = 'Inspect a selected local ' + kind + ' and return bounded evidence'

    def verify_preconditions(self, inputs):
        try:
            if not isinstance(inputs, dict) or set(inputs) != {'path'}:
                raise ValueError('Indica sólo path')
            validate_path(inputs['path'])
            if self.kind == 'media' and not shutil.which('ffprobe'):
                raise ValueError('ffprobe no está instalado/configurado')
            return True, 'Archivo local y lector comprobados'
        except (ValueError, OSError, TypeError) as exc:
            return False, str(exc)

    def execute(self, inputs):
        return self.execute_cancellable(inputs, None, threading.Event())

    def execute_cancellable(self, inputs, workspace_root, cancelled):
        from .tools import ToolResult
        try:
            valid, reason = self.verify_preconditions(inputs)
            if not valid:
                raise ValueError(reason)
            from .tools import artifact_path_error
            selected = Path(inputs['path'])
            if (not selected.is_absolute() or artifact_path_error(str(selected))
                    or selected.resolve(strict=True) != selected.absolute()):
                raise PermissionError('El artefacto debe ser el archivo exacto seleccionado, sin enlaces ni rutas indirectas')
            output = run_inspector(self.kind, inputs['path'], cancelled)
            # Independently bind the worker receipt to a fresh stable read at the
            # executor boundary; a successful worker response alone is not proof.
            current = hash_file(inputs['path'], cancelled)
            if current['sha256'] != output.get('sha256') or current['bytes'] != output.get('bytes'):
                raise ValueError('El artefacto cambió después de la inspección')
            return ToolResult(True, output=output, evidence={'verification': output['verification']})
        except Exception as exc:
            return ToolResult(False, error=str(exc)[:600], evidence={'cancelled': cancelled.is_set()})

    def verify_postconditions(self, inputs, result):
        try:
            valid = bool(result.success and hash_file(inputs['path'], threading.Event())['sha256'] == result.output['sha256'])
            return valid, 'Archivo inspeccionado sin cambios' if valid else 'No se verificó el archivo'
        except (ValueError, OSError, KeyError) as exc:
            return False, str(exc)


def worker_main():
    try:
        request = json.loads(sys.stdin.buffer.read(4097))
        if set(request) != {'kind', 'path'} or request['kind'] not in ('pdf', 'media', 'ifc', 'ocr', 'xlsx'):
            raise ValueError('Solicitud de inspector inválida')
        from .ifc_inventory import inspect_ifc
        from .local_ocr import inspect_ocr
        output = {'pdf': inspect_pdf, 'media': inspect_media, 'ifc': inspect_ifc, 'ocr': inspect_ocr,
                  'xlsx': inspect_xlsx}[request['kind']](request['path'])
        result = {'success': True, 'output': output}
    except Exception as exc:
        result = {'success': False, 'error': str(exc)[:600]}
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return 0 if result['success'] else 1


if __name__ == '__main__':
    raise SystemExit(worker_main())
