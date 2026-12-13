setopt histignorealldups sharehistory

# Use emacs keybindings even if our EDITOR is set to vi
bindkey -e

# Keep 1000 lines of history within the shell and save it to ~/.zsh_history:
HISTSIZE=1000
SAVEHIST=1000
HISTFILE=~/.zsh_history

# Use modern completion system
autoload -Uz compinit
compinit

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
zstyle ':completion:*' format 'Completing %d'
zstyle ':completion:*' group-name ''
# Interactive menu selection: Tab cycles, arrows move, highlighted current item.
zmodload zsh/complist
zstyle ':completion:*' menu select
eval "$(dircolors -b)"
# ma= is the selected-item style (One Dark blue bg, dark fg, to match kitty).
zstyle ':completion:*' list-colors ${(s.:.)LS_COLORS} 'ma=48;2;97;175;239;38;2;40;44;52'
zstyle ':completion:*' list-prompt %SAt %p: Hit TAB for more, or the character to insert%s
zstyle ':completion:*' matcher-list '' 'm:{a-z}={A-Z}' 'm:{a-zA-Z}={A-Za-z}' 'r:|[._-]=* r:|=* l:|=*'
zstyle ':completion:*' select-prompt %SScrolling active: current selection at %p%s
zstyle ':completion:*' use-compctl false
zstyle ':completion:*' verbose true

zstyle ':completion:*:*:kill:*:processes' list-colors '=(#b) #([0-9]#)*=0=01;31'
zstyle ':completion:*:kill:*' command 'ps -u $USER -o pid,%cpu,tty,cputime,cmd'



# --------------------- Manual configuartion added -------------
set editing-mode vi
set show-mode-in-prompt on
set vi-cmd-mode-string "\\1\\e[2 q\\2"   # Block cursor in command mode
set vi-ins-mode-string "\\1\\e[5 q\\2"   # Beam cursor in insert mode

# Custom alias
alias ll='ls -ahlF'
alias la='ls -A'
# alias l='ls -CF'
alias l='ls -aF'

alias aptup='sudo apt update && sudo apt upgrade -y && sudo apt full-upgrade -y && sudo apt autoremove -y && flatpak update -y'
alias vpn-connect='/opt/cisco/anyconnect/bin/vpnui &'
alias ovito='/home/andrew/Software/ovito-basic-3.7.12-x86_64/bin/ovito'
alias python='python3'
alias uconn-login='ssh ans18010@hpc2.storrs.hpc.uconn.edu'
alias uconn-login6='ssh ans18010@login6.storrs.hpc.uconn.edu'
alias uconn-login5='ssh ans18010@login5.storrs.hpc.uconn.edu'
alias uconn-login4='ssh ans18010@login4.storrs.hpc.uconn.edu'
alias cmmg-lab-login='sudo ssh andrew-cmmg@137.99.154.100:~/Desktop'
alias cmmg-lab-mount='sudo sshfs -o allow_other andrew-cmmg@137.99.154.100:/home/andrew-cmmg/Desktop /mnt/CMMG-Lab-Desktop'
alias cmmg-lab-unmount='sudo umount /mnt/CMMG-Lab-Desktop'
#alias cmmg-lab-wakeup='sudo wakeonlan -i 137.99.154.100 -p 3389 2e:a1:24:b5:0b:f4'
#alias cmmg-lab-wakeup='sudo wakeonlan -i 137.99.154.100 -p 3389 c4:5a:b1:dd:dd:81'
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


export PATH="$HOME/Sofware/EMC/v9.4.4/bin/:$PATH"
export PATH="$HOME/Software/EMC/v9.4.4/scripts/:$PATH"
export PATH=$PATH:$EMC_ROOT/bin:$EMC_ROOT/scripts
export PATH="/bin/pyton3:$PATH"

# export TERM=xterm-256color
# export COLORTERM=truecolor


# conda: lazy-loaded. The `conda shell.zsh hook` subprocess costs ~0.9s per
# shell; defer it until `conda` is first invoked. auto_activate is off in
# ~/.condarc (base's gcc/gfortran activation scripts cost ~4s).
conda() {
    unfunction conda
    eval "$('/home/andrew/miniconda3/bin/conda' 'shell.zsh' 'hook' 2> /dev/null)"
    conda "$@"
}
# base's bin dir holds fzf/fd/bat/eza/rg/nvim; put it on PATH without the
# cost of `conda activate base`.
export PATH="$HOME/miniconda3/bin:$PATH"


. "$HOME/.cargo/env"

# bun
export BUN_INSTALL="$HOME/.bun"
export PATH="$BUN_INSTALL/bin:$PATH"

# bun
export BUN_INSTALL="$HOME/.bun"
export PATH="$BUN_INSTALL/bin:$PATH"

# opencode
export PATH=/home/andrew/.opencode/bin:$PATH
export PATH="$PATH:/opt/nvim-linux-x86_64/bin"
export PATH="/opt/nvim-linux-x86_64/bin:$PATH"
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
# alias ls="eza --long --color=always --icons=always --no-user"
# alias ls="eza --color=always --icons=always --no-user"
# alias ls="eza --color=always --icons=always"

# Wezterm alias
alias wezterm='wezterm --config-file ~/.config/wezterm/wezterm.lua'

# Claude code alias
alias cc='claude --dangerously-skip-permissions'

# Adding zsh autosuggestions, MUST have this to work
source ~/.zsh/zsh-autosuggestions/zsh-autosuggestions.zsh

# Setting the ledger file location through an export varialbe
export LEDGER_FILE="~/finance-ledger/2026.ledger"

# Secrets (API keys) live in ~/.secrets, which is not tracked in dot-files.
[[ -f ~/.secrets ]] && source ~/.secrets

# Flatpak .desktop files for rofi
export XDG_DATA_DIRS="${XDG_DATA_DIRS:-/usr/local/share:/usr/share}:/var/lib/flatpak/exports/share:$HOME/.local/share/flatpak/exports/share"

alias j="just"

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

# Starship prompt (powerline, config in ~/.config/starship.toml).
# MUST be last: promptinit's `prompt <theme>` would remove starship's hook.
eval "$(starship init zsh)"
