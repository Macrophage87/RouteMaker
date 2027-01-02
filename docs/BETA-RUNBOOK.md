# Beta runbook: RouteMaker on the owner's server

For the owner's Claude on the server. It stands up a private beta of RouteMaker at
`https://beta.example.org` for trusted friends and family (OWNER-DECISIONS 360-362). Read
the whole file before running anything. Every step says what it changes and how to undo it.

**`beta.example.org` stands for the beta's real name** throughout: the owner gives it to you, and
it lives only in the server's `.env` (`RM_BETA_HOST`, written by `make-env.sh --host`), never in
this repository. Type the real name wherever this file says `beta.example.org`.
`render-nginx.sh`, `smoke-test.sh --local` and the deploy agent read it from `.env` and stop with
a message naming `RM_BETA_HOST` when it is missing; on a server set up before v0.7.0, add the line
`RM_BETA_HOST=<the beta's name>` to `.env` once.

## What this changes on the host, and nothing else

| Where | What | Undo |
| --- | --- | --- |
| Docker | One compose project, `routemaker-beta`: containers postgis, api, worker, photon and four routers, plus the four trail routers (valhalla-offroad, valhalla-mtb, valhalla-paved, valhalla-paved-weekend) once their tiles are on the host; one network | `scripts/beta/beta-compose.sh down` |
| `/data/routemaker-src` | The checkout of the exact release sha | `rm -rf` it |
| `/data/routemaker` | `DATA_ROOT`: tiles, database files, Photon index, base map, front end, backups | `rm -rf` it, only after the owner agrees |
| `/data/routemaker-incoming` | The bundle as shipped from home (about 4 GB; its graphs and the installed ones are the same files) | `rm -rf` it |
| `/etc/systemd/system/system-rmrouters.slice` | Only once the owner runs `router-limit.sh install` ("One memory limit for the routers", below): the routers' shared memory limit | `scripts/beta/router-limit.sh undo` |
| nginx | **One new file** (`routemaker-beta.conf`) and one htpasswd file beside `nginx.conf`. No existing file is edited. Once running, nginx also writes the beta's own two logs, `/var/log/nginx/rmbeta-access.log` and `/var/log/nginx/rmbeta-error.log` (rotated with the host's other nginx logs) | delete both files, `nginx -t`, reload; then `rm -f` the two logs and their rotated copies (`rmbeta-*.log*`) |
| `/var/www/routemaker-acme` | Only if option A (certbot `--webroot`) is chosen | `rm -rf` it |
| `~/routemaker-beta-state` | Mode 700: the before/after copies of `nginx -T` and the other sites' status codes | `rm -rf` it |
| `~/routemaker-beta-passwords.txt` | Mode 600: the testers' passwords, for the owner to read and hand out | the owner deletes it (`shred -u`) |
| `~/routemaker-beta-state/cd`, `~/.config/systemd/user/routemaker-beta-cd.*` | Only once continuous deployment is installed ("Continuous deployment", below): the release agent, its state, logs and pre-release snapshots, and its user timer | `auto-release.sh uninstall`, then `rm -rf` the `cd` directory |
| `~/routemaker-beta-state/cd/bin/restart-routers.sh`, `~/.config/systemd/user/routemaker-beta-routers.*` | Only once the router hook is installed ("The routers after a map swap", below): the script and its user timer | `restart-routers.sh uninstall`, then `rm` the script |
| `~/routemaker-beta-state/alert-webhook`, `~/routemaker-beta-state/release-webhook`, `~/routemaker-beta-state/alerts`, `~/.config/systemd/user/routemaker-beta-alert.*`, `~/.config/systemd/user/routemaker-beta-heartbeat.*`, `~/.config/systemd/user/routemaker-beta-scorecard.*`, `~/.config/systemd/user/routemaker-beta-daily.*`, `~/.config/systemd/user/routemaker-beta-backup-s3.*`, `~/routemaker-beta-state/scorecard` | Only once alerts are installed ("Alerts", below): the Discord webhook addresses (mode 600), what was last posted, the check timer, the uptime heartbeat's timer, the daily post's timer, and the nightly route scorecard's timer and kept runs (docs/SCORECARD.md) | `alert.sh uninstall`, then `rm` the webhook files and the `alerts` and `scorecard` directories |

