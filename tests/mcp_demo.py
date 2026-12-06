import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
async def main():
    async with streamablehttp_client('http://127.0.0.1:17869/mcp') as (r,w,_):
        async with ClientSession(r,w) as s:
            await s.initialize()
            print(await s.list_tools())
            print(await s.call_tool('get_state',{}))
            print(await s.call_tool('gesture',{'name':'nod'}))
asyncio.run(main())
