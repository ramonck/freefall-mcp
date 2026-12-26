#!/bin/sh
# Install or update Freefall MCP on macOS and Linux:
#
#   curl -fsSL https://raw.githubusercontent.com/ramonck/freefall-mcp/main/install.sh | sh
#
# Add the Freefall app too:  ... | sh -s -- --with-freefall
# It never uses sudo. FREEFALL_MCP_SOURCE installs from another folder or URL.
set -eu

SOURCE=${FREEFALL_MCP_SOURCE:-https://github.com/ramonck/freefall-mcp/archive/refs/heads/main.zip}

fail() { echo "error: $*" >&2; exit 1; }

main() {
  with_freefall=0
  for arg in "$@"; do
    case "$arg" in
      --with-freefall) with_freefall=1 ;;
      *) fail "unknown option $arg (only --with-freefall)" ;;
    esac
  done
  PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  export PATH
  if ! command -v uv >/dev/null 2>&1; then
    command -v curl >/dev/null 2>&1 || fail "curl is needed"
    echo "Installing uv, which manages the program and its Python..."
    installer=$(curl -fsSL https://astral.sh/uv/install.sh) || fail "could not download uv"
    printf '%s\n' "$installer" | sh || fail "could not install uv"
  fi
  uv tool install --python 3.12 --force --refresh --reinstall "$SOURCE" || fail "the installation did not finish"
  uv tool update-shell >/dev/null 2>&1 || true
  bin=$(uv tool dir --bin)
  if [ "$with_freefall" = 1 ]; then
    "$bin/freefall-mcp" install-freefall || echo "Freefall itself was not installed; see the message above." >&2
  fi
  echo
  "$bin/freefall-mcp" doctor || true
  echo
  echo "Next: open a new terminal and connect your chat app with: freefall-mcp setup"
}

# Runs only once the whole file has arrived.
main "$@"
