# ArchiveSystem 架构定位参考

本文档是 ArchiveSystem 当前结构的查询入口，用于在排障和改动前先缩小范围，再读取少量相关文件。

## 维护规则

- 修改 HTTP route、Pydantic response、前端 domain API、Tauri command、SQLite schema/migration、domain workflow、Job 状态机、视频链路、storage/coverage/folder stats 时，在同一提交里更新对应章节。
- 本文档由人工维护，没有自动同步脚本；`tests/test_architecture_reference_contracts.py` 只检查必备章节和关键术语。
- 排障和测试不读取真实素材、真实 embedding、`archive_data/`、`local_roots/`、`models/`、`snapshots/`。

## 快速定位指南

| 现象或报错 | 先判断 | 优先读取 |
| --- | --- | --- |
| `Internal Server Error` | 哪个 HTTP endpoint 返回 500 | `backend/app/routes/*` -> 对应 `backend/app/domains/*` service/repository -> `archive_data/run/backend.log` |
| `database is locked` | 是否是 Job/thumbnail/storage cleanup 并发写 SQLite | `backend/app/domains/jobs/`、`backend/app/domains/scanner/scanner_thumbnail_backfill.py`、`backend/app/infrastructure/sqlite/` |
| 缩略图生成卡住 | 是否有 active thumbnail job、heartbeat、per-item timeout、`job_items` 更新 | `backend/app/domains/scanner/scanner_thumbnail_backfill.py`、`backend/app/domains/scanner/scanner_thumbnail_pipeline.py`、`backend/app/domains/jobs/runtime/item_store.py`、`frontend/src/features/jobs/components/JobProgressPanel.tsx` |
| OpenCLIP 权重缺失 | 是否是向量生成或 preload，而不是缩略图 | `backend/app/infrastructure/openclip/`、`backend/app/domains/embeddings/`、`scripts/windows/download-openclip.ps1` |
| 视频播放或 LUT 失败 | native player、proxy、LUT、mpv 状态分别查 | `src-tauri/src/native_player/`、`backend/app/domains/video/proxy/`、`backend/app/domains/video/luts/`、`frontend/src/components/video-loupe/` |
| 视频代理重复生成、取消慢、显存高 | 先看 proxy action、runner profile、cancel token 是否进入 runner | `backend/app/domains/video/video_proxy_artifacts.py`、`video_runner.py`、`video_native_worker_runner.py`、`cuda_video_proxy.py`、`tests/test_video_stage_pipeline.py` |
| 镜头切分不符合预期 | 区分真正镜头检测和 OpenCLIP 兴趣段分段；检查 `shot_detector` 是否传到 stage/full processor | `backend/app/domains/video/stages/video_stage_processor.py`、`backend/app/domains/video/stages/video_stage_handlers.py`、`backend/app/domains/video/video_processing.py`、`backend/app/domains/video/segments/video_segment_queries.py` |
| 视频代理缓存超过 10GB | 持久代理、临时代理、legacy 代理分别查；前端只提醒不自动删除 | `frontend/src/features/storage/hooks/useVideoProxyCacheWarning.ts`、`frontend/src/features/storage/components/VideoProxyCacheWarning.tsx`、`backend/app/domains/storage/storage_health.py`、`backend/app/domains/storage/storage_repository.py` |
| 计数、coverage、folder stats 不一致 | 是 folder tree、asset listing、storage summary 还是 coverage snapshot | `backend/app/domains/roots/folder_stats.py`、`backend/app/maintenance/coverage.py`、`backend/app/consistency_service.py` |
| 中文显示为 `????` 或 mojibake | 文件编码或字符串常量损坏 | 前端组件/hook 文本、`README.md`、`ARCHITECTURE_REFERENCE.md`、对应 contract 测试 |
| RAW 显示无 EXIF | ExifTool 输出字段组名未被归一化、该素材还缺少正常 EXIF 明细，或 metadata coverage 没刷新 | `backend/app/infrastructure/exiftool/metadata.py`、`backend/app/domains/assets/metadata_status.py`、`backend/app/domains/scanner/scanner_metadata_pipeline.py`、`frontend/src/components/StatusStrip.tsx`、`frontend/src/utils/formatting.ts` |
| 前端 UI 没刷新或状态错乱 | 先判断是否属于垂直 feature，再检查 domain API、Wire -> UI adapter、hook、workspace controller、mock e2e 是否一致 | `frontend/src/features/`、`frontend/src/api/`、`frontend/src/hooks/`、`frontend/src/workspace/`、`frontend/e2e/` |
| Image clusters 显示旧任务或界面加载失败 | lifecycle generation、feature public/lazy boundary、presentation chunk 是否仍有效 | `frontend/src/features/image-clusters/`、`scripts/check_frontend_workspace_contracts.mjs`、`scripts/check_frontend_bundle_budget.mjs` |
| 数据管理中心/左右栏加载失败 | storage public/API boundary、共享 presentation promise、storage dynamic chunk 和样式聚合是否仍有效 | `frontend/src/features/storage/`、`scripts/check_frontend_workspace_contracts.mjs`、`scripts/check_frontend_bundle_budget.mjs` |
| `frontend workspace contract failed` | controller 是否仍精确返回八个 capability group、是否出现第二个聚合 hook 调用点或完整 controller prop/import | `docs/workspace-capabilities.md`、`frontend/src/workspace/useWorkspaceController.ts`、`frontend/src/workspace/WorkspaceShell.tsx`、`scripts/check_frontend_workspace_contracts.mjs` |
| OpenAPI 或前端传输类型漂移 | Pydantic model、命名响应、媒体类型、operationId 和 generated artifact 是否同步 | `backend/app/api_models/`、`backend/app/app_host/openapi_ids.py`、`backend/app/app_host/openapi_responses.py`、`scripts/check_api_contracts.py`、`frontend/src/api/generated/openapi.ts` |
| 桌面启动失败 | Tauri service runtime、Python path、Qdrant/backend 启动 | `src-tauri/src/service_runtime/`、`src-tauri/src/process_runtime/`、`scripts/windows/start.ps1` |

## 系统总览

```mermaid
flowchart LR
  User["用户 / 桌面窗口"] --> Tauri["Tauri shell"]
  Tauri --> React["React UI"]
  Tauri --> Commands["Tauri commands"]
  Commands --> ServiceRuntime["service_runtime / process_runtime"]
  ServiceRuntime --> FastAPI["FastAPI backend"]
  React --> ApiClient["frontend/src/api domain clients"]
  ApiClient --> FastAPI
  FastAPI --> Routes["backend/app/routes"]
  Routes --> Services["domain services"]
  Services --> SQLite["SQLite archive.db"]
  Services --> Qdrant["Qdrant vectors"]
  Services --> Tools["ExifTool / FFmpeg / OpenCLIP / mpv"]
  Services --> Sidecars[".archivesystem derived artifacts"]
```

核心原则：

- 原始素材只读；派生数据写入 `.archivesystem/`、SQLite、Qdrant 或应用数据目录。
- HTTP API 路径和 JSON wire shape 由 Pydantic models 定义，经 OpenAPI 生成 `frontend/src/api/generated/openapi.ts`；contract tests 和 byte-for-byte drift check 共同守护。`frontend/src/types.ts` 只为尚未迁移的领域保留过渡期 UI/view models；`ImageCluster*`、canonical jobs 与 storage/cleanup/diagnostics/archive-package models 已迁入各自 feature，其中 image clusters 通过 generated Wire aliases 和显式 adapter 建立传输边界。
- OpenAPI operationId 只依赖 HTTP method + normalized path；SSE 和二进制 endpoint 必须显式声明真实 media type，不得使用空 JSON schema 占位。
- 不保留根层 `backend.app.<module>` 兼容 facade；新实现应优先进入 `backend/app/domains/`、`core/`、`infrastructure/`、`maintenance/`。
- 领域包内代码导入真实实现文件，例如 `asset_service.py`、`job_service.py`、`video_workflow_service.py`；不保留短 alias 文件。
- 前端内部优先使用命名 domain API：`assetsApi`、`jobsApi`、`rootsApi`、`storageApi`、`diagnosticsApi`、`searchApi`、`copyApi`、`videoApi`、`systemApi`、`mediaUrlsApi`；`imageClustersApi`、`jobsApi`、`storageApi` 与 `diagnosticsApi` 由对应 vertical feature 持有，root API 仅兼容聚合。
- 开发工具链的版本事实源是 `.python-version`、`.node-version`、`frontend/package.json#packageManager` 和 `rust-toolchain.toml`；Conda/pip 只安装 `conda-win-64.lock` 与 backend hash lock，便携工具只安装 `config/windows-tool-artifacts.json` 中带 SHA256 的不可变产物。Windows setup 使用 `npm ci`，Full verify 精确校验已安装依赖并对 Cargo 使用 `--locked`。锁所有权、重建和漂移规则见 `docs/dependency-locks.md`。

