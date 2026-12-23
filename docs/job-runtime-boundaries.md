# Job 运行时边界

## 单一事实源

生产代码只把 `jobs`、`job_items`、`job_events` 作为任务状态的事实源。扫描、元数据、
缩略图、向量、视频、图片聚类、复制校验和维护计划不得再向旧的
`scan_jobs`、`scan_job_items`、`job_lifecycle_events` 双写。

旧表名只允许出现在以下兼容边界：

- 编号迁移 `59001` / `59002`；
- 离线回滚实现和回滚脚本；
- 对外保持兼容的存储清理字段名，例如 `scan_jobs`。

`JobRuntimeService` 是 canonical 数据访问门面。它按职责拆为 job、item、lifecycle、
event、retry、recovery、retention 等 mixin；业务领域通过 `JobService`、`JobManager`
或该门面的窄接口访问，不能直接恢复第二套生命周期实现。

## 状态与任务类别

Job 活跃状态为 `queued`、`running`、`pausing`、`paused`、`cancelling`；终态为
`completed`、`completed_with_errors`、`failed`、`cancelled`、`expired`、`blocked`。
Item 活跃状态为 `pending`、`running`；终态为 `succeeded`、`failed`、`skipped`、
`cancelled`、`ignored`、`resolved`。

任务类别集中定义在 `backend/app/domains/jobs/runtime/status.py`：

- processing：`scan`、`metadata`、`thumbnail`、`embedding`、`video`、`image_cluster`；
- copy：`copy_verify`；
- plan：`import_preflight`、`storage_cleanup`、`archive_package`、`diagnostics_action`。

外部兼容响应可以把 `queued` 映射为旧名称 `created`、把 `succeeded` 映射为 `done`，
但兼容名称不能写回 canonical 表。Job 终态不可改写为另一终态；重复写入同一终态是
幂等操作。Job item 必须以 `(job_id, stage, asset_id)` 或
`(job_id, stage, relative_path)` 提供稳定逻辑身份，重试与跨连接重复插入不得生成副本。

## Worker 所有权与安全边界

- 长任务使用 worker 自有的 SQLite 连接，创建者负责关闭。
- 文件系统、模型推理、Qdrant 和长时间等待放在写事务之外。
- worker 在每个可中断单元之间调用统一的 safe-boundary 判断，落实 pause/cancel；
  请求线程只持久化意图，不假定 worker 已经停止。
- 进度、item 结果和终态写入使用短事务；需要跨进程可见时保留明确的 durability
  checkpoint。
- 启动恢复把遗留活跃任务收敛到可解释状态，并补齐未落终态的 item；不能让 Job 与
  item 永久分裂。
- heartbeat 只更新活性时间，不制造无界事件日志；用户可见的状态变化才写 event。
- 当前应用按单进程调度；数据库 CAS 保证终态、artifact 和聚类结果只有一个发布者，但
  尚未为跨进程重复 dispatch 提供 lease/token。若未来支持多进程 worker，必须先增加
  带过期时间的执行权 claim，不能把 `running` 状态本身当作所有权凭证。

## 视频任务 command 边界

视频 HTTP body 继续由 `VideoProcessRequest` 定义和校验，公开字段、默认值与 full/stage
route 不变。`routes/jobs.py` 在 transport 边界将它投影为 frozen/slotted
`VideoProcessCommand` 或 `VideoStageCommand`；queue、retry dispatcher、workflow service
和 full/stage processor 只传递 command，不再重复展开同一组 workflow 关键字参数。

`VideoProcessCommand.job_options()` 必须精确保留原有 15 个持久化 key；
`VideoStageCommand.job_options()` 只额外增加 `stage`，共 16 个 key。runner 和运行时
detector 对象是执行注入，不进入 `options_json`，也不能参与任务恢复序列化。

视频 retry 只处理 retry planner 选出的失败 item。`for_retry()` 可以从原任务
`options_json` 恢复 folder、force、detector 名称和 tuning 参数，但必须丢弃原来的
`asset_id` 与 `limit`，并用失败 item 的 `asset_ids` 作为唯一资产集合；否则旧任务 scope
可能再次截断重试范围，或把已经成功的素材带入重试。

## HTTP 与前端边界

`GET /api/jobs` 返回 `CanonicalJobResponse[]`，支持 `status`、`job_kind`、`root_id`
服务端过滤。未指定状态时活跃任务优先排序，避免 SSE 的窗口上限隐藏正在运行的任务。
只有 processing 与 copy 类别拥有可消费安全边界的 worker，才接受 pause、resume、cancel，
并返回完整 canonical Job；plan 与未知类别返回 400，不得留下无人消费的 pausing/cancelling。
复制校验仍通过专用服务启动和唤醒 worker；通用控制路由负责把控制动作分派给该服务。

前端只保存 `CanonicalJob[]`。`frontend/src/features/jobs/` 统一持有 canonical models、API、组件、样式和测试，
其中 `useJobs` 是列表、SSE 和轮询状态的唯一拥有者；HTTP/SSE
对账不得让同一 job 从终态回退到活跃状态。其他功能
完成操作后只触发 refresh/invalidate。进度展示通过纯 view model 派生，
`processed_items` 已包含成功、失败和跳过项，不得再次累加。创建任务仍使用各领域专用
端点，通用 `POST /api/jobs` 只表示创建 canonical 记录，不隐式启动领域 worker。

## 升级与显式回滚

初始化 schema 与编号迁移在同一 `BEGIN IMMEDIATE` 中执行：

1. `59001 backfill_legacy_scan_jobs` 校验旧状态和逻辑身份，将缺失数据合并到 canonical
   表；已有 canonical 记录优先。
2. `59002 retire_legacy_scan_job_tables` 校验 job、item、event 对等性后原子删除三张旧表。

未知状态、身份冲突、重复逻辑 item、迁移账本名称或 checksum 不一致都会令整个初始化
回滚。迁移可重复执行，并通过迁移账本避免并发初始化重复应用。

需要退回旧版本时，先停止后端并备份数据库，再离线运行：

```powershell
python scripts/rollback_job_runtime.py C:\path\to\archive.db --yes
```

脚本从 canonical 表重建旧表并移除 `59001`、`59002` 的账本记录。再次启动当前版本会
重新执行单轨迁移。canonical 表在降级期间保持为无损事实源；旧版本对已有 legacy 行的
状态、计数和诊断更新会在再次升级时按 provenance 合并，但旧版本删除的历史行不会反向
删除 canonical 历史，升级后如需释放空间应重新执行当前版本的存储清理。该脚本是兼容
回滚工具，不代表生产代码可以恢复双写。旧 schema 无法表示已经删除 library root 后
留下的 `root_id=NULL` 历史任务；回滚会在结果中的 `skipped_jobs` 计数并跳过这些任务及其
item/event，canonical 历史仍完整保留。

## 回归门槛

任何 Job 变更至少覆盖：状态转换、pause/cancel 安全边界、失败与重试、跨连接幂等、
启动恢复、历史保留、API/OpenAPI 契约、前端 hook/组件和旧库升级。schema 变更还必须在
临时数据库上覆盖 fresh、legacy、mixed、并发、故障注入以及 up-down-up 路径；不得直接
对真实 `archive_data/archive.db` 做迁移试验。数据库一致性诊断必须同时检查终态计数分类、
item 逻辑身份重复以及身份 trigger/unique index 是否仍存在。
