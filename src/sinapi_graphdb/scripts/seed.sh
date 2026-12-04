#!/bin/sh
set -eu

GRAPHDB_URL="${GRAPHDB_URL:-http://graphdb:7200}"
GRAPHDB_REPOSITORY="${GRAPHDB_REPOSITORY:-sinapi-kg}"
SINAPI_KG_TTL="${SINAPI_KG_TTL:-/kg/sinapi_kg.ttl}"
REPO_CONFIG_TEMPLATE="${REPO_CONFIG_TEMPLATE:-/config/repo-config.ttl}"

echo "GraphDB URL: ${GRAPHDB_URL}"
echo "Repository: ${GRAPHDB_REPOSITORY}"
echo "TTL: ${SINAPI_KG_TTL}"

if [ ! -f "${SINAPI_KG_TTL}" ]; then
  echo "TTL not found: ${SINAPI_KG_TTL}" >&2
  echo "Generate it with: python src/sinapi_graphdb/scripts/kg_builder.py" >&2
  exit 1
fi

echo "Waiting for GraphDB..."
attempt=0
until [ "$(curl -sS -o /dev/null -w "%{http_code}" "${GRAPHDB_URL}/rest/repositories" || true)" != "000" ]; do
  attempt=$((attempt + 1))
  if [ "${attempt}" -ge 60 ]; then
    echo "GraphDB did not become ready in time." >&2
    exit 1
  fi
  sleep 2
done

if curl -fsS \
  -H "Accept: application/json" \
  "${GRAPHDB_URL}/rest/repositories/${GRAPHDB_REPOSITORY}" >/dev/null 2>&1; then
  echo "Repository already exists: ${GRAPHDB_REPOSITORY}"
else
  echo "Creating repository: ${GRAPHDB_REPOSITORY}"
  tmp_config="/tmp/repo-config.ttl"
  sed "s/rep:repositoryID \"sinapi-kg\"/rep:repositoryID \"${GRAPHDB_REPOSITORY}\"/" \
    "${REPO_CONFIG_TEMPLATE}" > "${tmp_config}"
  create_response="/tmp/create-repository-response.txt"
  create_status="$(curl -sS \
    -o "${create_response}" \
    -w "%{http_code}" \
    -X POST \
    -H "Accept: application/json" \
    -F "config=@${tmp_config};type=text/turtle" \
    "${GRAPHDB_URL}/rest/repositories")"
  if [ "${create_status}" -lt 200 ] || [ "${create_status}" -ge 300 ]; then
    echo "Repository creation failed with HTTP ${create_status}." >&2
    cat "${create_response}" >&2
    exit 1
  fi
fi

echo "Clearing repository statements..."
curl -fsS \
  -X DELETE \
  "${GRAPHDB_URL}/repositories/${GRAPHDB_REPOSITORY}/statements" >/dev/null

echo "Uploading TTL..."
curl -fsS \
  -X POST \
  -H "Content-Type: text/turtle" \
  --data-binary "@${SINAPI_KG_TTL}" \
  "${GRAPHDB_URL}/repositories/${GRAPHDB_REPOSITORY}/statements" >/dev/null

echo "Checking triples..."
curl -fsS \
  -X POST \
  -H "Accept: application/sparql-results+json" \
  --data-urlencode "query=SELECT (COUNT(*) AS ?triples) WHERE { ?s ?p ?o }" \
  "${GRAPHDB_URL}/repositories/${GRAPHDB_REPOSITORY}"

echo
echo "Seed complete."