## 目录职责地图

### 顶层目录

| 路径 | 主要职责 | 定位提示 |
| --- | --- | --- |
| `backend/` | FastAPI、本地业务逻辑、SQLite/Qdrant/tool 适配 | HTTP 500、任务失败、数据库一致性先看这里 |
| `frontend/` | React UI、domain API、hook、组件和 mocked tests | UI 状态、筛选、播放控制、进度展示先看这里 |
| `src-tauri/` | 桌面壳、Tauri command、服务进程、native player | 桌面启动、文件夹选择、资源管理器、mpv/native 播放先看这里 |
| `native/` | 原生 worker 或辅助二进制相关代码 | 后续 native 处理问题时检查 |
| `config/` | Qdrant 配置、视频 LUT manifest、Windows 工具 SHA256 manifest 等静态配置 | 配置文件可提交，修改后确认启动脚本、摘要来源和文档是否仍一致 |
| `scripts/` | Windows setup/start/stop/check 脚本 | 启动、锁定依赖安装、OpenCLIP/Qdrant 下载先看这里 |
| `tests/` | 后端、架构、数据库、视频、scanner contract tests | 后端回归和架构护栏 |
| `docs/` | 边界说明与 ADR | 索引见 `docs/README.md` |
| `archive_data/` | 本地数据库、派生文件、运行日志和 pid/heartbeat | 运行时数据，不应提交；Tauri 服务日志在 `archive_data/run/`，launcher 日志在 `archive_data/logs/` |
| `models/` | OpenCLIP 等本地模型权重缓存 | 体积大且机器相关，不应提交 |
| `tools/` | 便携 Qdrant、mpv、ExifTool、7-Zip 等外部工具 | setup 先验证 manifest SHA256 和 receipt 再安装，不应提交二进制工具 |
| `snapshots/` | 本地人工/调试快照 | 运行或调试产物，不应提交 |

### 后端包结构

| 路径 | 职责 |
| --- | --- |
| `backend/app/core/` | 配置、错误、路径、安全、ID、系统工具等跨域基础能力 |
| `backend/app/routes/` | FastAPI route 声明、依赖注入、参数转交与错误映射；不得声明 Pydantic wire model |
| `backend/app/api_models/` | request/response Pydantic wire contract 的显式领域 package；`__init__.py` 稳定重导出，子模块持有真实 class，不使用 wildcard/代理 subclass/shim |
| `backend/app/domains/assets/` | `AssetFilterQuery` / `AssetListQuery`、asset listing、filters、repository、metadata facets、tags/collections、preview/read thumbnail |
| `backend/app/domains/roots/` | library roots、目录树、folder stats、folder facet cache、relink 入口协作 |
| `backend/app/domains/jobs/` | scan/video/thumbnail/embedding job lifecycle、queue、repository、SSE 状态 |
| `backend/app/domains/scanner/` | scan pipeline、metadata backfill、thumbnail backfill、embedding backfill、file indexing |
| `backend/app/domains/thumbnails/` | thumbnail/full preview derivative generation |
| `backend/app/domains/embeddings/` | embedding 状态与向量相关领域逻辑 |
| `backend/app/domains/video/` | video workflow、immutable commands、proxy、LUT、segments、keyframes、diagnostics、runner；HTTP/job options 与运行时注入的边界在 `video_commands.py` |
| `backend/app/domains/copy_verify/` | copy verify jobs、hashing、reports、worker、summary |
| `backend/app/domains/storage/` | storage summary/health/cleanup、job history retention |
| `backend/app/domains/relink/` | missing asset 扫描、候选匹配、accept/reject |
| `backend/app/infrastructure/sqlite/` | schema fragments、indexes、legacy migrations、numbered migrations、migration ledger |
| `backend/app/infrastructure/openclip/` | OpenCLIP factory、worker、image loading、status |
| `backend/app/infrastructure/ffmpeg/` | FFmpeg/ffprobe probing and command helpers |
| `backend/app/infrastructure/exiftool/` | ExifTool/Pillow metadata extraction |
| `backend/app/maintenance/` | coverage snapshot、diagnostics、cross-domain maintenance workflows |
| `backend/app/app_host/openapi_ids.py` | method + path operationId 生成与碰撞阻断 |
| `backend/app/app_host/openapi_responses.py` | SSE、binary、206 和 204 的 OpenAPI response metadata |

### 前端结构

| 路径 | 职责 |
| --- | --- |
| `frontend/src/api/` | 共享 domain API clients 和 generated transport schema；不要在组件里手写 fetch，已垂直迁移领域的 API/adapter 留在 feature 内 |
| `frontend/src/api/generated/openapi.ts` | 从隔离 OpenAPI schema 生成的 transport types；禁止手改，使用 `api:types:generate` 更新 |
| `frontend/src/api/schema.ts` | generated components/paths 的稳定 type-only 入口；当前不暴露 operation aliases，也不替换运行时 client |
| `frontend/src/features/image-clusters/` | 首个垂直 feature；`wire.ts` 引用 generated aliases，`adapters.ts` 转为 `models.ts` 强类型 UI models，API/hooks/components/styles/tests 由领域内聚；`index.ts` 是宿主入口，presentation 只经 lazy boundary 加载 |
| `frontend/src/features/jobs/` | canonical jobs 垂直 feature；持有 API、models、snapshot/SSE hook、进度与失败组件、view-model utils、styles/tests；常驻任务控制不使用 lazy boundary |
| `frontend/src/features/storage/` | storage/cleanup/diagnostics/archive-package 垂直 feature；持有既有 UI models、API、hooks、管理组件、视频代理缓存提醒、styles/tests；中心区/左右栏通过同一缓存 lazy presentation 加载 |
| `frontend/src/types.ts` | 尚未迁移领域的过渡期 UI/view models；不再承载 `ImageCluster*`、canonical jobs 或 storage feature types，feature 迁移时不得复制新的 wire shape |
| `frontend/src/workspace/` | workspace 组合根与 layout/navigation/library/jobs/clusters/storage/copy/overlays 八组能力；完整 controller 只由 `WorkspaceShell` 持有，详见 `docs/workspace-capabilities.md` |
| `frontend/src/hooks/` | gallery data、processing actions、copy verify、asset search/selection 与跨域 root workflow；已迁移 feature hook 不再留 root shim |
| `frontend/src/components/` | 共享/宿主 UI 组件；`sidebar/` 和 `video-loupe/` 是重要子域，已迁移 feature 组件不再留 root shim |
| `frontend/src/styles/` | CSS 分层入口；`styles.css` 只聚合 import |
| `frontend/src/__tests__/` | Vitest component/hook regression tests |
| `frontend/e2e/` | Playwright mocked interaction tests，不连接真实 backend |

### Workspace capability 边界

- `useWorkspaceController` 的顶层返回值精确为 `layout`、`navigation`、`library`、`jobs`、`clusters`、`storage`、`copy`、`overlays`；没有扁平兼容字段或字符串索引签名。
- `WorkspaceShell` 是唯一调用聚合 hook、持有完整 controller 的生产组件。`WorkspaceLeftRail`、`WorkspaceTopChrome`、`WorkspaceCenter`、`WorkspaceRightRail` 和 `WorkspaceOverlays` 只接收显式 capability props，并可继续用 `Pick` 缩窄。
- `RightRailChrome` 只接收显式的折叠/resize 输入；storage 中心区、左栏和右栏经同一 lazy feature boundary 加载，`StorageRightRailSummary` 只接收 feature-owned storage controller；cluster summary 仍只接收 feature 的 `ImageClustersController`。
- 依赖方向固定为 domain hooks / vertical features -> `useWorkspaceController` -> `WorkspaceShell` -> Workspace 分区 -> leaf components；feature 和 leaf component 不得反向依赖组合根。
- 编译期 exact-key contract 与 TypeScript AST/type guard 共同阻止额外顶层字段、第二调用点和完整 controller prop/import。能力职责、修改规则和报错分类见 `docs/workspace-capabilities.md`。

