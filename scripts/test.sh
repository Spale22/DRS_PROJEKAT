#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
suite=${1:-all}
case "$suite" in
    all|backend|database|frontend) ;;
    *) echo "Usage: bash scripts/test.sh [all|backend|database|frontend]" >&2; exit 2 ;;
esac

scratch=$(mktemp -d)
run_id=${scratch##*.}
project="drs-check-${run_id,,}"
env_file="$scratch/.env"
test_schema=drs_pytest_cases
cp .env.example "$env_file"

# Use the example's disposable credentials even when shell exports are present.
while IFS='=' read -r name _; do
    if [[ $name =~ ^[A-Z_][A-Z_0-9]*$ ]]; then
        unset "$name"
    fi
done < "$env_file"
export DEMO_SEED=false
unset COMPOSE_PROFILES COMPOSE_ENV_FILES
export COMPOSE_PROJECT_NAME="$project"
export COMPOSE_FILE="$PWD/compose.yaml"

compose() {
    docker compose --env-file "$env_file" "$@"
}

images=()
cleanup() {
    local status=$?
    if (( status != 0 )) && [[ "$suite" != frontend ]]; then
        compose logs engine db redis >&2 || true
    fi
    compose down --volumes || { if (( status == 0 )); then status=1; fi; }
    if (( ${#images[@]} )); then
        docker image rm "${images[@]}" >/dev/null 2>&1 || true
    fi
    rm -rf -- "$scratch"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
    printf '| Check | Seconds | Exit code |\n| --- | ---: | ---: |\n' >> "$GITHUB_STEP_SUMMARY"
fi

timed() {
    local label=$1 start=$SECONDS status=0
    shift
    printf '\n%s\n' "$label"
    "$@" || status=$?
    local elapsed=$((SECONDS - start))
    printf '%s took %ss (exit %d)\n' "$label" "$elapsed" "$status"
    if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
        printf '| %s | %s | %s |\n' "$label" "$elapsed" "$status" >> "$GITHUB_STEP_SUMMARY"
    fi
    return "$status"
}

build() {
    local image=$1 prebuilt=$2
    shift 2
    images+=("$image")
    if [[ ${DRS_TEST_PREBUILT:-} == 1 ]]; then
        docker image tag "$prebuilt" "$image"
    else
        docker buildx build --load --tag "$image" "$@"
    fi
}

# Files that use Flask or Redis go to backend. The location file also contains
# one migration test, which database collects by excluding only its API test.
app_db_files=(
    tests/db/test_admin_author_requests_mysql.py
    tests/db/test_admin_users_mysql.py
    tests/db/test_auth_sessions_mysql.py
    tests/db/test_author_ranking_mysql.py
    tests/db/test_author_requests_mysql.py
    tests/db/test_catch_api_mysql.py
    tests/db/test_follower_notifications_mysql.py
    tests/db/test_forecast_api_mysql.py
    tests/db/test_password_change_mysql.py
    tests/db/test_profile_mysql.py
    tests/db/test_profile_images_mysql.py
    tests/db/test_ranking_cache_mysql.py
    tests/db/test_registration_mysql.py
    tests/db/test_reports_mysql.py
    tests/db/test_weather_dispatch_mysql.py
)
location_api_test=tests/db/test_locations_mysql.py::test_location_api_persistence_authorization_filters_and_image_cascades

prepare_test_schema() {
    # Use the same disposable server, with a separate schema for data-only cases.
    compose exec -T db sh -es "$test_schema" <<'SH'
schema=$1
case "$MYSQL_USER" in
    ''|*[!a-zA-Z0-9_]*) echo "Unsupported disposable MySQL username." >&2; exit 1 ;;
esac
export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"
mysql --protocol=SOCKET --user=root <<SQL
CREATE DATABASE \`$schema\`;
GRANT ALL PRIVILEGES ON \`$schema\`.* TO '$MYSQL_USER'@'%';
SQL
SH
}

python_tests() {
    local paths=()
    case "$suite" in
        all) paths=(tests/db tests/backend) ;;
        backend) paths=("${app_db_files[@]}" "$location_api_test" tests/backend) ;;
        database)
            local path
            for path in "${app_db_files[@]}"; do
                paths+=(--ignore "$path")
            done
            paths+=(--deselect "$location_api_test" tests/db)
            ;;
    esac

    # Reuse Engine's Compose environment and the same MySQL/Redis containers.
    cat > "$scratch/tests.yaml" <<'YAML' || return
services:
  engine:
    image: ${COMPOSE_PROJECT_NAME}-tests:local
    healthcheck:
      disable: true
YAML
    local status=0
    compose -f compose.yaml -f "$scratch/tests.yaml" run --rm --no-deps -T \
        -e "TEST_MYSQL_SCHEMA=$test_schema" \
        -v "$PWD/tests:/app/tests:ro" \
        -v "$PWD/frontend/nginx.conf:/app/frontend/nginx.conf:ro" \
        --entrypoint sh engine -ec '
            export TEST_DATABASE_URL="$DATABASE_URL"
            export TEST_REDIS_URL="$REDIS_URL"
            exec python -m pytest -p no:cacheprovider -ra "$@"
        ' sh "${paths[@]}" 2>&1 | tee "$scratch/pytest.log" || status=$?
    if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
        local result
        result=$(awk '/^=+ .* in [0-9.]+s =+$/ { result = $0 } END { print result }' "$scratch/pytest.log")
        if [[ -n "$result" ]]; then
            printf '| %s | | |\n' "$result" >> "$GITHUB_STEP_SUMMARY"
        fi
    fi
    return "$status"
}

check_compose() {
    compose config --quiet &&
        compose --profile dev config --quiet &&
        ENGINE_UPSTREAM=192.0.2.20:8000 compose -f compose.client.yaml config --quiet &&
        DB_HOST=192.0.2.10 REDIS_HOST=192.0.2.10 compose -f compose.app.yaml config --quiet &&
        compose -f compose.data.yaml config --quiet
}

check_engine() {
    # The same health probe can poll sooner during the lifecycle checks.
    cat > "$scratch/engine-health.yaml" <<'YAML' || return
services:
  engine:
    healthcheck:
      interval: 2s
      start_interval: 2s
YAML
    COMPOSE_FILE="$COMPOSE_FILE:$scratch/engine-health.yaml" bash tests/backend/engine_smoke.sh "$env_file"
}

if [[ "$suite" != frontend ]]; then
    test_target=test
    if [[ "$suite" == database ]]; then
        test_target=database-test
    fi
    timed 'Prepare Python test image' build "$project-tests:local" drs-ci-tests:local \
        --file backend/Dockerfile --target "$test_target" .
    timed 'Prepare Engine image' build "$project-backend:local" drs-ci-backend:local \
        --file backend/Dockerfile --target runtime .

    services=(db)
    if [[ "$suite" != database ]]; then
        services+=(redis)
    fi
    timed 'Wait for test data services' compose up -d --wait --wait-timeout 120 "${services[@]}"
    timed 'Provision the reusable test schema' prepare_test_schema
    timed 'Run Python checks' python_tests

    timed 'Prepare migrated schema through the Engine image' compose run --rm --no-deps -T \
        --entrypoint sh engine -ec '
            python -m alembic -c db/alembic.ini upgrade head
            if [ "$1" != backend ]; then
                python -m db.seed
            fi
        ' sh "$suite"

    if [[ "$suite" != database ]]; then
        timed 'Check Engine readiness and shutdown' check_engine
    fi
fi

if [[ "$suite" == frontend || "$suite" == all ]]; then
    timed 'Validate Compose configurations' check_compose
    timed 'Prepare Client image with Vitest, lint and build checks' build "$project-client:latest" drs-ci-client:local \
        --file frontend/Dockerfile --no-cache-filter build \
        --build-arg RUN_LINT=true --build-arg RUN_TESTS=true frontend
    timed 'Check Nginx configuration' compose run --rm --no-deps -T client nginx -t
fi
