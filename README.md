# Agentic Native 参考应用 · 个人清单

用同一张表单演示人工填写、Agent 预览和人工接管。打开两个窗口，可以观察一方接手后另一方如何停止提交。勾选“模拟回执丢失”可以核对原记录，检查一次操作是否只保存一条。

[应用改造指南](https://wwkdash01.github.io/DiOS-Agent-NoN1-Guide/#agentic-native) · [交互原型视频](https://wwkdash01.github.io/DiOS-Agent-NoN1-Guide/#examples)

## 启动

使用 Python 3.12、Node.js 22.12 或更高版本及 npm。下列命令适用于 macOS 和 Linux，首次安装需要访问 PyPI 和 npm。

```bash
git clone https://github.com/wwkdash01/agentic-native-example.git
cd agentic-native-example
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --prefix web
npm run build --prefix web
python -m uvicorn server.http.app:app --host 127.0.0.1 --port 8000
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。服务端同时提供页面与 API，无需额外启动前端。修改页面后重新构建，刷新浏览器即可。

**仅供本地演示。** Alice 和 Bob 是可自由切换的合成身份。默认的演示客户端以固定输入调用真实的 MCP 工具，不接入模型和 DiOS。请只使用模拟数据并保持回环监听。实际应用应接入自身认证、授权与会话管理。

示例用标签页的 sessionStorage 标记接管窗口，服务端以本人、操作号和版本保证同一操作不会重复提交。它不鉴别同一身份下的不同浏览器窗口。刷新仅恢复预览，未保存的手工修改不会持久化。若接管页已关闭，可在另一页选择“取消悬置代办”，确认后重新发起。

## 复现

| 操作 | 观察结果 |
|---|---|
| 手动填写标题并保存，然后选择“查询清单” | 演示客户端可以读取同一份清单，查询不会新增记录。 |
| 在标题输入框中保留一段草稿，选择“预览创建” | 页面提示已有草稿。可主动暂存并查看建议，结束代办后返回草稿。 |
| 通过“新窗口”打开第二页，在任意一页预览，另一页选择“接管编辑” | 两页看到同一操作。接管页保留字段，修改后可以保存。原页面停止确认。 |
| 再次预览，选择“确认创建”或“取消代办” | 确认只新增一条记录，取消不写入清单。 |
| 勾选“模拟回执丢失”，选择“直接创建” | 客户端丢弃成功回执，用同一操作号只读查证。展开“记录信息”可核对结果。 |
| 从 Alice 切换到 Bob | 两个窗口切换至 Bob，Alice 的条目、草稿和预览不在 Bob 的页面展示。 |

## 调用路径

```mermaid
flowchart LR
  UI[React 表单] -->|人工保存与接管| HTTP[FastAPI]
  Panel[演示面板] --> Client[演示客户端]
  CLI[命令行] --> Client
  Client -->|MCP stdio| Tools[清单工具]
  HTTP --> Domain[Checklist]
  Tools --> Domain
  Domain --> DB[(SQLite)]
  HTTP -->|SSE 状态快照| UI
```

[HTTP 入口](server/http/app.py)根据会话确定身份。[MCP 工具](server/mcp/app.py)由启动进程绑定演示身份。两边都调用 [Checklist](server/domain/checklist.py)，工具参数只携带操作号和业务字段。SQLite 为每个身份和操作号保留一条记录，每个身份同时最多有一个活动预览。

| 当前状态 | 允许的后续操作 |
|---|---|
| `pending` | 按预览版本确认、接管或取消。 |
| `taken` | 旧预览确认失效。人工提交须携带新版本，或取消这项代办。 |
| `committed` | 查看记录。相同身份、操作号和内容的重复创建返回原结果。 |
| `cancelled` | 保留取消记录。新意图使用新的操作号。 |

[工作区](web/src/workspace/)接收同一身份下的 SSE 快照，服务端定期读取数据库，发生变化时发送新快照。客户端负责保护草稿和呈现变化，服务端以事务、状态与版本决定是否接受写入。[表单与列表](web/src/components/)沿用用户原有编辑位置。

## 从命令行验证 MCP

另开终端进入同一目录，激活虚拟环境。保留页面打开，可观察列表同步。

```bash
source .venv/bin/activate
python -m demo.client query --user alice
python -m demo.client create --user alice --operation-id example-1
python -m demo.client create --user alice --operation-id example-1
python -m demo.client receipt --user alice --operation-id example-1
python -m demo.client preview --user alice --operation-id preview-1
```

两次创建应返回同一记录。最后一次调用返回预览回执，用户可以在页面继续处理。如需重做新的预览，请换用新的操作号。[演示客户端](demo/client.py)通过标准输入输出启动服务进程，先完成 MCP 初始化，再调用工具。

| 工具 | 输入 | 结果 |
|---|---|---|
| `list_items` | 无 | 本人已提交的清单条目 |
| `preview_item` | `operation_id`、`title`、可选 `note` | 待本人处理的预览回执 |
| `create_item` | 同上 | 直接创建的记录与回执 |
| `get_operation` | `operation_id` | 原操作状态，已提交时含记录 |

## 测试与重置

```bash
python -m unittest discover -s tests -v
npm run check --prefix web
```

[测试](tests/test_checklist.py)使用独立的临时数据库。应用默认使用 `.data/checklist.sqlite3`。若要重新开始，先停止示例服务及命令行进程，在项目根目录执行以下命令，将已存在的默认数据目录改名保留，然后重新启动服务。

```bash
if [ -d .data ]; then mv .data ".data-backup-$(date +%Y%m%d-%H%M%S)"; fi
```

也可以通过 `DEMO_DB` 指定另一个数据库文件。需要联动的进程应使用同一绝对路径。

## 示例范围

本仓演示单条创建、查询、预览与接管。视频中的批量编辑、方案对比与复杂视图是独立交互原型。应用可以选取适用的实现，按自身权限、事务、审批与客户端能力调整。
