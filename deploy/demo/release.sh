#!/usr/bin/env bash
# Run from the release checkout on Linux. The tunnel is managed separately.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
project=${ARDA_DEMO_PROJECT:-arda-demo}
compose=(docker compose -p "$project" -f docker-compose.yml -f deploy/demo/docker-compose.demo.yml)
exec 9>"$(git rev-parse --git-path arda-demo-release.lock)"
flock -n 9 || { echo "Another release is running" >&2; exit 1; }
previous="$project:previous"
case "${1:-}" in
  rollback)
    image=$previous
    docker image inspect "$image" >/dev/null || { echo "No previous release" >&2; exit 1; }
    ;;
  deploy)
    sha=$(git rev-parse --verify --end-of-options "${2:?supply a tag or commit}^{commit}")
    image="$project:$sha"
    if ! docker image inspect "$image" >/dev/null 2>&1; then
      git archive "$sha" Dockerfile pyproject.toml agents api core mcp_server docs evals/retrieval/corpus |
        docker build --build-arg ARDA_EXTRAS=embeddings --build-arg BAKE_DEMO_MODEL=true \
          --build-arg "ARDA_COMMIT=$sha" -t "$image" -
    fi
    # Exercise the candidate on this CPU with the deployment limit, before replacing the API.
    docker run --rm --network none --read-only --tmpfs /tmp --memory 2g --memory-swap 2g \
      -e DEMO_MODE=true -e ARDA_API_KEY=synthetic-preflight -e USE_MOCK_LLM=true \
      -e USE_MOCK_EMBEDDER=false -e EMBEDDING_MODEL_PATH=/opt/arda/minilm \
      -e HF_HUB_OFFLINE=1 -e HF_HOME=/tmp/huggingface -e LLAMA_INDEX_CACHE_DIR=/tmp/llama-index \
      "$image" python -c 'import asyncio; from api.demo import build_runtime; assert asyncio.run(build_runtime()).chunks > 0'
    current=$("${compose[@]}" ps -q api)
    if [[ -n "$current" && $(docker inspect -f '{{.State.Health.Status}}' "$current") == healthy ]]; then
      running=$(docker inspect -f '{{.Image}}' "$current")
      target=$(docker image inspect -f '{{.Id}}' "$image")
      if [[ "$running" != "$target" ]]; then docker tag "$running" "$previous"; fi
    fi
    ;;
  *) echo "Usage: bash deploy/demo/release.sh deploy TAG_OR_SHA | rollback" >&2; exit 2 ;;
esac
export ARDA_DEMO_IMAGE="$image"
if ! "${compose[@]}" up -d --no-build --pull never --wait --wait-timeout 180 api; then
  echo "Release unhealthy. If a prior release exists, run: bash deploy/demo/release.sh rollback" >&2
  exit 1
fi
