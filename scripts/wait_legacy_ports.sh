#!/usr/bin/env bash
# Legacy installers require the real default ports. Never stop unrelated services.
set -euo pipefail
filter='( sport = :80 or sport = :443 )'
listeners=$(ss -H -ltn "$filter")
[[ -n $listeners ]] || exit 0
echo 'Legacy 80/443 listener already present. Waiting up to 90 seconds for the runner.' >&2
# Only socket endpoints and process names, no command line or environment.
if [[ ${RUNNER_ENVIRONMENT:-} == github-hosted ]]; then
  sudo -n ss -H -lntp "$filter" >&2
else
  ss -H -lntp "$filter" >&2
fi
for _ in {1..90}; do
  sleep 1
  listeners=$(ss -H -ltn "$filter")
  [[ -n $listeners ]] || exit 0
done
echo 'Legacy network acceptance blocked by an existing listener.' >&2
exit 1
