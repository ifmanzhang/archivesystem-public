# ArchiveSystem

[![测试](https://github.com/ifmanzhang/archivesystem-public/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ifmanzhang/archivesystem-public/actions/workflows/tests.yml)

*ArchiveSystem is a local-first Windows app for browsing, searching and maintaining large RAW, photo and video libraries without ever modifying the originals.*

作品页：[yifanzhang.dev/archive](https://yifanzhang.dev/archive)

ArchiveSystem 是运行在本机的素材库。它给分散在各个硬盘里的 RAW、照片、视频和音频建立索引，让用户可以按目录、拍摄参数、文字描述或相似画面找到素材。

它主要解决三个问题：

- **找不到**：文件名和文件夹说不清画面内容。这里用 OpenCLIP 向量做文字搜图和以图搜图，也可以按 EXIF 筛选。
- **不敢动**：原始素材只读。程序不移动、不改名、不删除原文件，派生数据只写入素材根目录下的 `.archivesystem/` 和应用数据目录。
- **不想上传**：数据库、向量库、模型推理都在本机，服务只监听 `127.0.0.1`。

![操作演示：查看照片信息、按相似画面搜索、在三维空间里整理相似图片](docs/images/demo.webp)

<details>
<summary>更多界面：图库、三维聚类、单图查看</summary>

![图库：目录树、缩略图网格、EXIF 与相似搜索](docs/images/library.webp)

![三维聚类：按画面相似度分组整理](docs/images/clusters.webp)

![单图查看：直方图、白平衡与基础调整](docs/images/loupe.webp)

</details>

> 演示和截图里的 48 张图片全部由程序生成，演示中的计算等待已快进。向量来自演示用的颜色布局占位模型（界面显示为 `demo_color_layout_placeholder`），不是 OpenCLIP，因此这些画面只展示界面，不代表检索效果。

## 主要功能

| 功能 | 说明 |
| --- | --- |
| 编目与浏览 | 递归导入目录；按目录、相机、镜头、格式、拍摄日期筛选；支持标签、收藏集和保存视图 |
| 语义检索 | 文字搜图、以图搜图，可限定目录和媒体类型 |
| 图片聚类 | 按向量相似度分组，用 UMAP / MDS 布局成可旋转的三维空间；可收藏、固定、忽略和标记复核 |
| RAW 预览与调整 | 优先用内嵌 JPEG 生成预览；按需完整解码，并把色调匹配到相机直出；调整参数存数据库，不改原图 |
| 视频处理 | 按元数据匹配 LUT 生成 Rec.709 代理，做镜头检测和关键帧提取；桌面端用 mpv 播放 |
| 拷贝校验 | 多源到多目标拷贝，逐文件哈希校验（xxHash64、MD5、SHA-1，可选 BLAKE3），支持暂停、恢复和失败重试 |
| 存储维护 | 诊断报告、派生文件清理、丢失素材重连；删除类操作先生成计划，确认后再执行 |

## 架构

| 层 | 技术 | 职责 |
| --- | --- | --- |
| 桌面壳 | Tauri 2、Rust | 窗口、目录选择、mpv 播放、后端与 Qdrant 的进程生命周期 |
| 前端 | React 19、TypeScript、Vite | 拷贝、导入、图库（含聚类）、管理四个工作区；传输类型由 OpenAPI 生成 |
| 后端 | FastAPI、Python 3.12 | 119 个 HTTP 接口；按领域划分素材、任务、扫描、视频、存储等模块 |
| 元数据 | SQLite（37 张表） | 目录、素材、任务、派生文件、向量元数据；结构变化走编号迁移 |
| 向量 | Qdrant | 只存向量点和必要标识，不写入素材的绝对路径 |
| 模型与工具 | OpenCLIP、DINOv2、TransNetV2、FFmpeg、ExifTool、LibRaw | 向量、镜头检测、转码、元数据读取、RAW 解码 |

一次导入的路径：选择目录 → 扫描任务写入 SQLite → 用户按需启动元数据、缩略图、向量任务 → 前端通过 SSE 接收进度 → 向量写入 Qdrant 后即可检索。

更细的模块和调用链见 [ARCHITECTURE_REFERENCE.md](ARCHITECTURE_REFERENCE.md)，边界说明见 [docs/README.md](docs/README.md)。

## 关键技术取舍

- **SQLite 与 Qdrant 分工**：SQLite 是唯一事实源，Qdrant 只负责近邻检索。向量库可以重建，代价是两边需要一致性检查，诊断页提供了相应的核对。
- **所有长任务共用一套运行时**：扫描、缩略图、向量、视频、拷贝都写入同一组任务表，共享暂停、取消、重试和心跳规则。迁移成本较高，但失败处理不必在每个功能里重写。见 [docs/job-runtime-boundaries.md](docs/job-runtime-boundaries.md)。
- **接口类型从后端单向生成**：Pydantic 模型 → OpenAPI → TypeScript。检查脚本逐字节比对生成结果，接口改了而前端类型没更新时直接失败。见 [docs/api-contract-boundaries.md](docs/api-contract-boundaries.md)。
- **大范围聚类不建全量矩阵**：超过 3,000 张时改用最多 512 个代表点做布局，其余分块投影。结果是近似的，换来有上限的内存占用。
- **不按端口杀进程**：停止服务前核对 PID、可执行文件路径和创建时间。端口被别的程序占用时只报告、不终止。见 [docs/SECURITY.md](docs/SECURITY.md)。
- **依赖全部锁定**：Conda、pip、npm、Cargo 都有锁文件，便携工具校验 SHA256。升级更麻烦，但安装时不会重新求解版本。见 [docs/dependency-locks.md](docs/dependency-locks.md)。

## 测试情况

以下是 2026-12-23 在 Windows 11 上对这份代码运行的结果：

| 检查 | 结果 |
| --- | --- |
| Python 测试（`unittest`，资源泄漏按错误处理） | 569 个：568 通过，1 跳过 |
| 前端组件测试（Vitest） | 206 个通过 |
| 浏览器交互测试（Playwright，模拟接口） | 15 个通过 |
| Rust 测试 | 18 个通过 |
| Ruff、TypeScript、OpenAPI 类型一致性、依赖锁、仓库格式 | 通过 |
| 前端生产构建 | 通过，最大 JS 文件 262 KB（上限 500 KB） |

每次提交后，GitHub Actions 会在 Windows 上自动运行 Python 测试（CPU 版 PyTorch）、前端测试、浏览器交互测试和生产构建；Rust 测试只在本机运行。

跳过的 1 项需要厂商 LUT 文件，仓库没有附带。测试只用合成数据，不读取真实素材。

没有实测的部分：文字搜图与以图搜图的准确率、大型素材库的吞吐量、显存占用。仓库里没有这些基准，因此不给出数字。

## 运行

需要 Windows 11（Windows 10 未实测）、Conda、WebView2 运行时，以及 rustup 管理的 Rust MSVC 工具链。锁定的 PyTorch 是 CUDA 12.8 版本；视频 GPU 处理需要 NVIDIA 显卡。

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\windows\setup.ps1      # 创建环境，下载工具、模型权重和厂商 LUT，构建前端
.\scripts\windows\start.ps1      # 启动桌面应用
.\scripts\windows\stop.ps1       # 停止本地服务
```

`setup.ps1` 会联网下载较大的模型文件。要完全离线运行，先准备好 `models\openclip`，再设置 `ARCHIVE_OPENCLIP_AUTO_DOWNLOAD=0`。可配置项示例见 [.env.example](.env.example)。

开发和验证：

```powershell
.\scripts\windows\setup.ps1 -Dev           # 追加质量工具和测试浏览器
.\scripts\windows\verify.ps1 -Full         # 全部检查
conda run -n archivesystem npm --prefix frontend run tauri:dev
conda run -n archivesystem python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

| 地址或日志 | 位置 |
| --- | --- |
| 桌面端接口 | `http://127.0.0.1:8001/api/status` |
| 单独运行后端 | `http://127.0.0.1:8000/api/status` |
| 后端日志 | `archive_data\run\backend.log` |
| 启动器日志 | `archive_data\logs\launcher.log` |

## 已知限制

- 只支持 Windows，没有安装包，需要从源码安装。
- 单用户、单机使用，没有账号和权限系统；SQLite 与缩略图不加密。
- 仓库不附带厂商 LUT。没有匹配 LUT 的 Log 视频不能生成代理，获取方式见 [SOURCES.md](backend/app/domains/video/luts/builtin/SOURCES.md)。
- 没有 ExifTool 时，只能读到相机型号、尺寸等少量元数据。
- CUDA 视频处理程序需要自行编译（`native/video_worker`）；没有它时改用 FFmpeg / PyTorch 路径。

## 第三方组件

仓库不包含第三方源码、模型权重或二进制工具，它们在安装时从各自来源获取，按各自许可证使用。主要组件如下：

| 组件 | 许可证 |
| --- | --- |
| FastAPI、Pydantic、React、OpenCLIP（代码）、TransNetV2（PyTorch 版）、rawpy | MIT |
| PyTorch、SciPy、scikit-learn、PySceneDetect、umap-learn | BSD |
| Transformers、Qdrant、DINOv2 权重 | Apache-2.0 |
| Tauri | Apache-2.0 / MIT |
| OpenCLIP ViT-bigG-14（LAION-2B）权重 | MIT |
| LibRaw、7-Zip | LGPL（7-Zip 另含 unRAR 限制） |
| pillow-heif（预编译包） | GPL-2.0 |
| FFmpeg（Conda 构建）、mpv | GPL |
| ExifTool | GPL / Artistic |

## 版权

代码供作品展示，保留所有权利。此声明只适用于本仓库的自有代码，第三方组件按各自许可证执行。