### Tauri/Rust 结构

| 路径 | 职责 |
| --- | --- |
| `src-tauri/src/commands.rs` | Tauri command public surface |
| `src-tauri/src/service_runtime/` | backend/Qdrant 启动、状态、shutdown、环境变量 |
| `src-tauri/src/process_runtime/` | 子进程发现、端口/健康检查、日志诊断 |
| `src-tauri/src/native_player/` | mpv/native player 状态、IPC、LUT、bounds、诊断 |
| `src-tauri/src/lib.rs` | Tauri app wiring and command registration |

## 前后端调用索引

| 功能 | 前端 API | HTTP route | 后端入口 |
| --- | --- | --- | --- |
| 状态/解锁/文件夹选择 | `systemApi` | `/api/status`、`/api/unlock`、`/api/filesystem/*` | `backend/app/main.py`、`backend/app/routes/roots.py`、`src-tauri/src/commands.rs` |
| 素材列表/详情/预览 | `assetsApi`、`mediaUrlsApi` | `/api/assets`、`/api/assets/{asset_id}`、thumbnail/preview/full-preview/adjusted-preview | `routes/assets.py` 保留显式 HTTP 参数并构造 `AssetListQuery` -> `AssetApiService` -> `domains/assets/asset_listing.py`、`domains/thumbnails/` |
| metadata facets / coverage | `assetsApi.metadataFacets`、coverage methods | `/api/metadata/facets`、`/api/metadata/coverage`、`/api/index/coverage`、`/api/thumbnails/coverage` | `routes/catalog.py` -> `domains/assets/asset_listing.py`、`domains/assets/metadata_status.py`、`maintenance/coverage.py` |
| roots/tree/relink | `rootsApi` | `/api/roots`、`/api/roots/tree`、`/api/relink/*` | `routes/roots.py` -> `domains/roots/`、`domains/relink/` |
| scan/metadata/thumbnail/embedding jobs | `features/jobs/api.ts` 的 `jobsApi` | `/api/scans`、`/api/metadata/backfill`、`/api/thumbnails/backfill`、`/api/index/backfill`、`/api/jobs/events` | `routes/jobs.py` -> `domains/jobs/` -> `domains/scanner/` |
| image clusters | `features/image-clusters/api.ts` 的 `imageClustersApi` | `/api/image-clusters/*` | `routes/image_clusters.py` -> `domains/assets/image_cluster*.py` -> canonical job runtime |
| copy verify | `copyApi` | `/api/jobs/copy-verify*` | `routes/copy_verify.py` -> `domains/copy_verify/` -> canonical job runtime；创建任务支持 legacy `source_path`/`destination_path` 和多选 `source_paths`/`destination_paths` |
| storage management | `features/storage/api/storage.ts` 的 `storageApi` | `/api/storage/summary`、health、maintenance、cleanup plan/execute | `routes/storage.py` -> `domains/storage/` |
| diagnostics center | `features/storage/api/diagnostics.ts` 的 `diagnosticsApi` | `/api/diagnostics`、`/api/diagnostics/actions/{action_id}/plan`、execute、reports | `routes/diagnostics.py` -> `api_domain_services.DiagnosticsApiService` -> `maintenance/diagnostics.py`、`domains/storage/` |
| text/similar search | `searchApi` | `/api/search/text`、`/api/search/similar` | `routes/search.py` -> `domains/assets/search_service.py`、Qdrant adapter |
| video workflow/player data | `videoApi` | `/api/videos/process`、stage routes、proxy/keyframe/stream/shots/LUT | `routes/jobs.py`、`routes/video.py` -> `domains/video/` |

Search result controls:
- `frontend/src/components/TopBar.tsx` 的“保留”控件是前端显示比例，状态名是 `retentionPercent`，范围 1-100。
- `frontend/src/hooks/useVisibleAssets.ts` 只在 `viewMode === "search"` 时执行 `ceil(results.length * retentionPercent / 100)` 的前端裁剪；它不改变 Qdrant 数据、不删除 embedding，也不是后端检索 limit。
- 后端向量候选数量仍由 `/api/search/text`、`/api/search/similar` 的 `limit` 控制，当前前端搜索请求传 `limit=100`，后端最多返回 `requested_limit=min(limit, 100)` 个资产；有 root/folder/media scope 时，`domains/assets/search_service.py` 会临时扩大 Qdrant candidate limit 再过滤，最终仍裁到 `requested_limit`。
- `frontend/src/components/GalleryGrid.tsx` 只在搜索结果资产带有 `Asset.score` 时，在缩略图右上角显示余弦相似度百分比；显示值为 `Math.round(score * 100)` 后的整数，普通图库浏览不显示该标记。
- `frontend/src/components/StatusStrip.tsx` 的缩略图/向量状态优先跟随当前中间栏资产集合：搜索结果和已完整加载的小结果集直接用 `Asset.thumbnail_status`、`Asset.embedding_status` 汇总；大目录分页浏览时回退到 `/api/thumbnails/coverage`、`/api/index/coverage`。同一状态条还显示 EXIF 已读取数，来自 `/api/metadata/coverage`；它按“已有身份/日期字段且 `asset_metadata` 中至少有 `iso`、`aperture`、`shutter_speed`、`focal_length` 之一”判断正常 EXIF。coverage endpoints 接受与资产列表一致的 metadata filter 参数，多选目录时前端按目录聚合 coverage。

## 加工流程索引

### 目录导入与扫描

1. 前端从 `rootsApi.addRoot` 或 Tauri folder picker 进入。
2. 后端 `routes/roots.py` 创建 root，`routes/jobs.py` 启动 scan job。
3. `domains/scanner/scanner_scan_pipeline.py` 枚举文件，`scanner_file_index.py` 写入或更新 `assets`；导入扫描只建索引，不自动读取 EXIF/metadata。
4. 目录树和 folder stats 由 `domains/roots/root_tree_service.py` 与 `domains/roots/folder_stats.py` 重建。
5. 图片导入左栏的“读取所选目录元数据”按钮显式调用 `jobsApi.backfillMetadata`，可对单选或多选目录逐个排队。
6. 出错时先查 canonical `jobs`、`job_items`、`job_events`、backend log，再看 scanner pipeline。

### 元数据、缩略图、embedding

