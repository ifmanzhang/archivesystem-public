export const rootTree = [
  {
    root_id: "root_1",
    display_name: "Mock Library",
    root_path: "C:\\Mock",
    sidecar_path: "C:\\Mock\\.archivesystem",
    status: "active",
    created_at: "2026-01-01 00:00:00",
    asset_count: 4,
    tree: {
      name: "",
      path: "",
      asset_count: 4,
      children: [
        { name: "Day1", path: "Day1", asset_count: 3, children: [] },
        { name: "Day2", path: "Day2", asset_count: 1, children: [] },
      ],
    },
  },
];

export function asset(asset_id: string, relative_path: string, media_type: "image" | "video", extra: Record<string, unknown> = {}) {
  return {
    asset_id,
    root_id: "root_1",
    root_name: "Mock Library",
    relative_path,
    size_bytes: 1024,
    mtime_ns: 1,
    file_format: media_type === "video" ? "mp4" : "jpg",
    media_type,
    camera_model: "Sony A7",
    scan_status: "indexed",
    updated_at: "2026-01-01 00:00:00",
    ...extra,
  };
}

export const allAssets = [
  asset("img_1", "Day1/image-a.jpg", "image"),
  asset("img_2", "Day1/image-b.jpg", "image"),
  asset("raw_1", "Day1/raw-file.arw", "image", { file_format: "arw", is_raw: true }),
  asset("vid_1", "Day2/clip.mp4", "video", {
    segment_id: "seg_1",
    segment_type: "video_keyframe",
    segment_label: "Interest",
    start_ms: 5000,
    end_ms: 15000,
    keyframe_ms: 7000,
  }),
];
