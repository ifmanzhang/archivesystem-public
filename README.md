**中文** | [English](README.en.md)

# ArchiveSystem

[![测试](https://github.com/ifmanzhang/archivesystem-public/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ifmanzhang/archivesystem-public/actions/workflows/tests.yml)

**本地影像素材管理系统：给分散在各个硬盘里的照片、RAW 和视频建立索引，用文字、图片或拍摄参数找到它们。**

作者：张一蕃 · [作品页](https://yifanzhang.dev/archive)

![操作演示：查看照片信息、按相似画面搜索、在三维空间里整理相似图片](docs/images/demo.webp)

> 演示图片全部由程序生成，等待计算的过程已快进。演示用的是占位模型，不是 OpenCLIP，因此只展示界面，不代表检索效果。

它解决三个问题：

- **找不到**：文件名说不清画面内容。ArchiveSystem 用 OpenCLIP 实现文字搜图和以图搜图，也支持按 EXIF 筛选。
- **不敢动**：程序不移动、不改名、不删除原文件。缩略图等派生文件单独存放在素材根目录的 `.archivesystem/` 和应用数据目录。
- **不想上传**：数据库、向量库和模型推理都在本机，服务只监听 `127.0.0.1`。

<details>
<summary>更多界面：图库、三维聚类、单图查看</summary>

![图库：目录树、缩略图网格、EXIF 与相似搜索](docs/images/library.webp)

![三维聚类：按画面相似度分组整理](docs/images/clusters.webp)

![单图查看：直方图、白平衡与基础调整](docs/images/loupe.webp)

</details>

## 主要功能

| 功能 | 说明 |
| --- | --- |
| 浏览与筛选 | 按目录、相机、镜头、格式、日期筛选；支持标签、收藏集和保存视图 |
| 语义检索 | 文字搜图、以图搜图，可限定目录和媒体类型 |
| 相似聚类 | 把相似图片分组，放进可旋转的三维空间里整理 |
| RAW 与视频 | 预览 RAW 并做非破坏性调整；为视频套用 LUT 并生成代理文件、检测镜头、提取关键帧 |
| 拷贝校验 | 多源到多目标拷贝，逐文件哈希校验，支持暂停和恢复 |
| 存储维护 | 重连丢失素材；清理派生文件前先生成计划，确认后才执行 |

## 架构

| 层 | 技术 | 职责 |
| --- | --- | --- |
| 桌面 | Tauri 2、Rust | 窗口、视频播放、后端进程的启动和停止 |
| 前端 | React 19、TypeScript | 拷贝、导入、图库、管理四个工作区 |
| 后端 | FastAPI、Python 3.12 | 123 个接口，按素材、任务、视频、存储等领域划分 |
| 数据 | SQLite、Qdrant | SQLite 保存全部元数据，Qdrant 只做向量检索 |
| 模型与工具 | OpenCLIP、DINOv2、TransNetV2、FFmpeg、LibRaw | 向量、镜头检测、转码、RAW 解码 |

模块和调用链见[架构参考](ARCHITECTURE_REFERENCE.md)。

## 关键取舍

- **元数据以 SQLite 为准。** 向量库损坏后可以重建。代价是 SQLite 与向量库可能不一致，因此诊断页提供核对功能。
- **长任务共用一套运行机制。** 扫描、向量计算、视频处理和拷贝共用暂停、取消和重试规则，不必各写一遍。[说明](docs/job-runtime-boundaries.md)
- **接口类型从后端自动生成。** 后端改了而前端没更新，检查会直接失败。[说明](docs/api-contract-boundaries.md)
- **大批量聚类使用近似算法。** 超过 3,000 张时，最多用 512 个代表点计算布局，牺牲部分精度，换取可控的内存占用。

## 测试

2026-12-23 在 Windows 11 上的结果：

| 检查 | 结果 |
| --- | --- |
| Python | 568 项通过，1 项跳过（缺少未附带的厂商 LUT） |
| 前端组件 / 浏览器交互 | 206 项 / 15 项通过 |
| Rust | 18 项通过 |

除 Rust 外，以上测试在每次推送到主分支后由 GitHub Actions 自动运行。**尚未实测**：检索准确率、大型素材库的处理速度和显存占用。

## 运行

需要 Windows 11、Conda、WebView2 和 Rust MSVC 工具链。用 GPU 处理视频需要 NVIDIA 显卡。

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\windows\setup.ps1      # 安装环境，下载工具和模型（体积较大），构建前端
.\scripts\windows\start.ps1      # 启动
.\scripts\windows\stop.ps1       # 停止
```

首次使用：导入目录后，依次启动元数据、缩略图和向量任务。向量任务完成后，才能用文字或图片搜索。

<details>
<summary>开发、离线运行与排查</summary>

```powershell
.\scripts\windows\setup.ps1 -Dev           # 另外安装代码检查工具和测试浏览器
.\scripts\windows\verify.ps1 -Full         # 运行全部检查
conda run -n archivesystem npm --prefix frontend run tauri:dev
conda run -n archivesystem python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

离线运行：先准备好 `models\openclip`，再设置环境变量 `ARCHIVE_DINOV2_ENABLED=0`。单独运行后端时，还要设置 `ARCHIVE_OPENCLIP_AUTO_DOWNLOAD=0`；桌面端会把它固定为 1。其他环境变量见 [.env.example](.env.example)。

| 用途 | 位置 |
| --- | --- |
| 桌面端接口 | `http://127.0.0.1:8001/api/status` |
| 单独运行后端 | `http://127.0.0.1:8000/api/status` |
| 后端日志 | `archive_data\run\backend.log` |
| 启动器日志 | `archive_data\logs\launcher.log` |

</details>

## 已知限制

- 只支持 Windows，没有安装包，需要从源码安装。
- 单用户、单机使用；没有账号系统，数据库和缩略图不加密。
- 仓库不附带厂商 LUT，安装脚本会从厂商地址下载。如果下载后仍没有匹配的 LUT，对应的 Log 视频就不能生成代理，见[LUT 来源](backend/app/domains/video/luts/builtin/SOURCES.md)。
- 没有 ExifTool 时，只能读到相机型号、尺寸等少量元数据。
- CUDA 视频处理程序需要自行编译（`native/video_worker`）；没有它时改用 FFmpeg / PyTorch。

## 版权

本仓库的代码供作品展示，保留所有权利。第三方组件不包含在仓库中，安装时从各自来源获取，并按各自许可证使用。

<details>
<summary>主要第三方组件的许可证</summary>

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

</details>