- 元数据：`jobsApi.backfillMetadata` -> `/api/metadata/backfill` -> `scanner_metadata_pipeline.py` -> `asset_metadata` 和 `assets.shot_at`/materialized shot fields。导入目录不会自动启动 metadata job，必须由图片导入界面的元数据按钮或 API 显式触发。metadata backfill 只读取仍缺少正常 EXIF 的在线图片；已有正常 EXIF 的素材会跳过，判定条件集中在 `backend/app/domains/assets/metadata_status.py`，状态条的 `/api/metadata/coverage` 使用同一判定。
- ExifTool 批量读取优先使用 `ExifToolStayOpenSession` 长驻进程，减少每批启动成本；默认 `ARCHIVE_METADATA_WORKERS=1`，对 SSD 可调大以并发多个 metadata worker，对机械盘/USB 盘通常保持 1 更稳。stay-open 会话必须避免阻塞 stderr，并为每批读取设置超时；如果进度停在某个百分比且硬盘无占用，优先检查 ExifTool batch timeout、backend log 和 `job_items.error_message`。
- RAW/视频 EXIF 归一化在 `backend/app/infrastructure/exiftool/metadata.py`；ExifTool 使用 `-G1 -a` 输出时会出现 `IFD0:*`、`ExifIFD:*`、`EXIF:*`、`Composite:*`、`XML:*` 等组名前缀，核心字段必须统一映射到 `iso`、`aperture`、`shutter_speed`、`focal_length`、`camera_make`、`camera_model`、`lens_model`、`shot_at`。Sony XAVC 视频的 `XML:AcquisitionRecordGroupItemName/Value` 成对字段需要归一化为 `gamma`、`transfer_characteristics`、`color_primaries`，例如 `CaptureGammaEquation=s-log3-cine` 会推导 `transfer_characteristics=s-log3` 和 `color_primaries=s-gamut3.cine`，供 LUT 匹配使用。
- 缩略图：`jobsApi.backfillThumbnails` -> `/api/thumbnails/backfill` -> `scanner_thumbnail_backfill.py` -> `derived_artifacts` 和 `.archivesystem/thumbnails`。同一 root 的 thumbnail job 会串行执行，避免 SQLite 写锁；等待中的 job 先只读检查是否真的存在 stale job，只有需要清理时才写 canonical `jobs`，并低频写入 `queued` heartbeat。同一 root+folder 的重复请求会复用 active job，避免双击或重复触发创建重复 worker。处理中途遇到慢 RAW 时，worker 等待期间会继续写 heartbeat/ETA，单个素材超过 `ARCHIVE_THUMBNAIL_ITEM_TIMEOUT_SECONDS`（默认 45 秒）会记为失败并继续后续队列。`job_items` 的 insert/update 由 `domains/jobs/runtime/item_store.py` 统一校验逻辑身份、父任务状态、进度与失败信息；兼容入口 `JobManager` 只负责把旧调用形状归一到 canonical runtime。
- 缩略图方向：thumbnail 的 `generation_method` 也带 orientation-aware 版本。`scanner_queries.missing_thumbnail_rows` 和 coverage 查询会把旧的 `pillow`、`raw_embedded_preview`、`raw_full_decode` 缩略图视为过期，下一次生成预览图任务会自动重建并按 EXIF/RAW 方向转正；读取接口也会拒绝旧的 RAW 内嵌 JPEG 缩略图缓存，避免竖拍素材继续显示横向旧图。`domains/assets/artifact_repository.py` 同时判断缩略图文件是否真实损坏和 generation method 是否仍为当前可信版本。
- 图片预览方向与 RAW 匹配预览：`domains/thumbnails/derivatives.py` 在生成 JPEG 缩略图和 full preview 前会应用 EXIF Orientation；RAW 内嵌 JPEG/bitmap 优先复用 `raw.sizes.flip`，让内嵌预览和 `rawpy.postprocess` full decode 使用同一份 RAW 方向语义，缺少 rawpy flip 时才回退到内嵌 JPEG EXIF Orientation。RAW 内嵌 JPEG full preview 使用 `embedded_preview_exif_oriented_v2`，旧的 `embedded_preview_exif_oriented` 会被 `preview_service.py` 视为方向不可信并自动重建。双击 RAW 时，前端仍调用 `assetsApi.fullPreview(..., "raw_full_decode")`，后端优先生成 `raw_jpeg_matched_preview_v3`：用内嵌 JPEG 作为目标图，full-size `rawpy.postprocess(half_size=False)` 作为源图，并显式使用高质量 demosaic 设置，优先 `DemosaicAlgorithm.AMAZE`、轻量 `FBDDNoiseReductionMode.Light` 和 1 pass median，减少高频区域伪色。匹配流程会先裁掉低信号解码边框、做轻度 median 降噪，再把暗部和高光尾部一起纳入分布拟合，用软黑白点代替旧的 `0->0`、`255->255` 硬锚点，避免默认 RAW 解码相对相机 JPEG 出现两端堆积和过硬对比。该流程只按整体亮度分布和弱通道分布曲线靠近相机 JPEG，不做像素对像素拟合或 3x3 矩阵过拟合。调试时可把 `01_raw_half_decode.jpg`、`02_raw_cropped.jpg`、`03_raw_denoised.jpg`、`04_embedded_jpeg_target.jpg`、`07_luminance_distribution_match.jpg`、`08_final_distribution_match.jpg` 保存到 `.test_tmp/raw_match_debug/`。缺少内嵌 JPEG 或拟合失败时才回退 `raw_full_decode_rawpy_orientation_v6` 中性解码；旧的 v5 中性 full preview 和旧的 `raw_jpeg_matched_preview_v2` 都会被视为过期，以免挡住新的高质量解拜尔预览。API response 形状不变，`generation_method` 公开值分别是 `raw_matched_preview` 或 `raw_full_decode`。前端 `WebGLImageCanvas` 优先用 `createImageBitmap(..., { imageOrientation: "from-image" })` 加载预览图，再用方向修正后的位图尺寸计算“适应”缩放；WebGL 上传时不依赖 `UNPACK_FLIP_Y_WEBGL`，而是用倒置 Y 贴图坐标统一 `ImageBitmap` 和普通 `HTMLImageElement` 的方向，避免 loupe 画布上下翻转而 grid `<img>` 缩略图正常。100% 缩放按 CSS 像素 1:1 计算，不按高 DPI 的设备像素压小。`WebGL 预览已加载` 只表示当前 URL 已进入前端画布纹理，不代表 RAW 匹配预览生成完成；生成完成以 full-preview 返回的 `generation_method` 为准。竖图显示过大、被当横图缩放或旋转不对时，优先检查这三个位置。
- Image loupe 调整面板：双击图片进入 `frontend/src/components/ImageLoupeView.tsx`，中间栏只负责图片 stage、标题、缩放和切图；`信息` / `调整` 模式放在程序现有右边栏 `frontend/src/components/InspectorPanel.tsx`。调整状态由 `frontend/src/hooks/useImageLoupeAdjustments.ts` 在 workspace 层维护，右栏控件更新后刷新中间 loupe 预览。调整按 asset 保存到 `asset_adjustments`，前端通过 `assetsApi.adjustments`、`assetsApi.renderAdjustedPreview`、`assetsApi.resetAdjustments` 调用 `/api/assets/{asset_id}/adjustments` 和 `/api/assets/{asset_id}/adjusted-preview`。后端权威渲染在 `backend/app/domains/assets/adjustments.py`：RAW 初始白平衡来自 rawpy camera white balance/EXIF fallback，调整参数保存实际 `temperature_kelvin`、`tint`、`exposure_ev`、`contrast`、`saturation` 和 L/R/G/B 曲线。RAW 使用 full-size `rawpy.postprocess(output_bps=16, no_auto_bright=True, gamma=(1,1), half_size=False, user_wb=...)` 后转 `float32`，并使用与 full preview 一致的高质量 demosaic/伪色抑制参数；顺序固定为 16bit RAW 解码 -> 方向修正/裁边 -> 解码白平衡 -> 线性域曝光/对比度 -> 基础相机匹配 preset -> 饱和度 -> 用户平滑曲线 -> 最终 JPEG 量化；非 RAW 先从 sRGB/display 域转线性再调整。基础相机匹配不是每次滑块变化重新拟合：`get_camera_distribution_match_preset` 以素材路径、mtime、size、baseline 白平衡和匹配版本为 key，在进程内缓存 `CameraDistributionMatchPreset`，其中包含裁边框、亮度 LUT、RGB 通道 LUT 和饱和度系数；后续曝光/对比度/色彩/曲线调整只把同一个 preset 应用到新的工作图，避免“调整结果又被重新匹配回 JPEG”。同一素材同一白平衡还会缓存 full-size 16bit 中性 RAW (`RawNeutralPreview`)，所以只改曝光、对比度、饱和度或曲线时不应反复调用 `rawpy.postprocess`；改色温/色调会产生新的白平衡 key 并重新解码。`render_adjusted_preview` 在最终调整输出量化后、JPEG 写出前统计 256-bin RGB 直方图，并通过 `AdjustedPreviewResult.histogram` 返回；同一 response 还包含 `diagnostics`，用于定位 `raw_decode_ms`、`camera_preset_ms`、`pre_adjust_ms`、`camera_preset_apply_ms`、`post_adjust_ms`、`histogram_ms`、`jpeg_encode_ms`、`artifact_write_ms`、`total_ms` 以及 cache hit/miss。右栏 `ImageAdjustmentPanel` 的调整模式顶部展示该直方图，因此它反映的是所有右侧调整处理后的最终输出，而不是原始 RAW 或旧缩略图。曲线编辑器必须是 1:1 正方形，单击新增点、双击删除非端点，前后端均使用平滑单调三次/PCHIP 类 LUT，避免简单折线。网格缩略图暂不应用这些非破坏性调整。`WorkspaceShell` 用 `--top-rail-height` 和 `--bottom-rail-height` 把顶部筛选栏与底部胶片栏纳入显式 grid row，像左右栏一样由 shell 控制占位；`ImageLoupeView` 用 `ResizeObserver` 观察 `.loupe-stage`、`.loupe-image-wrap`、`.library-stage` 和 shell，按 `.loupe-stage` 的实际矩形扣除 padding 后生成 `fitFrame` 并显式传给 `WebGLImageCanvas`；“适应”和 100% 缩放只按这个中间 stage 可用矩形计算，右栏折叠/调整宽度、标题换行、上下栏变化和窗口 resize 都应重新测量，尤其要覆盖下栏从收起重新展开时的缩小路径。
- embedding：`jobsApi.backfillEmbeddings` -> `/api/index/backfill` -> `scanner_embedding_pipeline.py` -> OpenCLIP -> `embeddings` 表和 Qdrant point。OpenCLIP 会在处理 item 前 preload；权重缺失时默认以在线 cache 模式自动下载到 `models/openclip`，下载失败才快速把 job 标记为 `failed`，不能把 100% item 失败伪装成 `completed_with_errors`。完全离线环境可设 `ARCHIVE_OPENCLIP_AUTO_DOWNLOAD=0`。
- 前端进度：`frontend/src/features/jobs/hooks/useJobs.ts` 订阅 `/api/jobs/events`，feature 内的 `JobProgressPanel` 聚合显示 scan/thumbnail/embedding/video jobs。多选目录生成缩略图时，同一 root 下会显示为一个聚合进度卡，标题用数量表达批次，后端仍按文件夹 job 串行处理。只要本地还有进度任务，`useJobs` 会定期用 `/api/jobs` 对账，防止 SSE 漏掉终态后残留空的 queued 进度条；`/api/jobs` 优先用只读连接列出任务，只在先确认存在 stale active job 时才 best-effort 写入清理 scan/metadata/thumbnail/embedding/video 状态。

