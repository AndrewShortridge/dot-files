setopt histignorealldups sharehistory

# Use emacs keybindings even if our EDITOR is set to vi
bindkey -e

# Keep 1000 lines of history within the shell and save it to ~/.zsh_history:
HISTSIZE=1000
SAVEHIST=1000
HISTFILE=~/.zsh_history

# zinit plugin manager; clones itself to ~/.local/share/zinit on first run.
ZINIT_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/zinit/zinit.git"
if [[ ! -d "$ZINIT_HOME" ]]; then
  mkdir -p "${ZINIT_HOME:h}"
  git clone --depth=1 https://github.com/zdharma-continuum/zinit.git "$ZINIT_HOME"
fi
source "$ZINIT_HOME/zinit.zsh"

# Extra completion definitions. MUST be on fpath before compinit.
zinit light zsh-users/zsh-completions

# Use modern completion system
autoload -Uz compinit
compinit
# Replay compdef calls zinit captured before compinit existed.
zinit cdreplay -q

# kitty shell integration + `kitty`/`kitten` completions. kitty.conf has
# `shell zsh`, so kitty-spawned shells already have this (no-op there); this
# covers nested shells: `exec zsh`, `sudo -E zsh`, tmux, etc.
if [[ -n "$KITTY_INSTALLATION_DIR" ]]; then
  export KITTY_SHELL_INTEGRATION="enabled"
  autoload -Uz -- "$KITTY_INSTALLATION_DIR"/shell-integration/zsh/kitty-integration
  kitty-integration
  unfunction kitty-integration
fi

zstyle ':completion:*' auto-description 'specify: %d'
zstyle ':completion:*' completer _expand _complete _correct _approximate
zstyle ':completion:*' group-name ''
# fzf-tab (loaded below) shows candidates in fzf; `menu no` keeps zsh's own
# menu out of the way so fzf-tab can insert the unambiguous prefix first.
zstyle ':completion:*' menu no
eval "$(dircolors -b)"
zstyle ':completion:*' list-colors ${(s.:.)LS_COLORS}
zstyle ':completion:*' list-prompt %SAt %p: Hit TAB for more, or the character to insert%s
zstyle ':completion:*' matcher-list '' 'm:{a-z}={A-Z}' 'm:{a-zA-Z}={A-Za-z}' 'r:|[._-]=* r:|=* l:|=*'
zstyle ':completion:*' use-compctl false
zstyle ':completion:*' verbose true

zstyle ':completion:*:*:kill:*:processes' list-colors '=(#b) #([0-9]#)*=0=01;31'
zstyle ':completion:*:kill:*' command 'ps -u $USER -o pid,%cpu,tty,cputime,cmd'

# fzf-tab settings. Group headers come from the descriptions format (no escape
# sequences allowed there); `<`/`>` switch groups inside the list. The header
# is set only inside fzf-tab (IN_FZF_TAB), so the plain list the first Tab
# prints under the prompt has none. Messages (hints shown when there are no
# matches, e.g. "port number") keep theirs everywhere.
zstyle -e ':completion:*:descriptions' format '(( IN_FZF_TAB )) && reply=("Completing %d")'
zstyle ':completion:*:messages' format 'Completing %d'
zstyle ':completion:*:git-checkout:*' sort false
zstyle ':fzf-tab:*' switch-group '<' '>'
# Reuse FZF_DEFAULT_OPTS (One Dark colors) for the completion list.
zstyle ':fzf-tab:*' use-fzf-default-opts yes
zstyle ':fzf-tab:complete:cd:*' fzf-preview 'eza -1 --color=always --icons=always $realpath'



