# 内置 LUT 规则与来源

本目录只提交匹配规则 `luts.json`，不提交 `.cube` 文件。没有找到 DJI 与 Sony 允许再分发这些文件的明确许可（not redistributed），因此公开仓库不附带。

缺少 `.cube` 时，规则会被跳过：Rec.709 / SDR 和 BT.2020 HLG 素材不受影响，Log 素材显示为“未匹配”，需要先准备 LUT。

## 获取方式

- 推荐：运行 `scripts/windows/download-video-luts.ps1`，从厂商地址下载到 `archive_data/video_luts`，并生成对应规则。`setup.ps1` 会自动调用它。下载地址见 `config/video_luts_manifest.json`。
- 手动：从厂商页面下载后，按下表的文件名放到本目录。这些路径已被 `.gitignore` 排除。

`archive_data/video_luts` 的优先级始终高于本目录。

| 文件 | 来源 | SHA256 | 用途 |
| --- | --- | --- | --- |
| `sony/slog3_sgamut3cine_to_s709_v200.cube` | Sony Cine 的 `Slog3-S-Gamut3.Cine_To_s709_V200.zip`，https://sony-cinematography.com/resources/luts/ | `79F33E0DBA22F5E2E9710EF58C6CA3D331304A6DC2B66B5ED5047145ACC37A4D` | S-Log3 / S-Gamut3.Cine 转 s709 |
| `dji/dlog_m_to_rec709.cube` | DJI，https://docs.djicdn.com/Products+info/DLog-M+to+Rec709.cube | `73578DEC18662D12C27C6BF7EA6584AE0E90AD4CA10E432EE7655AC776FB96DF` | D-Log M 转 Rec.709 |
| `dji/mavic4pro_dlog_m_to_rec709_v1.cube` | DJI，https://www.dji.com/downloads/softwares/mavic-4-pro-dlog-m-to-rec709-lut | `CA8907D00573504B88D8BAEDBB43F417F8C408B65C8ED4BA062516BC626070DC` | Mavic 4 Pro D-Log M 转 Rec.709 |

这些 LUT 的权利归各自厂商所有。
