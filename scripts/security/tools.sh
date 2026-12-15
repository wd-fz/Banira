#!/usr/bin/env bash
# Install only verified upstream release assets into this job's private directory.
set -euo pipefail
dest="${RUNNER_TEMP:?}/banira-tools"
mkdir -p "$dest"
cd "$dest"
fetch_tool() {
  local url=$1 checksum=$2 filename=$3
  curl --proto '=https' --proto-redir '=https' --retry 4 --retry-all-errors --max-time 180 -fsSL "$url" -o tool.tgz
  echo "$checksum  tool.tgz" | sha256sum --check
  tar -xzf tool.tgz --no-same-owner --no-same-permissions "$filename"
  if [[ "$filename" == */* ]]; then mv "$filename" .; fi
  rm tool.tgz
}
case "${1:-}" in
  trivy)
    case $(uname -m) in
      x86_64) arch=64bit; sum=c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6 ;;
      aarch64) arch=ARM64; sum=fd74c0251b136a68532f1cdbe38c3a52c2da1b4f11b0b81f643babfbc36ca595 ;;
      *) exit 2 ;;
    esac
    fetch_tool "https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-$arch.tar.gz" "$sum" trivy
    ;;
  gitleaks)
    fetch_tool https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
      551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb gitleaks
    ;;
  cargo-audit)
    fetch_tool https://github.com/rustsec/rustsec/releases/download/cargo-audit/v0.23.0/cargo-audit-x86_64-unknown-linux-gnu-v0.23.0.tgz \
      b77993532b253fcbf550996d7716465ec3d734d4e74e7f87bfb65a19add0fb59 cargo-audit-x86_64-unknown-linux-gnu-v0.23.0/cargo-audit
    ;;
  *) exit 2 ;;
esac
echo "$dest" >> "${GITHUB_PATH:?}"
