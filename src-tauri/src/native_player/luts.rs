use serde_json::Value;
use std::{
    collections::HashSet,
    fs,
    path::{Path, PathBuf},
};

pub(super) fn match_lut_for_values(
    root: &Path,
    values: &[String],
) -> (Option<PathBuf>, Option<String>) {
    for lut_dir in candidate_lut_dirs(root, false) {
        let matched = match_lut_for_values_in_dir(&lut_dir, values);
        if matched.0.is_some() {
            return matched;
        }
    }
    (None, None)
}

fn match_lut_for_values_in_dir(
    lut_dir: &Path,
    values: &[String],
) -> (Option<PathBuf>, Option<String>) {
    let rules_path = lut_dir.join("luts.json");
    let Ok(text) = fs::read_to_string(&rules_path) else {
        return (None, None);
    };
    let text = text.trim_start_matches('\u{feff}');
    let Ok(payload) = serde_json::from_str::<Value>(text) else {
        return (None, None);
    };
    let Some(rules) = payload.get("rules").and_then(Value::as_array) else {
        return (None, None);
    };
    let haystack = normalize_lut_text(&values.join(" "));
    let compact = haystack.replace(' ', "");
    let mut sorted_rules: Vec<&Value> = rules.iter().collect();
    sorted_rules.sort_by_key(|rule| -(rule.get("priority").and_then(Value::as_i64).unwrap_or(0)));
    let Ok(lut_root) = lut_dir.canonicalize() else {
        return (None, None);
    };
    let mut best: Option<(f64, PathBuf, Option<String>)> = None;
    for rule in sorted_rules {
        let exact = lut_rule_matches(rule, &haystack, &compact);
        let score = if exact {
            1.0
        } else {
            lut_rule_score(rule, &haystack, &compact)
        };
        if score < 0.62 {
            continue;
        }
        let Some(file) = rule.get("file").and_then(Value::as_str) else {
            continue;
        };
        let Ok(candidate) = lut_dir.join(file).canonicalize() else {
            continue;
        };
        if !candidate.starts_with(&lut_root)
            || candidate.extension().and_then(|item| item.to_str()) != Some("cube")
        {
            continue;
        }
        let name = rule
            .get("name")
            .and_then(Value::as_str)
            .map(str::to_string)
            .or_else(|| {
                candidate
                    .file_stem()
                    .and_then(|item| item.to_str())
                    .map(str::to_string)
            });
        if exact {
            return (Some(candidate), name);
        }
        if best.as_ref().map(|item| score > item.0).unwrap_or(true) {
            best = Some((score, candidate, name));
        }
    }
    if let Some((_score, candidate, name)) = best {
        return (Some(candidate), name);
    }
    (None, None)
}

pub(super) fn match_manual_lut(
    root: &Path,
    file_name: &str,
    name: Option<&str>,
) -> (Option<PathBuf>, Option<String>) {
    let normalized = file_name
        .replace('\\', "/")
        .trim_start_matches('/')
        .to_string();
    if normalized.is_empty() || normalized.split('/').any(|part| part == "..") {
        return (None, None);
    }
    for lut_dir in candidate_lut_dirs(root, false) {
        let matched = match_manual_lut_in_dir(&lut_dir, &normalized, name);
        if matched.0.is_some() {
            return matched;
        }
    }
    (None, None)
}

fn match_manual_lut_in_dir(
    lut_dir: &Path,
    normalized: &str,
    name: Option<&str>,
) -> (Option<PathBuf>, Option<String>) {
    let Ok(lut_root) = lut_dir.canonicalize() else {
        return (None, None);
    };
    let Ok(candidate) = lut_dir.join(normalized).canonicalize() else {
        return (None, None);
    };
    if candidate.starts_with(&lut_root)
        && candidate.extension().and_then(|item| item.to_str()) == Some("cube")
    {
        return (
            Some(candidate.clone()),
            name.map(str::to_string).or_else(|| {
                candidate
                    .file_stem()
                    .and_then(|item| item.to_str())
                    .map(str::to_string)
            }),
        );
    }
    (None, None)
}

fn candidate_lut_dirs(root: &Path, create_user_dir: bool) -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    let user_dir = root.join("archive_data").join("video_luts");
    if create_user_dir {
        let _ = fs::create_dir_all(&user_dir);
    }
    if user_dir.exists() {
        dirs.push(user_dir);
    }
    let builtin_dir = root
        .join("backend")
        .join("app")
        .join("domains")
        .join("video")
        .join("luts")
        .join("builtin");
    if builtin_dir.exists() {
        dirs.push(builtin_dir);
    }
    let mut seen = HashSet::new();
    dirs.into_iter()
        .filter_map(|dir| dir.canonicalize().ok())
        .filter(|dir| seen.insert(dir.clone()))
        .collect()
}

fn lut_rule_matches(rule: &Value, haystack: &str, compact: &str) -> bool {
    if let Some(groups) = rule.get("all").and_then(Value::as_array) {
        return !groups.is_empty()
            && groups
                .iter()
                .all(|group| lut_alias_group_matches(group, haystack, compact));
    }
    if let Some(tokens) = rule.get("match").and_then(Value::as_array) {
        return !tokens.is_empty()
            && tokens
                .iter()
                .all(|token| lut_alias_group_matches(token, haystack, compact));
    }
    false
}

