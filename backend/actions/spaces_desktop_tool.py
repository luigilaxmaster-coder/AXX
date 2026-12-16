"""Desktop control admitted through the same approval authority as other Space tools."""
from .tools import BaseTool, ToolResult
from backend.workspaces.desktop_spaces import OPERATIONS, validate_operation


class SpacesDesktopTool(BaseTool):
    name = 'desktop_space_control'
    parameter_names = {'session_id','owner_run_id','fencing_token','operation','parameters'}

    def verify_preconditions(self, inputs):
        try:
            if set(inputs) != self.parameter_names: raise ValueError('Campos de escritorio inválidos')
            if not all(isinstance(inputs[k],str) and len(inputs[k]) == 32 for k in ('session_id','owner_run_id')):
                raise ValueError('Identidad inválida')
            if type(inputs['fencing_token']) is not int or inputs['fencing_token'] < 1: raise ValueError('Token inválido')
            validate_operation(inputs['operation'], inputs['parameters'])
            return True, ''
        except (TypeError, ValueError) as exc:
            return False, str(exc)

    def execute(self, inputs):
        raise PermissionError('Se requiere admisión del ejecutor')

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        receipt = executor.get_operation(operation_id)
        if (not receipt or receipt['state'] != 'running' or receipt['tool_name'] != self.name
                or receipt.get('inputs') != inputs or receipt.get('delivery_mode') != 'background'):
            raise PermissionError('Operación sin admisión')
        ok, reason = self.verify_preconditions(inputs)
        if not ok: raise ValueError(reason)
        if cancelled.is_set(): return ToolResult(False, error='Cancelado antes del despacho')
        manager = executor.runtime_services.get('spaces_desktop_manager')
        if manager is None: raise RuntimeError('Escritorio no disponible')
        try: result = manager.execute(inputs)
        except Exception as exc: return ToolResult(False, error=str(exc), evidence={'effect_uncertain':True})
        confirmed = result.get('state') in ('confirmed','stopped') and inputs['operation'] in ('start','launch','stop','transfer','export')
        return ToolResult(confirmed, output=result, evidence={'effect_uncertain':not confirmed,
                          'verification':'desktop_readback' if confirmed else 'dispatch_only'})

    def verify_postconditions(self, inputs, result):
        return result.success, '' if result.success else 'El efecto requiere revisión'
