"""Official SDK transport for an explicitly selected project turn with per-tool review."""
import asyncio
import json
import os
import time
from .session_transport import claude_executable, claude_environment


def run(target, message, cancel, deadline, emit, request_permission, usage_update=None):
    from claude_agent_sdk import (ClaudeSDKClient, ClaudeAgentOptions, AssistantMessage,
                                  TextBlock, ResultMessage, RateLimitEvent, PermissionResultAllow, PermissionResultDeny)
    executable = claude_executable()
    if not executable: raise RuntimeError('La CLI oficial de Claude Code no está instalada.')
    clean = claude_environment()
    # SDK env merges with the process env: explicitly clear excluded credential routes.
    env = {key: '' for key in os.environ if key not in clean}
    env.update(clean)

    async def permission(name, arguments, context):
        approved = await asyncio.to_thread(request_permission, name, arguments)
        return PermissionResultAllow(updated_input=arguments) if approved else PermissionResultDeny(message='No aprobado desde Axx.', interrupt=cancel.is_set())

    options = ClaudeAgentOptions(cli_path=executable, cwd=target['cwd'], resume=target['session_id'],
        tools=['Read', 'Glob', 'Grep', 'Edit', 'Write', 'Bash'], allowed_tools=[],
        permission_mode='default', can_use_tool=permission, setting_sources=[],
        strict_mcp_config=True, mcp_servers={}, env=env,
        settings=json.dumps({'disableAllHooks':True,'permissions':{'ask':['*']}}),
        extra_args={'disable-slash-commands':None,'no-chrome':None}, max_turns=20, max_buffer_size=1024*1024)

    async def work():
        response = ''
        async with ClaudeSDKClient(options=options) as client:
            await client.query(message, session_id=target['session_id'])
            async for item in client.receive_response():
                if cancel.is_set(): raise RuntimeError('Solicitud detenida; no se repetirá automáticamente.')
                if isinstance(item, RateLimitEvent):
                    if item.session_id != target['session_id']:
                        raise RuntimeError('Claude informó uso de otra conversación.')
                    if usage_update:
                        from .session_transport import claude_usage
                        usage_update(claude_usage({'rate_limit_info': item.rate_limit_info.raw}))
                elif isinstance(item, AssistantMessage):
                    for block in item.content:
                        if isinstance(block, TextBlock):
                            if len(response)+len(block.text)>512*1024: raise RuntimeError('Respuesta demasiado grande.')
                            response+=block.text;emit(block.text)
                elif isinstance(item, ResultMessage):
                    if item.session_id != target['session_id'] or item.is_error:
                        raise RuntimeError('Claude no confirmó el resultado en la conversación elegida.')
                    return item.result or response
        raise RuntimeError('Claude terminó sin confirmar el resultado.')

    async def bounded():
        task=asyncio.create_task(work())
        try:
            while not task.done():
                if cancel.is_set(): raise RuntimeError('Solicitud detenida; no se repetirá automáticamente.')
                if time.monotonic()>=deadline: raise TimeoutError('Plazo agotado; comprueba el resultado antes de reenviar.')
                await asyncio.sleep(.1)
            return await task
        finally:
            if not task.done(): task.cancel()
            await asyncio.gather(task,return_exceptions=True)
    return asyncio.run(bounded())