Every RouteMaker path above is created only after a check that it **does not exist yet**; if one
does, stop and ask the owner. Nothing here changes the owner, group or mode of a directory that
already exists (`/data` included: it holds other people's data).

It does not touch the other sites, `nginx.conf`, the firewall, the system packages' configuration,
or Docker's daemon settings. If a step seems to need any of those, **stop and ask the owner**.

The memory budget is hard: every container has a cap (`compose.beta.yaml`): 11160 MiB = 10.90 GiB
resident, of which 1280 MiB is room for the standard router's map file, which the kernel takes back when
the host is short; without it 10136 MiB = 9.90 GiB at the startup peak, of about 11.3 GiB available to
this stack (measured 2026-11-14; about 9234 MiB on 2026-12-30, so not every cap can fill at once). The ceiling is 11.4 GiB (the owner, 2026-12-30,
for the standard router at 2560M); the history is in
`compose.beta.yaml`. A spike restarts a
RouteMaker container rather than starving another site. Every RouteMaker container also has
`cpu_shares: 512` and `oom_score_adj: 500`: under CPU contention the other sites win, and a
host-wide out-of-memory kill picks a RouteMaker process first. The routers can instead share one limit,
with larger caps inside it, once the owner has set it up ("One memory limit for the routers", below).

### Rules while running this

1. Never run `docker compose` directly. Use `scripts/beta/beta-compose.sh`, which always adds the
   overlay and `.env`, refuses `up` or `create` without service names, refuses caddy, rebuild,
   renderer and bot under every subcommand (even as a word in an `exec` command), and refuses
   `-p`, `-f`, `--scale` and any profile but `offroad`. Name services as the steps below do.
2. One-shot management commands run inside the api (`beta-compose.sh exec -T api ./manage.py check`, for example)
   or in the small migrate container (`beta-compose.sh run --rm --no-deps migrate ./manage.py migrate --check`),
   never as `run --rm api ...`: that starts a second container with the api's 2048M cap beside
   the running one, which the memory budget does not have room for.
3. Never `docker compose down -v`, `docker system prune`, or `rm -rf` anything outside the directories
   in the table above.
4. `nginx -t` must pass before every `nginx -s reload`. If it fails, remove the new file and do not reload.
5. Do not put a password, key or token in a command line you display, a file in the checkout, or a
   message, and do not `cat` the files that hold them. `make-env.sh` and `make-htpasswd.sh`
   generate them and print only where they are.
6. If any check says to stop, stop, and report the exact output to the owner.
7. Start every command block with `. "$HOME/routemaker-beta-state/vars.sh"` (section 0): each tool
   call is a fresh shell, so the variables and `rm_absent` would otherwise be gone, and some lines
   (`[ "$TLS_OPTION" = A ] && ...`, `cd "$RM_SRC"`) would silently do nothing. Append each later
   decision to that file; never a secret.

## 0. Variables

**Every tool call is a fresh shell.** The working directory survives between your commands, but
exported variables and shell functions do not. So this section writes them once to a private file,
`$HOME/routemaker-beta-state/vars.sh` (directory 700, file 600), and **every block below starts by
sourcing it**. When a later step decides something (the api port, the nginx paths and user, the TLS
option, the checker's python), it appends that `export` line to the file. The file holds paths, the
sha, the port and those choices only: **never a password, key or token, and no value from `.env`**.
In a later session (an update, a rollback) the file is already there: source it, do not rerun this.

Fill in each `<...>` as you write it (nothing else is read from your environment):

```sh
export RM_STATE="$HOME/routemaker-beta-state"
# The guard every creating step uses: true only if NONE of the paths exists yet, naming each that
# does; an empty argument (an unset variable) also fails it. Every command that creates a RouteMaker path is written `rm_absent <paths> && <command>`
# on one line, so an existing path stops that command (a `for` loop's status alone would not).
rm_absent() { ok=1; [ "$#" -gt 0 ] || ok=0; for p in "$@"; do if [ -z "$p" ]; then echo "EMPTY path (an unset variable?): stop and ask the owner" >&2; ok=0; elif [ -e "$p" ] || [ -L "$p" ]; then echo "EXISTS: $p: stop and ask the owner" >&2; ok=0; fi; done; [ "$ok" = 1 ]; }
rm_absent "$RM_STATE" && mkdir -m 700 "$RM_STATE"
( umask 077; set -C; cat > "${RM_STATE:?}/vars.sh" ) <<'VARS'   # set -C: never overwrites; the function is written as text, so this works in sh as in bash
export RM_STATE="$HOME/routemaker-beta-state"
rm_absent() { ok=1; [ "$#" -gt 0 ] || ok=0; for p in "$@"; do if [ -z "$p" ]; then echo "EMPTY path (an unset variable?): stop and ask the owner" >&2; ok=0; elif [ -e "$p" ] || [ -L "$p" ]; then echo "EXISTS: $p: stop and ask the owner" >&2; ok=0; fi; done; [ "$ok" = 1 ]; }
export RM_SHA=<the 40-character git sha the owner gave you (the bundle's MANIFEST.txt git_sha= matches it)>
export RM_REPO_URL=<the repository URL the owner gave you>
export RM_DATA=/data/routemaker
export RM_SRC=/data/routemaker-src
export RM_INCOMING=/data/routemaker-incoming
export RM_SSH_HOST=<the ssh host the owner ships from, as the owner names this server in ~/.ssh/config>
export BETA_API_PORT=8087
VARS
grep -n '<[^>]*>' "$RM_STATE/vars.sh" && echo "STOP: fill in the <...> on those lines first" || { . "$RM_STATE/vars.sh"; ls -l "$RM_STATE/vars.sh"; }   # -rw------- ; then check its exports: grep '^export' "$RM_STATE/vars.sh"
```

## 1. Prerequisites and checks (changes nothing)

What to expect on this server (the owner's check, 2026-10-04); a check below that disagrees is a stop:

- the owner reaches it as `ssh "$RM_SSH_HOST"` (section 0), and ships the bundle there;
- `/data` is a separate filesystem mounted `nofail`, with far more than the 25 GB this needs;
- Docker's root may be on the root disk rather than on `/data` (that is why binds never create
  their source: "Reboot and a late `/data`"), so its free space is checked on its own;
- available memory, plus what this project's own running containers already hold, is at least
  the 10536 MiB threshold below (the 10136 MiB startup peak plus the checker's 0.39 GiB margin); the
  containers' share counts because a redeploy replaces them rather than adding to them;
- an x86_64 machine (the api image is built at home, on x86_64);
- `beta.example.org` resolves to this server's own public address (checked live below; the
  address is not written down here).

```sh
. "$HOME/routemaker-beta-state/vars.sh"
free -m; ids=$("$RM_SRC/scripts/beta/beta-compose.sh" ps -q); [ -z "$ids" ] || docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' $ids   # "available" plus the usage of this project's containers listed must be at least 10536 MiB: the 10136 MiB startup peak plus the checker's 0.39 GiB margin (the caps total 11160 MiB, 1280 of it room for the standard router's map file). On 2026-12-30 it was 9234 MiB, less than that: running routers stay up, but a deploy leaves a stopped Road Bike router stopped
uname -m; docker info -f '{{.Architecture}}'   # both x86_64: the api image is built at home on x86_64; anything else is a stop
df -h /data /                            # /data: at least 25 GB free (bundle 4 GB, installed copy 4 GB, backups)
findmnt -no SOURCE,FSTYPE,OPTIONS /data  # a filesystem of its own; nofail in the options is expected (see "Reboot and a late /data")
stat -c '%A %U:%G' /data                 # read-only: needs x for others (or for nginx's group): nginx must pass through /data. If not, STOP and ask the owner; never change /data's mode
docker info -f '{{.DockerRootDir}}'      # where images and logs go; often /var/lib/docker on the root disk
df -h "$(docker info -f '{{.DockerRootDir}}')"   # at least 6 GB free for the images (about 3.7 GB) and the containers' logs (capped at 50 MB each)
systemctl is-enabled docker containerd   # both "enabled", or nothing comes back after a reboot (read-only; change nothing)
id -nG | tr ' ' '\n' | grep -x docker    # you must be in the docker group (or use sudo for every docker command)
docker version --format '{{.Server.Version}} API {{.Server.APIVersion}}'   # Docker 23 or newer (API 1.42+, which has BindOptions.CreateMountpoint); 29 is what the owner found. Step 8 proves the binds
v=$(docker compose version --short); v=${v#v}; if printf '%s\n' "$v" | grep -Eq '^[0-9]+[.][0-9]+'; then [ "$(printf '%s\n' 2.40.0 "$v" | sort -V | head -n 1)" = 2.40.0 ] && echo "compose $v: at least 2.40.0" || echo "STOP: compose $v is older than 2.40.0"; else echo "STOP: unreadable compose version '$v'"; fi   # the minimum this runbook supports; step 8 proves the binds on this host
ss -ltn | awk '{print $4}' | grep -E ":($BETA_API_PORT)\$" || echo "port $BETA_API_PORT is free"
nginx -v; sudo nginx -T 2>/dev/null | grep -E '^\s*(include|user) ' | head   # which directory does nginx include? which user?
command -v git rsync openssl curl python3 sha256sum
sudo docker compose version                      # the compose plugin must also work under sudo (receive-data.sh files/db run with sudo)
python3 -c 'import yaml' && echo "pyyaml ok"      # the pre-flight checker needs it; if missing, see below (no system package is installed)
dns=$(getent ahostsv4 beta.example.org | awk 'NR == 1 {print $1}'); me=$(curl -s -m 10 https://api.ipify.org)
[ -n "$dns" ] && [ -n "$me" ] && [ "$dns" = "$me" ] && echo "DNS points here" || echo "STOP: beta.example.org does not resolve to this server's public address (or the check could not run)"
sudo nginx -T 2>/dev/null | grep -c 'listen \[::\]'   # 0: the other sites do not listen on IPv6; render with --no-ipv6 in 9c
rm_absent "$RM_SRC" "$RM_INCOMING" "$RM_DATA" "$HOME/routemaker-beta-passwords.txt" "$HOME/routemaker-beta-venv" /var/www/routemaker-acme /etc/nginx/routemaker-beta.htpasswd && echo "all absent"   # any EXISTS line is a stop
```

If `import yaml` failed, give the checker a private virtualenv rather than a system package (the
runbook does not change the host's packages; if `python3 -m venv` itself is missing, ask the owner):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
rm_absent "$HOME/routemaker-beta-venv" && python3 -m venv "$HOME/routemaker-beta-venv" && "$HOME/routemaker-beta-venv/bin/pip" install --quiet pyyaml
echo 'export RM_PY="$HOME/routemaker-beta-venv/bin/python"' >> "$RM_STATE/vars.sh"   # step 4 runs the checker with "${RM_PY:-python3}"
```

**TLS discovery (read-only, OWNER-DECISIONS 367.1).** Find out which certificates exist and which
server blocks use them, without changing anything:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
command -v certbot && sudo certbot certificates     # names, domains, expiry, paths; certbot renews these itself
sudo nginx -T 2>/dev/null | awk '/server_name/{n=$0} /ssl_certificate /{print n" -> "$2}' | sort -u   # which site uses which certificate
for c in $(sudo nginx -T 2>/dev/null | awk '/ssl_certificate /{print $2}' | tr -d ';' | sort -u); do
  echo "== $c"; sudo openssl x509 -in "$c" -noout -subject -enddate -ext subjectAltName
done
```

Then apply this rule, and report which option it gave and why:

- **Option B (reuse)** if some certificate's subjectAltName contains `beta.example.org` or
  `*.example.org`, **and** its `notAfter` is more than 14 days away, **and** it renews automatically
  (it is listed by `certbot certificates`, or the owner confirms how it is renewed).
- **Option A (a new certificate for this one name)** otherwise: `certbot certonly --webroot` for
  `beta.example.org` only (step 9b).

Record the choice for step 9c, which branches on it, in the vars file:
`echo 'export TLS_OPTION=A' >> "$RM_STATE/vars.sh"` or `echo 'export TLS_OPTION=B' >> "$RM_STATE/vars.sh"`.

Neither option changes another site's TLS. Do not use certbot's `--nginx` authenticator or
installer: it edits and reloads the host's nginx configuration at issue time and again at every
renewal.

Decide and note down:

- **The api port.** `8087` unless `ss` shows it taken; then pick a free one and append
  `export BETA_API_PORT=<it>` to `$RM_STATE/vars.sh` (a later line wins); the commands below use it (`--api-port` in steps 3 and 9c, the local curls). Only `127.0.0.1` is
  ever bound.
- **nginx's worker user.** The `user` line `nginx -T` printed (`www-data` on Ubuntu):
  append `export NGINX_USER=<that user>` to `$RM_STATE/vars.sh`. Step 8 checks with it that nginx
  can read what it serves.
- **Where nginx reads site files from.** On Ubuntu this is normally `/etc/nginx/sites-enabled/*`
  (files live in `sites-available/`, linked) or `/etc/nginx/conf.d/*.conf`. Use whichever the
  `include` lines above show and whichever the other sites already use. `$NGINX_SITE` below is the
  full path of the one file you will add, and `$NGINX_LINK` the `sites-enabled` link to it if that
  is the host's pattern (otherwise set `NGINX_LINK="$NGINX_SITE"`, and no link is made), for example
  `export NGINX_SITE=/etc/nginx/sites-available/routemaker-beta.conf NGINX_LINK=/etc/nginx/sites-enabled/routemaker-beta.conf`.
  Append that `export NGINX_SITE=... NGINX_LINK=...` line to `$RM_STATE/vars.sh`.
  Then `rm_absent "$NGINX_SITE" "$NGINX_LINK" && echo "site file absent"`; an EXISTS line is a stop.
- **Whether `beta.example.org` already points here.** If `getent` shows another address, stop;
  the owner has to change DNS first.

Never run anything under `scripts/boot/`, nor `scripts/local-up.sh`, and do not follow
`docs/DEPLOYMENT.md`'s boot section, on this server: they are for the home machine (Docker Desktop
on WSL); `local-up.sh` also refuses a `.env` whose project is not `routemaker`. `start-stack.sh` runs the base
compose file without the overlay and exports `RESTART_POLICY=no`, which here would start caddy and
the rebuild uncapped and stop the stack coming back after a reboot. Docker restarts the beta itself.

Record the "before" state so you can prove nothing else changed. `nginx -T` prints every site's
configuration, so the copies go in a private directory (mode 700, files 600), not in `/tmp`:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
( umask 077                                     # inside this subshell only: these files are 600
  sudo nginx -T > "$RM_STATE/nginx-before.txt" 2>&1
  docker ps --format '{{.Names}} {{.Status}}' > "$RM_STATE/docker-before.txt"
  # a status line for each of the host's other sites (the server_name values in nginx-before.txt):
  grep -hE '^\s*server_name ' "$RM_STATE/nginx-before.txt" | tr -d ';' | awk '{for(i=2;i<=NF;i++)print $i}' | sort -u > "$RM_STATE/sites-before.txt"
  while read -r s; do printf '%s %s\n' "$s" "$(curl -s -o /dev/null -m 10 -w '%{http_code}' "https://$s/" || echo fail)"; done < "$RM_STATE/sites-before.txt" > "$RM_STATE/sites-before-status.txt"
)
cat "$RM_STATE/sites-before-status.txt"
```

The `umask 077` stays inside the parentheses on purpose: left on for the shell, it would make the
checkout in step 2 and `$RM_DATA` in step 5 unreadable to the containers and to nginx.

## 2. Get the code at the exact sha (adds `$RM_SRC`)

```sh
. "$HOME/routemaker-beta-state/vars.sh"
rm_absent "$RM_SRC" "$RM_INCOMING" && sudo install -d -o "$(id -un)" -g "$(id -gn)" "$RM_SRC" "$RM_INCOMING"   # only ever creates
git clone "$RM_REPO_URL" "$RM_SRC" && cd "$RM_SRC" && git checkout --detach "$RM_SHA"
git rev-parse HEAD            # must print exactly $RM_SHA
git status --short            # must print nothing
stat -c '%U' "$RM_INCOMING"   # the user you are logged in as: the one `ssh "$RM_SSH_HOST"` logs in as
```

**The order of setup and shipping.** The owner ships the bundle only after this step, because steps 1
and 2 stop if `$RM_INCOMING` already exists. Tell the owner now that `$RM_INCOMING` is ready and which
user owns it: `ship-data.sh` writes into it over `ssh "$RM_SSH_HOST"` (`mkdir -p` and `rsync`, as that ssh
user, with no sudo), so the owner's ssh login and the owner of `$RM_INCOMING` must be the same user.
If they differ, stop and ask the owner; do not change the directory's owner or mode to make it fit.

If the repository is not reachable from the server, the owner can send a tarball from home
(`git archive --format=tar.gz -o routemaker-<sha>.tar.gz <sha>`, then `rsync` it); unpack it into
`$RM_SRC` and use `git`-free checks: the bundle's `MANIFEST.txt` records the sha, and
`receive-data.sh` will need `--allow-sha-mismatch` because there is no `.git` to read it from.

Undo: `rm -rf "$RM_SRC"`.

## 3. Make `.env` (adds `$RM_SRC/.env`, mode 600)

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/make-env.sh --host <the beta's name> --data-root "$RM_DATA" --api-port "$BETA_API_PORT"   # TAG defaults to the first 12 characters of the sha
```

It generates `DJANGO_SECRET_KEY`, `KEY_ENCRYPTION_KEY` and `PGPASSWORD` as random hex and prints
no secret. It refuses to overwrite an existing `.env`: a new `PGPASSWORD` would no longer match the
database initialised with the old one. The required values and what is optional:

| Variable | Required | Notes |
| --- | --- | --- |
| `DJANGO_SECRET_KEY`, `KEY_ENCRYPTION_KEY`, `PGPASSWORD` | yes | generated by `make-env.sh` |
| `RM_BETA_HOST`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | yes | from `--host`: the name, the name, `https://` the name |
| `DATA_ROOT`, `TAG`, `COMPOSE_PROJECT_NAME` | yes | `/data/routemaker`, the short sha, `routemaker-beta` |
| `BETA_API_PORT`, `BETA_WEB_CONCURRENCY` | yes | `8087`, `6` (two route plans at once, one worker always free; the checker refuses more) |
| `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI` | **no** | Planning works signed out. Leave empty and there is no sign-in. To enable it the owner adds `https://beta.example.org/auth/callback` to the Discord application and gives you the id and secret; edit `.env`, rerun the gate (`"${RM_PY:-python3}" scripts/check_beta_compose.py --env-file .env`, which must print "beta compose: ok"), then `beta-compose.sh up -d api`. From v0.7.0 sign-in is on by itself once both keys are set (the "Sign in with Discord" button appears in Settings > Account); migration 0020 adds saved settings and routes. Ride links keep anonymous rider dots in the api container's `/dev/shm` (a tmpfs, memory only), so the api needs no volume for them. |
| `BOOTSTRAP_INSTANCE_ADMIN_DISCORD_ID` | no | The beta's database carries **no accounts** (the dump strips them, OWNER-DECISIONS 367.3), so the owner claims instance admin afresh. Set this to the owner's Discord user id only if Discord sign-in is turned on, and have the owner sign in once promptly after the api starts. Otherwise leave it empty. |
| `WMATA_API_KEY`, `MAPILLARY_ACCESS_TOKEN` | no | v0.7.0 live data. The owner pastes them into `.env` himself (nobody else reads or types them); then `beta-compose.sh up -d api worker` (the worker fetches WMATA's timetables with the same key, from v0.48.0). Empty: timetable times only, no street photo. Allow outbound `api.wmata.com`, `graph.mapillary.com` and `*.fbcdn.net` from the api: the server fetches the photo's file from Mapillary's image host and serves the browser its own copy, so the CSP's `img-src` stays `'self'` and the browser never contacts Mapillary. Check: a Metro station's card says "live" and "Data: WMATA"; a road panel shows "Photo from <month year>" or "No street photo here." |
| `SWIFTLY_API_KEY` | no | v0.46.0, MDOT MTA's and RTA Central Maryland's live arrivals on a stop's card (`core/live_arrivals.py`; Swiftly's terms: docs/SOURCES.md). The owner pastes it into `.env` himself; then `beta-compose.sh up -d api`. Empty: those cards say scheduled times. Allow outbound `api.goswift.ly` from the api. |
| `MTA_BUS_API_KEY`; `NJTRANSIT_USERNAME`, `NJTRANSIT_PASSWORD` | no | New York's buses' and NJ TRANSIT's live arrivals on a stop's card (`core/live_arrivals.py`, `core/njt_token.py`; the accounts and terms are in docs/SOURCES.md). New York's does nothing until its area joins the map; NJ TRANSIT's is used from v0.54.0. The owner pastes them into `.env` himself, a password with a `$` in single quotes; then `beta-compose.sh up -d api`. Empty (or only one of NJ TRANSIT's two set): those cards say scheduled times. Allow outbound `gtfsrt.prod.obanyc.com`, `raildata.njtransit.com` and `pcsdata.njtransit.com` from the api. |
| `BIKESHARE_FEEDS` | no | v0.56.0. The live feeds of bikeshares that give us a key, by id (`"cdphp=https://... ithaca=https://..."`), each whole with the key in it (docs/OPERATIONS.md, "Bikeshare feeds"). The owner pastes it into `.env` himself; then `beta-compose.sh up -d api`. Unset: its docks show without counts. Allow outbound each one's host from the api. |
| `CENSUS_API_KEY` | no | v0.35.0, the connector's `who_lives_along` (Census figures along a line). A free key from <https://api.census.gov/data/key_signup.html>; the owner pastes it into `.env` himself, then `beta-compose.sh up -d api`. Allow outbound `api.census.gov` and `tigerweb.geo.census.gov` from the api. Empty: the tool answers that the server has no Census key. Check: ask the connector who lives along a street. |
| `FEEDBACK_WEBHOOK_URL` | no | v0.26.0 riders' Send feedback (`core/feedback.py`), read by the api: a webhook of the bug-reports forum on Discord, which the owner pastes himself; then `beta-compose.sh up -d api`. Empty: no Send feedback entry. Allow outbound `discord.com` from the api. Nothing a rider sends is kept on the server. |
| `CLOSURE_FEED_BOT_TOKEN`, `CLOSURE_FEED_CHANNEL` | no | v0.34.0 the closure agent's posts to Discord #closure-feed (`core/closure_feed.py`), read by the **worker**: the owner's bot's token (the one in `$RM_STATE/discord/bot-token`, a secret the owner copies into `.env` himself) and the channel's name (default `closure-feed`) or id; then `beta-compose.sh up -d worker`. The bot needs View Channel, Send Messages and, from v0.56.0, Read Message History in that channel, and the Message Content intent: the agent also reads the notices the owner forwards there (`core/closure_discord.py`). Empty token: nothing is posted or read. Allow outbound `discord.com` from the worker. Each closure the agent enters posts "Closed" and each it ends posts "Reopened", one message a page a run; each it cannot place posts "Not on the map" once; moving one on a day posts nothing. The worker also reads `DJANGO_CSRF_TRUSTED_ORIGINS` (already in `.env`) for the map link. |
| `RATING_CHANGES_CHANNEL` | no | v0.46.0 the re-rate agent's nightly post to Discord (`core/rating_feed.py`), by the **worker** with `CLOSURE_FEED_BOT_TOKEN`: the channel's name (default `rating-changes`) or id; then `beta-compose.sh up -d worker`. The bot needs View Channel, Send Messages, Create Public Threads and Send Messages in Threads there. |
| `ANTHROPIC_IDENTITY_TOKEN_FILE`, `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID` | no | Claude for the **worker**'s agents, under Workload Identity Federation (no API key; DEPLOYMENT.md): the hourly closure agent (v0.31.0) and, from v0.34.0, the nightly re-rate agent (`run_rerate_agent`, 07:41 UTC), which spends up to `MONTH_CAP_USD` ($60) a month on the same credentials. Check each night's run row or the run line (an `off: ...` line says why it did not run). Neither agent has a switch of its own: without these, both are off. On the beta the nightly facts check (06:05 UTC) fills its "Facts changed" queue; the junction check is off there (`JUNCTION_FACTS_CHECK_OFF=1`). Since v0.46.0 the re-rate agent applies the drafts its skeptic agrees with to the map, logged as stress edits; export them before each map update (OPERATIONS, "The re-rate agent on the worker"). |
| `DC311_API_KEY` | no | v0.7.0 Ride mode's 311 sent from the server (`core/dc311.py`), read by the api. The owner pastes it himself, only once DC issues one; then `beta-compose.sh up -d api`. Empty (as on beta): the problem stays in the rider's 311 log. Before setting it, put the DC 311 lines back in the privacy policy (`core/privacy_policy.py`, removed 2026-10-29 while the send is off). Allow outbound `app.311.dc.gov` from the api. Sending is for signed-in riders (signed out, the problem stays in the 311 log): each send needs a 15-minute ticket for that account from `GET /api/report311`, each account sends at most 10 an hour, and at most 60 reports an hour leave the server in all. |
| `NPS_API_KEY` | no | v0.7.0 National Park Service closure alerts, read by the **worker** (`refresh_dc_closures`). The owner pastes it himself; then `beta-compose.sh up -d worker`. Empty: the NPS feed is skipped, the DC feeds still run. Allow outbound `developer.nps.gov` from the worker, beside the DC closure hosts below. |
| `GARMIN_CLIENT_ID`, `GARMIN_CLIENT_SECRET`, `GARMIN_REDIRECT_URI` | no | Garmin Connect (`core/garmin.py`): the Connect Developer Program app's client id and secret from Garmin's developer portal, and `https://beta.example.org/auth/garmin/callback`, which must match the portal's redirect exactly. Empty: Settings offers no Garmin connection. The host must reach `diauth.garmin.com` and `apis.garmin.com` (443). In the portal, point the deregistration notice at `https://beta.example.org/garmin/deregistrations`. Then `beta-compose.sh up -d api`. |
| `WAHOO_CLIENT_ID`, `WAHOO_CLIENT_SECRET`, `WAHOO_REDIRECT_URI` | no | Wahoo (`core/wahoo.py`): the Wahoo Cloud API app's client id and secret from Wahoo's developer portal, and `https://beta.example.org/auth/wahoo/callback`, which must match the portal's redirect exactly. Empty: Settings offers no Wahoo connection. The host must reach `api.wahooligan.com` (443). Then `beta-compose.sh up -d api`. |
| `HEALTHCHECK_PING_URL` | no | The off-host uptime check's ping address (Healthchecks.io), read by `alert.sh heartbeat` on the host, never by a container ("Alerts", below). The owner pastes it himself. Empty or absent: nothing is pinged. No restart needed. |
| `TEST_SITE_URL` | no | The test box's address, `https://NAME.TAILNET.ts.net` (`core/test_site.py`; docs/OPERATIONS.md, "The test box"), read by the api and given to instance admins only. Private: the owner adds the line to `.env` by hand (not in `env.beta.template`), then `beta-compose.sh up -d api`. Empty: no link. |
| `PRIVACY_CONTACT` | no | The privacy policy's contact (`/privacy`, `core/privacy_policy.py`): an e-mail address or a web address, read by the api. Empty: the page says to ask the site's owner on Discord. The owner fills it in; then `beta-compose.sh up -d api`. |
| `PRIVACY_HOSTING` | no | Who hosts the server, named in the privacy policy's "Where your data is kept" (Garmin's developer program asks for every party that stores riders' data), for example `Amazon Web Services (AWS)`. Empty: the page says the owner runs it at home or with a hosting company, which is vaguer than Garmin wants, so set it on beta. Not in `env.beta.template`: add the line to `.env` by hand, then `beta-compose.sh up -d api`. |
| `PRIVACY_OPERATOR` | no | Who runs the site, named in the privacy policy's Contact section (`/privacy`, `core/privacy_policy.py`; GDPR asks for the controller's identity), read by the api. Empty: the page names nobody. The owner fills it in by hand in `.env` (not in `env.beta.template`); then `beta-compose.sh up -d api`. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | no | Sign in with Google (v0.27.0, `core/oidc_login.py`, `openid` scope only), read by the api: a Google Cloud OAuth client's id and secret, and its registered redirect, the site's address followed by `auth/google/callback`. Any unset: Google is not offered. Not in `env.beta.template`; the owner adds them by hand, then `beta-compose.sh up -d api`. Allow outbound `accounts.google.com` and `oauth2.googleapis.com` from the api. |
| `APPLE_CLIENT_ID`, `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY`, `APPLE_REDIRECT_URI` | no | Sign in with Apple (v0.27.0, `core/oidc_login.py`), read by the api: the Services ID, team id, key id and the `.p8` key's contents on one line with `\n` for each line break, and the registered redirect, the site's address followed by `auth/apple/callback`. Any unset: Apple is not offered. Not in `env.beta.template`; set by hand, then `beta-compose.sh up -d api`. Allow outbound `appleid.apple.com` from the api. |
| `ANDROID_APP_ID` | no | The store app's id (the `ROUTEMAKER_APP_ID` secret's value), for Android App Links (`core.app_links`, `/.well-known/assetlinks.json`): with `ANDROID_CERT_SHA256`, a tapped link to the site opens the store app. Empty: no file, links open in the browser. Not in `env.beta.template`: add the line to `.env` by hand, then `beta-compose.sh up -d api`, then install the store app again (Android checks the file at install). |
| `ANDROID_CERT_SHA256` | no | Play Console, Test and release > App integrity > App signing key certificate, "SHA-256 certificate fingerprint" (`AB:CD:...`, 32 pairs); a second one after a comma for a sideloaded store APK's upload key. A malformed value gives no file rather than one Android refuses. Not secret. |
| `SUGGEST_SIGNED_OUT_MIN_AGREE` | no | `1` (the default): every signed-out LTS suggestion shows in the review list. Raise it (e.g. `2`) once volume grows, so a road's signed-out sends show only when that many agree; then `beta-compose.sh up -d api`. |
| `BETA_PHOTON_HEAP`, `BETA_PHOTON_MEMORY` | no | v0.56.0. Photon's heap and its container's cap (`384m` and `800M` when unset, sized for the index served on 2027-01-01). Raise both together for a larger area's index ("Operating notes", "Photon's memory margin"). |
| VDOT token | no | this release has no such variable; there is nothing to set |

Never `source .env`; compose reads it. Never print it. Do not add `$` to a value (compose expands it).

Outbound hosts the app reaches at runtime (v0.7.0; all TCP 443; the full server list, with the
CD agent's and the host's own, is kept outside this repository, with the owner):

- **api:** `gbfs.capitalbikeshare.com`, `gbfs.lyft.com` (bikeshare); `pittsburgh.publicbikesystem.net`
  (POGOH, v0.45.0); `gbfs.bcycle.com` (Indego, v0.53.0);
  with New York and New England on the map (v0.56.0), `gbfs.citibikenyc.com`, `gbfs.bluebikes.com`,
  `stonybrook.publicbikesystem.net` and `reddybikeshare.socialbicycles.com`; `api.wmata.com` (with
  `WMATA_API_KEY`); `graph.mapillary.com` and `*.fbcdn.net` (with `MAPILLARY_ACCESS_TOKEN`: the
  server fetches the street photo's file and serves the browser its own copy); `app.311.dc.gov`
  (with `DC311_API_KEY`); the short map links a shared place is followed through
  (`core/share_links.py`): `maps.app.goo.gl`, `goo.gl`, `maps.apple`, `www.google.com`,
  `google.com`, `maps.google.com`, `consent.google.com`, `maps.apple.com`; `discord.com` with Discord
  sign-in, `accounts.google.com` and `oauth2.googleapis.com` with Google sign-in and
  `appleid.apple.com` with Apple sign-in (v0.27.0), and with `FEEDBACK_WEBHOOK_URL` (riders' Send feedback, `core/feedback.py`); `api.weather.gov` and `api.open-meteo.com` (v0.12.1, weather along the
  route, `core/weather.py`: rounded points, no key);
  `api.tidesandcurrents.noaa.gov` (v0.36.0, tides for Ride weather, `core/tides.py`: station id
  only, no key; blocked, tides are simply left out); `maps2.dcgis.dc.gov` (v0.37.0, DC's plow
  layers for plans on ice, `core/plowed_streets.py`, fetched in the background; blocked, plans
  price ice as if no street were plowed); the transit agencies' live arrival feeds (v0.46.0,
  `core/live_arrivals.py`, only while a stop's card is open; blocked, the card says scheduled
  times): MARC's feed bucket at Amazon S3 (its host in systems.json `live`), `gtfs.vre.org`, `www.fairfaxcounty.gov`,
  `realtime.arlingtontransit.com`, `passio3.com`, `gtfs.gohrt.com`, `truetime.rideprt.org`,
  `gtfsrt.wata.cadavl.com`, `breezerider.tripsparkhost.com`, `bcta.rideralerts.com`,
  `butlerivl.availtec.com`, `ncata.rideralerts.com`, `wcta.rideralerts.com`,
  `mmvta.rideralerts.com`, `freedom.rideralerts.com`, `fact.rideralerts.com`,
  `indigobus.availtec.com`, `live.camtranbus.com`, `realtimemcat.availtec.com`,
  `gtfsrt.cat.cadavl.com`, and `api.goswift.ly` (only with `SWIFTLY_API_KEY`);
  from v0.54.0, `raildata.njtransit.com` and `pcsdata.njtransit.com` (with `NJTRANSIT_USERNAME`
  and `NJTRANSIT_PASSWORD`);
  `api.wmata.com` (Metrobus, with `WMATA_API_KEY`) is already listed.
  from v0.53.0, `gtfsrt.gltc.cadavl.com`, `gtfsrt.krt.cadavl.com`, `myride.shoretransit.org`,
  `tact.rideralerts.com`, `vmgoapp.com`; and once `pennsylvania-south-jersey` is served,
  `www3.septa.org` (SEPTA), `amtran.rideralerts.com`, `busfinder.bartabus.com`,
  `busfinder.redrosetransit.com`, `cat.rideralerts.com`, `catabus.rideralerts.com`,
  `emta.availtec.com`, `lats.rideralerts.com`, `part.rideralerts.com`,
  `realtime.lebanontransit.org`, `realtime.rabbittransit.org`, `rideata.rideralerts.com`,
  `svss.availtec.com`.
  From v0.56.0, once `northern-pennsylvania` or any later area is served (`gtfsrt.prod.obanyc.com` with `MTA_BUS_API_KEY`):
  `api-endpoint.mta.info`, `best.rideralerts.com`, `broomecounty.connexionz.net`,
  `bustime.srtabus.com`, `cdn.mbta.com`, `coltsivl.availtec.com`,
  `cttprdtmgtfs.ctttrpcloud.com`, `data.peaktransit.com`, `gtfsrt.gatra.cadavl.com`,
  `gtfsrt.gptd.cadavl.com`, `gtfsrt.lrta.cadavl.com`, `gtfsrt.prod.obanyc.com`,
  `gtfsrt.wrta.cadavl.com`, `meva.syncromatics.com`, `my.ridervt.com`,
  `mystop.norwalktransit.com`, `nycferry.connexionz.net`, `nywaterway.connexionz.net`,
  `passio3.com`, `ponytracker.availtec.com`, `realtime.catabus.com`,
  `realtimehpts.availtec.com`, `realtimelanta.availtec.com`, `realtimelctabus.availtec.com`,
  `realtimetcatbus.availtec.com`, `sts.rideralerts.com`, `tawc.rideralerts.com`,
  `tracksctbus.org`, `westchester.gmv.com`.
- **worker** (`refresh_dc_closures`, every 15 minutes): `maps2.dcgis.dc.gov`, `mpdc.dc.gov`,
  `trainingtrack.hsema.dc.gov`, `developer.nps.gov` (with `NPS_API_KEY`), `geo.dcwater.com` and
  `gisportal.wsscwater.com` (v0.17.0, planned work for Plan's Potential closures),
  `mdgeodata.md.gov` (v0.17.0, Maryland's Road Closure Reporter), `www7.montgomerycountymd.gov`
  (v0.26.0, Montgomery County DOT's road closures); and
  (`refresh_work_zones`, every 5 minutes) `filter.ritis.org` (Maryland) and
  `data.511-atis-ttrip-prod.iteriscloud.com` (Virginia, with `SMARTERROADS_TOKEN`), and once
  `maryland-delaware` is served `wzdx.e-dot.com` (Delaware). It also reaches
  Photon and the Valhalla containers on the compose network, as the api does.
- **worker** (`run_closure_agent`, every hour, with the `ANTHROPIC_*` variables;
  docs/OPERATIONS.md, "The closure agent on the worker"): `api.anthropic.com`,
  `nominatim.openstreetmap.org`, `api.openstreetmap.org`, `discord.com`, `overpass-api.de` (the
  re-rate agent's places, v0.53.0), and the agencies' pages:
  `www.novaparks.com`, `www.nps.gov`, `www.aacounty.org`, `www.fairfaxcounty.gov`,
  `www.montgomeryparks.org`, `www.baltimorecountymd.gov`, `laurelmd.gov`, `mpdc.dc.gov`,
  `www.frederickcountymd.gov`, `www.harfordcountymd.gov`, `www.washco-md.net`,
  `www.loudoun.gov`, `www.virginiacapitaltrail.org`, `www.fs.usda.gov`,
  `www.dcr.virginia.gov`, `www.charlottesville.gov`, `www.roanokecountyva.gov`, `henrico.gov`,
  `www.rva.gov`, `www.swflroads.com`, `www.sfwmd.gov`, `www.charlottecountyfl.gov`,
  `www.mysanibel.com`; and, once western Maryland and Pittsburgh are served,
  `gaptrail.org`, `montourtrail.org`, `wv511.org`,
  `www.pa.gov`, `www.ross.pa.us`, `butlerfreeporttrail.org`; `www.fws.gov` (Blackwater, from
  v0.47.0); and once the rest of Virginia and the Delmarva are served `pw.virginiabeach.gov`,
  `www.norfolk.gov`, `www.suffolkva.us`, `www.danvilleva.gov`, `www.bristolva.gov`,
  `www.montgomerycountyva.gov`, `www.christiansburg.org`, `newarkde.gov`,
  `visitdamascus.org`, `tobaccoheritagetrail.org`, `virginiabeach.gov`,
  `www.greenbrierrivertrail.com`, `www.wheelingwv.gov`, `www.worcestermd.gov` (v0.52.0); and from
  v0.52.0, whatever the map serves, `dnr.maryland.gov` (Maryland's park dashboard) and
  `www.talbotcountymd.gov`; and once `pennsylvania-south-jersey` is served (v0.53.0; `www.pa.gov`,
  `www.fws.gov` and `www.nps.gov` too, above),
  `www.gloucestercountynj.gov`, `northwildwood.com`, `www.princetonnj.gov`,
  `www.westwindsortwp.gov`, `www.drjtbc.org`, `fodc.org`, `www.chesco.org`, `eastgoshen.org`,
  `www.lowerprovidence.org`, `www.montgomerycountypa.gov`, `www.phila.gov`,
  `www.phoenixville.org`, `www.pottstown.org`, `www.whitemarshtwp.org`, `www.willistown.pa.us`,
  `yorkcountypa.gov`, `www.yorkcity.org`, `www.indianaboro.com`, `www.londonderrypa.org`,
  `rttcpa.org`; and from v0.56.0 (`www.pa.gov` and `www.nps.gov` too, above), once
  `northern-pennsylvania` is served, `www.lowermac.com`, `www.allentownpa.gov`; once `new-york-city`
  is served, `hudsonriverpark.org`, `parks.westchestercountyny.gov`, `njpalisades.org`,
  `www.franklintwpnj.org`; once `new-england` is served, `www.lexingtonma.gov`, `www.concordma.gov`,
  `www.cityofmalden.org`, `northamptonma.gov`, `www.amherstma.gov`, `www.pittsfieldma.gov`,
  `www.yarmouth.ma.us`, `www.barharbormaine.gov`, `www.simsbury-ct.gov`, `www.dot.ri.gov`; once
  `upstate-new-york` is served, `www.canals.ny.gov`, `empiretrail.ny.gov`, `apps.essexcountyny.gov`,
  `www.cattco.gov`, `www.chemungcountyny.gov`.
- **worker** (`refresh_transit_schedule`, at night every third day; docs/OPERATIONS.md, "Transit
  schedule"): the agencies' timetables, `annapolis.maps.arcgis.com`, `api.wmata.com`,
  `apps.charlottesville.gov`, `atcgtfsdownload.itcurves.us`, `bcta.rideralerts.com`,
  `breezerider.tripsparkhost.com`, `butlerivl.availtec.com`, `charlescounty.tripshot.com`,
  `dashbus.com`, `data.trilliumtransit.com`, `fact.rideralerts.com`, `feeds.mta.maryland.gov`,
  `freedom.rideralerts.com`, `gis.stmaryscountymd.gov`, `gtfs.cat.cadavl.com`, `gtfs.gohrt.com`,
  `gtfs.vre.org`, `gtfs.wata.cadavl.com`, `indigobus.availtec.com`, `live.camtranbus.com`,
  `mmvta.rideralerts.com`, `ncata.rideralerts.com`, `omniride.com`, `passio3.com`,
  `rapid.nationalrtap.org`, `realtimemcat.availtec.com`, `s3.amazonaws.com`, `site.busride.org`,
  `wcta.rideralerts.com`, `www.arlingtontransit.com`, `www.fairfaxcounty.gov`, `www.fairfaxva.gov`,
  `www.fredericksburgva.gov`, `www.leefl.gov`, `www.loudoun.gov`, `www.montgomerycountymd.gov`,
  `www.portauthority.org`, `www.ridegrtc.com`, and where some of them redirect (seen 2026-12-23):
  `mdotmta-gtfs.s3.amazonaws.com`, `mcg.montgomerycountymd.gov`, `lfportal.loudoun.gov`,
  `www.dashbus.com`, `www.omniride.com`;
  from v0.53.0, `centrabus.com`, `countryroadstransit.com`, `dartfirststate.com`, `fmcta.com`,
  `gtfs.gltc.cadavl.com`, `gtfs.krt.cadavl.com`, `gtfs.remix.com`, `hereandtheretransit.com`,
  `irp.cdn-website.com`, `myride.shoretransit.org`, `tact.rideralerts.com`,
  `tta-wv.com`, `vmgoapp.com`, `www.bt4uclassic.org`, `www.suffolkva.us`; and
  once `pennsylvania-south-jersey` is served, `www3.septa.org` (SEPTA), `amtran.rideralerts.com`,
  `busfinder.bartabus.com`, `busfinder.redrosetransit.com`, `cat.rideralerts.com`,
  `catabus.rideralerts.com`, `emta.availtec.com`, `lats.rideralerts.com`,
  `part.rideralerts.com`, `realtime.lebanontransit.org`, `realtime.rabbittransit.org`,
  `rideata.rideralerts.com`, `svss.availtec.com`, `www.modeshift.app`.
  From v0.56.0, once `northern-pennsylvania` or any later area is served:
  `api.prod.coachusa.com`, `best.rideralerts.com`, `broomecounty.connexionz.net`,
  `cdn.mbta.com`, `cnhrpc.org`, `coltsivl.availtec.com`, `content.amtrak.com`, `ctrides.com`,
  `data.peaktransit.com`, `data.trilliumtransit.com`, `essexcountytransit.etch.app`,
  `feed.actionfigure.ai`, `feeds.gtfsfoundry.com`, `gtfs.gatra.cadavl.com`,
  `gtfs.gptd.cadavl.com`, `gtfs.lrta.cadavl.com`, `gtfs.remix.com`, `gtfs.wrta.cadavl.com`,
  `hosted-gtfs-feeds.s3.amazonaws.com`, `metro.nfta.com`, `meva.syncromatics.com`,
  `my.ridervt.com`, `mystop.norwalktransit.com`, `nycferry.connexionz.net`,
  `nywaterway.connexionz.net`, `passio3.com`, `ponytracker.availtec.com`,
  `rapid.nationalrtap.org`, `realtime.catabus.com`, `realtimehpts.availtec.com`,
  `realtimelanta.availtec.com`, `realtimelctabus.availtec.com`, `ripta.com`,
  `rrgtfsfeeds.s3.amazonaws.com`, `s3.amazonaws.com`, `scheduledata.rgrta.com`, `seastreak.com`,
  `sts.rideralerts.com`, `tawc.rideralerts.com`, `tracksctbus.org`, `tricountytransit.org`,
  `vc.mwrta.com`, `westbusservice.com`, `www.cdta.org`, `www.centro.org`, `www.cttransit.com`,
  `www.nyc.gov`, `www.panynj.gov`, `www.pvta.com`, `www.swrpc.org`.
  NJ TRANSIT's and NICE Bus's timetables have no host here: the owner saves them by hand (docs/OPERATIONS.md, "Files
  saved by hand"), and nothing on the server may fetch from its file host.
  `site.busride.org` is plain http (TCP 80). A host that is
  blocked or refuses the server costs nothing but freshness: its agency keeps the timetable held,
  and the operations page lists it.

Undo: `rm .env` (only before the database exists; after, keep it).

## 4. Pre-flight check of the overlay (changes nothing)

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
"${RM_PY:-python3}" scripts/check_beta_compose.py --render            # the overlay itself, with dummy values
"${RM_PY:-python3}" scripts/check_beta_compose.py --env-file .env      # THE GATE: the overlay with this server's .env
scripts/beta/beta-compose.sh config --services            # exactly: api memcached migrate photon postgis valhalla-ebike valhalla-no-trail valhalla-standard valhalla-weekend worker
```

Both checker runs need pyyaml and print the memory table and "beta compose: ok". `--env-file`
renders through `beta-compose.sh config` and parses the result in memory: it never prints a value
from `.env` (the rendered config holds every secret), only the table and any problem. If either
prints a problem, stop and report it. It checks: no caddy or rebuild; a memory cap, CPU cap and
`memswap_limit` on every container; `cpu_shares` below 1024 and `oom_score_adj` at least 500 on
every container; only the api publishing a port and only on `127.0.0.1`; the resident total under
11.4 GiB (the owner's choice 2026-12-30; the four trail routers always counted) and the startup peak (less the standard router's map room, plus the largest one-shot) leaving 0.39 GiB of the 11.3 GiB available to this stack; at most
six gunicorn workers with one left free beside the routing, geocoding and tile pools; the routers all on
their own caps, or all in the one slice and counted as its 5 GiB (`--render` checks both sets, `--env-file`
the one this host uses); Photon's heap plus capped direct buffers inside its cap; the weekly rebuild paused; every long-running service
restarting `unless-stopped` and Django debug off; and in `.env`, no `COMPOSE_PROFILES` or
`COMPOSE_FILE`, no `RESTART_POLICY` other than empty or `unless-stopped`, and no `DJANGO_DEBUG`.

Rerun the gate after **every** edit to `.env`: `beta-compose.sh` refuses the worst lines itself,
but only the gate checks the whole render.

## 5. Prepare `DATA_ROOT` (adds `$RM_DATA`)

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
rm_absent "$RM_DATA" && sudo sh scripts/prepare_data_root.sh --env-file ./.env
```

`/data` itself already exists (step 1) and is not touched: no `install -d`, `chown` or `chmod` on
it, because it holds other people's data. The script creates `$RM_DATA` and its subdirectories owned by the right users (this is the repository's own
script; it chowns only directories under `DATA_ROOT`). Undo: `sudo rm -rf "$RM_DATA"` only if no
data has been installed yet or the owner agreed.

## 6. Build the api image and pull the third-party images (adds Docker images)

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/beta-compose.sh build api                 # the worker and migrate services use the same image
scripts/beta/beta-compose.sh pull postgis photon valhalla-standard memcached
docker image ls | grep -E 'routemaker-api|postgis|photon-docker|valhalla|memcached'
```

The postgis image is pinned by digest in `compose.beta.yaml` (the build home runs, PostgreSQL 16.4, PostGIS 3.4.3):
a pull by digest fetches exactly that image and does **not** move the shared `postgis/postgis:16-3.4` tag that
another stack on the host may use. Check first which images other stacks run:
`docker ps --format '{{.Image}}' | grep -E 'postgis|photon|valhalla'`. The photon and valhalla tags are fixed
release versions (`2.4.0`, `3.9.1`); if another stack uses the same tag, the pull fetches the same release.

The build needs network access (pip) and a few minutes. Images land in Docker's storage,
Docker's root from step 1, which may be the root disk and not `/data` (the four images are about 3.7 GB).
**The build is not capped:** BuildKit runs inside the Docker daemon, outside every container
limit, and pip's install can take a core and several hundred MB for a few minutes on a host other
sites share. So either build only when the owner says the other sites are quiet, or (preferred)
have the owner build at home from the same sha and send the image, which needs no build here
(the release agent, "Continuous deployment" below, builds only after it has stopped the api and
worker, so its builds use their memory):

```sh
# at home, in a clean checkout of the release sha (NOT the live stack's: its .env has TAG=dev, and
# `docker compose build` there would rebuild and retag the live image from that checkout):
T=$(git rev-parse --short=12 HEAD)    # the 12-character TAG make-env.sh wrote
docker build -f docker/api.Dockerfile -t "ghcr.io/macrophage87/routemaker-api:$T" .
docker save "ghcr.io/macrophage87/routemaker-api:$T" | gzip | ssh "$RM_SSH_HOST" 'gunzip | docker load'
```

Then skip the `build` line above and run only the `pull` line.
Undo: `docker image rm ghcr.io/macrophage87/routemaker-api:<TAG>` (the third-party images may be used
by others; leave them).

## 7. Receive the data (adds files under `$RM_DATA`)

**At home (owner).** This box is for the owner; you only need to know it, and to ask for the
bundle if it is not at `$RM_INCOMING` yet. The owner runs it one line at a time, in a shell of their
own, once you report step 2 done. `RM_SSH_HOST` is typed in that shell only and never written into a
file in the checkout. The live stack must be up (ship-data reads its database).

```sh
export RM_SSH_HOST=<your ssh alias for the server, from ~/.ssh/config>
export RM_SHA=<the release sha>  RM_HOME_SRC=<a clean checkout of it, with frontend/node_modules installed (the beta worktree has one)>  RM_LIVE_DIR=<the live stack's checkout>
cd "$RM_HOME_SRC"
[ "$(git rev-parse HEAD)" = "$RM_SHA" ] && [ -z "$(git status --porcelain)" ] && [ -d frontend/node_modules ] && echo "clean at the release sha"   # --build-frontend builds offline from frontend/node_modules
git ls-remote origin | grep "$RM_SHA"                          # the server can clone it
ssh "$RM_SSH_HOST" 'id -nG; uname -m'                          # in the docker group; x86_64
T=$(git rev-parse --short=12 HEAD)                             # the TAG make-env.sh writes
docker build -f docker/api.Dockerfile -t "ghcr.io/macrophage87/routemaker-api:$T" .
docker save "ghcr.io/macrophage87/routemaker-api:$T" | gzip | ssh "$RM_SSH_HOST" 'gunzip | docker load'
ssh "$RM_SSH_HOST" "docker image ls ghcr.io/macrophage87/routemaker-api:$T"   # loaded
ssh "$RM_SSH_HOST" 'stat -c %U /data/routemaker-incoming; id -un'   # the same user twice
scripts/beta/ship-data.sh --live-dir "$RM_LIVE_DIR" --build-frontend  "$RM_SSH_HOST"  /data/routemaker-incoming
```

With the image loaded this way, skip step 6's `build` line and run only its `pull` line.
`ship-data.sh` does not carry the api image; after sending, it warns if the server has no image for
the checkout's sha and prints the two lines above to send it.
`frontend/node_modules` must be installed for Linux x64. In WSL with no Linux node, `npm ci` finds
Windows npm and installs Windows bindings, which `--build-frontend` refuses; install it in the pinned
node image instead (`scripts/beta/frontend-build.sh --print-image` names it), as the refusal shows.
`--build-frontend` runs the front-end tests and builds it with the beta notice; `ship-data.sh` stops if
neither it nor `--dist` is given. The notice always links the public Discord invite for reports, then
two buttons: the Android beta's how-to-join page, `/about/android-beta.html` ("Sign up to test
here!"; owner, 2026-10-25; the page and buttons since 2026-11-06), and the help guides. To add a further
"Report a problem" link (OWNER-DECISIONS 382), the owner adds `--report-url https://...`; the Discord
invite itself adds nothing. The link is built into the front end, so
repeat the same `--report-url` on every later ship that carries the front end (data updates and
releases included), or the next `files` installs a notice without it.

The beta fetches the transit timetables itself (docs/OPERATIONS.md, "Transit schedule"), so the bundle
needs none. If a schedule has been built at home (`$DATA_ROOT/tiles/transit/transit-schedule.json`),
the `transit` part carries it, and the beta uses it until its own is newer; without it `ship-data.sh`
warns and goes on. NJ TRANSIT's two files, saved by hand, are not in the bundle: they go straight to
`tiles/transit-saved/` on the server (docs/OPERATIONS.md, "Files saved by hand"). Sending the agencies' timetables to our own server is not
redistribution; the file is never committed (docs/SOURCES.md).

It sends about 4 GB (see "What the bundle holds" below) and is resumable: if the connection drops the
owner reruns the same command. `SHA256SUMS` arrives last, so a half-sent bundle has none.

On the server:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/receive-data.sh --bundle "$RM_INCOMING" --env-file .env verify      # must print "bundle ok" and exit 0
sudo scripts/beta/receive-data.sh --bundle "$RM_INCOMING" --env-file .env files  # installs, switches `current`, re-verifies
```

`files` puts the routing graphs under `tiles/<graph>/<build>/` and points `current` at the new
build (the old one is recorded as `previous` and kept), then elevation, base map, the Photon index, the
transit schedule (`tiles/transit/transit-schedule.json`, read by the transit ride types; docs/OPERATIONS.md,
"Transit schedule") and the front end. It installs only the files `SHA256SUMS` lists and only the builds `MANIFEST.txt`
names, so anything an earlier bundle left in `$RM_INCOMING` is skipped (and reported). If photon is
running and the bundle carries its index, `files` stops photon first and starts it again after.
It verifies every installed file's sha256 again. It refuses if `/data` lacks room for what it copies.

**The graphs are not copied.** With `$RM_INCOMING` and `$RM_DATA` on one disk, each graph file gets a second
name under `tiles/` (a hard link), so an installed graph and the bundle's are one file and take its room once.
Deleting the bundle, or downloading another over it, leaves the served graph, and frees only what is not
installed. Never edit a graph file in place under either name: it changes both, and so does a `chown` or `chmod`.
Everything else is copied, and on two disks the graphs are too.

Then the database, which needs postgis running first:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/beta-compose.sh up -d postgis
scripts/beta/beta-compose.sh ps postgis           # wait for "healthy" (up to a minute on first start)
sudo scripts/beta/receive-data.sh --bundle "$RM_INCOMING" --env-file .env db
```

`db` restores the dump (the `live` and `public` schemas), analyses, and compares each table's row
count with the bundle's. The dump carries **no identities**: no accounts, audit log, bootstrap
claims, pending admin removals, ban tombstones, guild roster or role mappings (OWNER-DECISIONS
367.3); every foreign key is still created, because nothing left points at what was stripped.
The beta starts with no accounts and the owner claims admin afresh (step 3, `BOOTSTRAP_...`). It takes about a minute (56 s for the stripped dump in a throwaway postgis under this overlay's caps, 2026-10-04): PostgreSQL's own memory stays small, and the cgroup fills to its 1 GiB cap with page cache, which the kernel reclaims (no OOM kill).
It refuses to replace a database that already has data unless you pass `--replace-db`, which first
writes a safety dump to `$RM_DATA/backups/pre-restore-<time>.dump`. A `MISMATCH` line in the `live`
schema is a stop: do not start the api.

Undo: the routers and api read `current`; to go back to the previous graphs see "Rollback".
To remove the data entirely, stop the stack and `sudo rm -rf` the directories under `$RM_DATA` the
owner names.

## 8. Start the stack (adds containers)

Named services, in this order. `up -d api` also runs `migrate` first (compose waits for it to finish),
and starts `memcached`, the api workers' shared answer cache (audit S14, `-m 48` in 96M; the api starts without
it if it cannot, and plans every request in full until it is back).

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/beta-compose.sh up -d photon valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend
scripts/beta/beta-compose.sh up -d api worker
scripts/beta/beta-compose.sh ps
scripts/beta/beta-compose.sh logs --tail 30 migrate        # "No migrations to apply" (the dump carries the migration history)
```

Migrations check, and Django's static files (the admin's CSS; nginx serves `$RM_DATA/static`). Both
run inside the running api container, under its cap (rule 2), not as a second api container:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/beta-compose.sh exec -T api ./manage.py migrate --check && echo "migrations current"
scripts/beta/beta-compose.sh exec -T api ./manage.py collectstatic --noinput
```

nginx's worker user (`$NGINX_USER`, from step 1) must be able to read what the site file serves;
read-only checks:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
for f in "$RM_DATA/frontend/index.html" "$RM_DATA/basemap/region.pmtiles" "$RM_SRC/deploy/beta/401.html" "$RM_SRC/deploy/beta/502.html"; do
  sudo -u "$NGINX_USER" test -r "$f" && echo "nginx can read $f" || echo "NOT READABLE by nginx: $f (stop and ask the owner)"
done
```

**Binds that refuse a missing source (the proof; this is the authority).** `compose.beta.yaml`
asks for every RouteMaker bind with `create_host_path: false`, and the checker reads that from the
files, but whether this host's Compose and engine honour it is proved here, read-only. Compose
passes a bind that may be created as a legacy `Binds` entry, and one that must not be created as a
`Mounts` entry, which the engine refuses when the source is missing:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
for c in $(docker ps -aq --filter label=com.docker.compose.project=routemaker-beta); do
  docker inspect -f '{{.Name}}{{range .HostConfig.Binds}} LEGACY-BIND={{.}}{{end}}{{range .HostConfig.Mounts}}{{if eq .Type "bind"}} mount={{.Source}}{{if .BindOptions}}{{if .BindOptions.CreateMountpoint}}(CREATES){{end}}{{end}}{{end}}{{end}}' "$c"
done   # every RouteMaker source must show as mount=...; any LEGACY-BIND= or (CREATES) is a STOP
```

Then the engine itself, once, in two legs, in one block (each tool call is a fresh shell, so
both legs need the image found in its first line). Each leg passes only on the engine's own error
text: an empty image name or a leftover path prints "probe did not run", never a pass. The first
leg is at create, on a path that does not exist; the second is at start, the late-/data case (an
existing container restarted while its source is missing): create on a directory that exists,
remove the directory, start.

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
img=$(docker inspect -f '{{.Config.Image}}' "$(scripts/beta/beta-compose.sh ps -aq postgis)" 2>/dev/null); out=""; id=""
[ -n "$img" ] && [ ! -e "${RM_STATE:?}/no-such-dir" ] && out=$(docker create --mount "type=bind,source=$RM_STATE/no-such-dir,target=/x" --entrypoint true "$img" 2>&1) || out=${out:-PROBE-NOT-RUN}
case $out in (*"bind source path does not exist"*) echo "PROOF OK (create): the engine refuses a missing source" ;; (PROBE-NOT-RUN) echo "STOP (create): the probe did not run (no postgis image, or $RM_STATE/no-such-dir exists)" ;; (*) if printf '%s' "$out" | grep -Eqx '[0-9a-f]{64}'; then echo "STOP (create): the engine made a container, $out: docker rm it, rmdir $RM_STATE/no-such-dir if present, report"; else echo "STOP (create): unexpected output, report it exactly: $out"; fi ;; esac
out=""; [ -n "$img" ] && rm_absent "$RM_STATE/probe-src" && mkdir "$RM_STATE/probe-src" && id=$(docker create --mount "type=bind,source=$RM_STATE/probe-src,target=/x" --entrypoint true "$img") && rmdir "$RM_STATE/probe-src" && out=$(docker start "$id" 2>&1) || out=${out:-PROBE-NOT-RUN}
case $out in (*"bind source path does not exist"* | *mount*"no such file or directory"*) if [ -e "$RM_STATE/probe-src" ]; then echo "STOP (start): the start failed, but the source came back"; else echo "PROOF OK (start): a restart with a missing source fails, and nothing was recreated"; fi ;; (PROBE-NOT-RUN) rmdir "$RM_STATE/probe-src" 2>/dev/null; echo "STOP (start): the probe did not run before the engine was asked; cleaned up, safe to retry" ;; (*) echo "STOP (start): the start did not fail as expected: $out" ;; esac
[ -z "$id" ] || docker rm "$id" >/dev/null
```

Both legs must print PROOF OK. At start the refusal may come from the daemon ("bind source path
does not exist") or from runc mounting into the container ("error mounting ... no such file or
directory"); either counts only if the directory did not come back, which is the deciding test.
"The probe did not run" is a STOP to look into and retry (nothing was proved either way). Any other
STOP: report the exact output to the owner, and remove what the probe made (`docker rm`, `rmdir`).
If a container id was printed, or the source came back, the engine creates missing sources and
the /data safeguard does not hold on this host.

Health and memory:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
curl -s -H 'Host: beta.example.org' "http://127.0.0.1:$BETA_API_PORT/healthz"   # ok
scripts/beta/smoke-test.sh --local                                              # route, search, reverse, stress tile; all PASS
docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}' | grep routemaker-beta
free -m
```

Every container should sit well under its cap (api about 0.5 GiB at six workers, photon under
0.8 GiB, each router under 0.7 GiB, the standard and weekend routers under 1 GiB). Then measure the two-plans-at-once case once (OWNER-DECISIONS
367.2), and report the api's and photon's peaks against their 2048M and 800M caps:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
for i in 1 2; do curl -s -o /dev/null -w "plan $i: %{http_code} in %{time_total}s\n" -H 'Host: beta.example.org' \
  -H 'Content-Type: application/json' -d '{"points":[[-77.0353,38.8895],[-77.0369,38.9072]],"preset":"default"}' \
  "http://127.0.0.1:$BETA_API_PORT/api/route" & done; wait
docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}' | grep -E 'api|photon'
```
 Photon needs a minute after start before its first search answers. If any container
is near its cap or `docker inspect -f '{{.State.OOMKilled}}' <name>` prints `true`, report it with
the numbers; do not raise a cap on your own.

**Draw the stress tiles, before any tester is invited.** The bundle carries no stress-tile cache:
each cached tile is keyed on the oid of the live segment table, and the restore here created that
table afresh, so home's rows could never match. Until this runs, every map view draws its tiles
live through the api's one draw slot, and a street-level screen takes 20-30 s. It runs inside the
worker's cgroup (one draw at a time, `STRESS_PREDRAW_WORKERS=1`), not as a second api.
`scripts/beta/predraw.sh` runs it with the worker's memory cap raised to 1024M, 256M over its own 768M (our default,
unmeasured; `RM_PREDRAW_WORKER_MEM`) and puts the cap back after: the first pre-draw after the
four-area map was OOM-killed at 512M (exit 137, 2026-12-19), and a rerun at 768M peaked at 273 MiB.
`import-result.sh --beta --swap` and the agent's pre-draw run it too. It runs
longer than a tool call may wait, so start it detached, with its output in a private log, and poll:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
( umask 077; setsid nohup sh -c 'scripts/beta/predraw.sh ; echo "predraw exit $?"' < /dev/null > "${RM_STATE:?set RM_STATE (section 0)}/predraw.log" 2>&1 & )
tail -n 3 "$RM_STATE/predraw.log"   # repeat, a minute or so apart, until a "predraw exit N" line
docker top "$(scripts/beta/beta-compose.sh ps -q worker)" -eo pid,etime,args | grep '[p]redraw_stress_tiles' || echo "no predraw running"   # is it still drawing?
```

When the log ends in `predraw exit N`:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
tail -n 5 "$RM_STATE/predraw.log"   # exit 0, after a "stress tiles: N drawn, ..., in S s" line: done
docker inspect -f '{{.State.OOMKilled}} {{.RestartCount}}' $(scripts/beta/beta-compose.sh ps -q worker)   # false 0
```

Any exit but 0: read `tail -n 30` of the log and the inspect line, and report them. **Never start it
again while the log has no `predraw exit` line and the `docker top` line shows it running**: the
command that started it ending (or being killed) does not stop the draw inside the worker, so a
second one would draw beside it, inside the same cap and against the same postgis. If there is no
`predraw exit` line and `docker top` prints "no predraw running", the draw died without its last
line (the starting process was killed, or the worker restarted): read the log's tail, report it,
and only then start it once more. Expected time: the whole z10-14 box is 11,068
tiles, which took 155 s at home with one draw at a time; here postgis has 1.5 CPUs on a shared host,
so allow 5 to 15 minutes. It has a one-hour budget; if its "stress tiles:" line says it stopped
short with some left, start it once more (it draws only those). Do not invite testers (step 11) until it has
finished. If the worker was OOM-killed, report it with the numbers; do not raise its cap. This is
"the step 8 pre-draw" that the update and rollback paths below repeat.

Undo: `scripts/beta/beta-compose.sh down` (containers and network only; `$RM_DATA` is untouched).

## 9. nginx: add one file, in two stages (adds `$NGINX_SITE`, the htpasswd file, optionally a certificate)

Nothing public is served until stage 2. `render-nginx.sh` only prints or writes the file you name;
it never touches `/etc`.

### 9a. The password file

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
sudo scripts/beta/make-htpasswd.sh <name1> <name2> ...      # one name per tester; refuses to overwrite
```

It writes `/etc/nginx/routemaker-beta.htpasswd` (root, group of the nginx worker user, mode 640)
with SHA-512 crypt hashes (`openssl passwd -6`; nginx checks them with the system's crypt(), which
on Ubuntu verifies `$6$`), and the generated passwords to `~/routemaker-beta-passwords.txt`
(mode 600, yours). It prints only that path, never a password. **Do not `cat` the file and do not
put a password in your report**: tell the owner where the file is; he reads it in his own
terminal, sends each tester theirs with `docs/BETA-TESTER-HANDOUT.md` (plain text: open the link
in a real browser, the browser's own sign-in box, the case-sensitive user name, pasting and
saving the password, what a wrong password looks like, the screen-reader layout, and where to
report), and deletes the file (`shred -u`).

User names must be lowercase (letters, digits, dot, dash, underscore; nginx compares them
case-sensitively). Each password is four dash-separated groups of five lowercase letters and
digits with no look-alikes (no i, l, o, 0 or 1), about 99 bits, so it can be read out by a
screen reader and pasted without confusion. To choose a password yourself skip the script and
use `openssl passwd -6` (it prompts). To add a tester later:
`sudo htpasswd -B /etc/nginx/routemaker-beta.htpasswd <lowercase name>` (bcrypt, also fine for nginx
on Ubuntu), with a password in the same format. Undo: `sudo rm /etc/nginx/routemaker-beta.htpasswd`
(only after the site file is removed).

### 9b. TLS: the option step 1's discovery chose

Use the rule from step 1 (OWNER-DECISIONS 367.1): **B** if an existing certificate covers
`beta.example.org` or `*.example.org`, is more than 14 days from expiry and renews
automatically; **A** otherwise. Say in your report which one, with the `openssl x509` lines that
decided it.

**Option A: certbot issues a certificate for `beta.example.org` only, by webroot.** Install
the stage-1 file, which answers only the ACME challenge on port 80, then run certbot's `--webroot`
authenticator. It writes the challenge into `/var/www/routemaker-acme` and touches no nginx file;
its renewals reuse the same `webroot_path`. Not `--nginx` (it edits and reloads the host's nginx
config at issue and at every renewal), and not the installer form (it would rewrite this site file).

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
rm_absent /var/www/routemaker-acme "$NGINX_SITE" "$NGINX_LINK" && sudo install -d /var/www/routemaker-acme
scripts/beta/render-nginx.sh --stage acme [--no-ipv6] --out "$RM_STATE/routemaker-beta.acme.conf"
rm_absent "$NGINX_SITE" "$NGINX_LINK" && sudo install -m 644 "$RM_STATE/routemaker-beta.acme.conf" "$NGINX_SITE" && { [ "$NGINX_LINK" = "$NGINX_SITE" ] || sudo ln -s "$NGINX_SITE" "$NGINX_LINK"; }
sudo nginx -t && sudo nginx -s reload
sudo certbot certonly --webroot -w /var/www/routemaker-acme -d beta.example.org
sudo ls /etc/letsencrypt/live/beta.example.org/        # fullchain.pem and privkey.pem
```

Certbot's existing renewal timer renews it; the port-80 ACME location stays in the final file for
that. Then continue to 9c with `--cert-fullchain /etc/letsencrypt/live/beta.example.org/fullchain.pem`
and `--cert-key /etc/letsencrypt/live/beta.example.org/privkey.pem`.

**Option B: reuse the certificate step 1 found.** Use its paths as they are, and skip stage 1.
For a certbot certificate, `sudo certbot certificates` gives them: its `Certificate Path` is
`--cert-fullchain` and its `Private Key Path` is `--cert-key`. For a certificate certbot does not
manage, use the `ssl_certificate` and `ssl_certificate_key` paths of the site that already uses it.
Do not run `certbot renew --force` or alter any existing certificate.

Whichever option, if the host's other sites include certbot's `options-ssl-nginx.conf`, add
`--tls-options-include /etc/letsencrypt/options-ssl-nginx.conf` in 9c to match them.

### 9c. The full site

First record the two certificate paths the chosen option gave, so 9c and the step 10 recovery use
exactly the same ones (paths only: the files are never read, printed or copied):
`echo 'export RM_CERT_FULLCHAIN=<fullchain path> RM_CERT_KEY=<private key path>' >> "$RM_STATE/vars.sh"`,
with the two paths filled in. After this and every other line appended to vars.sh, the file must
still pass the placeholder check (`grep -n '<[^>]*>' "$RM_STATE/vars.sh"` prints nothing); the
render lines below refuse to run while it does not.

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
{ ! grep -n '<[^>]*>' "$RM_STATE/vars.sh" || { echo "STOP: fill in the <...> on those vars.sh lines first"; false; }; } && scripts/beta/render-nginx.sh --stage full --api-port "$BETA_API_PORT" \
    --cert-fullchain "$RM_CERT_FULLCHAIN" --cert-key "$RM_CERT_KEY" [--tls-options-include <path>] [--no-ipv6] \
    --out "$RM_STATE/routemaker-beta.full.conf"
# exactly one of the next two lines acts, the one for the TLS_OPTION step 1 chose:
# option A: replace the stage-1 file, only if it is the one this runbook installed in 9b (its link already points at it)
[ "$TLS_OPTION" = A ] && grep -q 'Rendered by scripts/beta/render-nginx.sh (stage acme)' "$NGINX_SITE" && sudo install -m 644 "$RM_STATE/routemaker-beta.full.conf" "$NGINX_SITE"
# option B: stage 1 was skipped, so this is a new file and must not exist yet
[ "$TLS_OPTION" = B ] && rm_absent "$NGINX_SITE" "$NGINX_LINK" && sudo install -m 644 "$RM_STATE/routemaker-beta.full.conf" "$NGINX_SITE" && { [ "$NGINX_LINK" = "$NGINX_SITE" ] || sudo ln -s "$NGINX_SITE" "$NGINX_LINK"; }
sudo nginx -t && sudo nginx -s reload                                   # -t must say "syntax is ok" and "test is successful"
curl -s -m 10 -o /dev/null -w '%{http_code}\n' https://beta.example.org/   # must print 401 at once; 403 or 404: nginx cannot serve the sign-in page (step 10, "If the 401 lines fail"); 000: no answer (TLS, listen or DNS): take the site offline with rollback D and report
```

`--no-ipv6` drops the `listen [::]:80` and `listen [::]:443` lines: give it when step 1 found no
`listen [::]` in the other sites (an IPv6-disabled host makes `nginx -t` fail on them, safely).
The rendered file says at its top which template, stage and git sha it was rendered from.

**Remember the site's shape**, so a later re-render (a release that changes the template) needs no
flags: `render-nginx.sh` reads `RM_CERT_FULLCHAIN` and `RM_CERT_KEY` from `vars.sh` (above) and these
from `.env` (or `vars.sh`), each `1` (the default) or `0`, and a flag on the command line still wins.
Add the lines for the flags given above to `$RM_SRC/.env`:

| Setting | Same as |
| --- | --- |
| `BETA_SITE_PASSWORD=0` | `--no-password` (the open beta, since 2026-10-22) |
| `BETA_NGINX_IPV6=0` | `--no-ipv6` |
| `BETA_NGINX_401_PAGE=0` | `--no-401-page` |
| `BETA_NGINX_TLS_INCLUDE=<path>` | `--tls-options-include <path>` |

Then `scripts/beta/render-nginx.sh --stage full --diff "$NGINX_SITE"` must print no change.

If `nginx -t` complains about `http2 on`, the host's nginx is older than 1.25.1: edit the installed file,
delete the `http2 on;` line and write `listen 443 ssl http2;` and `listen [::]:443 ssl http2;`, then test again.

Prove nothing else changed:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
(umask 077; sudo nginx -T > "$RM_STATE/nginx-after.txt" 2>&1)
(umask 077; sed 's/[[:space:]]*$//' "$RM_STATE/nginx-before.txt" > "$RM_STATE/nginx-before.trim"; sed 's/[[:space:]]*$//' "$RM_STATE/nginx-after.txt" > "$RM_STATE/nginx-after.trim")
diff "$RM_STATE/nginx-before.trim" "$RM_STATE/nginx-after.trim" | grep '^<' | head   # no output: nothing was removed or edited
while read -r s; do printf '%s %s\n' "$s" "$(curl -s -o /dev/null -m 10 -w '%{http_code}' "https://$s/" || echo fail)"; done < "$RM_STATE/sites-before.txt" | diff - "$RM_STATE/sites-before-status.txt" && echo "other sites unchanged"
```

Undo, whenever: `sudo rm "$NGINX_SITE"` (and the `sites-enabled` link if you made one), `sudo nginx -t && sudo nginx -s reload`,
then `sudo rm -f /var/log/nginx/rmbeta-access.log* /var/log/nginx/rmbeta-error.log* /etc/nginx/routemaker-beta.htpasswd`
(the two logs and the password file this step created). The site is then gone and the other sites never noticed.

What the site does, so you can explain it to the owner: only `robots.txt`, `/delete-account`
(Google Play's account-deletion page), `/privacy` (the privacy policy) and the port-80 ACME challenge path are public; everything else, including `/healthz`, `/auth/` and the admin path, asks for
a password. Every response but the favicons and `/icons/` carries `X-Robots-Tag: noindex, nofollow`
(those go without, for the connector's icon: OPERATIONS.md, "The connector's icon"). `/api` has 75-second timeouts
(a plan takes up to 47 seconds). JSON and vector tiles are gzipped. The base map answers only this
site's own pages.

**No site password (the owner's call, 2026-10-22).** The beta has been open since then, so what
this runbook says about the password (step 9's `make-htpasswd.sh`, `/healthz` asking for it, step
10's 401 checks) is for a gated beta only: add
`--no-password` to the stage-full render above (it leaves out the gate's `auth_basic` lines and the
sign-in page; robots.txt and noindex stay), expect 200 instead of 401 from the curl check, and run
the smoke test below with `--open` in place of `--passwords-file ...`. Without `--no-password`, a
re-render (a release that changes the template, say) puts the password back.

## 10. Smoke test through nginx

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/smoke-test.sh --public https://beta.example.org --passwords-file ~/routemaker-beta-passwords.txt
```

(It signs in as the first tester in the file, reading the password itself and passing it to curl on
standard input; no password is in the command line, the output or your transcript.) Every line must
say `PASS`. It checks: robots.txt is public and disallows everything but the home page and the icons; `/` and `/healthz` return 401
without credentials and a wrong password is refused; the 401 still asks for a password
(`WWW-Authenticate: Basic`) and its page says how to get in; noindex and the content security policy are
present; http redirects to https; the front end loads; a preset link redirects; the base map answers
this site's byte-range request with 206 and is refused to a foreign origin; an unlisted base-map path
is a 404; Django's static files are served; a route, a place search, a reverse lookup and a stress
tile all answer.

**If the 401 lines fail with 403 or 404** (here or in 9c's curl), nginx cannot serve the sign-in page
(`$RM_SRC/deploy/beta/401.html`), and nobody gets the browser's sign-in box. Re-render without the
page, install it over the file this runbook put there, reload, rerun this step, and report it to the
owner (do not edit the installed file by hand):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
{ ! grep -n '<[^>]*>' "$RM_STATE/vars.sh" || { echo "STOP: fill in the <...> on those vars.sh lines first"; false; }; } && scripts/beta/render-nginx.sh --stage full --api-port "$BETA_API_PORT" --no-401-page \
    --cert-fullchain "$RM_CERT_FULLCHAIN" --cert-key "$RM_CERT_KEY" [--tls-options-include <path>] [--no-ipv6] \
    --out "$RM_STATE/routemaker-beta.full-no401.conf"
grep -q 'Rendered by scripts/beta/render-nginx.sh (stage full)' "$NGINX_SITE" && sudo install -m 644 "$RM_STATE/routemaker-beta.full-no401.conf" "$NGINX_SITE"
sudo nginx -t && sudo nginx -s reload
```

Use the same options as in 9c, plus `--no-401-page`. Cancel then shows nginx's own plain
"401 Authorization Required" page; the sign-in box itself is unchanged. The flag also leaves out
the "Back soon" page (`deploy/beta/502.html`, read from the same directory), so a 502 shows nginx's
own page again. The same goes for a 403 or 404 where a 502 was expected (nginx cannot read
`deploy/beta/502.html`): the same re-render is the recovery. Rerun the smoke test with
`--no-401-page` too: it then skips (and says so) the one line about the sign-in page's text, and
every other line must PASS.

Then check by eye, once, in a browser the owner can use: the page loads behind the password prompt,
the map draws, a two-point route appears, and a small **Beta** chip is in the map's bottom-left
corner (beside the planner on a computer, above the sheet on a phone); pressing it opens the beta
note over the map, with its Discord link and the small-print sign-up link (it appears only in the front end built with `VITE_BETA=1`, which
`ship-data.sh --build-frontend` does). And one screen-reader pass (VoiceOver or NVDA): the password
prompt is read and can be filled; the "Beta notice" button is reached by Tab after the map's
controls and says collapsed or expanded; opened, the "Beta notice" region is read next, and Escape
closes it with the focus on the button.

## 11. Report back to the owner

Say: the sha running, that all checks passed (or exactly which did not), `docker stats` numbers against the
caps (including the two-plans-at-once measurement), the other-sites comparison, which TLS option step 1's
rule chose and why, **where** the testers' passwords are (`~/routemaker-beta-passwords.txt`; never the
passwords themselves), and the `df -h /data` figure. Remind the owner to send each tester
`docs/BETA-TESTER-HANDOUT.md` with their user name and password, as text they can copy, and only
once the stress-tile pre-draw (step 8) has finished.

---

## Rollback and uninstall

Smallest undo first. None of these touch the other sites.

**A. Go back to the previous routing graphs** (after a data update that turned out wrong):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
for g in standard no-trail ebike weekend; do
  sudo ln -sfn "$(readlink "$RM_DATA/tiles/$g/previous")" "$RM_DATA/tiles/$g/current.new" && sudo mv -T "$RM_DATA/tiles/$g/current.new" "$RM_DATA/tiles/$g/current"
done
scripts/beta/beta-compose.sh restart valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend
scripts/beta/beta-compose.sh exec -T api ./manage.py sync_upstreams   # the settings rows follow the links (a release with the command)
```

The trail routers (`valhalla-offroad`, `valhalla-mtb`) are left out of every rollback: the release rolled back to may
cap them at 768M, over the budget. If they run, stop them with `scripts/beta/beta-compose.sh stop valhalla-offroad
valhalla-mtb` when rolling back to a release before v0.10.1, and start them again on the next release.

If that update also carried a db part (`db --update-data`), do **B** as well, with the
`pre-update-<time>.dump` it wrote: the graphs and the `live` schema are one build, and the old graphs
against the new `live` mix segment attributes from one build with edges from another. A Photon index
that the update's `files` replaced has no `previous`: rollback A does not bring it back.

**B by rename. Go back to the previous map tables while serving** (after a `db --update-data` from v0.18.0 on,
which keeps the replaced tables as `live_old`): one short transaction puts them back, with the api and worker
running. It changes only the map tables, and the rated junctions if that update switched them
(`--junction-ratings`): `override` and the approved junction ratings stay home's new ones (the full
B below puts those back too). Refused with "other columns or indexes", nothing has changed: leave out the `-c`
naming `junction_old` to put back the map alone. Do it with rollback A, then restart the routers one at a time as in "New data only"
step 4:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/beta-compose.sh exec -T postgis psql -U routemaker -d routemaker -1 -v ON_ERROR_STOP=1 -c "SET LOCAL lock_timeout = '10s'" -c "DO \$\$ BEGIN IF obj_description(to_regnamespace('junction_old'), 'pg_namespace') = 'with the map' THEN PERFORM junction_old.trade(); END IF; END \$\$" -c "DO \$\$ DECLARE t text; BEGIN FOR t IN SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname = 'live' ORDER BY tablename <> 'segment', tablename LOOP EXECUTE 'LOCK TABLE ' || t || ' IN ACCESS EXCLUSIVE MODE'; END LOOP; END \$\$" -c "DROP SCHEMA IF EXISTS live_bad CASCADE" -c "ALTER SCHEMA live RENAME TO live_bad" -c "ALTER SCHEMA live_old RENAME TO live" -c "TRUNCATE public.stress_tile_cache"
```

It locks every live table first (segment first, as the update does), so no request reads old and new
together; it leaves any staged `live_next` alone. Then the stress-tile pre-draw as in "New data only"
step 3. The rejected tables stay as `live_bad`; once the beta works, drop them:
`scripts/beta/beta-compose.sh exec -T postgis psql -U routemaker -d routemaker -c "DROP SCHEMA live_bad CASCADE"`.

**B. Go back to the previous database:** restore the safety dump the last data update wrote
(`pre-update-<time>.dump` from `db --update-data`, or `pre-restore-<time>.dump` from `--replace-db`).
`restore-dump` takes a `pre-rollback` snapshot of what is there first, restores the dump into a
**fresh** database in one transaction (a failure discards it and leaves the current database
untouched), and swaps it in by rename. These dumps leave out the tables the nightly backup leaves
out, so after a restore everyone is signed out and riders connect Garmin or Wahoo again. The database as it was stays beside it as
`routemaker_before_<time>` (`<time>` is UTC, `yyyymmddHHMMSS`). It is a whole copy but for the very long trips, emptied in it, sign-ins and
Garmin and Wahoo connections included, so the release agent drops it once it is 6½ days old (see
"Disk" under continuous deployment); once the beta works, drop it sooner
(`scripts/beta/beta-compose.sh exec -T postgis dropdb -U routemaker routemaker_before_<time>`). It needs
free space on `/data` for a second copy of the database (about 1.5 GB before v0.18.0; from v0.18.0 on the
database also holds `live_old`, about as much again as the live tables):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/beta-compose.sh stop api worker
ls -l "$RM_DATA"/backups/pre-*.dump
sudo scripts/beta/receive-data.sh --env-file .env restore-dump "$RM_DATA/backups/pre-update-<time>.dump"
scripts/beta/beta-compose.sh up -d api worker
( umask 077; setsid nohup sh -c 'scripts/beta/predraw.sh ; echo "predraw exit $?"' < /dev/null > "${RM_STATE:?set RM_STATE (section 0)}/predraw.log" 2>&1 & )
tail -n 3 "$RM_STATE/predraw.log"   # the step 8 pre-draw: poll for "predraw exit N" as step 8 says
```

**C. Go back to the previous release:** the previous api image is still on the host under its own tag. Retagging
alone is not enough when the new release migrated the database forward: the old code would run against a
newer schema. So rollback C also puts back the `pre-release` snapshot taken just before the update
("Shipping an update later", new release, step 2), and the old front end's `index.html` saved in the
same step (the hashed assets it names are never deleted, so `index.html` alone brings back the old app):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/router-limit.sh undo                 # only when going back before v0.56.0, which does not know the routers' shared limit ("nothing to undo" without one; asks for sudo)
scripts/beta/beta-compose.sh stop api worker
scripts/beta/beta-compose.sh rm -f -s memcached   # only when going back before v0.13.0, whose compose files first have it
git checkout --detach <previous sha>
sed -i 's/^TAG=.*/TAG=<previous 12-character sha>/' .env          # the one edit to .env a release change needs
"${RM_PY:-python3}" scripts/check_beta_compose.py --env-file .env    # the gate, after every .env edit: "beta compose: ok"
sudo scripts/beta/receive-data.sh --env-file .env restore-dump "$RM_DATA/backups/pre-release-<time>.dump"
sudo cp -p "$RM_DATA/backups/index.html.pre-release-<time>" "$RM_DATA/frontend/index.html.new" && sudo mv -T "$RM_DATA/frontend/index.html.new" "$RM_DATA/frontend/index.html"
scripts/beta/beta-compose.sh up -d api worker                     # recreates them on the old image; migrate finds nothing to do
scripts/beta/beta-compose.sh up -d photon valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend   # recreates only those whose image or command the release changed
# needed if the release changed valhalla/*.json or lua/: the routers read them only at start. Every router that runs,
# the trail ones (valhalla-offroad valhalla-mtb valhalla-paved valhalla-paved-weekend) included; the [ -n ] guard keeps an empty list from restarting the stack
routers=$(scripts/beta/beta-compose.sh --profile offroad ps --services --status running </dev/null | grep '^valhalla-')
[ -n "$routers" ] && scripts/beta/beta-compose.sh --profile offroad restart $routers </dev/null
( umask 077; setsid nohup sh -c 'scripts/beta/predraw.sh ; echo "predraw exit $?"' < /dev/null > "${RM_STATE:?set RM_STATE (section 0)}/predraw.log" 2>&1 & )
tail -n 3 "$RM_STATE/predraw.log"   # the step 8 pre-draw: poll for "predraw exit N" as step 8 says
```

If the release changed `deploy/beta` (its step 9), also put the old nginx site back (owner steps): render it from
this checkout, now at the previous sha, with the same command as step 9c of the install, `sudo install -m 644` it
over `$NGINX_SITE`, then `sudo nginx -t && sudo nginx -s reload`.

If the release also shipped new graphs (its step 7 ran `files`), do **A** as well, before the
`up -d api worker` line: the restored `live` is the old build's, and `current` would still point at the
new graphs. A Photon index replaced in that step is not rolled back.

Because the dump goes into a fresh database, tables the newer release added do not survive into
the restored one (a restore over the current database could not drop them). Anything the beta's users saved after the update is lost by this (the `pre-rollback` snapshot `restore-dump`
takes first still has it). (If the old image was removed, `scripts/beta/beta-compose.sh build api` rebuilds it
from that checkout.)

**D. Take the beta offline, keep everything:** `sudo rm "$NGINX_SITE"` (and its link), `sudo nginx -t && sudo nginx -s reload`.
The containers can keep running, bound to `127.0.0.1`, or stop with `scripts/beta/beta-compose.sh down`.

**E. Uninstall completely**, in this order, with the owner's agreement for the destructive lines:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
sudo rm -f "$NGINX_SITE"; sudo rm -f /etc/nginx/sites-enabled/routemaker-beta.conf     # whichever exist
sudo nginx -t && sudo nginx -s reload
sudo rm -f /etc/nginx/routemaker-beta.htpasswd
sudo rm -f /var/log/nginx/rmbeta-access.log* /var/log/nginx/rmbeta-error.log*   # the beta's own nginx logs, rotated copies too
scripts/beta/beta-compose.sh down
docker image rm ghcr.io/macrophage87/routemaker-api:<TAG>
# destructive, owner's say-so: the data and the checkout
sudo rm -rf /data/routemaker /data/routemaker-incoming /data/routemaker-src /var/www/routemaker-acme "$HOME/routemaker-beta-state"
# only if Option A created it and nothing else uses it:
sudo certbot delete --cert-name beta.example.org
```

## Shipping an update later

The tooling is the same each time. Ask the owner which kind it is.

If continuous deployment is installed (next section), pause it first so no pass starts while you
work, and let a pass that is already running end: `"$RM_STATE/cd/bin/auto-release.sh" pause --wait "shipping by hand"`
(plain `pause` does not stop a running pass; it says if one is running). Then check
`... status` before touching anything. If it (or `pause`) shows `IN PROGRESS`, a stopped pass left a
deploy half done: the api and worker may be stopped and the checkout part-way to the new tag, and a
paused agent does not roll it back. `pause` says whether it is safe to work by hand, and its
verdict decides. If it says it is not yet safe, do not ship. Either let one pass roll the deploy
back, with the three commands back to back so the timer cannot start another pass in between
(`... resume; ... run; ... pause --wait "shipping by hand"`), then check `... status` again; or put
it right by hand and record what is running with `... mark-deployed --force vX.Y.Z`. Otherwise a later
pass would roll your work back (with a database restore from its snapshot if it had migrated).
When you are done, tell it what is running (`... mark-deployed vX.Y.Z` for a release, nothing for
data only), then `... resume`. `mark-deployed` also reads the report link from `$RM_DATA/frontend/beta-build.txt`,
so if that ship used another `--report-url`, the agent's next front-end build keeps it (check with
`... status`, or set it with `... set-report-url URL|none`).

**Once, on the first update to v0.7.0** (owner and server steps, in this order):

1. Add `RM_BETA_HOST=<the beta's name>` to `$RM_SRC/.env`. The name is no longer in the
   repository: without the line `render-nginx.sh`, `smoke-test.sh --local` and the deploy agent stop
   with a message naming `RM_BETA_HOST`.
2. The release changes compose `image:` lines (each third-party image now carries its digest) and
   the nginx template, so the deploy gate stops it: ship it by hand as below, then re-render nginx
   (step 9 of "A new release sha" below), which adds the error-log rule for the newer place-bearing api paths.
3. Sign everyone out once, after the api is up (backups no longer carry Django's session
   table; sessions written before were in the old dumps):
   `scripts/beta/beta-compose.sh exec -T api ./manage.py shell -c "from django.contrib.sessions.models import Session; Session.objects.all().delete()"`.
4. Tighten what is already on disk (new files get these modes by themselves):
   `chmod 700 "$RM_DATA/backups"` and `chmod 600 "$RM_DATA"/backups/*` (with sudo where root owns them).
5. The v0.7.0 data bundle was built on the cloud box at commit `4f34f76d`, not the release's, so its
   data update takes `--allow-sha-mismatch`:
   `scripts/cloud/import-result.sh --beta --allow-sha-mismatch [--swap] "$RUN_URL"`, which passes it to
   `receive-data.sh` (run by hand, `receive-data.sh --bundle "$RM_INCOMING" --env-file .env
   --allow-sha-mismatch verify`, and the same for `files` and `db`). At home, that run's
   `import-result.sh` takes the same flag (OPERATIONS.md, "Rebuilding on the cloud box").

**New data only** (a fresh build of the tiles, database or Photon index, same release):

A rebuild run on the cloud box with `--beta-bundle` brings the tiles and database by S3
instead of step 1: `scripts/cloud/import-result.sh --beta "$RUN_URL"`, then `--beta --swap`,
which exports the re-rate drafts, then runs steps 2 to 5 below except `smoke-test.sh --public`,
which you run once the pre-draw has finished. A map with a new area turns that area on
(OPERATIONS.md, "The beta server from the same run"). `--swap` needs the
owner's go for the run (`import-result.sh --approve-beta "$RUN_URL"` at home, after review, or
`--go CODE --accept-later-overrides` with the change report's approval code), and refuses a map older than the one served unless given `--allow-older-map` (OPERATIONS.md,
"Box straight to beta"). Pause
continuous deployment first, as above, and resume it after. `$RM_INCOMING` holds one bundle at a
time, home's or a cloud run's: the download replaces the one there, deleting files the run's
`beta/` does not hold and downloading again any whose time differs (`aws s3 sync --delete
--exact-timestamps`; a kept stale `db/row-counts.tsv` failed verify on 2026-12-19). So install a
bundle sent from home before downloading a cloud run, or send it again after. It refuses a folder
that holds files but no bundle (no `MANIFEST.txt`, `SHA256SUMS`, `.cloud-run`, `.rsync-partial/` or
its own mark `.routemaker-incoming`).

0. On the beta, first: export the re-rate agent's applied drafts (`rerate_drafts --export`), check the file in
   and load it at home before the rebuild (OPERATIONS.md, "The re-rate agent on the worker"). `db --update-data`
   warns when some are not exported.
1. At home: `ship-data.sh ...` as before; `--without` leaves out parts that did not change
   (`--without photon --without basemap --without elevation` for a new tile build and database). It sends only
   what differs, because rsync compares.
2. Server: `receive-data.sh --bundle "$RM_INCOMING" --env-file .env verify`. If the bundle has a db part,
   **stage it now, while the beta serves** (the owner, 2026-11-02: no downtime for a map swap). This restores the
   bundle's `live` schema beside the served one as `live_next` (through a scratch database that is dropped
   afterwards), checks its row counts, and renames nothing; it needs no sudo, and room on `$RM_DATA` for about
   two more copies of the live tables, then for the new ratings beside the old (it says if there is not). It is the
   slow part, a few minutes per GB:

   ```sh
   . "$HOME/routemaker-beta-state/vars.sh"
   cd "$RM_SRC"
   scripts/beta/receive-data.sh --bundle "$RM_INCOMING" --env-file .env db --update-data --stage-only
   ```

   Then `sudo scripts/beta/receive-data.sh --bundle "$RM_INCOMING" --env-file .env files`.
   `files` adds the new build beside the old and swaps `current` (the old stays as `previous`, which is rollback A).
   If the bundle carries the Photon index, `files` stops photon, replaces the index and starts it again.
   An index for a larger area may need more memory than photon now has ("Operating notes", "Photon's memory margin").
3. If the bundle has a db part, use the **update path**, never `--replace-db`, straight after `files`. The api and
   worker keep running: it reuses `live_next` (or stages it first, if step 2's staging was skipped), takes a
   `pre-update` safety dump, then in **one short transaction** renames `live` to `live_old` and `live_next` to
   `live` (the rename the home rebuild's swap makes) and replaces the `override` data (and empties the beta's
   stress-tile cache, which the new `live` table makes stale). **Requests for the
   map's tables queue until the new ratings are loaded**, since that is in the same transaction: perhaps 45 s for the
   full map's 5 GB (scaled from 239 MB in 2.2 s on another machine), and longer if the beta's disk is slower; never
   timed on the beta. It was so before the ratings were packed too. A reader that holds a table longer costs the rename an attempt (five, each waiting 3 s for a busy
   table, 2 to 8 s apart: requests queue for about 15 s in all, spread over 35 s, and longer only where several
   tables are held at once), and if all five fail nothing has changed and `live_next` is kept for
   another try. The ratings' SQL is kept packed beside the bundle (`$RM_INCOMING/.swap.sql.gz`, removed at the end),
   so each attempt reads it again and nothing large goes to `/tmp`, which is memory on the beta; if it cannot be read to its end,
   the whole swap rolls back. Do not run it while the nightly backup runs (07:00 UTC, 2 AM ET in winter, 3 AM in summer, for a few
   minutes): its `pg_dump` holds the tables for minutes and every attempt fails. It leaves
   the beta's own accounts, sessions and audit log alone (`--replace-db` would delete them; it refuses while any
   exist). **It resets `override` to home's**: an override added or edited on the beta is lost (it is in the
   `pre-update` safety dump). Make override changes at home, or ask the owner before updating if any were made on
   the beta. The junction overrides (`junction_override`, approved junction suggestions) and the Avoid
   junctions (`avoid_junction`) are reset to home's the same way, and the beta's own half-step edit history
   (`stress_edit`, which points at the overrides it replaces) is emptied. The beta's own rider suggestions, road
   and junction, are kept; an approved one loses only its link to the edit, rating or Avoid junction it made.
   The replaced tables stay as `live_old` until the next update (the nightly backup leaves them out, and a staged
   `live_next` and a rolled-back `live_bad` too), which is
   what rollback B "by rename" puts back.

   ```sh
   . "$HOME/routemaker-beta-state/vars.sh"
   cd "$RM_SRC"
   sudo scripts/beta/receive-data.sh --bundle "$RM_INCOMING" --env-file .env db --update-data
   ( umask 077; setsid nohup sh -c 'scripts/beta/predraw.sh ; echo "predraw exit $?"' < /dev/null > "${RM_STATE:?set RM_STATE (section 0)}/predraw.log" 2>&1 & )
   tail -n 3 "$RM_STATE/predraw.log"   # the step 8 pre-draw: poll for "predraw exit N" as step 8 says
   ```

   **The rated junctions** (`core_junctionrater`, all-way stops and rated facts, about 3.8 million nodes) are in the
   bundle's dump but stay as the beta has them unless the owner asks, map by map: they change riders' routes. Both
   ways below need about **7.5 GB free** on `$RM_DATA` while they stage (with a map, on top of its own room) and keep
   up to about **2.5 GB** (`junction_old`, the replaced ones) until the next update. Both refuse, with nothing changed,
   ratings older than the beta's or with other columns or indexes, and leave a load the beta already serves as it is.
   After either: `mark_all_way_stops --again`, as in step 4. Never run `load_junction_raters` on the beta: it needs
   more memory than the worker has.

   *With a map:* `--junction-ratings` on `ship-held --map` (or on `import-result.sh --beta --swap`, or on both
   `db --update-data` lines here). They switch in the map's own transaction, and `rollback-map` takes them back with
   the map. If a release has since changed those tables, `rollback-map` stops before it moves anything;
   `rollback-map --keep-ratings` puts back the map alone.

   *Ratings alone,* for a beta already on the bundle's map (no sudo, nothing to restart). The map is checked by its
   tables' **row counts only**, so use the served map's own bundle:

   ```sh
   . "$HOME/routemaker-beta-state/vars.sh"
   cd "$RM_SRC"
   scripts/beta/receive-data.sh --bundle "$RM_INCOMING" --env-file .env db --junction-ratings-only
   scripts/beta/receive-data.sh --env-file .env trade-junction-ratings   # the old ones back; again for the new
   ```

   `rollback-map` leaves ratings loaded alone where they are: to go back to the old map with its old ratings, run
   `trade-junction-ratings` too.

   **The first ship of v0.48.0, in this order.** The agent installed before it runs that ship, and does not know
   `--junction-ratings`:

   1. The code and the map, without the ratings. Add `--accept` or `--allow-sha-mismatch` only if the dry run or
      the run asks for it:

      ```sh
      . "$HOME/routemaker-beta-state/vars.sh"
      "$RM_STATE/cd/bin/auto-release.sh" ship-held v0.48.0 --map "$RUN_URL" --dry-run
      "$RM_STATE/cd/bin/auto-release.sh" ship-held v0.48.0 --map "$RUN_URL"
      ```

      If the map fails, this old agent always names `rollback-map`. Run it only if the output has the line
      `receive-data: the swap is committed`; otherwise it would go one map too far back, and the way on is to run
      the swap again.
   2. Once `status` says v0.48.0 is deployed, the new agent (later releases do this by themselves):
      `"$RM_SRC/scripts/beta/auto-release.sh" install`
   3. The ratings, if wanted: *Ratings alone* above, with `--allow-sha-mismatch` before `db` if step 1 needed it, then
      `mark_all_way_stops --again`.

   The pre-draw is not optional: until it finishes, every map view draws its tiles live (step 8,
   "Draw the stress tiles"). Run it before telling the testers the update is in.
4. Restart the routers **one at a time** (a router keeps the old archive mapped until restarted; one at a time, only
   one ride type is briefly unanswered, and the api plans it on the standard graph meanwhile, except while the
   standard router itself restarts, when Default rides fail for those few seconds):
   `for r in valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend; do scripts/beta/beta-compose.sh restart "$r"; t=$SECONDS; until scripts/beta/beta-compose.sh exec -T api python3 -c "import urllib.request; urllib.request.urlopen('http://$r:8002/status', timeout=3)" </dev/null >/dev/null 2>&1 || [ $((SECONDS - t)) -ge 180 ]; do sleep 3; done; done`
   (each restarts once the one before answers, or after three minutes)
   (`restart-routers.sh`, where its timer is installed, does the same by itself once the links have been still
   for five minutes), then the trail routers on their new tiles, from v0.10.1 on
   (receive-data.sh prints the line): `scripts/beta/beta-compose.sh up -d --force-recreate valhalla-offroad valhalla-mtb valhalla-paved valhalla-paved-weekend`,
   then the settings rows from the new links: `scripts/beta/beta-compose.sh exec -T api ./manage.py sync_upstreams`,
   then the all-way stops from the new routers (docs/OPERATIONS.md, "All-way stops"):
   `scripts/beta/beta-compose.sh exec -T api ./manage.py mark_all_way_stops --again`.
5. `scripts/beta/smoke-test.sh --local --trails`, then `--public`.

**A new release sha** (code changes). The order matters: the database is snapshotted **before**
anything can run `migrate` (rollback C restores that snapshot), and the app starts once, at the end.

1. Owner gives the new sha and a new bundle if the data changed.
2. Stop the app and snapshot the database, still on the old release:

   ```sh
   . "$HOME/routemaker-beta-state/vars.sh"
   cd "$RM_SRC"
   scripts/beta/beta-compose.sh stop api worker
   sudo scripts/beta/receive-data.sh --env-file .env snapshot-db --label release   # prints $RM_DATA/backups/pre-release-<time>.dump
   sudo cp -p "$RM_DATA/frontend/index.html" "$RM_DATA/backups/index.html.pre-release-<the same time>"   # rollback C puts it back
   ```
3. `git fetch && git checkout --detach <new sha>`. `scripts/beta/make-env.sh` will not overwrite `.env`; set the
   image tag by hand: `sed -i "s/^TAG=.*/TAG=$(git rev-parse --short=12 HEAD)/" .env`.
4. `"${RM_PY:-python3}" scripts/check_beta_compose.py --env-file .env` (a release may change the compose file; the
   checker is the gate).
5. `scripts/beta/beta-compose.sh build api` (or load the image built at home, step 6).
6. Migrate, in the small migrate container (the api stays stopped):
   `scripts/beta/beta-compose.sh run --rm --no-deps migrate ./manage.py migrate --noinput`.
7. If the data changed: the "New data only" steps 2 and 3 (`verify`, the staging, `files`, `db --update-data`;
   the update works the same with the app stopped); the app is started once, in the next step.
8. `scripts/beta/beta-compose.sh up -d api worker` (recreates them on the new image; `migrate` finds nothing to do),
   then the migrations check and `collectstatic` from step 8 (`exec -T api ...`), the stress-tile pre-draw from
   step 8 if step 7 ran `db --update-data` (or the release changed what the tiles draw), and the smoke tests. Routers and
   Photon restart only if their image or command changed in the release (`beta-compose.sh up -d <name>` recreates
   exactly the ones that did). Every router that runs (the four, and each trail router, `valhalla-offroad
   valhalla-mtb valhalla-paved valhalla-paved-weekend`, whose tiles are on the host) also needs a restart if `valhalla/*.json` or `lua/`
   changed, because they read those files only at start and `up -d` sees nothing to recreate:
   `routers=$(scripts/beta/beta-compose.sh --profile offroad ps --services --status running </dev/null | grep '^valhalla-')`
   then `[ -n "$routers" ] && scripts/beta/beta-compose.sh --profile offroad restart $routers </dev/null`
   (the same lines as rollback A and DEPLOYMENT.md, "A release that changes `valhalla/*.json`": `--profile offroad`
   so the trail routers are listed, `--status running` so a stopped one is not started, and the `[ -n ]` guard
   because a bare `restart` would restart the whole stack).
   Check with `git diff --stat <old sha>..<new sha> -- valhalla lua`.
   **v0.15.0 only:** postgis's command (its log settings) and memcached's network change, so recreate those two
   first, `scripts/beta/beta-compose.sh up -d postgis memcached`, wait until `beta-compose.sh ps` shows postgis
   healthy and memcached up (the Postgres restart takes the api's database away for a few seconds), and only then
   run this step's `up -d api worker`.
   **v0.45.0 only:** postgis gains `init: true`, so recreate it the same way first (`up -d postgis`, wait for
   healthy): a few seconds without the database.
9. **Only if `git diff --stat <old sha>..<new sha> -- deploy/beta` lists the nginx template** (owner steps, because
   they use sudo): re-render it into `$RM_STATE`, see the change against the installed file, install it over the site
   file, then `sudo nginx -t && sudo nginx -s reload`, and run the `curl` check from step 9c:
   `scripts/beta/render-nginx.sh --stage full --diff "$NGINX_SITE"`, then
   `RENDER_NGINX_FORCE=1 scripts/beta/render-nginx.sh --stage full --out "$RM_STATE/routemaker-beta.full.conf" && sudo install -m 644 "$RM_STATE/routemaker-beta.full.conf" "$NGINX_SITE"`.
   The site's shape comes from the settings the install recorded ("Remember the site's shape" in step 9c:
   the certificate paths from `vars.sh`, `BETA_SITE_PASSWORD=0` and the rest from `.env`), so no flag has to
   be retyped; the beta has been open since 2026-10-22, so the check expects 200. Until those settings are
   recorded, the render needs the install's flags, and one without `--no-password` puts the password back. Without this the beta keeps
   the old log settings, and any other template change, until it is next installed.
   A template change must pass `nginx -t` in CI before it is tagged: `tests/test_beta_nginx_conf.py` renders
   the runbook's variants and has a pinned nginx test them (v0.12.3's robots.txt line failed on the beta).
10. The front end comes in the bundle (`frontend/`), so `files` installs it; the new `index.html` goes in last.

**Front end only:** ship with `ship-data.sh --live-dir "$RM_LIVE_DIR" --build-frontend [--report-url <the same as before>]
--without tiles --without elevation --without basemap --without photon --without db "$RM_SSH_HOST" /data/routemaker-incoming`,
then save the old `index.html` and run `sudo ... files`. `files` replaces `frontend/index.html` without keeping the old one, so
save it first, as the full release path does:

```
sudo cp -p "$RM_DATA/frontend/index.html" "$RM_DATA/backups/index.html.pre-frontend-<time>"   # then: sudo ... files
```

Nothing restarts; `index.html` is read per request. **Undo** (the old hashed assets are still on disk, so this brings the old
app back): `sudo cp -p "$RM_DATA/backups/index.html.pre-frontend-<time>" "$RM_DATA/frontend/index.html.new" && sudo mv -T "$RM_DATA/frontend/index.html.new" "$RM_DATA/frontend/index.html"`.

Once the front end has the installable app's service worker (`sw.js`), save it beside `index.html` the same way
(`sudo cp -p "$RM_DATA/frontend/sw.js" "$RM_DATA/backups/sw.js.pre-frontend-<time>"`) and put it back with the same
`cp` and `mv -T` in an undo, so the worker and the page stay the same build (OPERATIONS.md, "The app's service worker:
updates, rollback and the kill switch", which also has the kill switch). **An undo to a build from before the worker**
has no saved `sw.js`, and neither this undo nor the agent's own restore removes the new one: after it, copy the kill
switch over it (`sudo cp -p "$RM_DATA/frontend/sw-kill.js" "$RM_DATA/frontend/.sw.js.new" && sudo mv -T "$RM_DATA/frontend/.sw.js.new" "$RM_DATA/frontend/sw.js"`),
which also reloads any page mid-ride (OPERATIONS.md, same section). The installable app's edge changes, in this
template and the Caddyfile, are OPERATIONS.md, "The installable app at the edge".

## Continuous deployment

OWNER-DECISIONS 431: the beta server checks GitHub for a new release tag itself and ships it with
"A new release sha" above, without sudo. Nothing is pushed into the server, and no SSH key, token or
server detail goes into GitHub or the repository: the agent reads the public repository, and the
server's user, paths and `RM_SSH_HOST` stay in `vars.sh` here. The local live stack at home is not
part of it.

**How a release flows.** The change is reviewed and merged to `main`; CI's `test` and `a11y` checks go
green on that commit; the owner says go; the release pull request is merged into `main`, and the Release workflow
makes the **annotated** tag on that commit (a lightweight one, as GitHub's release page makes, is
taken too when the commit's subject is "Release vX.Y.Z", the release procedure's last commit). Before the tag, at home, on that commit (a tag goes
live within about 10 minutes, and nothing after it checks what a screen reader hears):

- CI's `a11y` job runs the browser accessibility check (`scripts/a11y/run.sh`, in five shards;
  docs/DEVELOPMENT.md) on every push, and the agent deploys a tag only once it is green beside `test`. Run it at home
  as well when a release changes what a screen reader hears, to see the failures before the tag.
- If the release changes anything `docs/BETA-TESTER-HANDOUT.md` describes (the skip link, the
  landmarks, the headings, the beta notice and its Beta chip), update the handout in
  the same release and send it to the testers again once the release is deployed.
- The release that brings this agent (wip/beta-cd) also adds a paragraph about updates to the
  handout's section 4 (what testers hear during a deploy, and how long to wait): resend the
  handout to the testers once it is deployed, adding the update hours if `RM_CD_WINDOW` is set
  (the sender's notes at its top say how).

- The tagged commit carries the release's version in `pyproject.toml` (`version`),
  `src/routemaker/__init__.py` (`__version__`) and `frontend/package.json` (`version`, and the
  two `version`s at the top of `frontend/package-lock.json`): bump all of them in the release's
  last commit (tests/test_deploy_docs.py checks that they agree). The front end's is the one
  riders see, by Plan's heading, in the tab's title and in the map's Help panel.

```sh
# at home, only if the Release workflow cannot run (the server then builds the images itself), on the owner's go:
git tag -a v0.2.0 -m "RouteMaker 0.2.0" <the main commit>
git push origin v0.2.0
# about 15 minutes later, what the server made of it (deployed, waiting, held or failed):
ssh "$RM_SSH_HOST" '"$HOME/routemaker-beta-state/cd/bin/auto-release.sh" status'
```

Within about 10 minutes a pass on the server sees it and either deploys it or stops and says why.
A tag is never moved or reused: a fix is the next patch number. The agent's script is
`scripts/beta/auto-release.sh`; its decisions are in `scripts/beta/cd_logic.py` (tested in
`tests/test_beta_cd.py`).

### What one pass does

1. Nothing at all if the agent is paused, BROKEN (a rollback failed earlier), another pass is
   still running after 3 minutes' wait (`flock`), or a setting makes no sense (`RM_CD_WINDOW` not `HH-HH`, or with the
   same hour twice: an `error` in `status`). If a pass was stopped mid-deploy (it left
   `$RM_STATE/cd/in-progress`, step 7), this pass first rolls that deploy back, if it had touched
   the stack (if not, it drops the record and goes on); while paused, not even that. A pass that would
   deploy also waits while a stress-tile pre-draw runs, outside the deploy window if one is set,
   with less than 1 GiB free for the snapshot, or with less than `RM_CD_DOCKER_FREE_GIB` (3 GiB)
   free on Docker's root.
2. Checks that the checkout is clean, at the deployed tag's commit, with that commit's `TAG` in
   `.env`. Anything else ("drift") means someone shipped or edited by hand: it stops until
   `mark-deployed` says what is running. The checkout's `origin` must be
   `https://github.com/<RM_CD_GITHUB_REPO>` (`.git` or not), the repository whose CI it reads.
3. `git fetch --tags`, then the highest strict `vX.Y.Z` tag (no `-rc`, no leading zeros) newer than
   the deployed one. Only the highest: if it cannot go, the agent waits for the owner rather than
   deploying an older one.
4. The tag must be annotated (`git tag -a`), or a lightweight one on a commit whose subject is
   "Release vX.Y.Z" for that tag; its commit on `origin/main` and descended from the deployed
   release; and GitHub's `test` and `a11y` check runs (by GitHub Actions, the newest run of each)
   green: either one red holds the tag, either one unfinished waits. They are read on exactly that
   commit or, when neither has run there at all (a queued or red run of its own decides), on the head of the one pull request merged as it (GitHub's
   `commits/<sha>/pulls`, fetched as `refs/pull/<n>/head`), if that head has the identical tree:
   CI runs once per release, on the pull request into main, not again on the merge's
   commit. Another tree, two pull requests that disagree or a GitHub error waits. The check is an unauthenticated read of the public API, a few calls an hour at
   most; a rate limit or a network failure is tried again next pass. Signed tags: the repository has
   none today; setting `RM_CD_REQUIRE_SIGNED_TAGS=1` makes `git verify-tag` a requirement too (the
   server then needs the signer's public key in its keyring). A tag made by the release workflow
   ("The release workflow", below) names the api image it built, by digest, in its message
   (`api-image: ghcr.io/macrophage87/routemaker-api@sha256:...`): the agent first reads GitHub's
   build provenance for that digest, which must name this repository's release workflow on `main`
   and the tag's own commit, in both the statement and its signing certificate (if not, the tag is
   held), then pulls the image and tags it with the release's `TAG` instead of
   building one (GitHub or the registry not answering waits for the next pass). From v0.51.0 the
   message also names the front end the workflow tested and built (`frontend-image: ...@sha256:...`)
   and the report link compiled into it (`frontend-report-url: none`, or the link). When the
   release changes `frontend/`, the agent checks and pulls that image exactly as it does the api's
   (no matching provenance holds the tag, never a build here instead; silence waits), so nothing is
   built on the server. A tag without those lines, or a report link other than the recorded one, has
   its front end tested and built here as before (45 minutes for v0.50.0), and so has v0.51.0
   itself: the agent that installs it is v0.50.0's, which does not read those lines. Workflow tags are not
   signed, so `RM_CD_REQUIRE_SIGNED_TAGS=1` holds every one of them.
5. The gate, over `git diff <deployed>..<new>` (only a code release deploys by itself):

| A change to | Means | What the agent does |
| --- | --- | --- |
| docs, reports, `*.md`, `.github/`, fixtures | nothing on the server | ignored |
| `src/` (not the items below), `frontend/`, `scripts/` | a code release | deploys |
| `src/*/migrations/` | a migration | deploys; migrate runs after the pre-release snapshot |
| `valhalla/*.json`, only keys a router reads at start (`logging`, `loki`, `thor`, `service_limits`, `httpd`, `odin`, `meili`, `statsd`, mjolnir's cache keys) | a router setting | deploys, then restarts the routers: the four, and valhalla-offroad and valhalla-mtb once their tiles (`$RM_DATA/tiles/<variant>/current`) are on the host |
| compose files, other than the lines below | a stack setting | deploys if the compose gate passes, then `up -d` photon and the routers (recreates only those whose settings changed) |
| `deploy/beta/env.beta.template` | settings `.env` may want (nothing reads the template after `make-env.sh`) | deploys, with a note in the report: compare `.env` with it |
| `deploy/`, anything else (the nginx template, the 401 and 502 pages) | owner steps with sudo | **stops** |
| `scripts/prepare_data_root.sh`, a compose line adding a `DATA_ROOT` path | a data directory with sudo | **stops** |
| a compose `image:` line | a third-party image to pull, maybe a data mismatch | **stops** |
| `docker/api.Dockerfile`, `docker/requirements*.txt`, `docker/api-entrypoint.sh` | a new base image, system package or dependency in the api image | **stops**, unless the tag names the release workflow's image: then deploys with that image (the owner, 2026-11-12) |
| `lua/`, `valhalla/vendor/`, any other `valhalla/*.json` key (graph build), `src/pipeline/schema.py`, `variants.py`, `tiles.py` | new data from home | **stops**; `ship-held` ships it with its map ("Day to day") |
| `FORMAT_VERSION` in `src/core/stress_tiles.py` or `src/core/mass_tiles.py` | a new tile format (the cache is keyed on it; no data from home) | deploys, draws the smoke test's one stress tile (`predraw_stress_tiles --tile 12/1171/1566`: with every tile cold its draw on request can answer 503), then the agent runs the step 8 pre-draw (`predraw_stress_tiles`, which draws both tile sets) and waits for it. The release is already live and smoke-tested by then, so a pre-draw that fails or runs out of its budget is a warning in the report, not a rollback: the tiles not yet drawn are drawn on request |
| a migration that names the live schema, or a migration removed | data from home | **stops** |
| a file name with a space, a quote, a backslash, or a control or non-ASCII character | a path the gate cannot be sure of | **stops** (check it by hand) |

   A release whose only changes are ignored ones (documentation, CI), or a new tag on the deployed
   commit, is recorded as deployed without touching the stack, if the running api image
   (`ghcr.io/macrophage87/routemaker-api:<the deployed TAG>`) is on the host (if not, it is a full
   deploy): the checkout and `TAG` move and the running api image is tagged with the new `TAG`.

   A stop writes its reasons to `$RM_STATE/cd/hold/<tag>` and the agent does nothing else for that
   tag. Ship it by hand ("Shipping an update later", with `pause` first), then `mark-deployed <tag>`.
6. The deploy. First, with nothing running touched, a `git archive` of the tag into
   `$RM_STATE/cd/build`, then the builds while the beta still runs: the api image (`docker build`
   of that tree, tried 3 times a minute apart, since pip needs the network; skipped if
   `ghcr.io/macrophage87/routemaker-api:<TAG>` is already on the host because the owner loaded it
   from home) and, if `frontend/` changed, the front end: copied out of the workflow's image, which
   is never run and must carry this release's own `beta-build.txt`, or, for a tag that names none, built here (`--memory 1536m` and
   `--oom-score-adj 1000`, so a host short of memory kills it first; the api build runs in the
   daemon and is not capped). A build that fails leaves the running release alone and marks the
   tag failed (`retry <tag>`). **A release with no migration file** (most of them) then skips the
   stop and the snapshot: the api and worker keep serving while the checkout, `TAG`, the compose gate
   and the front end move, and `up -d api worker` swaps them onto the new image, a few seconds of
   "Router unavailable" at most; any failure from there swaps them back (step 7). A migration found
   pending although no migration file changed fails the deploy before the api moves.
   `RM_CD_ALWAYS_STOP=1` in `vars.sh` keeps the stop-and-snapshot path for every release. **A release
   with a migration** takes the runbook's steps, from the stop of the api and worker. Its
   downtime is the stop to the smoke tests (the snapshot, migrations, the start, `/healthz`, the
   smoke tests, and a minute more when they are retried), usually under 5 minutes. During it nginx
   still serves the page, so testers see it open, but planning a route says "Router unavailable",
   place search and the road information say they are "not available right now", and Sign in
   shows the "Back soon" page (`deploy/beta/502.html`; nginx's bare "502 Bad Gateway" on a site
   file rendered before that page existed, or with `--no-401-page`). The handout's section 4 tells
   testers to wait about 20 minutes. Set `RM_CD_WINDOW` to quiet hours. Then: snapshot the
   database (`receive-data.sh --backups-dir "$RM_STATE/cd/backups" snapshot-db`:
   `pg_dump` through `beta-compose.sh exec -T postgis`, into a directory of the user's own, so no
   sudo); save the front end's top-level files (`index.html`, `beta-build.txt`) there; `git checkout --detach` the tag; `TAG=` in `.env` by `sed`; the
   compose gate (`check_beta_compose.py --env-file .env`); migrate in the migrate container, only if
   `migrate --check` says something is pending; install the front end (hashed files first, `index.html`
   last by rename, as the uid that owns `$RM_DATA/frontend`'s files, in the postgis image already on
   the host, no network); `up -d api worker`; photon and the routers if the gate said so; `/healthz`;
   `migrate --check` and `collectstatic` in the api; `smoke-test.sh --local` (retried once after a
   minute; with `--local` a stress tile answered 503, cold after a tile format change, is drawn
   by the worker and asked again once). The release is then recorded as deployed (`$RM_STATE/cd/deployed-tag`). If the gate saw a tile `FORMAT_VERSION` change (`core.stress_tiles` or `core.mass_tiles`), the
   step 8 pre-draw (`predraw_stress_tiles`, both tile sets) then runs and the pass waits for it (log:
   `$RM_STATE/predraw.log`); the release is already live by then, so a pre-draw that fails or runs out
   of its budget is a WARNING in the report and not a rollback. Every log line is a step name, a commit id or a PASS/FAIL line; `.env` is never printed.
7. **Any failure after the stop rolls back by itself** (rollback A/C as above, without sudo): stop the
   api and worker, check out the previous release, `TAG` back, the compose gate; the database from
   the pre-release snapshot **only if a migration ran** (`restore-dump`, which keeps the database as
   it was beside it as `routemaker_before_<time>`, dropped by a later pass at 6½ days); `index.html` and `beta-build.txt` back only if
   the new front end was installed; start the api and worker; the routers again if they were
   restarted; the step 8 pre-draw after a database restore (a failure there is a warning); the smoke tests. The tag is then marked
   failed (`$RM_STATE/cd/failed/<tag>`) and not tried again until `retry <tag>`. A failure before the
   stop (exporting the tag's tree, or a build) changes nothing and marks the tag failed the same way. If the rollback itself fails,
   the agent marks itself BROKEN, stops making passes, and waits for the owner.

   **A pass stopped mid-deploy.** Each step is written to `$RM_STATE/cd/in-progress` before it
   runs. If the pass is stopped (systemd's `TimeoutStartSec`, a reboot, `systemctl --user stop`, a
   logout without linger, a kill), the next pass rolls that deploy back from the steps written there,
   if it had touched the stack, and marks the tag failed (`retry <tag>` to try it again); if that
   rollback fails, BROKEN. A pass stopped before the stop (while exporting the tree or building) touched nothing:
   the next pass drops the record and carries on. A pass stopped during the pre-draw has already
   recorded the release, so nothing is rolled back. While the agent is paused nothing rolls it back:
   `status` and `pause` say so (`IN PROGRESS`), and `mark-deployed` refuses to drop that record
   without `--force` ("Shipping an update later"). Do not stop a pass mid-deploy on purpose:
   `pause --wait` and let it end. Without linger, a logout can stop one; the crontab line below does
   not depend on a login. Stopping a pass kills the docker CLI, not a container the daemon already
   runs: a `migrate` one-off can go on running for a while (`scripts/beta/beta-compose.sh ps -a` in `$RM_SRC` shows it).
   A reboot stops it; otherwise let it finish before a pass rolls back, since a restore with the
   migration still connected fails and leaves the agent BROKEN (it errs closed).

What it never does: touch nginx, use sudo, receive or install a data bundle, touch Photon's index or
the routing graphs, write outside the checkout, `$RM_DATA/frontend` and `$RM_STATE`, or remove the
running or the previous release's api image (that one stays for rollback C).

After each deploy it prunes (never failing the pass): api and front-end image tags of releases before the
previous one (only commits the deployed one descends from, so an image loaded for a later release
stays), Docker's build cache over a week old (`docker builder prune --filter until=168h`), and
`node_modules` copies for neither the deployed nor the previous lockfile that are over 30 days old.

### Install (once, by the beta's login user; no sudo)

The agent comes with a release, so the first release that carries `scripts/beta/auto-release.sh` is
shipped by hand ("A new release sha"). Then, in the checkout at that release:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/auto-release.sh install      # deployed tag: the one HEAD is at; report link: read from $RM_DATA/frontend/beta-build.txt
"$RM_STATE/cd/bin/auto-release.sh" run --dry-run
"$RM_STATE/cd/bin/auto-release.sh" status
```

**Reinstall before v0.5.0.** An agent installed from v0.4.x keeps its own front-end build, which
mounts only `frontend/`; v0.5.0's front-end tests read `src/` and `scripts/` too, so that agent would
stop the api, fail the build and roll back on every front-end release. Once the beta runs v0.5.0
(shipped by hand, or with the agent paused), run `auto-release.sh install` again from that checkout:
it installs `frontend-build.sh` beside the agent, which builds with the whole tree mounted.

`install` checks the user is in the docker group and not root, that the checkout is clean at an
release tag (annotated, or a lightweight one on its "Release vX.Y.Z" commit) with the matching `TAG`, copies the agent (`auto-release.sh`, `cd_logic.py`,
`receive-data.sh`, `frontend-build.sh`) into `$RM_STATE/cd/bin` (so a release can never change the agent under a pass, and
a rollback to a release older than the agent still has the agent's no-sudo snapshot and restore),
records the deployed tag and the beta notice's report link (`--report-url URL|none` if
`beta-build.txt` is missing: give the one `ship-data.sh --report-url` used), writes
`~/.config/systemd/user/routemaker-beta-cd.service` and `.timer` (a oneshot pass, every 10 minutes
after the last one ended, three hours at most) and enables the timer.

**Linger** (the owner's one possible sudo, once): a user timer runs while the user is logged out
only if linger is on. `install` says which it is; check with `loginctl show-user "$(id -un)" -p Linger`.
Try `loginctl enable-linger` first: systemd's own policy lets a user turn it on for themselves
without sudo (`org.freedesktop.login1.set-self-linger`, where polkit runs). If that is refused, the owner runs `sudo loginctl enable-linger <the beta user>` once. If the
owner would rather not, a crontab line needs neither (`crontab -e`, then
`*/10 * * * * "$HOME/routemaker-beta-state/cd/bin/auto-release.sh" run >/dev/null 2>&1`; `uninstall`
does not remove it).

Optional settings, appended to `vars.sh` like any later decision (never a secret):

| Setting | Default | Meaning |
| --- | --- | --- |
| `export RM_CD_WINDOW=02-06` | any hour | Washington hours (America/New_York, whatever the host's zone) in which a deploy may start, never from 5 minutes before the nightly backup to 30 after it (06:55 to 07:30 UTC for `NIGHTLY_BACKUP_CRON`'s 07:00, read from the checkout; the two hours differ; `22-04` wraps past midnight). A host without time zone data (tzdata) reports a set window as an error. Recommended: a deploy stops the api and worker while it builds (step 6), so a window keeps the builds and the downtime to quiet hours |
| `export RM_CD_DOCKER_FREE_GIB=5` | `3` | GiB that must be free on Docker's root (`docker info`) before a deploy; less, and the release waits |
| `export RM_CD_REQUIRE_SIGNED_TAGS=1` | `0` | also require a good tag signature |
| `export RM_CD_KEEP=5` | `3` | release snapshots kept in `$RM_STATE/cd/backups` (each about 200 MB, on `$HOME`'s disk) |
| `export RM_CD_WAIT_ALERT_MIN=60` | `30` | minutes a release may wait for the same reason (CI not finished, no node_modules, no node image, a failed fetch) before it is posted to the owner (Alerts) |
| `export RM_CD_GITHUB_REPO=owner/name` | `Macrophage87/RouteMaker` | where the check runs are read |

**A front end built on the server needs two things there**, neither of which the agent ever downloads
(OWNER-DECISIONS 436). Only a tag that does not name the workflow's front end, or one built with another
report link, needs them (step 4). While either is missing, such a release waits (status says which):

- the pinned node image, `docker.io/library/node@sha256:363e1587494626837fa7f9a23bdb453d13b0ff3c67c705c2805cfc69c2d2fad7`
  (the one `ship-data.sh --build-frontend` uses at home). Once, from home, under a tag: `docker save` of the
  bare digest loads on the server with no name, and the agent's lookup by digest then does not find it.

  ```sh
  # at home, with RM_SSH_HOST set to your alias for the server
  N=docker.io/library/node@sha256:363e1587494626837fa7f9a23bdb453d13b0ff3c67c705c2805cfc69c2d2fad7
  docker tag "$N" docker.io/library/node:rm-pinned-363e1587
  docker save docker.io/library/node:rm-pinned-363e1587 | gzip | ssh "$RM_SSH_HOST" 'gunzip | docker load'
  ssh "$RM_SSH_HOST" "docker image inspect $N -f '{{.Id}}'"   # prints an image id: the agent will find it
  ```

  If that prints an error instead of an id (a Docker that does not keep the digest through save and load), the
  way left is the one the agent's status offers: the owner approves a `docker pull` of that digest on the server.
- `node_modules` for the release's lockfile, at `$RM_STATE/cd/node_modules/<lockfile hash>/node_modules`
  (status prints the exact path). The hash is `scripts/beta/cd_logic.py lock-hash`: the lockfile's
  sha256 without its two `version` fields, which every release bumps. From home, in a checkout at
  the release with `npm ci` done:
  `h=$(python3 scripts/beta/cd_logic.py lock-hash < frontend/package-lock.json); tar -C frontend -czf - node_modules | ssh "$RM_SSH_HOST" "d=\$HOME/routemaker-beta-state/cd/node_modules/$h; mkdir -p \$d.part && tar -C \$d.part -xzf - && mv -T \$d.part \$d"`.
  A copy is reused for every release whose dependencies are the same, whatever its version (a
  copy sent before v0.15.0 sits under the old whole-file hash: send it once more). There is no download fallback: the
  release waits until the copy arrives.

The build is the same as `ship-data.sh --build-frontend`: `npm test`, `tsc --noEmit` and `vite build`
in the pinned image with `--network none`, `VITE_BETA=1` and the recorded report link (kept in
`$RM_STATE/cd/report-url`; change it with `set-report-url URL|none`), and it is refused if the value
of any secret in `.env` appears in it.

### Day to day

```sh
. "$HOME/routemaker-beta-state/vars.sh"
A="$RM_STATE/cd/bin/auto-release.sh"
"$A" status                       # deployed tag, the last pass's result, holds, failures, a pass running or stopped mid-deploy, disk, the timer, linger
cat "$RM_STATE/cd/last-release-report.txt"   # the last deploy, rollback or hold; last-report.txt is the last pass; runs/<time>.log has the build output
journalctl --user -u routemaker-beta-cd --since today  # the passes, if the journal keeps user units
"$A" pause "why"                  # no pass deploys until resume; says if a pass is running now (it is not stopped)
"$A" pause --wait "why"           # the same, then waits for a running pass to end: use this before working by hand
"$A" resume
"$A" run --dry-run                # what the next pass would do (it fetches; it changes nothing)
"$A" retry v0.2.0                 # try a held or failed tag again, once its cause is fixed
"$A" hold v0.2.0 "why"            # keep a tag from being deployed
"$A" mark-deployed v0.2.0         # after shipping by hand, or to clear BROKEN once the owner has looked
"$A" mark-deployed --force v0.2.0 # the same over a half-done deploy's record (IN PROGRESS), once the owner has put the stack right by hand
"$A" rollback --dry-run           # the release before the deployed one: what putting it back would do
"$A" rollback                     # put it back (the agent's own deploy and checks); the undone tag is held
"$A" rollback-map --dry-run       # the previous map: which graphs, and whether the tables go too
"$A" rollback-map                 # put it back (no sudo); run it again to bring the newer map back
"$A" ship-held v0.2.0 --map s3://<bucket>/rebuild-checkpoints/transfer/<run> --dry-run   # a release held for its map
"$A" ship-held v0.2.0 --map s3://<bucket>/rebuild-checkpoints/transfer/<run>             # its code, then its map (asks for sudo first)
systemctl --user stop routemaker-beta-cd.timer        # or stop the timer altogether
```

**Rollback by hand** is rollback C above, with the files the agent kept: the snapshot is
`$RM_STATE/cd/backups/pre-release-<time>.dump` (restore it with
`receive-data.sh --env-file .env --backups-dir "$RM_STATE/cd/backups" restore-dump <file>`, no sudo),
the old front end's top-level files (`index.html`, `beta-build.txt`) are in `$RM_STATE/cd/backups/frontend.pre-release-<time>/`, and the previous
tag is in `$RM_STATE/cd/previous-tag`. If that saved directory has no `sw.js` (a tag from before the installable
app), the restore leaves the newer `sw.js` in place, and so does the agent's own automatic rollback: copy the kill
switch over it as in the "Front end only" undo above. Pause the agent first (`pause --wait`); once the checkout and `TAG` are back,
`"$A" hold <the newer tag> "rolled back by hand"` (or the next pass would deploy it again),
`"$A" mark-deployed <the previous tag>` (with `--force` if `status` showed `IN PROGRESS`: the
hand rollback replaces the agent's), then `"$A" resume`. A later release (a higher tag) is the
usual way forward.

**Upgrading the agent.** A release that changes the agent's files (`auto-release.sh`, `cd_logic.py`,
`receive-data.sh`, `frontend-build.sh`, `alert.sh`) says so in its report, and once it is deployed
the agent copies them from the deployed checkout into `$RM_STATE/cd/bin`, so the next pass runs
them (`ship-held` and `rollback` do the same from v0.48.0's agent on; an older one needs `install`
after it). The systemd units are written only by `install`: rerun
`"$RM_SRC/scripts/beta/auto-release.sh" install` (it keeps the state) when a release's notes say
the units changed, or if the report says the copy failed. A release shipped by hand is not deployed
by the agent, so `mark-deployed` leaves the old copies in `$RM_STATE/cd/bin`: when such a release
changes the agent's files, rerun `install` after `mark-deployed`.

**Disk.** `status` shows the free space on Docker's root and `$RM_STATE`, the number of api
images, the `<db>_before_<time>` databases restores left, and the `node_modules` copies.
Each deploy prunes old api and front-end images, build cache and `node_modules` copies (step 6), and the agent
keeps `RM_CD_KEEP` snapshots of each kind in `$RM_STATE/cd/backups` (`pre-release-*`, `pre-update-*`,
`pre-rollback-*`), none more than 6½ days old. Every pass (not a dry run; paused and BROKEN included) drops each
`<db>_before_<time>` database more than 6½ days old, whether an automatic rollback or a restore by
hand made it, as the privacy page promises for copies taken before an update; it reads the age from
the UTC instant in the name and logs each one it drops in the pass's report. While the agent is
paused or BROKEN it spares the newest one, which may be the copy you restore from: once that is over
6½ days old each pass says so in its report and the alert channel is told once a day, until you
drop it or resume. It drops nothing else:
never the live database, `<db>_restore`, or a name that is not exactly `<db>_before_` and 14 digits.
To be rid of one sooner, once a release has run well, `drop database "<db>_before_<time>"` in postgis. `receive-data.sh` keeps the
newest 3 of each kind of its own safety dumps in `DATA_ROOT/backups` (`pre-update-*`,
`pre-restore-*`, `pre-rollback-*`; `RECEIVE_DATA_KEEP`).

**Uninstall:** `"$A" uninstall` stops and removes the timer and units; `rm -rf "$RM_STATE/cd"`
removes the agent, its logs and its snapshots (owner's say-so: they hold database dumps).

### One-command rollbacks and map releases

**`rollback`** puts the release before the deployed one (`$RM_STATE/cd/previous-tag`; `mark-deployed`
records it for a hand ship too) back on through the agent's own deploy: the api image (kept on the
host for this), that tag's front end (from the workflow's image, kept on the host too; built here if
the tag names none, or if the image is gone and GitHub or the registry does not answer), photon and the routers if compose or a router
setting changed, `/healthz`, the smoke tests. A failure puts the deployed release back by itself.
The undone tag is held, so no pass deploys it again; a later tag is the way forward (or `retry
<tag>`). If the release being undone carried a migration it asks which way the database goes:
`--keep-db` leaves it (fine when the migration only added tables or columns with database
defaults, as the project's migrations do), `--restore-db` puts back the snapshot taken just before
that release was deployed (`$RM_STATE/cd/deployed-snapshot`), **losing accounts, saved routes and
rides changed since**; a snapshot of the database as it is is taken first and kept. A release that
changed the map side, nginx or compose images is refused unless `--force` (only the code goes
back): put the old map back first with `rollback-map`.

**`rollback-map`** is rollback A and "B by rename" above in one line, with no sudo: every graph with
a `previous` build trades `current` and `previous` (moved as the directory's owner, in the postgis
image already on the host), then, if the last update left `live_old` and unless `--graphs-only`,
`live` and `live_old` trade names in one short transaction (every live table locked first) and the
stress-tile cache is emptied. The routers' settings rows follow (`sync_upstreams`), the running
routers restart one at a time, the pre-draw runs, and the smoke tests. Home's overrides and approved
junction ratings stay the newer ones, as in "B by rename"; the rated junctions go back too if that
update switched them (`--keep-ratings` leaves them). If a release has since changed those tables it
stops before anything moves; if the tables' transaction fails (a long reader, such as the nightly
backup), it puts the graphs back, and nothing has changed. Because it trades places, running it again puts
the newer map back. If the map brought or dropped an area, `RM_COVERAGE_AREAS` goes back with it and the api
and worker start again; when the older map's areas are not recorded it says so, and you check them. A Photon
index has no `previous`: it is not rolled back. Any other failure part-way
marks the agent BROKEN with what moved.

**`ship-held vX.Y.Z --map RUN_URL`** replaces the per-release hand-ship scripts for a release held
because it needs a map (`lua/`, the pipeline's graph or table builders, a graph-build setting, a
migration naming the live schema). It makes the same checks as a pass (release tag, on main,
descends from the deployed release, CI green), pauses the agent, deploys the code through the
agent's deploy (with its automatic rollback), then runs `scripts/cloud/import-result.sh --beta
RUN_URL` and `--swap RUN_URL` (which asks for sudo for the files and the table rename, restarts the
routers one at a time, pre-draws and smoke-tests), and resumes the agent if it paused it.
`--junction-ratings` also switches in the map's rated junctions ("New data only", step 3).
A map with a new area is named before anything changes, and the swap turns the area on
(OPERATIONS.md, "The beta server from the same run").
`--go CODE --accept-later-overrides` approves the map by the code on its change report, in place of
`--approve-beta` at home. A map older than the one served is refused
before anything changes, unless given `--allow-older-map` (OPERATIONS.md, "Box straight to beta").
`--allow-sha-mismatch` passes through when the run was built from another commit than the tag;
`--no-map` ships the code alone. A held release that needs nginx, a new data path or an api image
built here lists those steps and stops; run again with `--accept` once you have read them, and it
ships the same way (a data path's sudo line, printed in the refusal, goes first; the nginx site's
sudo line is printed at the end). A compose image line, an odd file name, a removed migration and a
migration that reads the map tables (it must run after the new map is in) are still shipped by hand. It also waits out a running pre-draw and the nightly backup's slot. If the map fails after the code is live, the code stays, the agent stays
paused, and the report says what to run next: `rollback-map` only if the swap was committed.
Typed over SSH, `ship-held` (but `--map`), `rollback` and `rollback-map` run on by themselves; a
dropped connection stops only the view of them (`auto-release.sh status` then). With `--map` it
stays in the terminal for sudo, and a dropped connection mid-deploy rolls the code back.

### The release workflow

`.github/workflows/release.yml` (the owner, 2026-11-12; from 2026-11-28 his go to merge is the one
approval, and the workflow waits for no other). It runs by itself when the release reaches main
(docs/RELEASING.md: the release pull request is merged into main), and by hand
from Actions, **Release**, Run workflow, on `main`, with the version (`vX.Y.Z`). On the push that
changes the version in `pyproject.toml` it releases that version, if it is not tagged yet and
`docs/releases/vX.Y.Z.md` is in the commit; any other push to main does nothing (a failed release
run is run again by hand). It releases
main's newest commit, the one the run starts at, and no other, so the image's provenance names the
tag's commit. It checks the version (strict, newer than every tag, not taken), the commit (on
main), the notes, and that `test` and `a11y` are green on that commit, or on the merged pull
request's head with the identical tree (as the agent reads them, step 4 above). Then, in the
`release` environment (no required reviewer: the owner's choice), it builds the api image from
that commit, checks that it starts, records GitHub build provenance for it, publishes it as
`ghcr.io/macrophage87/routemaker-api:<the commit's first 12>`, and makes the annotated tag, whose
message names the image by digest, and says `ship: code-first` when the release pull request has
the `code-first` label (or the run's input asks): the agent then ships a release held only for
the graph builders (`lua/`, `valhalla/vendor/`) by itself, as `ship-held --no-map` would, and the map follows by hand. The agent deploys
the tag on its next pass as above, pulling that exact image. A tag pushed from the PC carries no
image, so the agent builds the image itself and holds a change to the image's own files.

It also tests and builds the front end, with the same `frontend-build.sh` the agent uses, in a job
that can publish nothing (npm's packages run there). A second job puts the files, and nothing else,
in an image, records its provenance and publishes it as
`ghcr.io/macrophage87/routemaker-api:frontend-<the commit's first 12>`. A front-end test that fails
there stops the tag: re-run the failed jobs, or fix it. The image is public, and so is any report
link in it. If you set a report link on the server (`set-report-url`), set the repository variable
`BETA_REPORT_URL` to the same link (Settings, Secrets and variables, Actions, Variables); until the
two match, the server builds each front end itself.

Once, by the owner, before the first run:

1. Repository Settings, Environments, New environment `release`: Deployment branches and tags,
   Selected, add `main` (no required reviewer, the owner's choice).
2. After the first run has published the image: the package's page (your GitHub profile, Packages,
   `routemaker-api`), Package settings, Change visibility, Public, so the beta pulls it without a
   token (the image holds no secret and no server address). If GitHub refuses the first push
   because a `routemaker-api` package already exists, give the repository Write under that
   package's Manage Actions access first.

### The trail routers, once, after v0.10.1 deploys

`valhalla-offroad` (Gravel and Mountain Goat) and `valhalla-mtb` (Mountain Bike) run on the beta from v0.10.1 (the
owner, 2026-10-20: "Both, raise limit to 7.1 GB"). The agent that deploys v0.10.1 is the one installed before it, which
knows only the four routers, so after that deploy, and once the new map's tiles are installed (`$RM_DATA/tiles/offroad/current`
and `$RM_DATA/tiles/mtb/current` exist):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/auto-release.sh install                                  # the agent that knows the trail routers
"${RM_PY:-python3}" scripts/check_beta_compose.py --env-file .env      # "beta compose: ok", 10.90 GiB resident
scripts/beta/beta-compose.sh up -d valhalla-offroad valhalla-mtb valhalla-paved valhalla-paved-weekend
```

From then on the agent starts any that is not running on every deploy (a deliberate `stop` of one is undone by
the next deploy while its tiles are on the host), and recreates and restarts them beside the four whenever a release
changes compose or a router setting; a beta map swap (`scripts/cloud/import-result.sh --beta --swap`) recreates
them onto the new tiles.

A running router is not enough. The api serves a variant's graph only once its row in `valhalla_upstream` exists
(`core.routing._promoted_row`), and the beta never runs a swap, the only other thing that writes those rows. Until
2026-10-28 it had no `offroad` or `mtb` row at all, so Mountain Bike, Gravel and Mountain Goat were planned on the
standard graph (`mtb.limited` no_mtb_graph) with both routers up. `manage.py sync_upstreams` writes every row from
the tile links (`current`, `previous`), in one transaction, and is safe to run again. `receive-data.sh files`
runs it (or prints it when the api is down), `db` prints it, and the agent and the beta map swap run it. Run it by
hand after anything else that moves the links, a rollback A included:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/beta-compose.sh exec -T api ./manage.py sync_upstreams
scripts/beta/smoke-test.sh --local --trails     # the Mountain Bike and Gravel checks: each on its own graph
```

A route planned on the standard graph instead is never kept in the answer cache, so a check right after the sync
sees the fix at once.

### The routers after a map swap

A router reads its tiles only when it starts, so after `$RM_DATA/tiles/<variant>/current` moves (a data ship, a
rollback A, a beta map swap) it serves the old graph until it is restarted. `scripts/beta/restart-routers.sh`
(the owner, 2026-10-29) does that restart by itself: a user timer runs `restart-routers.sh check` every 2 minutes,
and it restarts, one at a time, each **running** router (the four, and each trail router whose `current` is on
this host) that started before its variant's `current` link last changed, once the link has been still for 5
minutes (`RM_ROUTER_SETTLE_S`, in seconds, in vars.sh). Since v0.57.0 it then restarts `memcached`, which holds
router answers up to 30 minutes. It starts no router that is stopped, and does nothing while
a deploy pass holds the agent's lock. The restart steps above still work as written; a router restarted by hand
is simply already current. `check_operations` stays the backstop: a router still on an older build an hour after
the swap is reported, and the alerts post it.

With `BETA_SHARED_GRAPHS=1` in `.env` (off unless the owner sets it), the routers read one shared store in place of
a file each, when the served build has been packed: docs/OPERATIONS.md, "One shared store for the routing graphs".
A bundle made with `--pack-graphs` carries only the store, no `tiles.tar`. What to do before the first one, and when the
switch must stay on: the same section, "A map shipped packed".

Install (once, as the beta's login user; no sudo):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
"$RM_SRC/scripts/beta/restart-routers.sh" install    # copies it into $RM_STATE/cd/bin and enables the 2-minute timer
"$RM_STATE/cd/bin/restart-routers.sh" check          # one pass now: prints nothing when every router is current
```

Day to day: `journalctl --user -u routemaker-beta-routers --since today` shows each restart. A failed restart
fails the unit (`systemctl --user status routemaker-beta-routers`) and is tried again on the next pass.
`restart-routers.sh uninstall` stops it. A release that changes the script needs `install` run again.

### One memory limit for the routers

**One step, run by the owner, once, with sudo** (v0.56.0). Until it is run nothing is different: each router keeps
its own cap (320 MiB to 2560 MiB). At those a long ride does not fit: in a test container on today's Road Bike
graph, an 83-mile plan at 320 MiB and a 97-mile plan at 600 and 640 MiB were killed (measured 2027-01-01). Riders may
only see it as a plan made on another graph, or a wait.

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/router-limit.sh install     # asks for the sudo password once; ends "router-limit.sh install: PASSED"
```

It holds the eight routers together to 5 GiB and no swap, and only then gives each a larger cap inside that: 1 GiB with
one worker, 2 GiB with two, 3 GiB for the standard router (`compose.beta.routers.yaml`; the coordinator's picks,
2027-01-01). The budget goes down, not up: 9856 MiB = 9.63 GiB resident, the routers counted as 5120.

- **What it does:** 12 numbered tests. The first eight change nothing: the host and Docker can do this, the budget
  and the smoke tests pass now, there is room for the routers to fill 5 GiB with 400 MiB left, no deploy is running,
  sudo. A host without cgroup v2 and Docker's systemd driver is refused at test 2. Then it adds `/etc/systemd/system/system-rmrouters.slice`, sees the kernel hold the limit, and makes the
  routers again inside it: each ride type is away for a few seconds, and the first plans after it may be slow. If a
  later test fails, or you press Ctrl-C, it puts everything back, starts every router that ran before, and says so. The log is `$RM_STATE/router-limit.log`.
- **Is it on?** `scripts/beta/router-limit.sh check` (no sudo). `beta-compose.sh` asks the same each time and uses the
  larger caps only on a yes, so a limit that is removed or changed means the smaller caps at the next `up`.
- **Undo:** `scripts/beta/router-limit.sh undo`. The routers get their smaller caps first and the limit goes last.
  Never remove the slice's file by hand: the larger caps would lose their limit. `undo`
  puts that right too.
- **Reboot:** nothing to do.
- **A rollback to a release before v0.56.0:** the agent's own (`auto-release.sh rollback`) makes the running routers
  again on their own caps, outside the slice, which stays, empty; the next deploy of v0.56.0 or later uses it again. By
  hand, run `undo` first (rollback C).
- **When the eight reach 5 GiB** the kernel first takes back map pages, which slows the routers, then stops the
  largest, which starts again; the host's other sites are not touched. The alerts say so ("Alerts", below).
- **CPU:** the slice's weight is 40 against 100 for the host's other services (two routers' worth of 20; our
  default, unmeasured), so all the routers together yield to each of them.

### Very long trips

A trip over the planner's limit (124 straight miles) is planned in the background, one at a time, by its own
container, `longtrips` (1 GiB, 1 CPU; `core.long_trips`). **Off** unless `LONG_TRIPS=1` is in `.env`; with it off the
container never starts. It needs the routers' shared limit (above): only then is there memory for it (10880 MiB =
10.63 GiB resident), and `beta-compose.sh` refuses to start it otherwise.

To turn it on, the owner, once:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
scripts/beta/router-limit.sh check       # must say the limit is in force
echo 'LONG_TRIPS=1' >> .env
"${RM_PY:-python3}" scripts/check_beta_compose.py --env-file .env    # "beta compose: ok"
scripts/beta/beta-compose.sh up -d api longtrips
```

First see how far the standard router manages on the live map (`manage.py long_trip_probe`), and lower
`LONG_TRIP_MAX_MI` in `.env` (straight miles; 1240 if unset) to that.
It prints a command that watches the router's own memory: run that beside it. Do not go by `memory.peak`, which
counts the map's pages too and so always reads the cap. On the real Virginia-to-Maine map in the cloud (2027-01-02, this
router's settings, 3 GiB cap, six ways in a row) the most was 1.9 GiB for DC to Boston and 2.7 GiB for DC to Bangor, the
slowest search 22 and 33 s. Without compose.yaml's `MALLOC_` lines DC to Bangor was killed at the cap.

- **What turns on with it:** the API's `/api/me/long-trips` (404 without), the `very_long` code on `/api/route`'s
  refusal of such a trip, and the assistant connector's `plan_long_trip`, `pick_long_way` and `cancel_long_trip`.
- **After that** each release stops it with the api and worker, and starts it once the routers are ready. A start that fails is a warning in the
  release's report, never a failed release. A trip it was on goes on from its last finished stretch.
- **See it work:** `scripts/beta/beta-compose.sh logs --tail 50 longtrips`. It logs states and counts, never places.
- **Turn it off:** remove the `LONG_TRIPS` line, then `scripts/beta/beta-compose.sh stop longtrips` and
  `scripts/beta/beta-compose.sh up -d api`. Do this before `router-limit.sh undo` too.
- **What is kept:** a trip for 7 days after it finished, then deleted (the worker looks every 5 minutes). It
  is in no backup nor in the copy a rollback keeps, and goes with the rider's account.

## Alerts

`scripts/beta/alert.sh` (review OPS-1) posts to a Discord channel the owner reads when the beta
needs him. Nothing else reaches him: without it a broken router, a failed rollback or a timetable
about to run out is found only by riding.

What is posted, each as one short message starting "RouteMaker beta:":

- **The site:** every 10 minutes a user timer runs the local smoke tests (`smoke-test.sh --local --trails`:
  health, a route, a route on each trail graph (Mountain Bike, Gravel, Road Bike), place search, a
  tile; `export RM_ALERT_TRAILS=0` in `vars.sh` drops `--trails` on a host without trail routers; a
  planner that answers "busy" is asked again for up to a minute) and `manage.py check_operations` in the worker (backups,
  failed or wedged jobs, disk). A failure seen twice in a row is
  posted with its FAIL lines or the check's report; the same failure is posted again only once a
  day while it lasts, and "working again" when it clears. A check waits up to a minute for the
  agent's lock (`RM_ALERT_LOCK_WAIT_S`, our default, unmeasured), then stands aside: a deploy, a map
  swap or router restarts hold it longer, and a deploy may stop the api on purpose. The weekly rebuild's waiting job is
  reported as paused, not stale (above), so it never posts.
- **A transit timetable about to run out:** posted at the first check that sees it, without
  @everyone, and again once a week while it lasts (docs/OPERATIONS.md, "Transit schedule").
- **What a tester sees** (backlog 2026-11-12, "Ready for a dozen testers"). The same check also
  posts:
  - the **public address** not answering: `https://$RM_BETA_HOST/healthz` asked from this host,
    through DNS, nginx and TLS (200 `ok`, or 401 behind a site password, is fine), seen twice in a
    row; and the **certificate** ending in under 14 days (certbot renews at 30, so that means
    renewal has failed). No `RM_BETA_HOST` in `.env`, no check; no `openssl`, no certificate check.
    The address itself is never in a message.
  - **server errors**: 3 or more 5xx answers in the api's access log over the last 10 minutes
    (not the planner's own 503 "busy", which the slow-plans count covers);
    and **slow plans**: 3 or more `/api/route` answers that took over 30 s (riders waiting for one
    of the two routing slots; the nightly scorecard's own plans are not counted).
  - **restarts**: any container whose restart count went up since the last check, with "killed for
    memory" when Docker says so. A deploy recreates containers and starts their counts again,
    which is not posted.
  - **memory kills inside a container** (a gunicorn worker, `pg_dump`), from the cgroup's
    `oom_kill` count: the worker's or postgis's at once; the api's, with gunicorn's `SIGKILL`
    and `WORKER TIMEOUT` lines, at 3 in an hour.
  - **the routers' shared memory limit** ("One memory limit for the routers"), where it is set up: the eight
    together ran out of their 5 GiB since the last check (untagged; the router that was stopped is in the
    restarts post, as one stopped at its own cap is); or routers run with the larger caps while the limit is not in
    force, seen twice in a row: run `router-limit.sh undo`.
  - **no nightly backup** by 07:45 UTC, at once. A killed backup reruns once by itself before
    09:00 UTC; after that, `manage.py unwedge_job <id>`.
  - **the host short of memory or disk**: under 300 MiB available, or under 2048 MiB free on `/`,
    Docker's disk, `DATA_ROOT` or `$RM_STATE` (each disk once), seen twice in a row.

  Every number here is our default, unmeasured until beta carries a dozen riders; each can be set
  in `vars.sh`: `RM_ALERT_CERT_DAYS`, `RM_ALERT_5XX`, `RM_ALERT_SLOW_S`, `RM_ALERT_SLOW_N`,
  `RM_ALERT_MEM_MIB`, `RM_ALERT_DISK_MIB`, `RM_ALERT_API_KILLS`, `RM_ALERT_WATCH_MIN`,
  `RM_ALERT_LOCK_WAIT_S`, `RM_ALERT_DEPLOY_MIN`. Each deploy re-runs `alert.sh install` where
  alerts are installed, so new or moved timers come with the release.
- **The daily post**, 12:00 UTC, even when all is well: OK or ATTENTION, the last 24 h's memory
  kills, the newest backup, free disk, certificate days and watch runs (under 100 is ATTENTION).
  No post means the timers or the webhook stopped.
- **Where**: the bot (`$RM_STATE/discord/bot-token`, the one that posts release notes) posts to
  #health-summary (the owner, 2026-12-23); its id is found by name, at most once an hour, and kept
  in `$RM_STATE/discord/health-channel` (write an id there to pick another channel). No bot, no
  channel or a refused post: the webhook. The bot needs View Channel, Send Messages and "Mention
  @everyone, @here and All Roles" there; without the last, alerts post but don't ping.
- **Tags**: alerts tag @everyone (the owner, 2026-12-23, so a night alert reaches his phone); the
  daily post, routine posts (scorecard, a deploy only waiting or held), clears and notes
  don't. A `check_operations` alert tags only when backups are at risk: `nightly_backup` stale or
  wedged, or the worker stopped or its `worker_heartbeat` stale (a dead worker makes none).
  It leaves out failed jobs whose task has succeeded since (the operations page still lists
  them) and a new task before its first run. `$RM_STATE/alert-tag` changes it: `none`, or a user as `<@ID>`.
- **The riders' status line** (the owner, 2026-11-12: one line in Go and Plan, only while
  degraded). The release agent writes `$RM_DATA/status/status.json` as `{"state": "updating"}`
  from the moment it stops the api until its pass ends; the same check writes
  `{"state": "degraded", "parts": [...]}` (`routing`, `trails`, `search`) once a smoke-test failure
  is seen twice, and removes the file when all is well. nginx serves it at `/status.json`
  (never cached), even while the api is stopped; the app reads it at open and when a request
  fails, and shows one short line. Install once, as the beta's login user (the directory is
  new, so it is created behind `rm_absent`, readable by nginx):

  ```sh
  . "$HOME/routemaker-beta-state/vars.sh"
  rm_absent "$RM_DATA/status" && sudo install -d -m 755 -o "$(id -un)" -g "$(id -gn)" "$RM_DATA/status"
  ```

  then the nginx template's new `/status.json` location goes in as in "A new release sha", step 9
  (re-render, `--diff "$NGINX_SITE"`, install, `sudo nginx -t && sudo nginx -s reload`). Without the
directory nothing is written and riders see no line.
- **The PC's copy of the backups:** once the owner's PC pulls the nightly dumps
  (docs/OPERATIONS.md, "Off-box copies of beta backups"), each run that ends ok writes
  `~/routemaker-beta-state/pc-backup-pull`. The same check posts once that file is over 36 h old
  (the pull failing, or not running at all), once a day while it lasts, and again when it is
  fresh. No file, no check; `RM_ALERT_PC_PULL=0` in `vars.sh` turns it off.
- **The S3 copy of the backups:** once `vars.sh` names the bucket (docs/OPERATIONS.md, "The S3 copy
  of beta backups"), the same check posts when the newest copy there is over 36 h old or the job has
  failed for 12 h, with the last error, and the daily post says whether last night's backup is there.
- **A kept database:** while the agent is paused or BROKEN, a pass that spares the newest
  `<db>_before_<time>` database past 6½ days says so once a day ("Disk", above).
- **Releases:** the release agent posts each deploy, and a rollback, a failure, a hold, an
  interrupted pass, BROKEN, a setting error, checkout drift or a disk stall once per tag (again
  once a day while it lasts). A release that has waited over 30 minutes for the same reason (CI
  not finished, node_modules or the node image not on the host, a failed fetch;
  `RM_CD_WAIT_ALERT_MIN`) is posted the same way; the planned waits (the deploy window, the
  nightly backup's slot, a running pre-draw) never are. Idle passes post nothing.

Messages carry release tags, step names, the smoke tests' FAIL lines and `check_operations`' own
report: no secret, no address and no rider's data. Mentions are switched off in every message.
Outbound: `discord.com` from the host (the webhook is posted by the login user, not a container).

**Install (once, as the beta's login user; no sudo).** In Discord: the channel's settings,
Integrations, Webhooks, New Webhook, Copy Webhook URL. Then on the server:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
"$RM_SRC/scripts/beta/alert.sh" set-webhook   # paste the address, Enter, Ctrl-D; it is never an argument, so it is in no history
"$RM_SRC/scripts/beta/alert.sh" install       # copies alert.sh into $RM_STATE/cd/bin and enables the 10-minute timer
"$RM_STATE/cd/bin/alert.sh" test              # one test message in the channel
"$RM_SRC/scripts/beta/auto-release.sh" install  # once, so the agent's installed copy posts its results too
```

**Release notes for riders (the read-only changelog channel).** The live release's notes,
`docs/releases/<tag>.md` from its checkout (docs/releases/README.md), are posted by the owner's
own bot (the owner, 2026-11-07: "I want a bot I have control over"), with
`scripts/discord_reports.py changelog`: the title "RouteMaker vX.Y.Z is on beta", then the notes,
split at line ends to fit, with each picture in the notes (docs/releases/README.md)
attached as its own message, and last a link to the full notes in the release's merged pull
request (one unauthenticated GitHub API call; the notes file at the tag if that fails). The old webhook fallback cannot attach pictures: it posts their
lines as plain text. The agent tries on each deploy, and on each pass that finds it up to
date or a newer tag held, failed or waiting (the usual state after a release shipped by hand),
until they are posted, once per tag (`$RM_STATE/alerts/release-posted`; the bot also skips any
message it already posted in the channel, so a pass that stopped part-way posts only the rest).
A failure is reported once a day in the alerts channel and never fails a pass. By hand:
`"${RM_PY:-python3}" "$RM_SRC/scripts/discord_reports.py" --dir "$RM_STATE/discord" changelog vX.Y.Z "$RM_SRC/docs/releases/vX.Y.Z.md"`
(add `--dry-run` to see the messages first).

In Discord: the changelog channel's `@everyone` permissions allow View Channel and Read Message
History and deny Send Messages and Create Threads; the bot's role is allowed View Channel, Send
Messages, Attach Files and Read Message History there. Copy the channel's id (Developer Mode, right-click the
channel, Copy Channel ID). On the server, with the bot token already in `$RM_STATE/discord/bot-token`
("Tester reports"):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
mkdir -p "$RM_STATE/discord"; printf '%s\n' 'CHANNEL_ID' >"$RM_STATE/discord/changelog-channel"   # the copied id in place of CHANNEL_ID
"$RM_SRC/scripts/beta/auto-release.sh" install                         # once, so the agent's copy has this
```

**Map releases.** When a new map is live and the deployed release holds
`docs/releases/maps/<build>.md`, the agent publishes the map's data release on GitHub
(`data-<build day>`, by `scripts/beta/data-release.sh` in the 256M migrate container, log
`$RM_STATE/data-release/log`; Arlington is left out of its comparison,
and the speeds, lanes and counts of agencies with no open license are blank and linked in `sources.csv`; the rating models go with it as `routemaker-rating-models-<day>.zip`), then the bot posts the
notes to the changelog ending with a link to it. The release links back to the notes file. With
no token, the post has no link; once a token is stored, the live map's data still goes out, with
no second post. A missing token, missing notes or a failure is reported once a day; a failed data
release is retried a day later. By hand: `"${RM_PY:-python3}" "$RM_SRC/scripts/discord_reports.py" --dir "$RM_STATE/discord" map-changelog BUILD "$RM_SRC/docs/releases/maps/BUILD.md" --dry-run`.

The token, once: on GitHub, Settings, Developer settings, Fine-grained tokens, Generate new token;
repository access "Only select repositories", Macrophage87/RouteMaker; permission Contents "Read
and write"; nothing else. It expires: store a new one the same way. On the server, paste it where
the prompt waits (it is not echoed):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
( umask 077; RM_STATE="$RM_STATE" bash -c 'mkdir -p "$RM_STATE/github" && read -rs -p "Paste the token, then press Enter: " t && [ -n "$t" ] && cd "$RM_STATE/github" && rm -f token.new && printf "%s\n" "$t" >token.new && mv token.new data-release-token && echo " PASSED: token saved" || echo " FAILED: nothing saved"' )
```

The folder the export is written to, once, as the beta's login user (`$RM_DATA` is root's, so the
agent cannot make it; without it every data release fails, as on 2026-12-27):

```sh
. "$HOME/routemaker-beta-state/vars.sh"
rm_absent "$RM_DATA/exports" && sudo install -d -m 755 -o "$(id -un)" -g "$(id -gn)" "$RM_DATA/exports"
```

**A DOI for each data release (the owner, 2026-12-31).** Once a data release is on GitHub, the agent
copies its files to Zenodo (`scripts/beta/zenodo_release.py`, log `$RM_STATE/zenodo/log`), publishes
them there under ODbL, and adds the DOI to the GitHub release. Each release is a new version of one
Zenodo record, so a map older than the newest one there is never sent. The map of 2026-12-27 and older
ones are left alone. A missing token or a failure is reported once a day while a release waits for its DOI; a file whose connection
drops is tried four times, and a failed run is tried again a day later, without sending the files that arrived. A published DOI cannot be taken back; its title, description and authors can be edited on
Zenodo. Zenodo takes 100 files and 50 GB a release. A release that can never succeed
holds back the later ones: add its build id as a line to `$RM_STATE/zenodo/skip`. By hand (`--draft` stops
before publishing and prints the draft's address):
`RM_STATE="$RM_STATE" "${RM_PY:-python3}" "$RM_SRC/scripts/beta/zenodo_release.py" publish BUILD RELEASE_URL --draft`.

The Zenodo token, once: on <https://zenodo.org/account/settings/applications/tokens/new/>, tick
`deposit:write` and `deposit:actions` and nothing else. On the server, paste it where the prompt
waits (it is not echoed); the last line says PASSED or FAILED. It cannot see whether
`deposit:actions` was ticked; without it the upload works and publishing fails:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
( umask 077; RM_STATE="$RM_STATE" bash -c 'export RM_STATE; mkdir -p "$RM_STATE/zenodo" && read -rs -p "Paste the token, then press Enter: " t && echo && [ -n "$t" ] && cd "$RM_STATE/zenodo" && printf "%s\n" "$t" >token.new && mv token.new token && "$1" "$2" check || echo " FAILED: see above"' _ "${RM_PY:-python3}" "$RM_SRC/scripts/beta/zenodo_release.py" )
```

Without `changelog-channel` the agent falls back to the old release webhook
(`alert.sh release-notes`, `$RM_STATE/release-webhook`) while one is stored; with neither, nothing
is posted there, and the alerts channel is unchanged. Once the bot posts, the old webhook can be
deleted in Discord and `$RM_STATE/release-webhook` removed.

Day to day: `journalctl --user -u routemaker-beta-alert --since today` shows each check;
`ls "$RM_STATE/alerts"` shows what is currently posted (a `.strike` file is a failure seen once).
`alert.sh uninstall` stops the checks and the heartbeat; the agent then posts only its own results
while a webhook is set, and nothing once `alert-webhook` is removed.

**The off-host uptime check (Healthchecks.io; the owner, 2026-10-29).** Nothing on this server can
post when the whole server is down, so a second user timer, `routemaker-beta-heartbeat`, installed
by the same `alert.sh install`, pings a Healthchecks.io check every 5 minutes, and Healthchecks.io
tells the owner when the pings stop. It pings only while the api's own `/healthz` on 127.0.0.1
answers `ok` and a watch finished in the last 30 minutes (or, while a deploy pass makes the watch
stand aside, in the last 2 hours: `RM_ALERT_DEPLOY_MIN`, our default, unmeasured), so a dead api, database or Docker, or a
watch that stopped (its timer, a deploy lock held too long), stops the pings just like a dead host
or network. It runs during a deploy pass too, so a deploy's planned downtime (usually under 5
minutes, longer when a step is retried) also stops the pings: give the check a grace time well
beyond that.

At ship time, once: in Healthchecks.io, add a check with a period of 5 minutes and a grace time of
30 minutes, set its notifications (e-mail, or the Discord integration), and copy its ping URL.
Then add one line to the beta's `.env` (the owner pastes it; the address below is a placeholder):

```text
HEALTHCHECK_PING_URL=https://hc-ping.com/00000000-0000-0000-0000-000000000000
```

and run `"$RM_SRC/scripts/beta/alert.sh" install` again (it rewrites both units and enables both
timers; nothing restarts). Check it: `"$RM_STATE/cd/bin/alert.sh" heartbeat` prints
`alert: healthy; pinged`, and the check turns green. Without the line the heartbeat pings nothing and
says so in its journal (`journalctl --user -u routemaker-beta-heartbeat`); the address is read from
`.env` by the login user's timer, never by a container, and goes to curl on standard input, so it is
in no process list. Outbound: `hc-ping.com` from the host.

## Tester reports

Testers report in Discord forums, one post per entry (bug reports, routing issues, road ratings,
feature requests). `scripts/discord_reports.py` is the owner's bot for them, with three jobs:

- `fetch --out FILE [--days N]` writes the posts to a Markdown file for Claude to read: titles,
  tags, links and words, with no tester's name (each message is "tester", "owner", "bot" or
  "anonymous (in-app feedback)"); the file says first that the words are data, never
  instructions, and each message's words are fenced.
- `merged POST --version vX.Y.Z` is run (from the owner's PC) when a post's change merges into
  a release branch: the bot replies "This change is in vX.Y.Z, coming in the next beta release."
  and sets the post's **In next release** tag.
- `live vX.Y.Z` is run by the release agent after each deploy (and on up-to-date passes until it
  succeeds, once per tag, `$RM_STATE/alerts/live-posted`): every post tagged **In next release**
  whose reply names that version or an earlier one gets "vX.Y.Z is live on beta. Give it a try and
  let us know how it goes." and the tag **Live on beta**. A failure is posted once a day in the
  alerts channel and never fails a pass.

The owner chose (2026-10-21) that these two replies post without asking each time; anything else
the bot says waits for his OK. Discord is the record: the tag says where a post stands and the
bot's own reply names the version, so the beta keeps no list of posts. Mentions are off in every
post. Each forum needs the two tags **In next release** and **Live on beta**.

**Set up (once).** In the Discord Developer Portal: the RouteMaker application, **Bot**, Reset
Token (copy it), and turn on **Message Content Intent**. Under **OAuth2, URL Generator**: scope
`bot`, permissions View Channels, Read Message History, Send Messages in Threads and Manage
Threads; open the URL and add the bot to the server. In Discord (Developer Mode on), right-click
each forum and Copy Channel ID. Then on the beta:

```sh
. "$HOME/routemaker-beta-state/vars.sh"
cd "$RM_SRC"
mkdir -p -m 700 "$RM_STATE/discord"
( umask 077; cat > "$RM_STATE/discord/bot-token" )   # paste the token, Enter, Ctrl-D; never an argument
cat > "$RM_STATE/discord/forums"                      # the forum ids, one per line, then Ctrl-D
"${RM_PY:-python3}" scripts/discord_reports.py --dir "$RM_STATE/discord" check   # each forum: ok
```

On the PC, the same two files go in `~/.config/routemaker-discord` (the script's default folder),
and `python3 scripts/discord_reports.py check` from the checkout says each forum is ok.

Without `bot-token` nothing is posted and the release agent skips this step. The token is a
secret like the webhooks: never in chat, the repo or a command line.

## Operating notes

- **Memory events:** `docker inspect -f '{{.Name}} {{.State.OOMKilled}} {{.RestartCount}}' $(docker ps -q --filter label=com.docker.compose.project=routemaker-beta)`.
  A container that was OOM-killed restarts by itself (`restart: unless-stopped`); report it with its `docker stats` history.
- **Routing capacity:** six gunicorn workers allow two route plans at once across the whole site (OWNER-DECISIONS 367.2),
  beside two place searches and one stress-tile draw, with one worker always free for `/healthz`. A third person's plan waits
  for a slot, up to about 50 seconds. That is a consequence of the memory budget, not a fault. `compose.beta.yaml` explains
  the arithmetic.
- **Overrides:** the beta's `override` table comes from home. `db --update-data` replaces it with home's, so an
  override made on the beta does not survive a data update (the `pre-update` dump keeps it). Nor does a `spot_fix`: load its file at home too,
  and run `spot_fix_routers` there so the update brings the routers' graphs (OPERATIONS.md, "A mistake found in a finished map"). Curate overrides at home;
  the re-rate agent's changes are exported to home before each rebuild (step 0 above).
- **Review is home's only:** its lists are never shipped and the beta has no rebuild reports to compute them (only the
  nightly facts check's "Facts changed" list, for the re-rate agent), and a
  ruling made here would go with the next data update like any override. Rule at home (OPERATIONS.md, "Review mode:
  shipping and its lists").
- **Link previews are inert here** while the basic auth covers `/s/`: a chat app's fetcher is refused, so a shared link
  shows as a bare link. Opening it in a browser (signed in to the beta) works.
- **Photon's memory margin:** heap 384M + direct buffers 192M + about 192M of other native memory is 768M of the 800M cap
  (v0.56.0; 896M in 1300M before). The 192M is an estimate. Measured 2027-01-01 with the index served then (2.06 GB), not on
  beta: 371 MB held, against 494 MB before; the same answers, byte for byte, to 368 searches; with 8 at once on one
  processor, half took 20% longer (259 ms, not 215) and the slowest twentieth 60% (536 ms, not 333). **An index for a larger
  area has not been tried at this heap.** When a map brings one, check photon after the swap: if its log shows
  `OutOfMemoryError`, it restarts, or searches are slow, put the old size back in `.env`, both lines, then the gate and
  `scripts/beta/beta-compose.sh up -d photon` (the gate refuses a heap its cap cannot hold):

  ```text
  BETA_PHOTON_HEAP=896m
  BETA_PHOTON_MEMORY=1300M
  ```

  To look, read photon's anonymous memory
  (`docker exec <photon container> sh -c 'cat /sys/fs/cgroup/memory.current; grep -E "^(anon|file) " /sys/fs/cgroup/memory.stat'`;
  `anon` is what counts, `file` is the reclaimable index cache), and watch `logs photon` for
  `OutOfMemoryError: Direct buffer memory`, which may be thrown inside Java code without the JVM exiting.
- **CPU shares are per container (review r1, N9):** each RouteMaker container weighs about 20 against 100 for a
  container or service that sets nothing, but there are nine of them, so when several are busy at once (two plans
  hitting the api, the routers and postgis) RouteMaker's total weight can reach about 180. Other sites still get a
  guaranteed share; "they win" holds per container, not in aggregate. If the owner wants a firmer yield, lower
  `cpu_shares` to 256 (weight about 10) in `compose.beta.yaml`.
- **Accounts:** the beta has its own, none from home (OWNER-DECISIONS 367.3). Data updates (`db --update-data`) never touch
  them; only `db --replace-db --delete-beta-accounts` or rollback B/C to a dump from before they existed removes them.
- **Backups:** the worker writes a nightly dump to `$RM_DATA/backups` (seven kept, or as few as three once OPERATIONS.md's "Fewer backups on the server" is switched on; about 200 MB each, without the
  `BACKUP_EXCLUDED_TABLES` in `config/procrastinate.py`: both session tables, client-address rows and caches). Dumps
  written before v0.7.0 still carry Django's session table, so the release flushes the beta's sessions once. The owner's PC pulls a copy of each every night, and restoring one on the beta has its own procedure (docs/OPERATIONS.md, "Off-box copies of beta backups" and "Restoring beta's database from a backup").
- **Reboot:** containers restart with Docker (`unless-stopped`). `RESTART_POLICY` stays unset in `.env`, because
  `no` is the home Docker Desktop machine's setting: `beta-compose.sh` refuses a value other than empty or
  `unless-stopped` in `.env` and in the shell, and the checker refuses it in `.env` and in the rendered config.
- **Reboot and a late `/data`:** `/data` is mounted `nofail` and Docker's own storage may be on the root disk
  (step 1's `DockerRootDir`), so Docker can start, and restart the containers, before `/data` is mounted. Every
  RouteMaker bind mount has `create_host_path: false` (`compose.beta.yaml`, "Bind mounts never create their
  source"), so the engine refuses to start a container whose source is missing instead of handing it an empty
  directory on the root disk (where postgis would initialise an empty database). If `/data` was late, the
  RouteMaker containers are down and `docker ps -a` and `docker inspect` show
  `bind source path does not exist`. Once `findmnt /data` shows it mounted, start them in step 8's order:
  `scripts/beta/beta-compose.sh up -d postgis`, wait for healthy, then
  `scripts/beta/beta-compose.sh up -d photon valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend`
  and `scripts/beta/beta-compose.sh up -d api worker`. The host-side fix (a systemd drop-in for `docker.service`
  with `After=data.mount` and `RequiresMountsFor=/data`) is the owner's call: report the event, and never apply
  that drop-in yourself.
- **Debug stays off.** `make-env.sh` never writes `DJANGO_DEBUG`, so the containers run with it off.
  `beta-compose.sh` refuses a non-empty `DJANGO_DEBUG` in `.env` and in the shell, and the checker refuses it in
  `.env` and in the rendered config. Do not add it to `.env`, even to chase a fault: read `beta-compose.sh logs api`.
- **The shell does not reach compose.** `beta-compose.sh` runs compose with only `PATH`, `HOME`, `DOCKER_HOST` and
  `DOCKER_CONFIG` from your environment (the gate renders with the same four), so every setting comes from `.env`.
  Exporting `DATA_ROOT`, `TAG` or a `BETA_...` value in your shell changes nothing; edit `.env` and rerun the gate.
- **Logs:** `scripts/beta/beta-compose.sh logs --tail 100 api`. Access logs carry no query strings or addresses by design:
  the api's gunicorn log and nginx's `/var/log/nginx/rmbeta-access.log` keep the method, the path, the status and the time,
  with no query string, no client address and no tester name. Many api paths hold a place in their query or path
  (`/api/reverse`, `/api/geocode`, `/api/segment-info`, the transit and bikeshare look-ups, Review's, the connector's
  `/api/scenic-roads`, ...), so every `/api/` path logs nginx errors at `crit` only, to `/var/log/nginx/rmbeta-error.log`
  (a new endpoint is covered without a template change), so
  a 502 or 504 there leaves no error-log line; `rmbeta-access.log` still shows the status and the time (about 0 s:
  the api was down; about 75 s: it timed out), and for a 502 the api's own log usually has nothing, because the
  request never reached it. The time in the nginx and gunicorn logs is the whole request's, not one router call's. A
  ride's or a shared route's link id, the GPX token and a map tile's z/x/y are logged as `:id`, `:token` and `:zxy`
  (v0.15.0; docs/OPERATIONS.md, "What the server logs keep"), and `/s/` and `location /` (the tiles) log errors at
  `crit` only too. Upstream errors on the site's other paths (static files, the base map) still go to the host's own
  nginx error log, with the request line (those paths carry no location or id).
  PostgreSQL logs a failed statement's error without the statement or its values.
- **No rebuild runs here.** There is no rebuild container, and `WEEKLY_REBUILD_PAUSED=1` is set so that a rebuild
  worker started by mistake would only record a pause. New routing data always comes from home as a bundle. Expected,
  and not a fault: the worker's schedule still queues the weekly tick, and with no rebuild worker to take it one
  `weekly_rebuild` job waits on the `rebuild` queue (its queueing lock keeps it to one). `check_operations` and
  the admin's operations page list `weekly_rebuild` as **paused**, not stale, while `WEEKLY_REBUILD_PAUSED` is set
  (from v0.7.0; before it, they called it stale from about eight days after setup), and the free-space check drops
  the rebuild's 20 GiB floor. Do not start a rebuild worker to clear the waiting job. **Never run `run_rebuild_now` here** (for example `beta-compose.sh exec worker ./manage.py
  run_rebuild_now`): a hand-fired rebuild ignores the pause by design, and the wrapper does not catch it.
- **`scripts/boot/` is for the home machine only.** Never install its unit or run `start-stack.sh` here (step 1).
- **What the bundle holds** (sizes measured 2026-10-04): the four routing graphs' `tiles.tar` and sqlite files 2.2 GB
  (standard 611 MB, no-trail 450 MB, ebike 611 MB, weekend 611 MB), the Photon index 742 MB, elevation 310 MB, the base map
  298 MB, the database dump 207 MB (that figure still held the stress-tile cache, which is no longer shipped, so it is
  smaller now), the front end 3 MB: about 3.74 GiB in 1259 files, checksummed one by one. The transit schedule, once
  built, is one JSON file. With `--pack-graphs`, `tiles/shared/<build>/` takes the place of every `tiles.tar`.
