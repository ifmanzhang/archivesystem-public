use std::{env, path::PathBuf};

use super::command_utils::hidden_command;

fn find_conda_exe() -> Result<PathBuf, String> {
    if let Ok(path) = env::var("ARCHIVE_CONDA_EXE") {
        let candidate = PathBuf::from(path);
        if candidate.exists() {
            return Ok(candidate);
        }
    }

    if let Ok(user_profile) = env::var("USERPROFILE") {
        for relative in [
            "miniconda3\\Scripts\\conda.exe",
            "anaconda3\\Scripts\\conda.exe",
            "mambaforge\\Scripts\\conda.exe",
            "miniforge3\\Scripts\\conda.exe",
        ] {
            let candidate = PathBuf::from(&user_profile).join(relative);
            if candidate.exists() {
                return Ok(candidate);
            }
        }
    }

    let output = hidden_command("where")
        .arg("conda")
        .output()
        .map_err(|err| format!("Unable to locate conda: {err}"))?;
    if output.status.success() {
        let stdout = String::from_utf8_lossy(&output.stdout);
        for line in stdout.lines() {
            let candidate = PathBuf::from(line.trim());
            if candidate.exists() {
                return Ok(candidate);
            }
        }
    }
    Err(
        "Unable to locate conda.exe. Set ARCHIVE_CONDA_EXE to your conda executable path."
            .to_string(),
    )
}

pub(crate) fn find_archive_python_exe() -> Result<PathBuf, String> {
    if let Ok(path) = env::var("ARCHIVE_PYTHON_EXE") {
        let candidate = PathBuf::from(path);
        if candidate.exists() {
            return Ok(candidate);
        }
    }

    if let Ok(user_profile) = env::var("USERPROFILE") {
        for relative in [
            "miniconda3\\envs\\archivesystem\\python.exe",
            "anaconda3\\envs\\archivesystem\\python.exe",
            "mambaforge\\envs\\archivesystem\\python.exe",
            "miniforge3\\envs\\archivesystem\\python.exe",
        ] {
            let candidate = PathBuf::from(&user_profile).join(relative);
            if candidate.exists() {
                return Ok(candidate);
            }
        }
    }

    if let Ok(conda_exe) = find_conda_exe() {
        if let Some(conda_root) = conda_exe.parent().and_then(|path| path.parent()) {
            let candidate = conda_root
                .join("envs")
                .join("archivesystem")
                .join("python.exe");
            if candidate.exists() {
                return Ok(candidate);
            }
        }
    }

    Err("Unable to locate archivesystem python.exe. Set ARCHIVE_PYTHON_EXE to the conda env Python path.".to_string())
}
