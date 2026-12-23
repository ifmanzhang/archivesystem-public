from __future__ import annotations

from backend.app.domains.video.luts import video_lut_catalog
from backend.app.domains.video.proxy.video_metadata_proxy import prepare_video_metadata
from backend.app.domains.video.video import list_video_luts, lut_status
from backend.app.infrastructure.sqlite.database import connect_database, init_schema
from tests.video_fixtures import *


REPO_ROOT = Path(__file__).resolve().parents[1]
BUNDLED_CUBES_PRESENT = all(
    (video_lut_catalog.BUILTIN_LUT_DIR / name).exists()
    for name in (
        "sony/slog3_sgamut3cine_to_s709_v200.cube",
        "dji/dlog_m_to_rec709.cube",
        "dji/mavic4pro_dlog_m_to_rec709_v1.cube",
    )
)


class VideoMetadataLutTest(unittest.TestCase):
    def test_ffprobe_video_metadata_normalization(self) -> None:
        metadata = parse_ffprobe_json(
            {
                "streams": [
                    {
                        "codec_type": "video",
                        "codec_name": "hevc",
                        "duration": "12.5",
                        "avg_frame_rate": "30000/1001",
                        "width": 3840,
                        "height": 2160,
                        "color_primaries": "bt2020",
                        "color_transfer": "arib-std-b67",
                        "color_space": "bt2020nc",
                        "bits_per_raw_sample": "10",
                        "profile": "Main 10",
                    }
                ]
            }
        )
        self.assertEqual("hevc", metadata.codec)
        self.assertAlmostEqual(29.97, metadata.fps or 0, places=2)
        self.assertEqual("bt2020", metadata.color_primaries)
        self.assertEqual(10, metadata.bit_depth)

    def test_ffmpeg_capability_parser_detects_gpu_proxy_stack(self) -> None:
        caps = parse_ffmpeg_capabilities(
            " ... libplacebo          V->V\n ... scale_cuda        V->V\n",
            "Hardware acceleration methods:\ncuda\nvulkan\nd3d11va\n",
            " V....D h264_nvenc           NVIDIA NVENC H.264 encoder\n V....D hevc_nvenc           NVIDIA NVENC hevc encoder\n",
            "libplacebo AVOptions:\n   custom_shader_path <string>\n",
        )
        self.assertTrue(caps.libplacebo)
        self.assertFalse(caps.libplacebo_cube_lut)
        self.assertTrue(caps.libplacebo_custom_shader)
        self.assertTrue(caps.vulkan)
        self.assertTrue(caps.cuda)
        self.assertTrue(caps.scale_cuda)
        self.assertTrue(caps.h264_nvenc)

    def test_hlg_metadata_uses_builtin_rec709_transform_without_cube_lut(self) -> None:
        match = match_lut(
            {
                "color_primaries": "bt2020",
                "transfer_characteristics": "arib-std-b67",
                "matrix_coefficients": "bt2020nc",
                "codec": "hevc",
                "profile": "Main 10",
            },
            None,
        )
        self.assertEqual("builtin_hlg_to_rec709", match.status)
        self.assertIsNone(match.lut_path)
        self.assertEqual("BT.2020 HLG to Rec.709", match.rule_name)

    def test_rec709_sdr_metadata_uses_direct_proxy_without_cube_lut(self) -> None:
        match = match_lut(
            {
                "color_primaries": "smpte432",
                "transfer_characteristics": "bt709",
                "matrix_coefficients": "smpte170m",
                "codec": "hevc",
                "profile": "Main",
                "pix_fmt": "yuvj420p",
            },
            None,
        )
        self.assertEqual("direct_rec709_proxy", match.status)
        self.assertIsNone(match.lut_path)
        self.assertEqual("Direct Rec.709 / SDR", match.rule_name)

    def test_plain_h264_8bit_420_uses_direct_proxy_without_color_tags(self) -> None:
        match = match_lut(
            {
                "codec": "h264",
                "profile": "High",
                "pix_fmt": "yuv420p",
                "width": "720",
                "height": "1560",
            },
            None,
        )
        self.assertEqual("direct_rec709_proxy", match.status)

    def test_lut_matching_uses_local_rules_only(self) -> None:
        with temporary_directory() as temp_dir:
            lut_dir = Path(temp_dir) / "luts"
            lut_dir.mkdir()
            (lut_dir / "sony.cube").write_text("TITLE sony\n", encoding="utf-8")
            (lut_dir / "luts.json").write_text(
                json.dumps({"rules": [{"name": "Sony S-Log3", "match": ["sony", "s-log3"], "file": "sony.cube"}]}),
                encoding="utf-8",
            )
            match = match_lut({"camera_make": "SONY", "profile": "S-Log3"}, lut_dir)
            self.assertEqual("matched", match.status)
            self.assertEqual("Sony S-Log3", match.rule_name)
            self.assertEqual("unmatched", match_lut({"camera_make": "Canon"}, lut_dir).status)

    def test_lut_matching_supports_alias_groups_and_priority(self) -> None:
        with temporary_directory() as temp_dir:
            lut_dir = Path(temp_dir) / "luts"
            (lut_dir / "dji").mkdir(parents=True)
            (lut_dir / "sony").mkdir()
            (lut_dir / "dji" / "m4p_dlogm.cube").write_text("TITLE dji\n", encoding="utf-8")
            (lut_dir / "sony" / "s709.cube").write_text("TITLE sony\n", encoding="utf-8")
            (lut_dir / "luts.json").write_text(
                json.dumps(
                    {
                        "rules": [
                            {
                                "name": "DJI generic",
                                "file": "dji/m4p_dlogm.cube",
                                "priority": 1,
                                "all": [["dji"], ["d-log m", "dlogm"]],
                            },
                            {
                                "name": "DJI Mavic 4 Pro D-Log M",
                                "file": "dji/m4p_dlogm.cube",
                                "priority": 10,
                                "all": [["dji"], ["mavic 4 pro", "mavic4pro"], ["d-log m", "dlogm"]],
                            },
                            {
                                "name": "Sony S-Log3 S-Gamut3.Cine",
                                "file": "sony/s709.cube",
                                "priority": 5,
                                "all": [["sony"], ["s-log3", "slog3"], ["s-gamut3.cine", "sgamut3cine"]],
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            dji = match_lut({"camera_make": "DJI", "camera_model": "Mavic4Pro", "profile": "DLog-M"}, lut_dir)
            self.assertEqual("matched", dji.status)
            self.assertEqual("DJI Mavic 4 Pro D-Log M", dji.rule_name)

            sony = match_lut({"camera_make": "SONY", "profile": "SLog3 SGamut3Cine"}, lut_dir)
            self.assertEqual("matched", sony.status)
            self.assertEqual("Sony S-Log3 S-Gamut3.Cine", sony.rule_name)

    def test_prepare_video_metadata_honors_manual_lut_selection(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            lut_dir = base / "luts"
            lut_dir.mkdir()
            (lut_dir / "look.cube").write_text("TITLE look\n", encoding="utf-8")
            conn = connect_database(base / "archive.db")
            self.addCleanup(conn.close)
            init_schema(conn)
            conn.execute(
                "INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status) VALUES ('root', 'Root', ?, ?, 'active')",
                (str(base), str(base / ".archivesystem")),
            )
            conn.execute(
                """
                INSERT INTO assets(
                  asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
                  file_format, media_type, content_signature
                )
                VALUES ('clip', 'root', 'clip.mp4', 'hash', 1, 1, 'mp4', 'video', 'sig')
                """
            )
            arguments = {
                "asset": {"asset_id": "clip"},
                "source_path": base / "clip.mp4",
                "runner": FakeVideoRunner(),
                "lut_dir": lut_dir,
            }
            _metadata, automatic = prepare_video_metadata(conn, **arguments)
            self.assertEqual("direct_rec709_proxy", automatic.status)

            conn.executemany(
                "INSERT INTO asset_metadata(asset_id, key, value) VALUES ('clip', ?, ?)",
                [("manual_lut_file", "look.cube"), ("manual_lut_rule", "Picked look")],
            )
            _metadata, manual = prepare_video_metadata(conn, **arguments)
            self.assertEqual("matched", manual.status)
            self.assertEqual("Picked look", manual.rule_name)
            self.assertEqual((lut_dir / "look.cube").resolve(), manual.lut_path)
            conn.commit()
            conn.close()

    def test_downloaded_manifest_luts_match_without_bundled_cubes(self) -> None:
        manifest = json.loads((REPO_ROOT / "config" / "video_luts_manifest.json").read_text(encoding="utf-8"))
        with temporary_directory() as temp_dir, mock.patch.object(video_lut_catalog, "BUILTIN_LUT_DIR", Path(temp_dir) / "absent"):
            lut_dir = Path(temp_dir) / "video_luts"
            sony = {"camera_make": "SONY", "profile": "S-Log3", "color_primaries": "s-gamut3.cine"}
            self.assertEqual("unmatched", match_lut(sony, lut_dir).status)

            for rule in manifest["rules"]:
                cube = lut_dir / rule["file"]
                cube.parent.mkdir(parents=True, exist_ok=True)
                cube.write_text("TITLE synthetic\n", encoding="utf-8")
            (lut_dir / "luts.json").write_text(json.dumps({"rules": manifest["rules"]}), encoding="utf-8")
            self.assertEqual("Sony S-Log3 S-Gamut3.Cine to s709", match_lut(sony, lut_dir).rule_name)
            mavic4 = {"camera_make": "DJI", "camera_model": "DJI Mavic 4 Pro", "profile": "D-Log M"}
            self.assertEqual("DJI Mavic 4 Pro D-Log M to Rec.709", match_lut(mavic4, lut_dir).rule_name)

    @unittest.skipUnless(
        BUNDLED_CUBES_PRESENT,
        "厂商 LUT 没有明确的再分发许可，未随仓库提供；按 luts/builtin/SOURCES.md 放入 .cube 后执行",
    )
    def test_builtin_luts_cover_sony_slog3_and_dji_dlogm(self) -> None:
        sony = match_lut(
            {
                "camera_make": "SONY",
                "profile": "S-Log3",
                "gamma": "s-log3-cine",
                "color_primaries": "s-gamut3.cine",
            },
            None,
        )
        self.assertEqual("matched", sony.status)
        self.assertEqual("Sony S-Log3 S-Gamut3.Cine to s709 V200", sony.rule_name)
        self.assertTrue(sony.lut_path and sony.lut_path.exists())
        self.assertEqual(33, read_cube_lut(sony.lut_path).size)

        mavic4 = match_lut(
            {"camera_make": "DJI", "camera_model": "DJI Mavic 4 Pro", "profile": "D-Log M"},
            None,
        )
        self.assertEqual("matched", mavic4.status)
        self.assertEqual("DJI Mavic 4 Pro D-Log M to Rec.709 V1", mavic4.rule_name)
        self.assertTrue(mavic4.lut_path and mavic4.lut_path.exists())

        generic = match_lut({"camera_make": "DJI", "profile": "DLog-M"}, None)
        self.assertEqual("matched", generic.status)
        self.assertEqual("DJI D-Log M to Rec.709", generic.rule_name)
        self.assertTrue(generic.lut_path and generic.lut_path.exists())

        status = lut_status(None)
        self.assertTrue(status["configured"])
        self.assertGreaterEqual(status["rules"], 3)
        self.assertGreaterEqual(status["lut_files"], 3)
        names = {item["name"] for item in list_video_luts(None)}
        self.assertIn("Sony S-Log3 S-Gamut3.Cine to s709 V200", names)
        self.assertIn("DJI Mavic 4 Pro D-Log M to Rec.709 V1", names)
        self.assertIn("DJI D-Log M to Rec.709", names)

    def test_sony_xml_video_metadata_maps_gamma_for_lut_matching(self) -> None:
        metadata = normalize_exiftool_record(
            {
                "XML:DeviceManufacturer": "Sony",
                "XML:DeviceModelName": "ILCE-7SM3",
                "XML:VideoFormatVideoFrameVideoCodec": "AVC_3840_2160_H422IP@L51",
                "XML:AcquisitionRecordGroupItemName": "CaptureGammaEquation",
                "XML:AcquisitionRecordGroupItemValue": "s-log3-cine",
                "Track1:BitDepth": 10,
            }
        )
        self.assertEqual("Sony", metadata["camera_make"])
        self.assertEqual("ILCE-7SM3", metadata["camera_model"])
        self.assertEqual("s-log3-cine", metadata["gamma"])
        self.assertEqual("s-log3", metadata["transfer_characteristics"])
        self.assertEqual("s-gamut3.cine", metadata["color_primaries"])

        with temporary_directory() as temp_dir:
            lut_dir = Path(temp_dir) / "luts"
            (lut_dir / "sony").mkdir(parents=True)
            (lut_dir / "sony" / "s709.cube").write_text("TITLE sony\n", encoding="utf-8")
            (lut_dir / "luts.json").write_text(
                json.dumps(
                    {
                        "rules": [
                            {
                                "name": "Sony S-Log3 S-Gamut3.Cine",
                                "file": "sony/s709.cube",
                                "priority": 100,
                                "all": [["sony"], ["s-log3", "slog3"], ["s-gamut3.cine", "sgamut3cine"]],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            match = match_lut(metadata, lut_dir)
            self.assertEqual("matched", match.status)
            self.assertEqual("Sony S-Log3 S-Gamut3.Cine", match.rule_name)

    def test_sony_xml_video_metadata_maps_explicit_color_primaries_pair(self) -> None:
        metadata = normalize_exiftool_record(
            {
                "XML:AcquisitionRecordGroupItemName": "CaptureColorPrimaries",
                "XML:AcquisitionRecordGroupItemValue": "s-gamut3-cine",
            }
        )

        self.assertEqual("s-gamut3-cine", metadata["color_primaries"])

    def test_cube_lut_is_converted_to_mpv_hook_shader_for_gpu_proxy(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            cube = base / "identity.cube"
            cube.write_text(
                "\n".join(
                    [
                        'TITLE "identity"',
                        "LUT_3D_SIZE 2",
                        "0 0 0",
                        "1 0 0",
                        "0 1 0",
                        "1 1 0",
                        "0 0 1",
                        "1 0 1",
                        "0 1 1",
                        "1 1 1",
                    ]
                ),
                encoding="utf-8",
            )
            lut = read_cube_lut(cube)
            self.assertEqual(2, lut.size)
            shader = cube_lut_to_mpv_hook(lut)
            self.assertIn("//!HOOK MAIN", shader)
            self.assertIn("ARCHIVE_LUT_SIZE 2", shader)
            shader_path = ensure_gpu_lut_shader(cube, base / "proxy_job", max_size=17)
            self.assertTrue(shader_path.exists())
            self.assertIn("ArchiveSystem GPU 3D LUT", shader_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
