#!/usr/bin/env bash
# Pack exactly the local images that passed the Compose checks.
set -euo pipefail
sha=${1:?usage: package-release.sh FULL_SHA NEW_ARCHIVE_PATH}
archive=${2:?missing archive path}
[[ "$sha" =~ ^[0-9a-f]{40}$ ]]
[[ "$sha" == "$(git rev-parse HEAD)" ]]
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
images=()
for service in backend frontend proxy; do
    image="sutryn-$service:$sha"
    [[ "$(docker image inspect -f '{{ index .Config.Labels "org.opencontainers.image.revision" }}' "$image")" == "$sha" ]]
    images+=("$image")
done
git show "$sha:compose.yaml" > "$tmp/compose.yaml"
git show "$sha:deploy/compose.https.yaml" > "$tmp/compose.https.yaml"
docker image inspect -f '{{.Id}}' "${images[@]}" > "$tmp/image-ids"
docker image save "${images[@]}" | gzip -1 > "$tmp/images.tar.gz"
# Hard-link a completed archive in the destination directory without overwriting.
staged=$(mktemp "$(dirname "$archive")/.sutryn-release.XXXXXXXX")
trap 'rm -rf "$tmp"; rm -f "$staged"' EXIT
COPYFILE_DISABLE=1 tar -C "$tmp" -cf "$staged" compose.yaml compose.https.yaml image-ids images.tar.gz
ln "$staged" "$archive"
