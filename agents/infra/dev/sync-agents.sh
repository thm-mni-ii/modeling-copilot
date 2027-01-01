#!/bin/sh
# Runs on every `docker compose up`; never deletes data or cluster resources.
set -eu
cd /workspace
node=desktop-control-plane
ns=agent-runtime
kube() {
  docker exec "$node" kubectl --kubeconfig /etc/kubernetes/admin.conf "$@"
}
# Variant that forwards stdin (manifests via pipe).
kube_in() {
  docker exec -i "$node" kubectl --kubeconfig /etc/kubernetes/admin.conf "$@"
}
docker inspect "$node" >/dev/null
image=$(docker compose --profile agents config --images agents)
key=$(printf '%s' "$image" | tr '/:' '__')
fingerprint=$(find agents -type f ! -path '*/.venv/*' ! -path '*/__pycache__/*' ! -name '*.pyc' ! -path 'agents/docs/*' -print | sort | xargs sha256sum | sha256sum | cut -d ' ' -f 1)
if ! docker image inspect "$image" >/dev/null 2>&1 || { [ -f "/state/$key.source" ] && [ "$(cat "/state/$key.source")" != "$fingerprint" ]; }; then
  docker compose --profile agents build agents
fi
digest=$(docker image inspect --format '{{.Id}}' "$image")
cached=$(docker exec "$node" ctr -n k8s.io images list -q | grep -Fx "docker.io/$image" || true)
changed=""
if [ -z "$cached" ] || [ "$(cat "/state/$key" 2>/dev/null || true)" != "$digest" ]; then
  echo "Importing $image into Kubernetes"
  docker image save -o /state/image.tar "$image"
  docker exec -i "$node" ctr -n k8s.io images import - < /state/image.tar
  rm /state/image.tar
  changed=1
fi
kube_in apply -f - < agents/infra/kubernetes.yaml
kube_in apply -f - < agents/infra/dev/kubernetes.yaml
[ -n "${LOCAL_MODEL_BASE_URL:-}" ] || kube_in apply -f - < agents/infra/models.yaml
# Optional model server, router and tracing settings are only added when set.
set -- --from-literal=MONGODB_URI="$MONGODB_URI" --from-literal=AGENTS_SERVICE_KEY="$AGENTS_SERVICE_KEY"
# An external server replaces the one in the cluster: the secret overrides the values of agent-config.
[ -z "${LOCAL_MODEL_BASE_URL:-}" ] || set -- "$@" --from-literal=LOCAL_MODEL_BASE_URL="$LOCAL_MODEL_BASE_URL"
[ -z "${LOCAL_MODEL:-}" ] || set -- "$@" --from-literal=LOCAL_MODEL="$LOCAL_MODEL"
[ -z "${ROUTER_BASE_URL:-}" ] || set -- "$@" --from-literal=ROUTER_BASE_URL="$ROUTER_BASE_URL"
[ -z "${ROUTER_API_KEY:-}" ] || set -- "$@" --from-literal=ROUTER_API_KEY="$ROUTER_API_KEY"
[ -z "${ROUTER_MODEL:-}" ] || set -- "$@" --from-literal=ROUTER_MODEL="$ROUTER_MODEL"
[ -z "${PHOENIX_COLLECTOR_ENDPOINT:-}" ] || set -- "$@" --from-literal=PHOENIX_COLLECTOR_ENDPOINT="$PHOENIX_COLLECTOR_ENDPOINT"
[ -z "${LANGFUSE_BASE_URL:-}" ] || set -- "$@" --from-literal=LANGFUSE_BASE_URL="$LANGFUSE_BASE_URL"
[ -z "${LANGFUSE_PUBLIC_KEY:-}" ] || set -- "$@" --from-literal=LANGFUSE_PUBLIC_KEY="$LANGFUSE_PUBLIC_KEY"
[ -z "${LANGFUSE_SECRET_KEY:-}" ] || set -- "$@" --from-literal=LANGFUSE_SECRET_KEY="$LANGFUSE_SECRET_KEY"
# The orchestrator reads the secret only when it starts.
secret=$(kube -n "$ns" create secret generic agent-secrets "$@" --dry-run=client -o yaml | kube_in apply -f -)
case "$secret" in *configured) changed=1 ;; esac
# Also cover a rebuilt local image whose tag was left unchanged.
[ -z "$changed" ] || kube -n "$ns" rollout restart deployment/agent-orchestrator
kube -n "$ns" rollout status deployment/agent-orchestrator --timeout=180s
if [ -z "${LOCAL_MODEL_BASE_URL:-}" ]; then
  kube -n "$ns" rollout status deployment/agent-models --timeout=900s
  model=${LOCAL_MODEL:-$(kube -n "$ns" get configmap agent-config -o jsonpath='{.data.LOCAL_MODEL}')}
  if ! kube -n "$ns" exec deploy/agent-models -- ollama list | grep -Fq "$model"; then
    kube -n "$ns" exec deploy/agent-models -- ollama pull "$model"
  fi
fi
printf '%s' "$fingerprint" > "/state/$key.source"
printf '%s' "$digest" > "/state/$key"
echo "Agents synchronized."