### Image clusters 三维工作台与边界

1. 宿主通过 `frontend/src/features/image-clusters/index.ts` 使用 `useImageClusters`、`ImageClustersController` 和 lazy presentation；不得从 workspace 或通用组件静态导入具体 feature 组件。
2. HTTP response 先按 `wire.ts` 的 generated aliases 接收，再由 `adapters.ts` 转为 `models.ts` 的强约束 UI models；`api.ts`、hooks、components、utils 和 styles 均在 feature 内。`frontend/src/api.ts` 只保留兼容聚合，旧 root API/hook/component/style 路径不存在 shim。
3. 聚类地图的权威坐标是 `x/y/z` 单位立方体；后端 UMAP/MDS 产出三维坐标，`map_layout.coordinate_space` 为 `unit_cube`。旧 `unit_square` 或缺少 `z` 的结果由 adapter 补为 `z=0.5`，工作台必须显示“兼容二维平面”，不能把历史二维结果伪装成真实三维。
4. `ClusterScene3D.tsx` 编排场景、输入和可访问节点，投影、相机、命中测试与密集场景绘制分别放在纯函数模块。可见节点不超过 240 时全部使用可访问 DOM；超过阈值后成员/单例进入 Canvas，代表图和悬停/激活点保留为 DOM，避免生成上千个 Tab 节点。交互契约是拖动旋转、`Shift`+拖动平移、滚轮/键盘缩放、方向键微调、`0` 重置以及等距/正面/俯视预设；筛选隐藏选中簇时必须同步清除旧选择。
5. 三维布局除临时 result JSON 外，还写入 `image_cluster_map_layouts`、`image_cluster_map_nodes` 和 `image_cluster_map_edges`。JSON 清理或进程重启后，result fallback 必须从 SQLite 恢复坐标、角色、簇关联和边；schema/migration、写入和恢复由独立 map repository 负责。
6. 超过 3,000 张的大范围请求走确定性 landmark 分块路径，不得构造全量 `N×N` 相似度/距离矩阵；“快速分块”最多使用 256 个 landmark，“高精度分块”最多使用 512 个，只有该有界方阵可进入 UMAP/MDS，其余点按 256 条分块投影。`cancel` 只是在前端放弃确认的哨兵值，服务端拒绝用它创建任务，不能静默退化为快速分块。主 result response 最多内联 1,800 个地图节点和 3,600 条边、优先保留代表图；scope、embedding、预览 artifact、资产行和状态均分批查询，簇预览/单例/地图资产合并加载，避免超长 SQL 参数与 N+1。
7. `useImageClusters` 每次启动任务、切换 scope 或清空结果时更新 lifecycle generation；轮询和异步响应只允许更新当前 generation，迟到的旧 job 结果不得覆盖新任务或新范围。
8. Workspace 中心区和右栏只经公共 lazy boundary 装载同一 presentation module；右栏组件只接收 `ImageClustersController`，不依赖完整 Workspace controller。
9. Vite manifest 将 presentation 输出为独立 dynamic chunk。`scripts/check_frontend_bundle_budget.mjs` 在 build 和 Full verify 中校验任意 JavaScript chunk 不超过 500,000 bytes、image-cluster presentation 不超过 150,000 bytes；具体产物大小以当前 build 的 budget 输出为准。
10. `frontend/e2e/image-clusters.spec.ts` 使用 mocked API 覆盖启动 create 交互 -> missing-vector decision -> create request -> 三维 workbench/right rail -> 相机交互与筛选 -> loupe -> 返回 cluster -> 返回 grid；真实后端素材验收另用隔离的临时图库，不连接或改写用户正式图库。

### 视频 workflow