# --------------------- Manual configuartion added -------------
# Custom alias
alias aptup='sudo apt update && sudo apt upgrade -y && sudo apt full-upgrade -y && sudo apt autoremove -y && flatpak update -y'
alias vpn-connect='/opt/cisco/anyconnect/bin/vpnui &'
alias ovito="$HOME/Software/ovito-basic-3.7.12-x86_64/bin/ovito"
alias python='python3'
alias uconn-login='kitten ssh ans18010@hpc2.storrs.hpc.uconn.edu'
alias uconn-login6='kitten ssh ans18010@login6.storrs.hpc.uconn.edu'
alias uconn-login5='kitten ssh ans18010@login5.storrs.hpc.uconn.edu'
alias uconn-login4='kitten ssh ans18010@login4.storrs.hpc.uconn.edu'
alias cmmg-lab-login="ssh -t andrew-cmmg@137.99.154.100 'cd ~/Desktop && exec \$SHELL -l'"
alias cmmg-lab-mount='sudo sshfs -o allow_other andrew-cmmg@137.99.154.100:/home/andrew-cmmg/Desktop /mnt/CMMG-Lab-Desktop'
alias cmmg-lab-unmount='sudo umount /mnt/CMMG-Lab-Desktop'
alias cmmg-lab-wakeup='sudo wakeonlan -i 137.99.154.100 -p 3389 4c:77:cb:25:71:82'
alias backup-cmmg-phd='rsync -ahzv andrew-cmmg@137.99.154.100:~/Desktop/PhD ~/Documents'
alias backup-cmmg-personal='rsync -ahzv andrew-cmmg@137.99.154.100:~/Desktop/Personal ~/Documents'
alias backup-cmmg-personal-vault='rsync -ahzv andrew-cmmg@137.99.154.100:~/Desktop/Personal\ Vault ~/Documents'
alias backup-dryrun-cmmg-phd='rsync --dry-run -ahzv andrew-cmmg@137.99.154.100:~/Desktop/PhD ~/Documents'
alias backup-dryrun-cmmg-personal='rsync --dry-run -ahzv andrew-cmmg@137.99.154.100:~/Desktop/Personal ~/Documents'
alias backup-dryrun-cmmg-personal-vault='rsync --dry-run -ahzv andrew-cmmg@137.99.154.100:~/Desktop/Personal\ Vault ~/Documents'


alias nv='nvim'
alias neovim='nvim'
alias vim='nvim'
alias v='nvim'

# Default editor: the Neovim ~/.local/bin/nvim links to (0.13-dev for now).
# A full path, not `nvim`: inside Neovim, init.lua puts conda's bin first on
# PATH, and conda has an older nvim.
export EDITOR="$HOME/.local/bin/nvim"
export VISUAL="$HOME/.local/bin/nvim"


# EMC
export EMC_ROOT="$HOME/Software/EMC/v9.4.4"
export PATH="$EMC_ROOT/bin:$EMC_ROOT/scripts:$PATH"

# export TERM=xterm-256color
# export COLORTERM=truecolor


# conda: lazy-loaded. The `conda shell.zsh hook` subprocess costs ~0.9s per
# shell; defer it until `conda` is first invoked. auto_activate is off in
# ~/.condarc (base's gcc/gfortran activation scripts cost ~4s).
conda() {
    unfunction conda
    eval "$("$HOME/miniconda3/bin/conda" 'shell.zsh' 'hook' 2> /dev/null)"
    conda "$@"
}
# base's bin dir holds fzf/fd/bat/eza/rg/nvim; put it on PATH without the
# cost of `conda activate base`.
export PATH="$HOME/miniconda3/bin:$PATH"


. "$HOME/.cargo/env"

# bun
export BUN_INSTALL="$HOME/.bun"
export PATH="$BUN_INSTALL/bin:$PATH"

# opencode
export PATH="$HOME/.opencode/bin:$PATH"

# User binaries (incl. the nvim symlink EDITOR points at); first on PATH.
export PATH="$HOME/.local/bin:$PATH"


# fzf
eval "$(fzf --zsh)"
alias f='fzf'
export FZF_DEFAULT_COMMAND="fd --hidden --strip-cwd-prefix --exclude .git"
export FZF_CTRL_T_COMMAND="$FZF_DEFAULT_COMMAND"
export FZF_ALT_C_COMMAND="fd --type=d --hidden --strip-cwd-prefix --exclude .git"

# fzf colors: One Dark, mirrors ~/.config/kitty/current-theme.conf
export FZF_DEFAULT_OPTS="--height 50% --layout=default --border \
--color=fg:#979eab,bg:#282c34,hl:#61afef \
--color=fg+:#abb2bf,bg+:#393e48,hl+:#61afef:bold \
--color=info:#e5c07b,prompt:#c678dd,pointer:#e06c75 \
--color=marker:#98c379,spinner:#56b6c2,header:#56b6c2 \
--color=border:#393e48,gutter:#282c34,query:#abb2bf \
--color=separator:#393e48,scrollbar:#393e48,preview-border:#393e48,label:#979eab"

