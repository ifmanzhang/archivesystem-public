# 安全边界

ArchiveSystem 的设计目标是完全本地化运行。程序只管理索引、缩略图、元数据、UI 和本地检索，不向外部服务上传素材、路径或 embedding 向量。

## 本机监听

- 桌面模式的 FastAPI 后端只绑定 `127.0.0.1:8001`。
- 手动开发模式可绑定 `127.0.0.1:8000`。
- Qdrant 只绑定 `127.0.0.1:6333`。
- Qdrant telemetry 已在配置和启动参数中禁用。
- 桌面前端由 FastAPI 本地静态托管，入口为 `http://127.0.0.1:8001`；手动开发入口仍可使用 `http://127.0.0.1:8000`。
- Tauri 桌面壳只负责窗口、原生目录选择和本次启动的本地进程管理；前端不能获得任意 shell 执行能力。

## 本地进程生命周期边界

ArchiveSystem 不会把“监听固定端口”视为进程归属证明。`127.0.0.1:8001` 和
`127.0.0.1:6333` 可能由其他开发服务或用户程序占用；遇到无法确认归属的监听者时，桌面端
会停止启动并记录原因，`stop.ps1` 也只报告占用，不会终止该进程。

可终止的进程仅来自以下两类证据：

- 当前 Tauri 实例仍持有的 `std::process::Child`/Windows Job Object；
- 异常退出后的 JSON ownership record，且记录的角色、PID、可执行文件完整路径、Windows
  进程创建时间、桌面 owner 状态和实际监听 PID 均通过校验。

在 PID 文件陈旧、PID 已复用、记录仍属于另一个存活桌面实例、记录为旧版纯数字格式，或
进程/端口身份无法查询时，默认行为都是跳过终止并报告。经 PID 记录恢复清理时，桌面端会
在同一个 Windows process handle 上再次核对身份后终止，以避免检查与终止之间的 PID 复用。
正常关闭后端时，桌面端会等待 shutdown prepare 完成资源释放并返回 HTTP 200（最长 30 秒），
实际停止仍通过已持有的 child handle；非 200、超时或连接错误会记录后再进入安全强制停止。
如果 kill/wait 不能确认退出，记录不会被删除。

归属判断和清理结果写入 `archive_data\logs\desktop-shutdown.log`。`.pid` 文件包含进程元数据，
不包含凭据；不要手工修改它来授权终止任意进程。

## 原始素材

- 原始素材只读。
- 程序不移动、不重命名、不删除原始素材。
- 每个素材根目录只允许写入 `.archivesystem/`，用于保存缩略图、预览图等派生数据。
- 目录浏览接口会阻止用户进入 `.archivesystem/` 内部派生目录。

## 向量和检索

- Qdrant point id 使用 `embeddings.embedding_id`。
- `assets.asset_id` 表示原始素材。
- `segments.segment_id` 表示可检索片段。
- `embeddings.embedding_id` 表示某个片段在某个模型下的一条向量。
- Qdrant payload 只包含 `asset_id`、`segment_id`、`model_id`、`created_at`。
- API 不提供 embedding 导出接口。
- API 不提供原始向量读取接口。
- 搜索接口返回素材和相似度，不返回原始向量。

## 模型和依赖

- 当前模型为 OpenCLIP `ViT-bigG-14 / laion2b_s39b_b160k`。
- 模型权重位于 `models\openclip`。
- 默认配置允许 OpenCLIP cache miss 时联网下载权重到 `models\openclip`；自动下载开启时，程序会在需要补下载前临时将 `HF_HUB_OFFLINE` 设为 `0`。
- 完全离线运行必须提前运行下载脚本或手动导入权重，并设置 `ARCHIVE_OPENCLIP_AUTO_DOWNLOAD=0`；仅设置 `ARCHIVE_OPENCLIP_OFFLINE=1` 不能阻止自动补下载。
- Qdrant、便携 ExifTool、mpv、7-Zip 只能从 `config/windows-tool-artifacts.json` 中的不可变 HTTPS URL 下载；安装脚本必须在解压或执行前核对预期 SHA256，摘要不匹配时硬失败。便携 ExifTool 普通下载失败时会先隔离失效安装，再回退到 Conda 锁中的 ExifTool。
- Conda 与 pip 安装只消费仓库内已提交的 win-64 explicit/hash lock；已有环境发生缺包、版本或来源漂移时默认拒绝继续，不能退回在线重新求解。
- OpenCLIP 权重应由安装脚本或手动导入到本机路径；模型 revision/摘要尚未纳入工具二进制的锁定范围。

## 数据库和派生文件

- SQLite 数据库位于 `archive_data\archive.db`。
- 当前版本不加密 SQLite。
- 缩略图和 sidecar 派生文件当前也不加密。
- 不要把 `archive_data`、`models` 或真实素材目录同步到云盘，除非你明确接受对应风险。

## 运行建议

- 启动脚本会后台运行 Qdrant 和后端，只打开本地 UI app 窗口。
- Tauri 开发模式会在窗口打开时启动本地服务，在窗口关闭时停止本次启动的服务。
- 如需停止 ArchiveSystem 已记录且身份校验通过的本地进程，运行 `scripts\windows\stop.ps1`；
  未跟踪或无法核验的进程会保留并报告。
- 防火墙或杀毒软件提示时，应确认监听地址仍为 `127.0.0.1`，不要允许公网入站访问。
