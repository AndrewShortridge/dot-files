#!/usr/bin/env bash
# Builds the andrew-lsp extension into extension.wasm and has Zed load it.
#
# Zed reads extension.wasm from disk at every start, but takes the manifest and
# languages from extensions/index.json, which it rebuilds only when
# extensions/installed is newer (ExtensionStore::new in extension_host.rs).
# That rebuild reloads the extension after startup, and Zed 1.32 never restarts
# the servers of a reloaded extension, so a manifest change costs two restarts:
# the first rebuilds the index, the second starts the servers. A wasm-only
# change needs one, so installed is bumped only when the manifest changed. Its
# watcher reacts only to events under installed/<id>, so the bump leaves the
# running session alone. --live recreates the symlink instead: Zed reloads the
# extension at once, but its servers stay stopped until restart.
set -euo pipefail

usage() {
  printf 'usage: %s [--live]\n' "${0##*/}"
  printf '  --live  reload in the running Zed (stops its servers until restart)\n'
}

live=false
case "${1-}" in
  "") ;;
  --live) live=true ;;
  -h | --help)
    usage
    exit 0
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

script=$(realpath -- "${BASH_SOURCE[0]}")
ext_dir=${script%/*}
installed="${XDG_DATA_HOME:-${HOME}/.local/share}/zed/extensions/installed"
link="${installed}/andrew-lsp"
index="${installed%/*}/index.json"

cargo build --manifest-path "${ext_dir}/Cargo.toml" --release \
  --target wasm32-wasip2
cp -- "${ext_dir}/target/wasm32-wasip2/release/andrew_lsp.wasm" \
  "${ext_dir}/extension.wasm"

if [[ "${live}" == true ]]; then
  ln -sfn -- "${ext_dir}" "${link}"
  printf 'Zed reloaded andrew-lsp; its servers stay stopped until Zed restarts.\n'
  exit 0
fi

target=$(readlink -- "${link}" || true)
if [[ "${target}" != "${ext_dir}" ]]; then
  printf '%s does not link to %s; run with --live to install it.\n' \
    "${link}" "${ext_dir}" >&2
  exit 1
fi
changed=yes
if [[ -e "${index}" ]]; then
  changed=$(find "${ext_dir}/extension.toml" "${ext_dir}/languages" \
    -newer "${index}" -print -quit)
fi
if [[ -z "${changed}" ]]; then
  printf 'Built. Restart Zed once to load it.\n'
  exit 0
fi
touch -- "${installed}"
printf 'Built, manifest changed. Restart Zed twice: the first start rebuilds\n'
printf 'the index and stops these servers (Zed 1.32), the second starts them.\n'
