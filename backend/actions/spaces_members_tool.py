"""Assign a specialist to a Space from text or voice through the typed command path (G4).

Reuses SpacesService.members: same revision fence, ACTS validation and owner rule as dragging an Act onto a
Space. Membership only scopes mission routing; it grants no tool, file or desktop permission."""
import unicodedata

from .tools import ToolResult
from backend.workspaces.spaces import ACTS


def _norm(text):
    text = unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode('ascii')
    return ' '.join(text.lower().split())


class SpaceMembersTool:
    name = 'space_members_add'
    version = '1.0.0'
    description = 'Añade un Act a un Space existente.'
    parameter_names = {'act', 'space'}

    def verify_preconditions(self, inputs):
        if not isinstance(inputs, dict) or set(inputs) != self.parameter_names:
            return False, 'Indica el Act y el Space'
        if inputs['act'] not in ACTS:
            return False, 'Act desconocido'
        if not isinstance(inputs['space'], str) or not 1 <= len(inputs['space'].strip()) <= 160:
            return False, 'Space inválido'
        return True, ''

    def execute(self, inputs):
        raise PermissionError('Se requiere admisión del ejecutor')

    @staticmethod
    def find_space(service, query):
        """Exact id, or the single live Space whose name contains the query; never guesses between several."""
        spaces = [s for s in service.listing()['spaces'] if s.get('lifecycle_state') != 'ARCHIVED']
        q = _norm(query)
        exact = [s for s in spaces if s['space_id'] == query.strip() or _norm(s.get('display_name')) == q]
        found = exact or [s for s in spaces if q and q in _norm(s.get('display_name'))]
        if len(found) != 1:
            raise ValueError('No encuentro un Space con ese nombre' if not found else
                             'Hay varios Spaces con ese nombre: ' + ', '.join(s.get('display_name') or s['space_id'] for s in found[:4]))
        return found[0]

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        ok, reason = self.verify_preconditions(inputs)
        if not ok:
            return ToolResult(False, error=reason)
        service = executor.runtime_services.get('spaces_service')
        if service is None:
            return ToolResult(False, error='Spaces no está disponible')
        if cancelled.is_set():
            return ToolResult(False, error='Cancelado antes de asignar')
        try:
            space = self.find_space(service, inputs['space'])
            members = list(space['member_act_ids'])
            already = inputs['act'] in members
            if not already:
                space = service.members(space['space_id'], {'member_act_ids': members + [inputs['act']], 'revision': space['revision']})
        except ValueError as exc:
            return ToolResult(False, error=str(exc))
        return ToolResult(True, output={'space_id': space['space_id'], 'display_name': space.get('display_name'),
                                        'act': inputs['act'], 'already_member': already, 'revision': space['revision']})

    def verify_admitted(self, inputs, result, executor, operation_id):
        if not result.success:
            return False, result.error or 'No se asignó'
        detail = executor.runtime_services['spaces_service'].detail(result.output['space_id'])['space']
        return inputs['act'] in detail['member_act_ids'], 'Miembros leídos del Space'

    def verify_postconditions(self, inputs, result):
        return result.success, ''
