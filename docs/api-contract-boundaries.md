# API 契约边界

本文记录 ArchiveSystem 的 HTTP/OpenAPI/TypeScript 传输契约规则。目标是让后端返回值、机器可读 schema 和前端使用的 wire types 只有一条可重复生成的来源链。

## 契约来源链

```text
Pydantic request/response models
  -> FastAPI OpenAPI
  -> scripts/export_openapi_schema.py（隔离临时应用）
  -> openapi-typescript@7.13.0
  -> frontend/src/api/generated/openapi.ts
  -> feature Wire -> UI adapter
```

- `backend/app/api_models/` 领域 package 统一持有 request/response JSON wire shape；route 只引用模型并声明 `response_model`，不得在 route 内定义 Pydantic class。`__init__.py` 是稳定显式出口，实体模型分属 assets/jobs/storage/video 等模块。
- `backend/app/app_host/openapi_ids.py` 以 HTTP method + normalized path 生成 operationId。Python handler、模块或函数名不属于公开标识。
- `backend/app/app_host/openapi_responses.py` 定义 SSE、binary、partial content 和 no-content 的文档形状。
- `frontend/src/api/generated/openapi.ts` 是生成物，禁止手工编辑。
- `frontend/src/api/schema.ts` 只暴露 components/paths 的 type aliases；生成链不生成或替换运行时 HTTP client，也不把 operation aliases 作为前端公共 API。运行时 client 可以像 image clusters 一样引用这些 aliases，并在 feature 边界显式适配。
- `frontend/src/types.ts` 仍承载尚未迁移领域的 UI/view model，但不再包含 `ImageCluster*`、canonical jobs 或 storage/cleanup/diagnostics/archive-package models。feature adapter 必须在边界处处理默认值、可选字段和开放字典，不能再复制新的 wire shape。

## Image clusters 试点边界

`frontend/src/features/image-clusters/` 是首个前端垂直 feature，依赖方向固定为：

```text
generated schema -> wire.ts aliases -> adapters.ts -> strong models.ts
                 -> feature api.ts -> hooks -> components/styles
```

- `wire.ts` 只为 generated components 建立领域内别名；`adapters.ts` 显式处理 nullable、optional、默认值和集合复制，组件不直接消费 Wire shape。
- Feature 的公共入口是 `index.ts`；宿主只从该入口取得 controller 类型、hook 和 lazy presentation。具体 presentation 由单一 dynamic import 加载，旧的 root component/hook/style/API 路径已删除且不保留 shim。
- Root `frontend/src/api.ts` 只为现有调用方聚合 `imageClustersApi`；endpoint、Wire 类型和 adapter 的所有权都在 feature 内。
- `useImageClusters` 用 lifecycle generation guard 失效旧轮询和旧请求结果，防止切换范围或启动新 job 后，迟到的异步响应覆盖当前状态。

## Canonical jobs feature 边界

`frontend/src/features/jobs/` 统一持有 canonical job models、runtime API、SSE/轮询 hook、进度/失败组件、view-model utils、styles 和 tests。根 `api.ts` 只聚合 feature API；root types、API、hook、component、style 旧路径均删除且不保留 shim。

- `useJobs` 与 `JobProgressPanel` 是常驻任务安全控制入口，保持同步加载；`FailureWorkbench` 由 jobs feature 持有，但允许 storage presentation 作为宿主。
- Feature 内部只依赖自己的 modules 和共享 `api/client`，不得反向导入根 `api.ts` 或 Workspace。
- Image clusters 和宿主 processing actions 可单向调用 jobs API；Workspace controller 的 `jobs` capability shape 保持不变。

## Storage feature 边界

`frontend/src/features/storage/` 统一持有 storage、cleanup、diagnostics 与 archive-package 的现有 UI models、运行时 API、管理 hooks、视频代理缓存提醒、presentation、styles 和 tests。

