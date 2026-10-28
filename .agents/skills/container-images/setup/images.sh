#!/usr/bin/env bash
set -euo pipefail

# Build and check the production images listed in .docker/prod/images.conf.
#
#   .docker/prod/images.sh build [name] [--tag t]   build for this machine's platform
#   .docker/prod/images.sh lint  [name]             hadolint over the Dockerfiles
#   .docker/prod/images.sh test  [name] [--tag t]   container-structure-test specs from .docker/prod/tests/
#   .docker/prod/images.sh scan  [name] [--tag t]   Trivy: fails on fixable HIGH or CRITICAL findings
#   .docker/prod/images.sh sbom  [name] [--tag t]   an SPDX SBOM per image into reports/
#
# The tag defaults to "ci". Every tool runs from an image pinned by digest,
# never from a host install.

HADOLINT=hadolint/hadolint:v2.15.1@sha256:32dac94127fd60b7b7e3fbfc65e1383b9b5e25c9bfd7b8536de7a539fe68a12d
# v1.16.0; the registry publishes no version tags, so the digest is the pin.
STRUCTURE_TEST=gcr.io/gcp-runtimes/container-structure-test:latest@sha256:377f9a9bc00376b9fa6dc6a3a020dbe40e84ebe9481b71969aa3ff9d1c9ea17e
TRIVY=aquasec/trivy:0.76.0@sha256:2416d1f74045b57274df1a340eee6b510cacd73c66a6ccb8da092b117eb7d222

root="$(cd "$(dirname "$0")/../.." && pwd)"
prod="$root/.docker/prod"
socket=/var/run/docker.sock

command="${1:-}"; shift || true
only=""; tag=ci
while [ $# -gt 0 ]; do
  case "$1" in
    --tag) tag="$2"; shift 2 ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *) only="$1"; shift ;;
  esac
done

# Lines of "name dockerfile target image" from images.conf, filtered by name.
images() {
  local found=0
  while read -r name dockerfile target image; do
    case "$name" in ''|'#'*) continue ;; esac
    [ -z "$only" ] || [ "$only" = "$name" ] || continue
    found=1
    echo "$name $dockerfile $target $image"
  done < "$prod/images.conf"
  [ "$found" = 1 ] || { echo "no image named '$only' in .docker/prod/images.conf" >&2; exit 2; }
}

trivy() {
  docker run --rm -v "$socket:$socket" -v trivy-cache:/root/.cache/ "$@"
}

case "$command" in
  build)
    images | while read -r name dockerfile target image; do
      docker build -f "$root/$dockerfile" --target "$target" \
        --build-arg VERSION=0.0.0-dev --build-arg REVISION="$(git -C "$root" rev-parse HEAD)" \
        -t "$image:$tag" "$root"
    done ;;
  lint)
    images | awk '{print $2}' | sort -u | while read -r dockerfile; do
      echo "hadolint $dockerfile"
      docker run --rm -i -v "$prod/hadolint.yaml:/.config/hadolint.yaml:ro" "$HADOLINT" < "$root/$dockerfile"
    done ;;
  test)
    images | while read -r name _ _ image; do
      docker run --rm -v "$socket:$socket" -v "$prod/tests:/tests:ro" "$STRUCTURE_TEST" \
        test --image "$image:$tag" --config "/tests/$name.yaml"
    done ;;
  scan)
    images | while read -r _ _ _ image; do
      trivy -v "$prod/trivyignore:/trivyignore:ro" "$TRIVY" image --skip-version-check --scanners vuln \
        --exit-code 1 --severity HIGH,CRITICAL --ignore-unfixed --ignorefile /trivyignore "$image:$tag"
    done ;;
  sbom)
    # As the user, so the reports are theirs; the socket's group grants Docker access.
    mkdir -p "$root/reports"
    socket_group="$(stat -c %g "$socket" 2>/dev/null || stat -f %g "$socket")"
    images | while read -r name _ _ image; do
      docker run --rm -u "$(id -u):$(id -g)" --group-add "$socket_group" -e HOME=/tmp \
        -v "$socket:$socket" -v "$root/reports:/out" "$TRIVY" image --skip-version-check --format spdx-json --output "/out/sbom-$name.spdx.json" "$image:$tag"
    done ;;
  *)
    sed -n '4,13p' "$0" | sed 's/^# \{0,1\}//'
    exit 2 ;;
esac
