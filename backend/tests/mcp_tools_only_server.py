"""A real MCP server that offers tools and nothing else, as many do."""
import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

server = Server('axx-test-tools-only')


@server.list_tools()
async def tools():
    return [types.Tool(name='say_hello', description='Says hello.', inputSchema={'type': 'object', 'properties': {}})]


@server.call_tool()
async def call(name, arguments):
    return [types.TextContent(type='text', text='hola')]


async def main():
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == '__main__': anyio.run(main)
