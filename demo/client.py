"""A deterministic MCP client for the CLI and the local demo panel."""
import argparse
import asyncio
import json
import os
import sys
from uuid import uuid4

from mcp import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters
from server.domain.checklist import Conflict, database_path, ROOT


async def call(user, tool, arguments, session=None):
    env = {"DEMO_USER": user, "DEMO_DB": str(database_path())}
    if "PYTHONPATH" in os.environ:
        env["PYTHONPATH"] = os.environ["PYTHONPATH"]
    if session:
        env["DEMO_SESSION"] = session
    params = StdioServerParameters(command=sys.executable, args=["-m", "server.mcp.app"],
                                   env=env, cwd=str(ROOT))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as client:
            await client.initialize()
            result = await client.call_tool(tool, arguments)
    if result.is_error or not isinstance(result.structured_content, dict):
        raise Conflict("工具未能完成操作，请核对原操作号及清单状态")
    return result.structured_content


async def run(user, mode, operation_id, session=None):
    if mode == "query":
        return await call(user, "list_items", {}, session)
    if mode == "receipt":
        return await call(user, "get_operation", {"operation_id": operation_id}, session)
    title, note = {
        "create": ("整理阅读笔记", "归纳本周读完的三篇文章"),
        "preview": ("准备周会", "汇总本周进展，补充下周安排"),
    }[mode]
    return await call(user, mode + "_item", {
        "operation_id": operation_id, "title": title, "note": note,
    }, session)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["query", "preview", "create", "receipt"])
    parser.add_argument("--user", choices=["alice", "bob"], default="alice")
    parser.add_argument("--operation-id")
    args = parser.parse_args()
    if args.mode == "receipt" and not args.operation_id:
        parser.error("receipt requires --operation-id")
    result = asyncio.run(run(args.user, args.mode, args.operation_id or str(uuid4())))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
