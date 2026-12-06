#!/usr/bin/env bash
# Install keyd (Pop!_OS 24.04 has no package; use the upstream PPA) and apply
# ~/.config/kitty/keyd/default.conf as /etc/keyd/default.conf, plus the
# restart.conf systemd drop-in that brings keyd back after a crash.
#
#   ./keyd/install.sh          # first time: adds PPA, installs, enables, applies
#   ./keyd/install.sh apply    # later: just copy the config and restart
#
# Needs sudo. Panic exit if the keyboard wedges: backspace+esc+enter.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
src="$here/default.conf"
dst=/etc/keyd/default.conf
dropin_src="$here/restart.conf"
dropin_dir=/etc/systemd/system/keyd.service.d

if [[ "${1:-}" != "apply" ]] && ! command -v keyd >/dev/null; then
  sudo apt-get update
  sudo apt-get install -y software-properties-common
  sudo add-apt-repository -y ppa:keyd-team/ppa
  sudo apt-get update
  sudo apt-get install -y keyd
fi

sudo install -d -m 755 /etc/keyd
if [[ -f "$dst" ]] && ! sudo cmp -s "$src" "$dst"; then
  sudo cp "$dst" "$dst.bak-$(date +%Y%m%d%H%M%S)"
fi
sudo install -m 644 "$src" "$dst"
sudo install -d -m 755 "$dropin_dir"
sudo install -m 644 "$dropin_src" "$dropin_dir/restart.conf"
sudo systemctl daemon-reload

# Restart, never `keyd reload`: v2.6.0's reload frees the keyboard state but
# keeps a pointer to it (daemon.c active_kbd), so the next hold timeout
# segfaults the daemon. Delete this note once keyd fixes reload.
sudo systemctl enable keyd
sudo systemctl restart keyd
sleep 1
# keyd logs config parse errors to the journal; surface them here.
journalctl -u keyd --no-pager -n 20 -o cat | sed -n '/ERROR\|error\|Loaded/p' || true
echo "keyd: $(systemctl is-active keyd); config applied from $src"
