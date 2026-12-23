use std::{path::Path, process::Command};

use crate::desktop_config::CREATE_NO_WINDOW;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

pub(crate) fn hidden_command(program: impl AsRef<Path>) -> Command {
    let mut command = Command::new(program.as_ref());
    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);
    command
}
