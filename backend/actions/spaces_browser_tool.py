"""Reviewed entry point for leased, isolated Space browsers."""
from .tools import BaseTool


class SpacesBrowserTool(BaseTool):
    name = 'browser_space_control'
    version = '1.0.0'
    description = 'Control a leased, isolated headless Space browser'

    def verify_preconditions(self, inputs):
        from backend.workspaces.browser_sessions import BrowserSpaceTool
        return BrowserSpaceTool(None).verify_preconditions(inputs)

    def execute(self, inputs):
        raise PermissionError('Browser actions require ActionExecutor admission')

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        from backend.workspaces.browser_sessions import BrowserSpaceTool
        manager = executor.runtime_services.get('spaces_browser_manager')
        if manager is None:
            raise RuntimeError('Space browser service is unavailable')
        return BrowserSpaceTool(manager).execute_admitted(inputs, workspace_root, cancelled, executor, operation_id)

    def verify_postconditions(self, inputs, result):
        return result.success, '' if result.success else 'Browser effect requires reconciliation'
