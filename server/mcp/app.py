"""Local stdio server. The launching process chooses the synthetic principal."""
import os
from functools import wraps
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from server.domain.checklist import (
    Checklist, Conflict, Draft, Note, OperationId, OperationMissing, Title, initialize,
)

server = MCPServer("personal-checklist", log_level="ERROR")


def checked(func):
    """Expose expected tool failures without logging them as server crashes."""
    @wraps(func)
    def invoke(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ValidationError:
            raise ToolError("无效的清单内容") from None
        except (Conflict, PermissionError, OperationMissing) as exc:
            raise ToolError(str(exc)) from None
    return invoke


def current():
    return Checklist(os.environ["DEMO_USER"], os.getenv("DEMO_SESSION"))


@server.tool()
@checked
def list_items() -> dict[str, Any]:
    """List the caller's saved items."""
    return {"items": current().snapshot()["items"]}


@server.tool()
@checked
def preview_item(operation_id: OperationId, title: Title, note: Note = "") -> dict[str, Any]:
    """Propose an item for human approval. Does not save it to the list."""
    return current().preview(Draft(operation_id=operation_id, title=title, note=note))


@server.tool()
@checked
def create_item(operation_id: OperationId, title: Title, note: Note = "") -> dict[str, Any]:
    """Directly create one item. Reuse the operation ID when retrying."""
    return current().create(Draft(operation_id=operation_id, title=title, note=note))


@server.tool()
@checked
def get_operation(operation_id: OperationId) -> dict[str, Any]:
    """Read the original operation receipt without resubmitting it."""
    return current().receipt(operation_id)


if __name__ == "__main__":
    initialize()
    current()
    server.run(transport="stdio")