export FZF_CTRL_T_OPTS="--preview 'bat --color=always -n --line-range :500 {}'"
export FZF_ALT_C_OPTS="--preview 'eza --tree --color=always {} | head -200'"

# eza
alias l="eza --no-time --no-permissions --no-user --long --color=always --icons=always"
alias ll="eza --all --long --no-time --no-permissions --no-user --color=always --icons=always"
alias la="eza --all --long --color=always --icons=always"
alias ls="eza --color=always --icons=always --grid --group-directories-first"

# Wezterm alias
alias wezterm='wezterm --config-file ~/.config/wezterm/wezterm.lua'

# Claude code alias
alias cc='claude --dangerously-skip-permissions'

# fzf-tab: every Tab completion opens a searchable fzf list. MUST load after
# compinit and `fzf --zsh`, and before plugins that wrap widgets
# (autosuggestions, syntax highlighting).
zinit light Aloxaf/fzf-tab

# Double Tab: the first Tab runs zsh's native completion (inserts the
# unambiguous prefix, lists ambiguous matches under the prompt); a second Tab
# in a row opens fzf-tab. fzf-tab's compadd hook passes matches straight
# through outside fzf-tab-complete, so the native widget works while fzf-tab
# is enabled. The leading `.` keeps autosuggestions/syntax-highlighting from
# wrapping the inner widget (same trick fzf-tab uses).
# List ambiguous matches on the same Tab that inserts the shared prefix
# (zsh's default waits for the next Tab, which now goes to fzf-tab).
unsetopt list_ambiguous
zle -C .native-expand-or-complete .expand-or-complete _main_complete
_double-tab-fzf() {
  if [[ $LASTWIDGET == _double-tab-fzf ]]; then
    zle fzf-tab-complete
  else
    # fzf-tab's _main_complete hook returns 1 outside fzf-tab-complete even
    # when matches were added, so the status says nothing; discarding it
    # stops zle beeping on every first Tab.
    zle .native-expand-or-complete || :
  fi
}
zle -N _double-tab-fzf
bindkey -M emacs '^I' _double-tab-fzf

# Fish-style autosuggestions from history.
zinit light zsh-users/zsh-autosuggestions

# Syntax highlighting. MUST be the last widget-wrapping plugin.
zinit light zsh-users/zsh-syntax-highlighting

# hledger default journal: includes every monthly file combine.py writes.
export LEDGER_FILE="$HOME/finance-ledger/03_Combined-Ledger/combined.journal"

# Secrets (API keys) live in ~/.secrets, which is not tracked in dot-files.
[[ -f ~/.secrets ]] && source ~/.secrets

# Flatpak .desktop files for rofi
export XDG_DATA_DIRS="${XDG_DATA_DIRS:-/usr/local/share:/usr/share}:/var/lib/flatpak/exports/share:$HOME/.local/share/flatpak/exports/share"

alias j="just"
alias icat="kitten icat"

# superfile: quit with `Q` and the shell cd's to superfile's last folder.
# spf writes `cd '<dir>'` to its lastdir file on that quit; this sources it.
# Upstream's function (superfile cd_on_quit/cd_on_quit.sh), zsh form. The
# path comes from the binary, so it follows XDG_STATE_HOME.
spf() {
  local last_dir
  if last_dir="$(command spf path-list --lastdir-file)"; then
    export SPF_LAST_DIR="$last_dir"
  else
    SPF_LAST_DIR=''
  fi

  command spf "$@"

  if [[ -f "$SPF_LAST_DIR" ]]; then
    source "$SPF_LAST_DIR"
    rm -f -- "$SPF_LAST_DIR"
  fi
}

# Drop duplicate PATH entries (nested shells re-run the PATH exports above).
# MUST come after every PATH change: -U only dedupes when set and on `path=(...)`
# assignments, not on `export PATH=...` strings.
typeset -U path

# Starship prompt (powerline, config in ~/.config/starship.toml).
# MUST be last: promptinit's `prompt <theme>` would remove starship's hook.
eval "$(starship init zsh)"

# Atuin shell history (config and theme in ~/.atuin). Up-arrow stays plain history;
# Ctrl-R searches.
. "$HOME/.atuin/bin/env"
eval "$(atuin init zsh --disable-up-arrow)"
