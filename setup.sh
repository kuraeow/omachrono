#!/usr/bin/env bash
set -euo pipefail
main() {
  local dir="$HOME/.local/share/omachrono" bin="$HOME/.local/bin/omachrono"
  local repo=https://github.com/kuraeow/omachrono.git
  if [[ -L $bin || -e $bin ]]; then
    [[ -L $bin && $(readlink "$bin") == "$dir/omachrono" ]] || { echo "Already exists: $bin" >&2; exit 1; }
  fi
  mkdir -p "$(dirname "$bin")" "$(dirname "$dir")"
  if [[ ! -e $dir && ! -L $dir ]]; then
    git clone --single-branch --branch main "$repo" "$dir"
  fi
  if [[ -L $dir || ! -d $dir/.git || $(git -C "$dir" remote get-url origin) != "$repo" ||
        $(git -C "$dir" branch --show-current) != main || -n $(git -C "$dir" status --porcelain) || ! -x $dir/omachrono ]]; then
    echo "Unexpected or edited checkout: $dir" >&2
    exit 1
  fi
  if [[ ! -L $bin ]]; then ln -s "$dir/omachrono" "$bin"; fi
  if (( $# == 0 )); then exec "$bin" </dev/tty; fi
  exec "$bin" "$@"
}
main "$@"