fn lut_rule_score(rule: &Value, haystack: &str, compact: &str) -> f64 {
    if let Some(groups) = rule.get("all").and_then(Value::as_array) {
        if groups.is_empty() {
            return 0.0;
        }
        let scores: Vec<f64> = groups
            .iter()
            .map(|group| lut_alias_group_score(group, haystack, compact))
            .collect();
        let strong = scores.iter().filter(|score| **score >= 0.94).count();
        if strong >= 2 {
            return scores.iter().sum::<f64>() / scores.len() as f64;
        }
        return 0.0;
    }
    if let Some(tokens) = rule.get("match").and_then(Value::as_array) {
        if tokens.is_empty() {
            return 0.0;
        }
        let scores: Vec<f64> = tokens
            .iter()
            .map(|token| lut_alias_group_score(token, haystack, compact))
            .collect();
        return scores.iter().sum::<f64>() / scores.len() as f64;
    }
    0.0
}

fn lut_alias_group_matches(group: &Value, haystack: &str, compact: &str) -> bool {
    if let Some(items) = group.as_array() {
        return items
            .iter()
            .any(|item| lut_alias_group_matches(item, haystack, compact));
    }
    let Some(alias) = group.as_str() else {
        return false;
    };
    let token = normalize_lut_text(alias);
    !token.is_empty() && (haystack.contains(&token) || compact.contains(&token.replace(' ', "")))
}

fn lut_alias_group_score(group: &Value, haystack: &str, compact: &str) -> f64 {
    if let Some(items) = group.as_array() {
        return items
            .iter()
            .map(|item| lut_alias_group_score(item, haystack, compact))
            .fold(0.0, f64::max);
    }
    let Some(alias) = group.as_str() else {
        return 0.0;
    };
    let token = normalize_lut_text(alias);
    if token.is_empty() {
        return 0.0;
    }
    let compact_token = token.replace(' ', "");
    if haystack.contains(&token) || compact.contains(&compact_token) {
        return 1.0;
    }
    let token_words: Vec<&str> = token.split_whitespace().collect();
    let hay_words: Vec<&str> = haystack.split_whitespace().collect();
    if token_words.len() > 1 && token_words.iter().all(|word| hay_words.contains(word)) {
        return 0.96;
    }
    if token.len() >= 5 && haystack.contains(token_words.first().copied().unwrap_or("")) {
        return 0.7;
    }
    0.0
}

fn normalize_lut_text(value: &str) -> String {
    let text = value
        .to_lowercase()
        .replace("rec.709", "rec709")
        .replace("bt.709", "bt709");
    let mut output = String::with_capacity(text.len());
    let mut last_space = true;
    for ch in text.chars() {
        if ch.is_ascii_alphanumeric() {
            output.push(ch);
            last_space = false;
        } else if !last_space {
            output.push(' ');
            last_space = true;
        }
    }
    output.trim().to_string()
}

pub(super) fn mpv_property_path(path: &Path) -> String {
    path.to_string_lossy().to_string()
}

#[cfg(test)]
mod tests {
    use super::{match_lut_for_values, match_manual_lut};
    use std::{
        fs,
        path::{Path, PathBuf},
    };

    const SONY_LUT: &str = "sony/slog3_sgamut3cine_to_s709_v200.cube";

    /// 厂商 .cube 不随仓库分发，用真实规则加合成文件搭一个临时仓库根目录。
    struct TempRoot(PathBuf);

    impl TempRoot {
        fn new(label: &str) -> Self {
            let root = std::env::temp_dir()
                .join(format!("archivesystem-lut-{label}-{}", std::process::id()));
            let builtin = "backend/app/domains/video/luts/builtin";
            let rules = Path::new(env!("CARGO_MANIFEST_DIR"))
                .parent()
                .expect("src-tauri has a repository parent")
                .join(builtin)
                .join("luts.json");
            let target = root.join(builtin);
            fs::create_dir_all(target.join("sony")).expect("create temporary LUT directory");
            fs::copy(rules, target.join("luts.json")).expect("copy built-in LUT rules");
            fs::write(target.join(SONY_LUT), "TITLE synthetic\n").expect("write synthetic LUT");
            Self(root)
        }
    }

    impl Drop for TempRoot {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn manual_lut_can_resolve_builtin_lut_files() {
        let root = TempRoot::new("manual");
        let (path, name) = match_manual_lut(
            &root.0,
            SONY_LUT,
            Some("Sony S-Log3 S-Gamut3.Cine to s709 V200"),
        );
        assert!(path.as_ref().is_some_and(|item| item.is_file()));
        assert_eq!(
            name.as_deref(),
            Some("Sony S-Log3 S-Gamut3.Cine to s709 V200")
        );
    }

    #[test]
    fn automatic_lut_matching_uses_builtin_lut_rules() {
        let root = TempRoot::new("automatic");
        let values = vec![
            "Sony".to_string(),
            "S-Log3".to_string(),
            "S-Gamut3.Cine".to_string(),
        ];
        let (path, name) = match_lut_for_values(&root.0, &values);
        assert!(path.as_ref().is_some_and(|item| item.is_file()));
        assert!(name.as_deref().unwrap_or("").contains("S-Log3"));
    }
}
