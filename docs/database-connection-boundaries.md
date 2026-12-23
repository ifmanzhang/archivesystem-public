# 数据库连接边界

## 当前结论

- Python 后端是 SQLite 写入、schema 初始化和迁移的唯一运行时边界。
- Rust/Tauri 端只允许直接读取 `archive_data/archive.db`，用于资源管理器定位和原生播放器路径解析。
- archive package 只通过 `sqlite3.Connection.backup` 复制数据库快照，不拥有产品 schema 或迁移职责。

## Python 边界

- 统一入口：`backend/app/infrastructure/sqlite/database.py`。
- `connect_database` 负责设置 `foreign_keys`、`busy_timeout`、`WAL` 和 `synchronous`。
- `init_schema` 负责 schema 初始化、迁移和迁移索引创建。
- 后端任务、导入、视频处理和维护服务应通过该入口获得连接。

### 连接所有权

- `ArchiveService` 主连接只用于短请求和短 checkpoint，并由同一个可重入锁串行访问。
- scan、metadata、thumbnail、embedding 等长任务必须创建、初始化并关闭自己的 worker 连接。
- 同一个 `sqlite3.Connection` 禁止跨线程并发使用；`conn.in_transaction` 不能区分调用栈嵌套与线程交错。
- 临时只读连接使用 `owned_read_connection()`，创建方始终负责关闭。

### 事务所有权

- 写入边界使用 `backend/app/infrastructure/sqlite/transactions.py::transaction`。
- 干净连接上的最外层事务负责 `BEGIN`、commit 和异常 rollback；读后写默认使用 `IMMEDIATE`，避免 WAL `BUSY_SNAPSHOT`。
- 已有事务中的明确嵌套调用使用 SAVEPOINT，只释放或回滚自己的范围，不提交调用方事务。
- failure recovery 边界先丢弃失败 worker 的半写，再用新的短事务持久化 failed 状态。
- 文件复制/删除、Qdrant、模型推理和长时间 sleep 不得置于 SQLite 写事务内。
- copy/scan worker 为进度可见性、暂停/取消和崩溃恢复保留的手工 commit 必须带 checkpoint 注释和失败路径测试。

## Rust/Tauri 边界

- 生产读取文件：
  - `src-tauri/src/commands.rs`
  - `src-tauri/src/native_player/asset_resolver.rs`
- 当前用途：
  - 按 `asset_id` 或 `root_id` 查询路径。
  - 校验素材在线状态和根目录边界。
  - 读取视频 LUT 相关 metadata。
- 禁止事项：
  - 不在 Rust/Tauri 生产路径写 SQLite。
  - 不在 Rust/Tauri 生产路径执行 schema 初始化或 migration。
  - 不绕过 Python 连接策略新增写库 PRAGMA、锁策略或索引变更。

## 未来变更门槛

如确需 Rust/Tauri 写库，必须先单独设计并审批：

- SQLite PRAGMA 和连接超时策略。
- 与 Python 后端并发写入的锁策略。
- schema/migration 兼容方案。
- 旧库回滚和数据清理方案。
- 覆盖读写边界的 contract test。

## 回归保护

- `tests/test_database_connection_boundaries.py` 固化 Python 写入边界与 Rust/Tauri 只读预期。
- Rust fixture 测试允许写临时库，但不代表生产 Rust 路径拥有写库职责。
