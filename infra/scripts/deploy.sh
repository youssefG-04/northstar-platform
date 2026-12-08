#!/usr/bin/env bash
# Deploy one environment of a cell (ADR-0042). Run by .github/workflows/deploy.yml, or by an operator to roll back.
#
#   deploy.sh <environment> <image-tag> [<frontend-dir>]
#
# 1. With <frontend-dir> (holding staff/ and portal/), upload the apps under releases/<tag>/ in their buckets.
# 2. Run the migrations with the new image as a one-off task, and stop if they fail.
# 3. Give every backend service a task-definition revision with the new image, and wait until they are stable.
#    The ECS circuit breaker rolls a service back by itself if its new tasks do not become healthy.
# 4. Make releases/<tag>/ the live apps and refresh CloudFront.
#
# Rolling back is the same command with an earlier tag and no <frontend-dir>: that build is still in the
# registry and under releases/. Migrations are expand-then-contract (ADR-0011), so older code runs on a newer schema.
set -euo pipefail

environment="${1:?environment: staging or production}"
tag="${2:?image tag (the commit SHA)}"
frontend="${3:-}"
name="ns-${environment}"

settings="$(aws ssm get-parameter --name "/${name}/deploy" --query Parameter.Value --output text)"
get() { jq -r "$1" <<<"$settings"; }
cluster="$(get .cluster)"
repository="$(get .repository)"
image="${repository}:${tag}"
network="awsvpcConfiguration={subnets=[$(get '.subnets | join(",")')],securityGroups=[$(get .security_group)],assignPublicIp=DISABLED}"

aws ecr describe-images --repository-name "${repository#*/}" --image-ids "imageTag=${tag}" >/dev/null \
  || { echo "image ${image} is not in the registry" >&2; exit 1; }

# A new revision of a family's latest task definition, with the new image in the "app" container.
revise() {
  aws ecs describe-task-definition --task-definition "$1" --query taskDefinition --output json \
    | jq --arg image "$image" '
        .containerDefinitions |= map(if .name == "app" then .image = $image else . end)
        | del(.taskDefinitionArn, .revision, .status, .requiresAttributes, .compatibilities,
              .registeredAt, .registeredBy, .deregisteredAt)' \
    > /tmp/taskdef.json
  aws ecs register-task-definition --cli-input-json file:///tmp/taskdef.json \
    --query taskDefinition.taskDefinitionArn --output text
}

if [ -n "$frontend" ]; then
  for app in staff portal; do
    bucket="$(get ".static_buckets.${app}")"
    echo "uploading ${app} to s3://${bucket}/releases/${tag}/"
    aws s3 sync "${frontend}/${app}/" "s3://${bucket}/releases/${tag}/" --only-show-errors
  done
fi

echo "migrating with ${image}"
migrate="$(revise "$(get .migrate_family)")"
task="$(aws ecs run-task --cluster "$cluster" --task-definition "$migrate" --launch-type FARGATE \
  --network-configuration "$network" --started-by "deploy-${tag:0:12}" --query 'tasks[0].taskArn' --output text)"
aws ecs wait tasks-stopped --cluster "$cluster" --tasks "$task"
# shellcheck disable=SC2016  # the backticks are a JMESPath literal, not a shell expansion
code="$(aws ecs describe-tasks --cluster "$cluster" --tasks "$task" \
  --query 'tasks[0].containers[?name==`app`].exitCode | [0]' --output text)"
if [ "$code" != "0" ]; then
  echo "migrations failed (exit ${code}); the services keep running the previous build" >&2
  exit 1
fi

services=()
while IFS= read -r service; do services+=("$service"); done < <(get '.services[]')
for service in "${services[@]}"; do
  family="$(aws ecs describe-services --cluster "$cluster" --services "$service" \
    --query 'services[0].taskDefinition' --output text | sed -E 's#.*/([^:]+):[0-9]+$#\1#')"
  revision="$(revise "$family")"
  echo "updating ${service} to ${revision##*/}"
  aws ecs update-service --cluster "$cluster" --service "$service" --task-definition "$revision" >/dev/null
done
echo "waiting for ${#services[@]} services to become stable"
aws ecs wait services-stable --cluster "$cluster" --services "${services[@]}"

for app in staff portal; do
  bucket="$(get ".static_buckets.${app}")"
  aws s3api head-object --bucket "$bucket" --key "releases/${tag}/index.html" >/dev/null \
    || { echo "no ${app} build for ${tag} under releases/" >&2; exit 1; }
  # Hashed assets first and cached for a year; index.html last and never cached, so no page points at a
  # file that is not there yet. Earlier assets stay, so a page opened before the deploy can still load its chunks.
  aws s3 sync "s3://${bucket}/releases/${tag}/" "s3://${bucket}/live/" --exclude index.html \
    --cache-control "public, max-age=31536000, immutable" --only-show-errors
  aws s3 cp "s3://${bucket}/releases/${tag}/index.html" "s3://${bucket}/live/index.html" \
    --cache-control "no-cache" --content-type "text/html; charset=utf-8" --only-show-errors
  distribution="$(get ".distributions.${app} // empty")"
  if [ -n "$distribution" ]; then
    aws cloudfront create-invalidation --distribution-id "$distribution" --paths "/index.html" "/" >/dev/null
  fi
done
echo "deployed ${tag} to ${name}"
