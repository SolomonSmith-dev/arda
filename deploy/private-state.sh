#!/usr/bin/env bash
# Private stack only. Compose project and backup directory are explicit inputs.
set -euo pipefail
umask 077
action=${1:?backup or restore}
project=${2:?private compose project}
dir=${3:?backup directory}
[[ $project =~ ^[a-z0-9][a-z0-9_-]*$ && $project != arda-demo ]] || exit 2
compose=(docker compose -p "$project" -f docker-compose.yml)
case "$action" in
  backup)
    mkdir -m 700 -- "$dir"
    "${compose[@]}" exec -T redis redis-cli --rdb - >"$dir/dump.rdb"
    "${compose[@]}" exec -T api python -m core.state_snapshot >"$dir/state.tar.gz"
    (cd "$dir" && sha256sum dump.rdb state.tar.gz >SHA256SUMS)
    ;;
  restore)
    (cd "$dir" && sha256sum --check SHA256SUMS)
    if [[ -n $(docker ps -aq --filter "label=com.docker.compose.project=$project") ]]; then
      echo "Restore requires an unused project" >&2; exit 1
    fi
    for suffix in redis_data arda_state; do
      if docker volume inspect "${project}_$suffix" >/dev/null 2>&1; then
        echo "Restore requires fresh volumes" >&2; exit 1
      fi
    done
    # Create stopped containers and labelled volumes with the project's Compose file.
    "${compose[@]}" create redis api
    "${compose[@]}" run --rm -T --no-deps --entrypoint sh redis -ec \
      'cat >/data/dump.rdb && redis-check-rdb /data/dump.rdb && chown redis:redis /data/dump.rdb' <"$dir/dump.rdb"
    "${compose[@]}" run --rm -T --no-deps --entrypoint python api -c \
      'import sys,tarfile; tarfile.open(fileobj=sys.stdin.buffer,mode="r|gz").extractall("/app/.arda", filter="data")' <"$dir/state.tar.gz"
    ;;
  *) echo "Expected backup or restore" >&2; exit 2 ;;
esac