1. 前端 `videoApi.processVideos` 或 `videoApi.processVideoStage` 进入 `routes/jobs.py`。HTTP body 仍由 `api_models/video.py::VideoProcessRequest` 校验，字段、默认值和 route 参数不变；route 校验后立即投影为 frozen/slotted `VideoProcessCommand` 或 `VideoStageCommand`，Pydantic transport model 不进入领域 workflow。
2. `domains/jobs/job_queue_service.py`、`job_retry_dispatcher.py`、`domains/video/video_workflow_service.py` 和 full/stage processors 只以 command 传递可持久化 workflow 选项，不再展开同一组长关键字参数。`command.job_options()` 对 full 固定输出原有 15 个 key，对 stage 固定输出 `stage` 加同一组 15 个 key；runner 和测试/运行时 detector 对象继续作为独立注入，不写入 command 的持久化 options。
3. `domains/video/video_workflow_service.py` 调度 full process 或单 stage；两者统一从 command 读取 target scope，并通过 `video_targets.resolve_video_targets` 做 ID/root/folder/limit 目标解析。视频失败项重试使用 `for_retry()` 从旧 `options_json` 重建 command，但必须丢弃原任务的 `asset_id` 和 `limit`，只处理 retry planner 选出的失败 `asset_ids`，避免旧 scope 再次截断重试范围。
4. `video_asset_batch.run_video_asset_batch` 拥有 full/stage 共享的 safe-boundary、item 状态、heartbeat、missing/cancel/fail/done、计数和终态收尾；processor 只保留 detector/handler、GPU/embedder、temp cleanup 和 proxy cache/force 差异。proxy 构造在 `domains/video/proxy/`，LUT 匹配在 `domains/video/luts/`，segments 在 `domains/video/segments/`，keyframes 在 `domains/video/keyframes/`。
   - 如果 proxy/shot/keyframe 一批全失败且 item 错误是 `video proxy requires a matched or manually selected LUT`，先查 `asset_metadata` 是否已有 `gamma`、`transfer_characteristics`、`color_primaries` 和 `lut_status`。Sony S-Log3/S-Gamut3.Cine、DJI D-Log M、DJI Mavic 4 Pro D-Log M 有内置匹配规则，位置在 `backend/app/domains/video/luts/builtin/`（`.cube` 不随仓库分发，获取方式见该目录的 `SOURCES.md`）；用户自定义 LUT 仍放在 `archive_data/video_luts/luts.json` + `.cube`，并且优先级高于内置 LUT。没有 metadata 命中或内置/用户 LUT 文件损坏时才会继续是 `unmatched`。
   - 如果 item 错误是 `native video worker is not built`，检查 `native/video_worker/build/Release/archive-video-worker.exe` 是否存在。`video_worker_config.py` 的默认路径指向仓库根目录的 `native/video_worker`；native worker 缺失或运行失败时，proxy 默认继续回退到 ffmpeg/Python 路径并在 `fallback_errors` 中记录原因。只有显式设置 `ARCHIVE_VIDEO_STRICT_NATIVE_WORKER=1` 时，native worker 失败才应该硬失败。若错误是 `avcodec_open2 h264_nvenc failed: Function not implemented`，说明当前 FFmpeg/驱动/NVENC 组合不能在 native worker 内打开 NVENC 编码器，优先检查 `native/video_worker/build/Release` 中是否残留旧 `avcodec-58.dll` 等 FFmpeg DLL；Windows 会优先加载 exe 同目录 DLL，PATH 无法覆盖它。`native/video_worker/build.ps1` 必须先清理旧 FFmpeg DLL，再复制 Gyan shared build 的 `avcodec-62.dll` 等新 DLL。native worker 成功后由 `video_runner.py` 写 proxy attempt diagnostic，不能因为诊断日志异常再误入 PyTorch fallback。
   - 单独 `/api/videos/proxy` stage 会把代理持久保留在 `derived/video_proxies/asset_<asset_id>.mp4` 并登记 `derived_artifacts(video_proxy)`。`video_proxy_artifacts.resolve_existing_video_proxy` 是统一复用入口：优先 `derived_artifacts(video_proxy)`，其次 canonical persistent file，再其次 temp proxy。下一次同一资产生成代理时，完整持久代理会标记为 `proxy_action=cached_persistent` 或 `cached_persistent_file` 并跳过 runner；只有请求 `force=true`、执行 `cleanup_proxies`、storage cleanup 删除 video proxies，或登记存在但文件丢失/空文件时才重跑。
   - Shot detect 和 full video process 也会复用 persistent proxy。full process 现在同样把新生成的代理写到 `derived/video_proxies/asset_<asset_id>.mp4` 并登记 `derived_artifacts(video_proxy)`；重启后再次处理同一资产会先走 `resolve_existing_video_proxy`，只有 `force=true`、文件丢失/空文件或用户清理了 video proxies 才重渲染。`proxy_action` 用来定位行为：`cached_persistent` / `cached_persistent_file` 表示跳过渲染，`rendered_persistent_for_full_process` 表示 full process 本次生成并持久化，`rendered` 表示 proxy stage 本次生成。
   - “镜头切分”和“兴趣点分段”是两条不同内部路径。`shot_detector=content`、`scenedetect` 或 `transnetv2` 时，stage/full processor 必须调用 `segments/video_segment_queries.py::detect_video_shots` 并写入 `segments.segment_type='video_shot'`；`shot_detector=openclip_kts`、`interest` 或 `interest_kts` 时才调用 `segments/video_interest.py::detect_video_interest_segments` 并写入 `video_interest_segment`。前端视频导入默认发送 `shot_detector=content`，也就是基于内容变化的真实镜头检测；如果切分结果仍像 30-90 秒长段，优先检查 payload、`video_stage_processor.py` 是否把 detector/name 继续传给 handler，以及 `tests/test_video_stage_pipeline.py` 中 content mode 用例是否通过。
   - 取消链路：前端 cancel -> `/api/jobs/{job_id}/cancel` -> job lifecycle 把 scan-style video job 标记 `cancelling` -> stage/full processor 生成 `cancel_check` -> `render_video_proxy` -> `LocalVideoRunner`/native worker/FFmpeg/PyTorch CUDA fallback。FFmpeg fallback 使用可轮询 `Popen`，native worker stdout loop 和 CUDA batch loop 都会周期性检查 cancel；取消时 terminate，必要时 kill，清理 `.tmp` 输出，不登记 `derived_artifacts`。如果 startup/recovery 或旧进程清理已经把 job 直接标成 `cancelled`，safe-boundary 也必须视为停止信号，避免 native worker 在 DB 已取消后继续占用 GPU。
   - GPU/显存诊断：native worker 请求会写入 `batch_size`、`pipeline_depth`、`encoder_pool_frames`，完成后同步到 proxy diagnostic / asset metadata。默认策略偏保守：4K batch 2、1080p batch 4、低分辨率 batch 8；pipeline depth 默认 1-2，encoder pool 默认 `batch_size * pipeline_depth + 2`。可用 `ARCHIVE_NATIVE_VIDEO_BATCH_SIZE`、`ARCHIVE_NATIVE_VIDEO_PIPELINE_DEPTH`、`ARCHIVE_NATIVE_VIDEO_ENCODER_POOL_FRAMES` 临时覆盖。若 GPU 利用率约 60% 但显存高，先看这些字段和 `fallback_errors`，区分 native worker、FFmpeg fallback 还是 PyTorch CUDA fallback。
   - proxy/keyframe/cleanup 这类不需要 OpenCLIP 的视频阶段会调用 `release_idle_embedder_gpu`，让预加载的 embedding worker 先释放显存；如果 `nvidia-smi` 仍显示大显存占用，先区分是 OpenCLIP worker、native video worker、ffmpeg NVENC 还是 PyTorch fallback。Proxy diagnostic 会记录 `profile`、`proxy_action`、`batch_size`、`fallback_errors`、可用时的 `gpu_memory_before/gpu_memory_after`；native/PyTorch batch 默认更保守，4K 为 2、1080p 为 4、低分辨率为 8，可用 `ARCHIVE_NATIVE_VIDEO_BATCH_SIZE` 或 `ARCHIVE_CUDA_PROXY_BATCH_SIZE` 覆盖。
5. stage 结果和诊断在 `domains/video/diagnostics/` 与 `video_stage_processor.py` 附近维护。
6. 播放端分两层：HTTP proxy/keyframe/stream 在 `routes/video.py`；native mpv player 在 `src-tauri/src/native_player/` 和 `frontend/src/components/video-loupe/`。

### 拷贝校验

1. 前端 `copyApi.createCopyJob` 创建任务。桌面端拷贝校验目录选择优先调用 Tauri `pick_directories` 一次多选目录；浏览器或旧环境回退到单目录 picker。旧调用可继续传 `source_path`/`destination_path`；新 UI 传 `source_paths` 和 `destination_paths`。
2. `routes/copy_verify.py` 进入 `domains/copy_verify/copy_job_service.py`。多个源目录会合并统计；多个目标目录会创建多个独立 copy job，每个目标各写一份完整拷贝。
3. 多源目录写入时，canonical `job_items.relative_path` 是目标内相对路径；为避免多个源同名文件互相覆盖，多源任务会用源目录 label 作为目标前缀，例如 `card_a/same.raw`。真实源位置由 item 级 `source_json.source_root_path` 和 `source_json.source_relative_path` 指向。
4. 枚举、hash、单文件复制校验、报告、状态汇总分布在 `domains/copy_verify/`；`copy_and_verify_file` 接收目标相对路径和源相对路径，保持源只读。
5. copy verify 不再使用独立 `copy_jobs` / `copy_job_items` 表；任务、item、失败分类、retry lineage 统一写入 `jobs`、`job_items`、`job_retry_plans` 和 `job_events`。

### Storage cleanup、coverage、relink

- Storage cleanup HTTP endpoints: `/api/storage/cleanup/plan`, `/api/storage/cleanup/execute`.
- Storage cleanup：`features/storage/api/storage.ts` 的 `createCleanupPlan`/`executeCleanupPlan` -> `domains/storage/storage_cleanup*.py` -> `cleanup_plans`、`cleanup_audit`、derived artifact 删除。root 删除前的 cleanup workflow 直接依赖该 feature API，只有执行结果为 `completed` 才移除 root。
- 视频代理缓存提醒：前端 `features/storage/hooks/useVideoProxyCacheWarning.ts` 复用 `/api/storage/summary` 和 `/api/storage/health`，把 `artifacts.video_proxies.bytes`、`orphan_temp_video_proxy_bytes`、`legacy_video_proxy_bytes` 合并计算；超过 10GiB 时显示非阻塞提醒，低于 8GiB 后重置提醒状态。触发点包括应用启动、视频 proxy job 完成、数据管理刷新/清理后和 5 分钟兜底；视频 proxy job 运行中最多每 60 秒检查一次，避免跟随 job 进度高频扫盘。
- Coverage：`maintenance/coverage.py` 管理 `coverage_snapshots`，scan/thumbnail/vector/cleanup/relink 后需 stale 或刷新。
- Relink：`rootsApi.relink*` -> `domains/relink/` -> `relink_candidates`，accept/reject 后更新 root/assets 状态和相关统计。

## 数据库结构索引

SQLite 入口：

- 连接和初始化：`backend/app/infrastructure/sqlite/database.py`
- schema 聚合：`backend/app/infrastructure/sqlite/schema.py`
- production schema fragments：`schema_core.py`、`schema_assets.py`、`schema_job_runtime.py`、`schema_storage.py`、`schema_video.py`、`schema_relink.py`；`schema_jobs.py` 只保存迁移/离线回滚使用的 legacy schema
- migration ledger：`migration_ledger.py`
- migrations：`migrations.py`、`migrations_legacy.py`、`migrations_assets.py`、`migrations_job_runtime.py`、`migrations_jobs.py`、`migrations_storage.py`

