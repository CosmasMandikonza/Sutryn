# Running and releasing Sutryn

Sutryn serves unauthenticated simulation cases, media and voice tools. Use synthetic or permissioned simulation footage on a trusted host. The default publishes only Caddy on IPv4 loopback. The backend, frontend and Docker socket have no public mappings. A local client can read and change all cases. The edge accepts loopback hostnames on this listener and checks browser origins for API, media and voice requests. Use same-origin URLs in the browser.

## Local startup

Install Docker Engine 28 or newer with Compose and Buildx for loopback port isolation. On macOS, start the Colima Docker profile first. On the prepared Mac, use `colima start --profile sutryn` and the `colima-sutryn` Docker context. The build sends its contexts to Docker and works without mounting the host home directory. [Colima installation](https://colima.run/docs/installation/) · [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/)

```sh
docker compose up -d --build --wait
docker compose ps
curl --fail http://127.0.0.1:8080/health
```

Open `http://127.0.0.1:8080`. Create a case, upload a clip from `test_data/`, open the workspace and seek the video. A healthy response includes `"service":"sutryn-backend"` and `"status":"ok"`. Provider flags report key presence. Live inference and quota need separate verification. Stop with `docker compose down`. Keep the volumes when recreating containers.

Compose runs a single non-root Uvicorn worker, FFmpeg/FFprobe and SQLite FTS5. A separate static server serves the Vite production build, SPA entry page and anatomy models. Caddy forwards `/health`, `/api/*`, `/media/*` and `/ws/*` with their paths intact. Uploads, range requests and the voice WebSocket share the page origin.

### Configuration

Defaults work without an environment file. For overrides copy `.env.example` to the ignored root `.env`; restrict it to the operator. Run released stacks with the operator-managed `server.env` described below. Keep provider keys server-side.

| Setting | Default and purpose |
| --- | --- |
| `SUTRYN_PORT`, `CORS_ORIGINS` | Host port 8080, origin `http://127.0.0.1:8080`. Change both for a different local port. Use the exact allowed origin for the domain. |
| `COMPOSE_PROJECT_NAME`, `SUTRYN_DATA_VOLUME` | Project `sutryn`, volume `<project>_app_data`. Keep both stable across releases. A fresh volume gives an empty library. |
| `DATABASE_URL`, `MEDIA_LOCAL_DIR` | Fixed internally to `sqlite:////data/sutryn.db` and `/data/media`; the same volume contains original media, derived files and SQLite sidecars. Image UID/GID 10001 owns the initialized data directory. |
| `MAX_UPLOAD_BYTES`, `ALLOWED_VIDEO_MIME_TYPES` | 2 GiB per file; MP4, WebM, QuickTime and AVI. Allow temporary upload space as well as stored media and FFmpeg output. |
| `DEFAULT_SAMPLING_FPS`, `MAX_PROCESSING_FRAMES` | 0.5 and 60. Measure processing and free space using representative clips before raising these. |
| `GEMINI_API_KEY`, `VIDEODB_API_KEY` | Empty by default. Local preprocessing and SQLite search work offline; voice reports `offline_unconfigured`. Optional SDKs are included. |
| `GEMINI_MODEL`, `GEMINI_LIVE_MODEL` | Existing application defaults in `backend/app/config.py`. Provider access, model availability, usage limits and billing are separate from Azure credits. |
| `SUTRYN_IMAGE_TAG` | `local` for developer builds. CI and the release receiver set the full Git SHA. |

### Back up, restore and import

The backup helper verifies the configured volume against the backend container’s actual mount, stops the writer, checks the SQLite schema and integrity, and archives that volume read-only. It restarts the backend after a standalone backup. Keep the current backend container available for backup. Allow active processing to finish first. Backups contain the case library and media. Use a restricted backup directory, an encrypted copy on a separate approved device, and periodically rehearse recovery. A copy on the VM disk alone cannot recover from disk loss. Keep host secrets, DNS records and Caddy TLS/config volumes under the operator's separate backup controls.

From the **same Compose project and environment** as the application, choose a new archive path and unused recovery volume name:

```sh
python3 scripts/data.py backup /private-backups/sutryn-before-update.tar.gz
python3 scripts/data.py restore /private-backups/sutryn-before-update.tar.gz sutryn_recovery_01
```

Restore leaves the serving volume in place and checks SQLite integrity in the new volume. In a maintenance window, save `SUTRYN_DATA_VOLUME=sutryn_recovery_01` in the environment, then run `docker compose up -d --wait`. Verify case IDs, captures and a known clip's SHA-256. The former volume remains available. A failed restore leaves the partial recovery volume for inspection; retry with a fresh name.

To import the previous development installation, shut down its backend first. From its `backend/` directory, archive the existing `sutryn.db`, any `sutryn.db-wal`, `sutryn.db-shm` or journal files present, and the complete `media/` tree at the archive root. Keep the originals. Build the backend image, then use the same restore procedure. Preserve relative case paths. Avoid running two writers on the same volume.

## CI and founder controls

Pull requests run backend tests with the provider SDKs, frontend typecheck/lint/build, all three image builds, and Compose smoke tests through Caddy. The container job uploads a synthetic clip, performs full-byte and range checks, opens the voice socket, validates SPA routes and GLB hashes, then repeats checks across recreation and a fresh-volume restore. Push CI runs on the feature branch and `main`.

1. Protect the future upstream release branch `main`. Require PR review, up-to-date branches and **SUT-19 required checks** from GitHub Actions. Restrict direct pushes, force pushes and bypass privileges. The required job fails on any failed, cancelled or skipped dependency. Require review of workflow and receiver changes by the release owner.
2. Leave the repository variable `SUTRYN_DEPLOY_ENABLED` unset during development. The release job accepts only an upstream `main` push with this variable exactly `true` and a successful required job. Neither a PR nor a push to a fork qualifies.
3. Before enabling, create the `sutryn-production` GitHub environment. Restrict deployment branches to protected `main`, require founder review, prevent self-review and disable bypass where supported. If the account cannot enforce these protections, leave deployment disabled. Configure environment variables `SUTRYN_SSH_HOST`, `SUTRYN_SSH_USER` and secrets `SUTRYN_SSH_KEY`, `SUTRYN_SSH_KNOWN_HOSTS`, and `SUTRYN_RELEASE_SIGNING_KEY`. The last secret is a **separate** Ed25519 private signing key used only by this protected environment. Never authorize the signing key for SSH login. Supply the verified host key obtained out of band; never accept a new key during a release.
4. Only the founder enables the repository variable after host, budget, media permissions, network and approval controls are ready. CI packages its tested Linux/amd64 images, their IDs and both Compose manifests from the exact commit. The artifact expires after one day. Rerun **all jobs** if the artifact expires or the attempt changes. The release job checks the protected branch tip and compares the downloaded archive with the SHA-256 output of the container job. It signs the VM’s single-use challenge together with the commit, byte count and archive digest. The receiver verifies that signature and the complete archive before it imports images or reconciles a release. Jobs and the host receiver each serialize releases.

A failed check blocks deployment even if branch protection has yet to be configured. Branch protection independently prevents merging a failed change. [GitHub protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) · [Deployment environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)

## Single Linux VM handoff

Use a supported x86-64 Linux VM matching the standard Ubuntu CI runner, a persistent managed data disk, SSH, Python 3.11+, Docker Engine with Compose, OpenSSH with `ssh-keygen -Y` support, and a dedicated unprivileged release account. Use a rootless Docker daemon with user lingering for reboot persistence. Docker access on a rootful daemon is root-equivalent. Confirm the deploy account can run `docker info` and `docker compose version` in a non-interactive SSH session. Set its rootless Docker context or `DOCKER_HOST` accordingly. [Docker rootless setup](https://docs.docker.com/engine/security/rootless/)

- Mount the managed disk by UUID before Docker and the release service can start. Put Docker's data root (including named volumes) and private release state/backups on that disk. Configure the service to require the mount. Verify with `findmnt`, `docker info` and `docker volume inspect` after a reboot. A missing mount can start an empty library on the OS disk. Use the host's image/data layout to account for any separate containerd storage.
- Install reviewed copies of `scripts/release.py` and `scripts/data.py` together in an operator-owned directory such as `/opt/sutryn/bin`. Give the deployment account write access to `/srv/sutryn` with mode 0700. Create `/srv/sutryn/server.env` mode 0600 with `COMPOSE_PROJECT_NAME=sutryn`, `SUTRYN_PORT=8080` and any approved overrides. Budget space for current and previous images, two copies of the incoming archive during verification, a full cold backup, and working media. Bootstrap in a new project with an unused data volume, then import a library through the restore procedure.
- Install a dedicated key with the following prefix in the deployment user's `authorized_keys`. In the operator-owned receiver directory, install `allowed_signers` containing one line of the form `sutryn-production namespaces="sutryn-release" ssh-ed25519 <SIGNING_PUBLIC_KEY>`. Keep the receiver, its Python modules, parent directories and signer list read-only to the release account. Use rootless Docker and the dedicated account as the privilege boundary. The receiver accepts only a full commit SHA and release bytes. The key has no interactive shell, agent, port or X11 forwarding. Provide a reachable, approved SSH network path from the runner; leave release disabled until one is available.

```text
restrict,command="/usr/bin/python3 /opt/sutryn/bin/release.py ssh" ssh-ed25519 <CI_PUBLIC_KEY>
```

- Keep inbound application ports closed. Authorized operators can view the loopback site over a separate SSH account with `ssh -L 8080:127.0.0.1:8080 operator@vm`. Use only authorized simulation media. For remote HTTPS, complete the access-control and permissioned-media review first.
- On receive, the host checks revisions and image IDs, backs up the previous library, starts the new release, then verifies all running image IDs and the proxied health response before recording `/srv/sutryn/state.json`. Before switching, the receiver checks the planned port bindings, mounted storage and image IDs. It reads case and asset rows through the deployed ORM before starting the proxy. A failed update attempts to reactivate the last verified images. If recovery fails, the receiver stops ingress and the backend and retains the transaction journal. The application data volume persists. An interrupted transaction is reconciled on the next invocation.

### Optional custom domain and HTTPS

The local default needs no domain, certificates or cloud account. For an explicitly authorized protected domain, verify DNS ownership, point its A record at the approved endpoint and add AAAA only if IPv6 reaches it. Set `SUTRYN_TLS_IP` to the VM's approved **local interface** address, `SUTRYN_DOMAIN` to the DNS hostname, `SUTRYN_ACCESS_USER` to the access username and `SUTRYN_ACCESS_HASH` to the output of interactive `caddy hash-password`. Single-quote the bcrypt hash in the env file so Compose preserves dollar signs. The remote operator opts in by creating `/srv/sutryn/enable-https`. For manual Compose use `-f compose.yaml -f deploy/compose.https.yaml`.

The override publishes TCP 443 and requires credentials for the whole domain, including API, media and WebSocket handshakes. HTTP stays loopback-only. Caddy needs persistent certificate storage and a working ACME validation path, such as TLS-ALPN on reachable TCP 443. Rootless Docker needs host support to publish privileged port 443. If private networking prevents validation, keep the SSH tunnel or use an operator-approved certificate design. Verify unauthenticated requests return 401 and authenticated requests pass, then verify a real browser connection. This shared gate supplies no individual case authorization or clinical-data controls. [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https) · [Let's Encrypt certificates](https://letsencrypt.org/docs/faq/)

### Verification, rollback and troubleshooting

Read `/srv/sutryn/state.json` for the current and preceding SHAs. From the current release directory, use the following commands. Include the HTTPS override in `COMPOSE_FILE` when enabled. Serialize standalone data operations with the receiver. On Linux, prefix both manual data commands with `flock -n /srv/sutryn/deploy.lock`. Use the same lock for manual Compose changes.

```sh
cd /srv/sutryn
export SUTRYN_IMAGE_TAG=$(python3 -c 'import json;print(json.load(open("state.json"))["current"])')
export COMPOSE_FILE="/srv/sutryn/releases/$SUTRYN_IMAGE_TAG/compose.yaml"
export COMPOSE_ENV_FILES=/srv/sutryn/server.env
docker compose ps
docker compose port proxy 8080
# Use the loopback address printed above when the host port differs.
curl --fail http://127.0.0.1:8080/health
docker compose logs --tail=60 backend proxy
```

For an operator-authorized rollback run `python3 /opt/sutryn/bin/release.py rollback`. It takes another cold backup, reuses the previous local images and configuration, and verifies the result. Retain at least the last two release directories and image sets. If an older version cannot read a changed schema, stop writes and restore the matching pre-update archive into a **new** volume; obtain operator approval for any loss of writes after that backup. Select the recovery volume in `server.env`, then retry the intended release. Protect backup retention and free disk space; the receiver never prunes old data or images automatically.

| Symptom | Check |
| --- | --- |
| Blank library after restart | Verify mounted disk, Docker context, project and volume names before creating any data. |
| Unhealthy backend or upload error | Inspect backend logs, free space, ownership of `/data`, FFmpeg/FFprobe and upload limits. A healthy endpoint alone does not validate storage capacity or inference. |
| Playback or voice failure | Check media `HEAD`, `Range: bytes=0-15` returning 206, and `/ws/cases/<id>/voice`. Empty keys should report `offline_unconfigured`. Browser microphones require a secure context. |
| Update failed or blocked | Inspect the check/approval, transfer artifact, host key, disk and receiver output. Verify current SHA and health. Keep old images and volumes. A failed lock acquisition means another maintenance operation is active. |

### Image maintenance

Dockerfiles pin multi-architecture base digests. The frontend uses its npm lockfile and the backend constrains runtime Python packages. Alpine installs available security updates during clean builds, so rebuilding later can resolve different OS packages. CI promotes the tested image IDs. Refresh base digests, rebuild without cached OS layers, rescan and retest before enabling a release.

The December 11 audit identified three High advisories in the stock Caddy 2.11.9 binary. That was the latest stable Caddy release checked. Both the frontend and the proxy build the standard 2.11.9 module set with the official xcaddy builder and the three upstream fixes below. The Go toolchain stays in the build stage. Keep the dependency pins in both Dockerfiles in sync until an official Caddy image incorporates them. [Caddy release](https://github.com/caddyserver/caddy/releases/tag/v2.11.9)

| Advisory | Exposure in Sutryn before patching | Shipped fix |
| --- | --- | --- |
| CVE-2026-116587 · RSA JWK parsing | Caddy’s PKI module pulls in JOSE v3 via Smallstep. The application proxy uses Basic Auth for optional HTTPS and exposes no JWK import or ACME server endpoint. Unbounded RSA key validation could exhaust CPU if an untrusted key reached the affected parser. | The v3 maintainer backported the bounds checks after v3.0.5. Both images pin the exact upstream revision `0e502b87c7aa`. The advisory does not list a fixed v3 release, so version-range scanners can continue to flag it. [Upstream backport](https://github.com/go-jose/go-jose/commit/0e502b87c7aa651155b11ae8e195ec33ce10230a) · [Go advisory](https://pkg.go.dev/vuln/GO-2026-6810) |
| CVE-2026-116591 · zstd decoder panic | The static server encodes outbound responses. Neither Caddyfile enables request-body zstd decompression. The affected decoder can terminate a process receiving malformed compressed input. | `github.com/klauspost/compress v1.20.5`. [Go advisory](https://pkg.go.dev/vuln/GO-2026-6865) |
| CVE-2026-78661 · HTML parser resource exhaustion | Static SPA delivery and reverse proxying serve HTML bytes directly. No route invokes the affected HTML parser on submitted markup. | `golang.org/x/net v0.65.0`. [Go advisory](https://pkg.go.dev/vuln/GO-2026-6860) |

Both builds also pin the OpenTelemetry log SDK to v1.48.0 to address a separate finding during the rebuild. On December 11, Trivy 0.77.0 reported zero findings across the Alpine packages and Go binaries in both final Linux ARM64 images. CI compares the Caddy binary digests between services on the hosted runner.

Reassess reachability when enabling additional modules, changing the certificate trust model or adding new proxy handlers. Before retiring the overrides, inspect both replacement binaries with `caddy build-info` and rescan the exact images.

## Student credit and resource budget

**Strict spending limit: $0 out of pocket.** The founder must verify student eligibility, available credits, expiration and region/SKU quotas before creating resources. Azure for Students lists $100 for 12 months without a card. Eligible new customers have limited monthly quantities for selected SKUs (including 750 hours each on specified burstable VMs). The B2s example below uses retail rates before any credit. Free-tier SKU capacity, architecture and RAM must fit the application; the supplied release artifact targets amd64. Keep Azure's spending limit, decline paid upgrades and Marketplace add-ons, and export backups before credit exhaustion or expiry can disable service. Alerts alone do not cap billing. [Azure for Students](https://azure.microsoft.com/en-us/free/students/) · [Azure spending limit](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/spending-limit)

Illustrative East US monthly budget in USD, checked December 11, 2026 against Microsoft's public Consumption meters. Assume 730 allocated hours, one VM, one OS disk and one data disk; actual usage and eligibility determine the charge against credits. [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices)

| Resource | Assumption | Retail estimate |
| --- | --- | ---: |
| Linux Standard_B2s | 730 h × $0.0416 | $30.37 |
| E4 Standard SSD LRS OS + E6 data disk | 32 GiB + 64 GiB, one month | $2.40 + $4.80 |
| Regional Standard IPv4 static public IP, if required | 730 h × $0.005 | $3.65 |
| Internet egress | 20 GB/month, within the first 100 GB allowance, assuming no other qualifying usage | $0 |
| **Example subtotal** | Before disk transactions, backups, extra networking, taxes and benefits | **$41.22/month** |

At that subtotal $100 lasts about 2.4 months. Deallocating compute saves VM hours; retained disks and an allocated static IP can continue consuming credit. Monitor disk operations (E4/E6 example $0.002 per 10,000), media growth, transfer and backup storage. Confirm a separate, included backup destination. Keep paid Bastion, gateways, snapshots and DNS zones disabled. Stop before provisioning if the available included resources and credits cannot cover the estimate. [Azure bandwidth](https://azure.microsoft.com/en-us/pricing/details/bandwidth/) · [Public IP billing](https://azure.microsoft.com/en-us/pricing/details/ip-addresses/) · [Pricing calculator](https://azure.microsoft.com/en-us/pricing/calculator/)

Budget CI as runner time across jobs, including parallel jobs. Example: 20 runs × 10 total runner-minutes = 200 runner-minutes/month; replace with measured hosted usage after approval. Standard public-repository runners are free. Private usage depends on the owner's plan. GitHub Free lists 500 MB artifact storage and 10 GB cache per repository; allow room for other jobs and artifacts. The pre-audit ARM64 release archive was about 246 MiB; measure the actual release artifact before enabling transfers. The workflow stores release bundles only for enabled upstream releases, for one day. Verify amd64 size and included storage before enabling, and configure a zero-spend Actions budget that stops usage, or keep releases disabled. Retention for one day can still overlap across several releases. [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

The Student Developer Pack lists a one-year .me registration offer. Verify student status, name availability, renewal terms and an included DNS provider. Disable paid auto-renewal and record expiry. Use the local address if redemption requires payment. No domain, subscription or live provider quota is needed for local testing. [GitHub Student Developer Pack](https://education.github.com/pack)
