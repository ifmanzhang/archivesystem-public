# ADR-0001：SQLite 使用版本化迁移

- 状态：accepted
- 日期：2026-07-10

## 背景

ArchiveSystem 必须兼容已有本地数据库。早期没有迁移账本，结构变化直接在启动时修补；统一任务运行时需要重建任务表后，这种做法会让 schema 与运行时事实分叉。

## 决策

任何 SQLite 表、索引、触发器或约束变化都必须：

1. 通过编号迁移进入 `schema_migrations` 账本，不在启动路径中做无版本的临时修补。
2. 对支持的旧库保持前向兼容，并在同一事务中原子完成或完整回滚。
3. 明确定义重复执行行为；需要离线回滚时提供受控工具，运行时不恢复 legacy 双写。
4. 在临时数据库验证升级、失败回滚、重复执行以及适用时的 up/down/up。
5. 同步 `ARCHITECTURE_REFERENCE.md`、相关领域边界文档和迁移不变量测试。

## 结果

实现入口为 `backend/app/infrastructure/sqlite/`，任务迁移规则以 `docs/job-runtime-boundaries.md` 为准。
