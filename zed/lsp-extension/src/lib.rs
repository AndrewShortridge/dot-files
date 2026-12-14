//! Language servers Zed has no adapter for, configured entirely by `lsp.<id>`
//! in settings.json, the keys Zed's built-in servers read. Zed itself starts
//! a server from `binary` (path, arguments, env, `~` expanded, in the login
//! shell's environment) and sends `initialization_options`. This extension
//! supplies what Zed leaves to adapters: the error for a missing
//! `binary.path` and `settings` as workspace configuration.

use zed_extension_api::{
  self as zed, Command, LanguageServerId, Result, Worktree, serde_json::Value,
  settings::LspSettings,
};

struct AndrewLsp;

impl zed::Extension for AndrewLsp {
  fn new() -> Self {
    Self
  }

  /// Zed calls this only when `lsp.<id>.binary.path` is unset; there is no
  /// PATH fallback, since a server without a configured command is a config
  /// error, not a different binary.
  fn language_server_command(
    &mut self,
    server: &LanguageServerId,
    _worktree: &Worktree,
  ) -> Result<Command> {
    Err(format!(
      "language server {server}: set lsp.\"{server}\".binary.path in settings.json or \
       .zed/settings.json"
    ))
  }

  fn language_server_workspace_configuration(
    &mut self,
    server: &LanguageServerId,
    worktree: &Worktree,
  ) -> Result<Option<Value>> {
    Ok(LspSettings::for_worktree(server.as_ref(), worktree)?.settings)
  }
}

zed::register_extension!(AndrewLsp);
