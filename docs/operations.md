# Folio operations

## First start

Copy `.env.example` to `.env` and follow the [quick start](../README.md#quick-start). Compose enables the development profile by default through this file. Services bind to IPv4 loopback. Do not copy the root file into the backend. The local API reads a separate configuration when run outside Compose.

| Service | Address or role |
| --- | --- |
| web | [Console](http://localhost:3200), same-origin HTTP proxy |
| api | [OpenAPI](http://127.0.0.1:8200/docs), [readiness](http://127.0.0.1:8200/ready), [metrics](http://127.0.0.1:8200/metrics) |
| db | Internal PostgreSQL 16 with pgvector |
| redis | Internal fixed-window limits and worker notifications |
| worker, store | Ingestion worker with metrics on 9200 and private [SeaweedFS S3](https://github.com/seaweedfs/seaweedfs/wiki/Amazon-S3-API) endpoint on 8333 |
| prometheus | [Targets](http://localhost:9092/targets), 10-second scrape interval |
| grafana | [Provisioned dashboard](http://localhost:3201/d/folio-overview), generated password |

`initialize` creates independent random service credentials on dedicated volumes only when absent. PostgreSQL initializes a non-superuser application role and installs the vector extension on its first start. The migration service waits for database readiness and applies Alembic before the application starts. Keep credential volumes paired with their corresponding data volumes. Regenerating a password file alone does not reset a database user.

```bash
docker compose config -q
docker compose up -d --build
docker compose ps -a
docker compose logs --tail=80 api migrate worker
python ops/check.py
docker compose exec grafana cat /run/dash/password
```

Run the last command in a private terminal. Sign in as `admin` and rotate the password. Restart with `docker compose up -d`; keep data with `docker compose down`. Avoid volume deletion unless disposing of a test environment.

## Providers and scaling

The CPU profile stores objects on a dedicated single-node S3-compatible service with a generated identity. For a managed store, supply the endpoint, region configuration, bucket, access key and secret directly to the API and worker using their normal container commands. The Compose launcher explicitly selects internal credentials. Remove that launcher when supplying external credentials. Precreate the bucket and restrict its access.

Use the same [provider settings](../backend/CONFIG.md) for indexing and querying. Opt into the ML image with `ML=1` and rebuild. Set an encoder, model and dimension together. Set a reranker model only if installed. To use external generation, supply a supported provider, the served model ID and a base URL ending in `/v1`. Use a protected secret store for tokens. Reindex after an encoder change. Dense retrieval rejects a mismatched fingerprint.

```bash
docker compose up -d --build --scale worker=2
docker compose logs --tail=100 worker
```

Each worker can load its own model. Size memory accordingly. The supplied scrape configuration targets one worker DNS name. Configure service discovery for per-replica time series. Use one worker and the offline providers when reproducing the browser walkthrough.

## Production-oriented deployment

Use a separate environment and empty volumes. Set `COMPOSE_PROFILES=production` and `COOKIE_SECURE=true` in a private environment file. Set a strong random `SETUP_TOKEN` and exact `FRONTEND_ORIGINS`. Enroll the initial administrator through a protected channel.

Terminate TLS in a reverse proxy, disable buffering on event streams, retain `X-Request-ID`, enforce body limits and configure idle timeouts above the generation deadline. Use secret injection, private authenticated Redis, off-host backups and access-controlled observability. The production profile shares the single-host service topology. It does not provide replication or automatic failover.

CI tests CPU containers on pushes and pull requests. A version tag beginning with `v` publishes backend and frontend images to the repository's GHCR namespace after the quality jobs succeed. Review registry access and pin image digests before deploying.

## Backup and recovery

Use a protected Bash shell and an encrypted, access-controlled backup location. Pause writes before a consistent snapshot. The example uses the Compose service account for a custom-format dump and a temporary directory outside the checkout. Preserve the environment, credential volumes and object data separately. Copy backups off-host and test restoration regularly.

```bash
umask 077
backup=$(mktemp -d)
docker compose stop web api worker store
docker compose exec -T db pg_dump -U postgres -d evidence -Fc > "$backup/database.dump"
docker compose run --rm --no-deps -T --entrypoint tar store -C /data -czf - . > "$backup/objects.tgz"
docker compose start store worker api web
printf 'Protected snapshot in %s\n' "$backup"
```

Restore **only into a new empty project** on an isolated host, using the same database major version and compatible service images. Set `backup` to the protected snapshot directory. The initialization hook prepares the application role and pgvector. Do not start the API before the restore finishes.

```bash
docker compose up -d --wait db
docker compose exec -T db pg_restore --exit-on-error -U postgres -d evidence < "$backup/database.dump"
docker compose run --rm --no-deps -T --entrypoint tar store -C /data -xzf - < "$backup/objects.tgz"
docker compose up -d --build
python ops/check.py
```

Verify login, permissions and sample downloads through reindexing and a cited query. Restoring database state may restore active sessions. Revoke stale credentials. Redis state is outside the SQL dump. Workers can rediscover queued rows and expired leases.

## Troubleshooting

| Symptom | First action |
| --- | --- |
| No services selected | Copy the environment file or pass `--profile development`. |
| Migration fails | Check `docker compose logs db migrate` and compare the schema revision with the image. Keep the paired credentials. |
| Login does not persist | Use a single host name throughout. Only enable secure cookies behind HTTPS. |
| Empty charts | Generate traffic, wait two scrapes, then inspect the Prometheus targets. Counters reset on process restart. |
| 429 or 503 | Check quotas, peer limits, Redis readiness and worker logs. |
| Job stays queued | Check worker startup, Redis and S3. Review processing history before retrying. |
| Search reports 409 | Check encoder model, dimension and revision. Reindex incompatible documents. |
| Empty or weak answer | Inspect the retrieval view, document filters, extraction quality, evidence budget and similarity threshold. |

[Prometheus alert rules](../ops/alerts.yml) illustrate initial thresholds. Tune them against actual workloads. Add Alertmanager and delivery routing to send notifications.