主要表：

| 表 | 归属 | 用途 |
| --- | --- | --- |
| `settings` | core | 应用设置 |
| `library_roots` | roots | 导入根目录和状态 |
| `assets` | assets/scanner/video | 素材主记录，包含路径、媒体类型、EXIF 归一字段、shot materialized fields |
| `asset_folders` | roots/assets | folder tree 统计 JSON cache |
| `folder_facets` | roots/assets | 可查询 folder facet cache；读取优先级为 table -> JSON cache -> live query |
| `asset_metadata` | assets/metadata | 额外 EXIF/metadata |
| `asset_adjustments` | assets/loupe | 双击 loupe 的非破坏性调整参数；只保存 JSON 参数，不改原图 |
| `asset_tags`、`collections`、`collection_items` | catalog | 标签和收藏集 |
| `jobs`、`job_items`、`job_retry_plans`、`job_events` | jobs runtime | 统一任务、item、失败分类、retry lineage、runtime 事件；copy verify 已完全迁入这里 |
| `derived_artifacts` | storage/thumbnails/video | 缩略图、preview、video proxy/keyframe 等派生文件索引 |
| `cleanup_plans`、`cleanup_audit` | storage | 数据管理 cleanup plan 和审计 |
| `coverage_snapshots` | maintenance | thumbnail/embedding coverage 快照和 stale reason |
| `segments` | video | 视频 segment/shot/interest range |
| `embeddings` | embeddings/video | image/video embedding metadata；Qdrant point id 使用 embedding id |
| `relink_candidates` | relink | missing asset 与新路径候选 |
| `schema_migrations` | sqlite infrastructure | numbered migration ledger |

`scan_jobs`、`scan_job_items`、`job_lifecycle_events` 只存在于旧库升级和离线兼容回滚边界；
编号迁移 `59001` / `59002` 完成后生产数据库会删除它们，运行时不得恢复双写。详见
`docs/job-runtime-boundaries.md`。

Qdrant：

- Adapter 在 `backend/app/infrastructure/vector_store.py`；根层 `vector_store.py` 和旧 `infrastructure/qdrant/` alias package 已移除。
- Collection 默认与 OpenCLIP model id 相关。
- Payload 只保留必要标识，如 `asset_id`、`segment_id`、`model_id`、`created_at`；不应写入真实绝对素材路径。

## Tauri command 索引

| Command | 用途 | 相关前端/后端 |
| --- | --- | --- |
| `start_services`、`stop_services`、`service_status` | 启停和查询 backend/Qdrant | `frontend/src/runtime.ts`、`src-tauri/src/service_runtime/` |
| `pick_directory` | 原生单目录选择 | roots import、relink、旧 copy verify 兼容 |
| `pick_directories` | 原生多目录选择 | copy verify 多源/多目标选择器 |
| `open_log_folder` | 打开日志目录 | 设置/诊断入口 |
| `open_reports_folder` | 打开诊断报告目录 | 数据管理诊断 Tab |
| `reveal_asset_in_explorer`、`open_folder_in_explorer` | 在资源管理器定位素材或目录 | context menu、left sidebar |
| `native_player_open`、`native_player_set_bounds` | 嵌入 mpv/native player | `VideoLoupeView`、`useVideoNativePlayer` |
| `native_player_play/pause/seek/set_volume/set_muted/set_lut/status/close` | 播放控制和状态 | `frontend/src/components/video-loupe/` |

Explicit native player command names used by tests and troubleshooting include
`native_player_set_lut`, `native_player_status`, and `native_player_close`.

## 测试与护栏索引

| 改动类型 | 优先测试 |
| --- | --- |
| HTTP response 或前端 transport type | `tests/test_api_contracts.py`、`scripts/check_api_contracts.py`、`conda run -n archivesystem npm --prefix frontend run api:types:check`、`frontend/src/api/generated/openapi.ts` |
| 后端包结构和 facade | `tests/test_architecture_dependency_boundaries.py`、`tests/test_architecture_public_contracts.py` |
| SQLite schema/migration | `tests/test_architecture_migration_invariants.py`、`tests/test_database_connection_boundaries.py` |
| Job lifecycle 或 progress | `tests/test_job_manager.py`、`tests/test_job_runtime.py`、`tests/test_job_lifecycle_policy.py` |
| Scanner/thumbnail/embedding | `tests/test_scanner_*.py`、`tests/scanner_fixtures.py` |
| Asset listing Query / saved view / coverage | `tests/test_asset_listing_query.py`、`tests/test_saved_views.py`、`tests/test_consistency_contracts.py` |
| Image loupe、RAW 调整或 full preview | `tests/test_asset_adjustments.py`、`frontend/src/__tests__/ImageLoupeView.test.tsx`、`frontend/src/__tests__/WebGLImageCanvas.test.tsx` |
| Image clusters 三维布局、持久化、大范围安全或 presentation | `tests/test_image_clusters.py`、`tests/test_image_cluster_map_persistence.py`、`tests/test_image_cluster_large_scope_safety.py`、`tests/test_image_cluster_response_scaling.py`、`frontend/src/features/image-clusters/__tests__/`、`frontend/e2e/image-clusters.spec.ts`、`scripts/check_frontend_workspace_contracts.mjs`、`scripts/check_frontend_bundle_budget.mjs` |
| Canonical jobs API、SSE/轮询、进度或失败闭环 | `frontend/src/features/jobs/__tests__/`、`frontend/e2e/jobs.spec.ts`、`frontend/e2e/storage.spec.ts`、`scripts/check_frontend_workspace_contracts.mjs` |
| Video workflow 与 typed command 边界 | `tests/test_video_commands.py`、`tests/test_video_architecture_contracts.py`、`tests/test_video_targets.py`、`tests/test_video_stage_pipeline.py`、`tests/test_video_*.py`、`tests/video_fixtures.py` |
| Storage/cleanup/diagnostics UI、API、lazy presentation | `frontend/src/features/storage/__tests__/`、`frontend/src/__tests__/useRootRemoval.test.ts`、`frontend/e2e/storage.spec.ts`、`scripts/check_frontend_workspace_contracts.mjs`、`scripts/check_frontend_bundle_budget.mjs` |
| Storage/coverage/relink/diagnostics backend | `tests/test_storage_cleanup.py`、`tests/test_diagnostics.py`、`tests/test_consistency_contracts.py`、`tests/test_scanner_relink.py` |
| 前端 workspace 行为 | `frontend/e2e/*.spec.ts`、`frontend/src/__tests__/Workspace*.test.tsx` |
| Workspace capability shape、所有权或依赖方向 | `frontend/src/workspace/__tests__/workspaceController.contract.test.ts`、`scripts/check_frontend_workspace_contracts.mjs`、`npm --prefix frontend run typecheck` |
| 测试隔离和真实数据安全 | `tests/test_architecture_safety_boundaries.py` |
| 依赖锁、外部工具与 Tauri/Rust | `tests/test_dependency_lock_contracts.py`、`tests/test_toolchain_contracts.py`、`tests/test_windows_native_contract.py`、`scripts/check_dependency_locks.py`、`cargo check --locked --manifest-path src-tauri/Cargo.toml` |

## 常见定位路径

### `Internal Server Error`

1. 看浏览器/network 或 UI banner 的 endpoint。
2. 找 `backend/app/routes/<domain>.py` 对应 route。
3. 顺 route 依赖找 service：通常在 `api_domain_services.py`、`import_service.py`、`maintenance_service.py`、`domains/*/*service.py`。
4. 如果是 DB 写入，继续查对应 repository 和 `infrastructure/sqlite/` migration/schema。
5. 看 `archive_data/run/backend.log`，但不要把日志里的真实路径写入测试或文档。
6. 如果 endpoint 是 `/api/jobs` 或 `/api/jobs/events`，重点看 `domains/jobs/job_service.py`：任务列表读取应优先走只读连接；stale cleanup 只能在先确认存在 stale job 后机会性写入，且必须容忍写锁失败，不能把 SQLite 清理异常直接变成 500。

### `frontend workspace contract failed`

