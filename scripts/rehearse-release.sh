#!/usr/bin/env bash
# Only run in a disposable clean Linux checkout. No tunnel or provider credentials.
set -euo pipefail
[[ -n ${RUNNER_TEMP:-} && ! -e .env && ! -e .env.demo ]] || exit 2
umask 077
printf 'ARDA_API_KEY=synthetic-ci-only\nUSE_MOCK_LLM=true\n' >.env
cp .env .env.demo
first=$(git rev-parse HEAD)
bash deploy/demo/release.sh deploy "$first"
URL=http://127.0.0.1:5001
EXPECTED_DEMO_MODE=mock NO_EDGE=1 bash deploy/demo/check.sh "$URL"
verify_revision() {
  python3 -c 'import json,sys,urllib.request; assert json.load(urllib.request.urlopen(sys.argv[1]+"/health"))["commit"] == sys.argv[2]' "$URL" "$1"
}
verify_revision "$first"
docker image inspect --format 'Image size in bytes: {{.Size}}' "arda-demo:$first"
docker exec arda-demo-api-1 awk '/^VmRSS:/ {print}' /proc/1/status
# Same tree, distinct revision, exercises image selection and rollback without pushing.
git -c user.name=Rehearsal -c user.email=rehearsal@example.invalid commit --allow-empty -m rehearsal
second=$(git rev-parse HEAD)
bash deploy/demo/release.sh deploy "$second"
verify_revision "$second"
bash deploy/demo/release.sh rollback
verify_revision "$first"
# Run the optional HTTP retrieval case inside the image with the baked model.
docker run --rm --network none --read-only --tmpfs /tmp -v "$PWD/tests:/suite:ro" -e ARDA_API_KEY=synthetic-ci-only \
  -e LLAMA_INDEX_CACHE_DIR=/tmp/llama-index -e HF_HOME=/tmp/huggingface \
  -e USE_MOCK_LLM=true -e HF_HUB_OFFLINE=1 -e EMBEDDING_MODEL_PATH=/opt/arda/minilm \
  "arda-demo:$first" python /suite/finrod/test_semantic_retrieval.py

# Two distinct private project volumes, one exposed stack at a time.
docker tag "arda-demo:$first" arda:0.3.0
src=(docker compose -p rehearsal-source)
dst=(docker compose -p rehearsal-restored)
"${src[@]}" up -d --no-build --wait redis api
"${src[@]}" exec -T redis redis-cli RPUSH synthetic:queue sample
"${src[@]}" exec -T api sh -ec 'echo sample >/app/.arda/synthetic-index'
bash deploy/private-state.sh backup rehearsal-source "$RUNNER_TEMP/backup"
"${src[@]}" stop
bash deploy/private-state.sh restore rehearsal-restored "$RUNNER_TEMP/backup"
"${dst[@]}" up -d --no-build --wait redis api
[[ $("${dst[@]}" exec -T redis redis-cli LINDEX synthetic:queue 0) == sample ]]
[[ $("${dst[@]}" exec -T api cat /app/.arda/synthetic-index) == sample ]]
