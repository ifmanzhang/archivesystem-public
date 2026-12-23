# Workspace 能力边界

## 目标

`useWorkspaceController` 是 Workspace 的组合根，而不是供所有组件共享的扁平状态包。它只返回八个顶层能力组：

```text
layout / navigation / library / jobs / clusters / storage / copy / overlays
```

这八个键是完整公共契约。不得增加顶层业务字段、字符串索引签名或扁平兼容层；需要新增状态或操作时，应先判断所属能力组，再只把该能力传给实际消费者。

## 能力职责

| 能力组 | 主要职责 | 主要来源 |
| --- | --- | --- |
| `layout` | 左右栏、筛选栏、胶片栏的折叠状态、尺寸与 resize 入口 | `useWorkspaceChrome` |
| `navigation` | Workspace 模块、导入/素材库 surface、中心模式、视图模式、root/folder 选择与目录多选 | `useWorkspaceNavigation` |
| `library` | root 导入与目录树、素材列表和筛选、搜索、saved/quick views、素材选择与 loupe、图片调整、relink | gallery、selection、search、saved-view、import/relink hooks |
| `jobs` | canonical job 快照与控制、目录加工操作、视频处理参数 | `useJobs`、`useDirectoryProcessingController` |
| `clusters` | 图片聚类任务、结果、workbench 和决策流程 | image-clusters feature 的 `useImageClusters` / `ImageClustersController` |
| `storage` | 存储摘要与健康、诊断/清理计划、归档包操作，以及刷新后的代理缓存检查 | storage feature 的 `useStorageManagement`、`useVideoProxyCacheWarning` |
| `copy` | 拷贝校验目录选择、任务配置、任务创建与控制 | `useCopyVerify` |
| `overlays` | 目录选择器、root 删除/重定位、资源管理器菜单和视频代理缓存提醒等跨 surface 浮层状态 | picker、root removal/relink、context-menu hooks |

能力组表达的是宿主编排职责，不意味着把领域实现迁入 Workspace。`clusters` 直接引用 feature 的 `ImageClustersController`；jobs 与 storage 也由各自垂直 feature 向宿主提供窄 controller 或 view model，Workspace 只负责跨能力编排。

## 依赖方向

```text
domain hooks / vertical features
              ↓
    useWorkspaceController
              ↓
       WorkspaceShell
              ↓
LeftRail / TopChrome / Center / RightRail / Overlays
              ↓
       leaf components
```

- `WorkspaceShell` 是生产代码中唯一调用 `useWorkspaceController`、唯一持有完整 `WorkspaceController` 的组件。
- `WorkspaceLeftRail`、`WorkspaceTopChrome`、`WorkspaceCenter`、`WorkspaceRightRail` 和 `WorkspaceOverlays` 只接收显式 capability props；消费者还可以用 `Pick<...>` 进一步缩窄字段。
- 子组件不得接收名为 `controller` 的聚合 prop、等价于完整 `WorkspaceController` 的类型，或导入聚合 controller 类型来恢复扁平访问。
- feature、domain hook 和 leaf component 不得反向依赖 Workspace 组合根。能力之间的协作在 `useWorkspaceController` 内完成，由 `WorkspaceShell` 负责向下分发。
- `RightRailChrome` 只接收 `collapsed`、`onToggleCollapsed`、`onResizeStart` 三个显式 layout 输入；它不接收 layout group 或完整 controller。
- `StorageRightRailSummary` 只接收 feature-owned `StorageManagementController`；它与中心区、左栏共用 storage feature 的单一缓存 lazy presentation。图片聚类右栏经自己的 lazy feature boundary 只接收 `ImageClustersController`，两者均不依赖其他 Workspace 能力。

## 修改规则

1. 新增状态或操作时，先放入已有职责最接近的能力组；只有出现独立、稳定且有明确消费者边界的新领域时才考虑增加能力组，并同步修改精确键契约。
2. 新组件只声明自己需要的 capability group；字段较少时优先使用 `Pick` 或显式 handler props。
3. 跨能力协作留在组合根，例如存储刷新后检查视频代理缓存；不要让一个 leaf component 为此接收两个无关的大对象。
4. 不新增 flat alias、`...controller` spread、兼容 facade 或字符串索引签名。
5. 修改本边界时同步更新 `ARCHITECTURE_REFERENCE.md`、本文件、compile-time contract 和 AST guard。

## 契约与排障

`frontend/src/workspace/__tests__/workspaceController.contract.test.ts` 使用 `expectTypeOf` 编译期断言保证 `keyof WorkspaceController` 精确等于八个能力键，并确认历史扁平字段不可见。

`scripts/check_frontend_workspace_contracts.mjs` 通过 TypeScript compiler API 读取真实 AST 和类型信息，检查：

- 聚合返回类型没有缺失键、额外键或字符串索引签名；
- 只有 `WorkspaceShell.tsx` 调用 `useWorkspaceController`；
- 五个 Workspace 分区、`RightRailChrome` 和 storage 的三个 lazy presentation surface 没有导入或接收完整 controller；
- 组件 props 不含 `controller`，也不与聚合类型等价。
- storage models/API/hooks/components/styles 只有一个 feature owner，旧 root 路径不存在；三个展示面只能通过一个缓存 dynamic import 加载。

优先验证命令：

```powershell
npm --prefix frontend run typecheck
npm --prefix frontend run test:components -- workspaceController.contract.test.ts
npm --prefix frontend run lint
```

若 `frontend workspace contract failed` 报错，先按消息分类：

1. `missing capability groups` / `forbidden flat`：检查 `useWorkspaceController` 的最终 `return` 是否仍精确返回八组。
2. `only WorkspaceShell.tsx may call`：删除新的聚合 hook 调用，由 Shell 分发所需能力。
3. `must not receive/import the full WorkspaceController`：把组件 prop 改成具体 capability、`Pick` 或显式 handler。
4. 图片聚类相关依赖报错：继续检查 `frontend/src/features/image-clusters/` 的 public/lazy boundary，不能通过 Workspace 类型绕回 feature。
5. storage ownership/lazy 报错：检查 `frontend/src/features/storage/` 的 public/API boundary、`presentation.ts` 与 `lazyPresentation.tsx`；不得恢复 root shim 或从宿主静态导入具体展示组件。
