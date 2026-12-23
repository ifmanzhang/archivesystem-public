use serde_json::Value;

pub(super) fn parse_video_params(
    value: Option<&Value>,
) -> (Option<String>, Option<String>, Option<String>) {
    let Some(Value::Object(map)) = value else {
        return (None, None, None);
    };
    let width = map
        .get("w")
        .or_else(|| map.get("dw"))
        .and_then(Value::as_i64);
    let height = map
        .get("h")
        .or_else(|| map.get("dh"))
        .and_then(Value::as_i64);
    let resolution = match (width, height) {
        (Some(w), Some(h)) => Some(format!("{w}x{h}")),
        _ => None,
    };
    let bit_depth = map
        .get("component-depth")
        .or_else(|| map.get("bits-per-channel"))
        .and_then(Value::as_i64)
        .map(|bits| format!("{bits}-bit"));
    let chroma_format = map
        .get("chroma-location")
        .or_else(|| map.get("pixelformat"))
        .and_then(Value::as_str)
        .map(str::to_string);
    (resolution, bit_depth, chroma_format)
}