- Workspace 只从 feature `index.ts` 取得 hooks、eager warning 和三个 lazy wrappers；中心区、左栏和右栏由一个缓存 Promise 与唯一 dynamic import 共同加载 `presentation.ts`，具体组件不得从宿主静态导入。
- 根 `frontend/src/api.ts` 只保留 `storageApi` / `diagnosticsApi` 兼容聚合；root removal 等跨域 workflow 可直接依赖 feature API 子模块，但不得通过根 API barrel 把 UI/runtime 重新耦合在一起。
- 17 个既有模型由 `features/storage/models.ts` 唯一持有，根 `types.ts` 不做反向重导出。它们当前是 UI/runtime 契约，不冒充 generated Wire aliases；若未来接入 generated schema，必须先为 OpenAPI response 与现有可选/default 假设建立显式 adapter。
- `FailureWorkbench` 保持 jobs feature 所有权，storage presentation 只能单向消费；storage feature 不得反向依赖 Workspace。

## 生成与检查

```powershell
conda run -n archivesystem npm --prefix frontend run api:types:generate
conda run -n archivesystem npm --prefix frontend run api:types:check
conda run -n archivesystem python scripts/check_api_contracts.py
conda run -n archivesystem python -m unittest tests.test_api_contracts
```

`api:types:check` 在临时目录重新导出和生成，然后与已提交文件逐字节比较；检查模式不会覆盖生成物。统一验证脚本会在 Python 测试和前端构建前执行该检查。导出器同时校验 Python 3.12 以及 `backend/requirements.txt` 中精确固定的 FastAPI/Pydantic 版本，避免在另一套全局 Python 中生成伪漂移。

OpenAPI 导出使用临时 `ARCHIVE_APP_DATA`、deterministic embedding 配置和内存 vector store，不得连接真实 `archive_data/archive.db`、Qdrant 或用户媒体目录。

## JSON model 策略

- `ResponseContractModel` 暂时保留 `extra = "allow"` 以兼容已有响应扩展；代码已知或前端消费的字段必须显式进入命名 response model，不能只依赖 extension bag。
- `RequestContractModel` 保留既有可扩展请求行为。当前明确开放的请求是 bulk tags/collections 和 image-cluster create/weights/decision/bulk/save/tag/refresh。
- `IgnoreExtraRequestModel` 用于从 route 迁入领域模块的 41 个 legacy 请求以及既有 image-adjustment 请求，保持 Pydantic 默认 `extra = "ignore"` 行为；架构测试同时禁止 route 重新声明 Pydantic model。
- 真正的开放映射必须声明为 `dict[str, T]`；所有 JSON 2xx response 不得退回空 schema 或无类型的顶层 generic object。
- optional、nullable 和有默认值是不同语义。Pydantic/OpenAPI 按 wire 行为定义，UI 需要更强保证时由 adapter 填默认值或收窄，不能反向篡改 wire schema 迎合组件假设。

## 非 JSON 响应

- Job 和 copy-verify 事件流声明为 `text/event-stream`。OpenAPI 只表达 stream body；EventSource framing 和事件 JSON payload 由前端 SSE adapter 校验。
- preview、thumbnail、video proxy、keyframe 和 stream 声明为 binary；video stream 同时声明 200 与 206。
- 204 response 不带 content。
- `/api/docs` 的 HTML、浏览器 URL/Blob/media element 使用方式不属于 JSON transport adapter。

## 修改检查单

修改 route、Pydantic model 或 wire 字段时：

1. 为 JSON success response 指定命名或明确类型的 response model。
2. 为已知返回字段补全类型、required/default/nullable 语义。
3. 为 SSE、文件或 range response 声明真实 media/status，不保留默认 JSON 占位。
4. 运行 API contract tests，并重新生成 transport types。
5. 连续生成两次时文件内容必须相同；`api:types:check` 必须通过。
6. feature adapter 和 UI model 如受影响，补 hook/component/Playwright 回归测试。
