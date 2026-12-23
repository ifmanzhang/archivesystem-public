# 依赖与外部工具锁边界

ArchiveSystem 的可复现安装目标固定为 Windows x86-64、CPython 3.12.13。`environment.yml`、
`backend/requirements*.txt` 和 Windows `.in` 文件是人工维护输入；安装脚本只消费已提交的锁，
不会在用户机器上重新求解版本。

## 所有权

| 层 | 人工输入 | 安装锁 | 所有权 |
| --- | --- | --- | --- |
| Conda | `environment.yml` | `conda-lock.yml`、`conda-win-64.lock` | Python、Node、pip/setuptools/wheel、FFmpeg、ExifTool 及其 Conda 闭包 |
| pip runtime | `backend/requirements.txt`、`backend/requirements-windows.in` | `backend/requirements-windows.lock.txt` | 后端应用包、CUDA `torch==2.11.0+cu128` 与完整传递依赖 |
| pip dev | runtime 输入、`backend/requirements-dev.txt`、`backend/requirements-dev-windows.in` | `backend/requirements-dev-windows.lock.txt` | runtime 全集加质量工具 |
| Node | `frontend/package.json` | `frontend/package-lock.json` | 前端依赖 |
| Rust | `src-tauri/Cargo.toml` | `src-tauri/Cargo.lock` | 桌面端依赖 |
| 便携工具 | `config/windows-tool-artifacts.json` | 同一 manifest 中的不可变 URL 与 SHA256 | Qdrant、ExifTool、mpv、7-Zip |

Conda 与 pip 不得分别安装两套应用依赖。packaging、setuptools 和 wheel 等 bootstrap 包由
Conda 唯一拥有，并从 pip hash lock 中显式排除。`tzdata` 是唯一且受校验的替换例外：Conda
explicit lock 在冷创建时提供系统时区数据，随后 pip hash lock 安装语义对应的 `tzdata==2025.3`，
使 pandas 能读取 Python distribution 元数据。最终环境由 pip 拥有该记录；除此以外两套集合不得重叠。

## 安装与漂移

`scripts/windows/install-locked-environment.ps1` 限定 conda-forge 通道，从 `conda-win-64.lock` 冷创建环境，再用
`pip --require-hashes --no-deps --only-binary=:all:` 安装 runtime 或 dev 锁。`setup.ps1` 只调度
该脚本，不再调用 `conda env update`、普通 `pip install -r` 或第二条 CUDA PyTorch 安装路径。

已存在环境必须与选择的 profile 精确一致；检查器会逐项比较 Conda 制品 URL、subdir 与 MD5，
并验证 PyPI 版本和可见 distribution。脚本不会用 `conda install --file` 静默保留额外包。
发生漂移时默认硬失败，并提示显式使用 `-RecreateEnvironment`。该开关拒绝 Conda `base` 和
当前激活环境，防止误删。切换 runtime/dev profile 也应使用独立环境或显式重建。

外部工具先下载到 `.partial`，SHA256 与 manifest 一致后才移动、解压或执行。缓存每次重验；
损坏缓存会删除并硬失败。安装 receipt 同时绑定版本、URL、归档摘要、主可执行文件摘要和完整
安装目录树摘要，所以旧版本或被篡改的 DLL/sidecar 不会因“exe 已存在”而被静默复用。ExifTool 只有普通网络/解压失败
可以回退 Conda，摘要不匹配不可降级为 warning。

## 再生成与验收

锁生成器固定为 `conda-lock==4.0.2` 与 `pip-tools==7.5.3`。再生成必须在干净的 Windows
CPython 3.12 环境完成，审查所有版本变化后同步更新 `config/dependency-locks.json` 中的输入
与输出 SHA256。不得用已有混合环境的 `pip freeze` 代替解析。

提交前至少运行：

```powershell
python scripts\check_dependency_locks.py
python -m unittest tests.test_dependency_lock_contracts tests.test_toolchain_contracts
scripts\windows\verify.ps1 -Full -DependencyProfile dev
```

冷安装验收应使用唯一临时 Conda 环境：从 explicit lock 创建、安装 dev hash lock、执行 installed
checker 与 `pip check`，再重复安装和检查一次证明幂等，最后在 `finally` 中删除该临时环境。
不要为 smoke test 修改真实 `archivesystem` 环境、`archive_data` 或用户素材目录。
