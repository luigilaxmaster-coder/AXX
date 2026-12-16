"""Approval-gated Cua semantic invocation for a leased Windows window."""
from .tools import BaseTool, ToolResult


class SpacesCuaTool(BaseTool):
    name = 'spaces_cua_invoke'
    version = '1.0.0'
    description = 'Invoke an observed control in a leased window through Cua'
    fields = {'owner_run_id', 'fencing_token', 'window_key', 'hwnd', 'pid', 'control_id', 'postcondition'}

    def verify_preconditions(self, inputs):
        if not isinstance(inputs, dict) or set(inputs) != self.fields:
            return False, 'Invalid Cua fields'
        for key, limit in (('owner_run_id',160), ('window_key',300), ('control_id',160)):
            if not isinstance(inputs[key], str) or not 1 <= len(inputs[key]) <= limit:
                return False, 'Invalid Cua identity'
        for key in ('fencing_token','hwnd','pid'):
            if type(inputs[key]) is not int or not 1 <= inputs[key] <= 9007199254740991:
                return False, 'Invalid Cua identifier'
        post = inputs['postcondition']
        if (not isinstance(post, dict) or set(post) != {'automation_id','field','equals'}
                or post['field'] not in ('value','label') or not isinstance(post['automation_id'], str)
                or not 1 <= len(post['automation_id']) <= 160 or not isinstance(post['equals'], str)
                or len(post['equals']) > 512):
            return False, 'Observable Cua postcondition required'
        return True, ''

    def execute(self, inputs):
        raise PermissionError('Cua requires ActionExecutor admission')

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        receipt = executor.get_operation(operation_id)
        if (not receipt or receipt['state'] != 'running' or receipt['tool_name'] != self.name
                or receipt.get('inputs') != inputs or receipt.get('delivery_mode') != 'background'):
            raise PermissionError('Cua operation was not admitted')
        ok, reason = self.verify_preconditions(inputs)
        if not ok:
            raise ValueError(reason)
        router = executor.runtime_services.get('spaces_interaction_router')
        if router is None:
            raise RuntimeError('Space interaction service unavailable')
        result = router.invoke_cua_admitted(**inputs, operation_id=operation_id, cancelled=cancelled)
        confirmed = bool(result.get('verified'))
        return ToolResult(confirmed, output=result, evidence={'effect_uncertain': not confirmed})

    def verify_postconditions(self, inputs, result):
        return result.success, '' if result.success else 'Cua effect requires reconciliation'