1. `missing capability groups` 或 `forbidden flat/top-level fields`：检查 `useWorkspaceController` 最终返回值是否仍精确为八个能力组，不要恢复历史扁平 alias。
2. `only WorkspaceShell.tsx may call`：生产代码只能由 `WorkspaceShell` 调用聚合 hook，其他组件应接收显式 capability props。
3. `must not receive/import the full WorkspaceController`：将组件输入收窄为对应 capability、`Pick` 或显式 handler；右栏 chrome、storage summary 和 cluster summary 尤其不得接收完整 controller。
4. 先运行 `npm --prefix frontend run typecheck` 确认 TypeScript 类型，再运行 `npm --prefix frontend run lint` 复现 AST/type guard；完整边界见 `docs/workspace-capabilities.md`。

### `database is locked`

优先范围：

- `domains/jobs/job_repository.py`
- `domains/jobs/runtime/item_store.py`
- `domains/jobs/runtime/lifecycle.py`
- `domains/scanner/scanner_thumbnail_backfill.py`
- `domains/storage/storage_cleanup_execution.py`
- `infrastructure/sqlite/database.py`

常见原因是多个后台 job 同时写 SQLite、长事务未提交、共享 connection 被后台线程使用，或任务进度 item 参数没有先归一化。
`/api/jobs` 高频轮询时应以只读查询为主；正常 active job 运行期间不能每次轮询都执行 `UPDATE jobs`。只有发现 stale active job 时才允许 best-effort stale cleanup；遇到 `database is locked` 或 `another row available` 应回滚清理事务并继续返回已有任务列表。
`/api/roots/tree` 会在 folder index 过期时重建 `asset_folders` / `folder_facets`；该重建必须使用独立 SQLite 写连接并由 `RootService.list_root_tree` 串行保护，避免前端列表/coverage 轮询在共享连接上留下未完成 cursor 后触发 `another row available`。
后台线程标记失败必须走 `JobService.mark_failed`，不要直接裸用共享 connection；缩略图 item 进度统一走 `JobManager` / `domains/jobs/runtime/item_store.py` 的 canonical 写入边界。

### 缩略图卡住

优先读取：

- `routes/jobs.py` 的 `/api/thumbnails/backfill`
- `domains/jobs/job_queue_service.py`
- `import_service.py` 的 `backfill_thumbnails`
- `domains/scanner/scanner_thumbnail_backfill.py`
- `domains/jobs/runtime/item_store.py`
- `frontend/src/features/jobs/components/JobProgressPanel.tsx`

检查点：

- 同一 root 下是否有多个 active thumbnail jobs。
- 同一 root+folder 是否因为重复点击创建了重复 active job；正常情况下后端应复用已有 active job，前端批量按钮在提交期间应禁用。
- 是否复用了旧的 orphan `queued` job（专用兼容响应可能显示为 `created`）；排队前应先清理 stale queued/running job，不能复用没有 worker 的旧任务。
- `jobs.last_heartbeat_at` 是否长时间不更新。
- `job_items` 是否停在 running/pending。
- 前端是否聚合显示多个同类 job。
- 如果 `/api/jobs` 已经没有 active thumbnail job，但 UI 仍显示 queued/等待前一个任务，优先检查 `frontend/src/features/jobs/hooks/useJobs.ts` 的 reconcile 轮询是否生效，以及 SSE 是否漏发了 terminal event。
- 如果 UI 顶部同时出现 `Internal Server Error`，先查 `/api/jobs` stale cleanup 是否被 SQLite 写锁打断；这类错误会让进度面板停在旧状态，但不一定代表当前缩略图 worker 已停止。

### OpenCLIP 权重缺失

错误通常来自 `infrastructure/openclip/`，影响 embedding 和 vector search，不应误判为 thumbnail 问题。默认会在 cache miss 时自动下载；如果下载失败，再检查网络、`ARCHIVE_OPENCLIP_AUTO_DOWNLOAD`、`ARCHIVE_OPENCLIP_OFFLINE` 和 `models/openclip`，必要时运行 `scripts/windows/download-openclip.ps1`。
如果 `/api/status` 显示 CUDA 可用但 GPU 没占用，通常说明模型还没成功加载到 GPU；先看 backend log 和 `/api/jobs` 中 embedding job 的 `error_message`，再确认 OpenCLIP cache。

### 视频 native player 失败

分层定位：

- HTTP proxy/keyframe/stream：`routes/video.py`
- proxy 生成：`domains/video/proxy/`
- LUT：`domains/video/luts/`
- stage job：`domains/video/stages/`
- Tauri/mpv：`src-tauri/src/native_player/`
- UI controls：`frontend/src/components/video-loupe/`

Windows native player 依赖仓库内的 `tools/mpv/mpv.exe`，或环境变量 `ARCHIVE_MPV_DIR` 指向的目录。Tauri 嵌入播放默认不用用户 mpv 配置，避免外部脚本/配置影响应用；如需调试个人 mpv 配置，可临时设置 `ARCHIVE_MPV_USE_CONFIG=1`。Windows 默认播放参数优先使用 `--vo=gpu-next`、`--gpu-api=d3d11`、`--hwdec=auto-safe`，仍可用 `ARCHIVE_MPV_VO`、`ARCHIVE_MPV_GPU_API`、`ARCHIVE_MPV_HWDEC` 覆盖。`gpu-next` 是 LUT 预览的默认路径；`vo=gpu` 可能接受 `lut` 属性但不实际加载 `.cube`，日志里会缺少 `Loading custom LUT`。

如果双击视频后播放器闪退或显示 unknown，先看 `archive_data/logs/mpv-native-launch.log` 和 `archive_data/logs/mpv-native.log`。前者记录本次启动的 mpv 路径、源文件、vo/gpu/hwdec 参数；后者是 mpv 自身详细日志。若 `native_player_open` 报 `mpv IPC did not become ready`，Rust 会清理当前 mpv 子进程和嵌入窗口，避免残留进程让下一次打开继续失败。

Native preview 的 LUT 解析在 `src-tauri/src/native_player/luts.rs`，必须同时查用户目录 `archive_data/video_luts` 和仓库内置目录 `backend/app/domains/video/luts/builtin`。后端 `video_lut_status` 返回的内置 LUT 文件名如 `sony/slog3_sgamut3cine_to_s709_v200.cube`，手动选择后会写入 `asset_metadata.manual_lut_file`；Tauri 打开视频时再从这两个目录解析实际 `.cube` 路径，并通过 mpv `lut` / `lut-type` 属性启用。若手动选择显示成功但画面无变化，先查 `mpv-native.log` 是否有 `lut` 属性错误，再查 `asset_metadata.manual_lut_file` 是否与后端 LUT 列表中的 `file` 一致。

### 计数不一致

先确认是哪类计数：

- gallery total：`domains/assets/asset_listing.py`
- folder tree count：`domains/roots/root_tree_service.py`、`domains/roots/folder_stats.py`
- metadata facets：`folder_facets`、`asset_folders.*_counts_json`、live query fallback
- thumbnail/embedding coverage：`maintenance/coverage.py`
- storage summary/health：`domains/storage/`

相关一致性测试在 `tests/test_consistency_contracts.py`。
如果刷新目录树时出现 `UNIQUE constraint failed: asset_folders.root_id, asset_folders.folder_path`，优先检查 `domains/roots/root_tree_service.py` 的 folder index rebuild 是否幂等，以及 `RootService.list_root_tree` 是否串行保护了共享 SQLite connection。
如果 `/api/roots/tree` 返回 `Internal Server Error` 且 backend log 出现 `sqlite3.DatabaseError: another row available`，优先检查 `RootService.list_root_tree` 是否仍通过 dedicated connection 调用 `ensure_asset_folder_index`，以及 `tests/test_scanner_folder_tree.py` 的 root tree rebuild regression。

## 修改时必须同步本文档的触发器

| 修改内容 | 必须同步章节 |
| --- | --- |
| 新增/删除/重命名 route | 前后端调用索引、快速定位指南、测试与护栏索引 |
| 新增/改变前端 domain API | 前后端调用索引、前端结构 |
| 新增 Tauri command | Tauri command 索引、系统总览 |
| 改 SQLite 表、索引、migration | 数据库结构索引、常见定位路径 |
| 改 scan/thumbnail/embedding/video/copy workflow | 加工流程索引、常见定位路径 |
| 改 Job 状态机或 SSE | 任务相关流程、测试与护栏索引 |
| 改 folder stats、coverage、storage summary | 数据库结构索引、计数不一致定位路径 |
| 改测试布局或新增关键测试类别 | 测试与护栏索引 |
| 改 Workspace controller shape、调用所有权或分区 props | 前端结构、Workspace capability 边界、测试与护栏索引、`docs/workspace-capabilities.md` |
