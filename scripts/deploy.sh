#!/usr/bin/env bash
# Continuous Deployment, the server's side. Run it every few minutes (cron):
# when CI has published a newer image, switch to it; if the new version does not
# become healthy, go back to the previous one.
#
#   */5 * * * * /srv/marketplace/scripts/deploy.sh >> /srv/marketplace/deploy.log 2>&1
#
# The server is a clone of the repository (branch main) with its own .env.
set -euo pipefail

log() { echo "$(date '+%F %T') $*"; }

main() {
    cd "$(dirname "$0")/.."
    exec 9>.deploy-lock
    flock -n 9 || exit 0  # the previous run is still working

    # compose file and monitoring settings of the new version
    git pull --quiet --ff-only || log "git pull failed; keeping the current files"

    export APP_IMAGE=${APP_IMAGE:-ghcr.io/alma252/freelance-marketplace:latest}
    local old="" new container
    container=$(docker compose ps -q web)
    if [ -n "$container" ]; then
        old=$(docker inspect -f '{{.Image}}' "$container")
        # Keep the working version for a rollback. This must happen before the
        # pull, which moves the name "latest" away from it.
        if [ "$(docker inspect -f '{{.State.Health.Status}}' "$container")" = healthy ]; then
            docker tag "$old" marketplace-app:previous ||
                log "warning: cannot keep the running version for a rollback"
        fi
    fi

    docker compose pull --quiet web
    new=$(docker image inspect -f '{{.Id}}' "$APP_IMAGE")
    [ "$old" != "$new" ] || exit 0
    [ "$(cat .deploy-failed 2>/dev/null)" != "$new" ] || exit 0  # already failed once

    log "deploying $new"
    if up; then
        log "deployed"
        rm -f .deploy-failed
    else
        log "the new version is not healthy"
        echo "$new" > .deploy-failed
        if docker image inspect marketplace-app:previous >/dev/null 2>&1; then
            APP_IMAGE=marketplace-app:previous up && log "rolled back to the previous version"
        fi
        exit 1
    fi
}

# `setup` runs first (database changes), then the site and the automations
up() {
    docker compose up --detach --no-build --wait --wait-timeout 180 web automations
}

main "$@"
