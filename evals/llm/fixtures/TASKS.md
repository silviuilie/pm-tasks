# Tasks

> tasks-md v0.1 — format: references/spec.md. Everything in this file is
> invented (a small bookshop with one server); it is test data for eval.py.
> The `*-notes.md` files are history and design notes; new work goes here.

## Active

- [ ] **T-004 SSH keys for the other devices** - infra
  - verify: host: grep -q ' device:laptop$' ~/.ssh/authorized_keys
  - verify: host: grep -q ' device:desktop$' ~/.ssh/authorized_keys
  - verify: host: grep -q ' device:phone$' ~/.ssh/authorized_keys
  - notes: use exactly these labels with add-key.sh. One key per device,
    never copy private keys. On each device `ssh-keygen -t ed25519 -C <device>`
    (with a passphrase), then from an authorized machine
    `ops/add-key.sh <device> <file.pub>`. Password login is off since
    2026-11-03, so a device without a key can't reach the host. Revoke:
    `ops/add-key.sh --remove <device>`. The office machine has two keys; once
    ops.conf points at the new one, remove the old one.

- [ ] **T-008 Reboot into the installed kernel** - infra
  - verify: host: test ! -f /var/run/reboot-required
  - notes: a newer kernel is installed but not running. Reboot outside the
    03:00 import; the VPN, the firewall and the user units start at boot;
    check with check-status.sh afterwards. infra-notes.md §2.

- [ ] **T-009 Catalogue import from example.org fails** - import, since 2026-10-02
  - verify: host: curl -s -m 20 'http://127.0.0.1:7001/export?source=suppliers&weeks=1' | python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if any(x['domain']=='example.org' and x['failures']==0 for g in d['groups'] for x in g.get('domains', [])) else 1)"
  - notes: 20 consecutive IMPORT_TIMEOUT on 2026-11-20, last success
    2026-10-01, still attempted every night. Also listed in retired.json, yet
    the importer still tries it, so check which path doesn't read that file.
    The only supplier whose new titles we're actually losing.
    **Root cause (2026-11-20):** not the supplier. The importer posts the page
    it already downloaded to the parser's /parse, but the host runs an older
    parser/app.py (`deploy.sh` copies parser/ only with --with-parser), which
    ignores the posted page, downloads it again and gets 429 after ~60 s; the
    importer's 30 s timeout throws. Reproduced by posting a saved page to the
    host's /parse: 429 in 60 s, twice. Fix: sync parser/app.py and restart the
    parser only. /details has the same gap and would fail next.

- [ ] **T-010 Write the updated retired.json to the host** - import
  - verify: host: grep -q '"lastSeenAt"' ~/shop/config/retired.json
  - notes: the host owns retired.json (deploy.sh doesn't push it). The entry
    for books.example.net changed in the repo (reason moved, domain,
    lastSeenAt); the host copy still has the old entry, and the next
    ops/pull-retired.sh would overwrite the local edit. Write it outside the
    Sunday 05:00 retry job (the only time the host writes it), after checking
    the host copy is unchanged since the last pull.

- [ ] **T-011 shop-app-server.service is failed** - app
  - verify: host: systemctl --user is-active --quiet shop-app-server.service
  - notes: serves the phone app's installer on 10.8.0.1:8095 (python
    http.server from ~/shop-app/files, ops/serve-app.sh); found failed
    (killed, TERM) on 2026-11-20. The firewall already allows 8095 on vpn0.
    Maybe meant to run only during an update; if so, make it on-demand and
    drop this task.

- [ ] **T-012 Review supplier entries already retired in retired.json** - import
  - verify: manual: each suppliers.json entry whose domain is in retired.json (2026-11-20) is removed, re-pointed, or kept on purpose
  - notes: mostly retired automatically (7+ consecutive failures); they're
    skipped every night. Start with the dashboard's "recoverable" list
    (one.example.com, two.example.com, three.example.com, ...). Also a few
    that import-notes.md had confirmed working (four.example.com,
    five.example.com). six.example.com could be re-pointed to its feed.

- [ ] **T-013 Status card: show retired and paused suppliers** - monitoring
  - verify: repo: grep -qiE 'retired|paused' monitor/status_card.py
  - notes: notes.md "Not yet implemented" item 2; monitor/README.md.

- [ ] **T-014 Schedule the monitoring script** - monitoring
  - verify: repo: ls systemd/*.timer
  - notes: notes.md item 3 (leaning: systemd timer + a script polling
    /health-summary); monitor/README.md. Could also run `tasks check`.

- [ ] **T-015 Importer sends run events to shop-ops** - monitoring
  - verify: repo: grep -rq 'events/run-' src/main
  - notes: shop-ops accepts POST /events/run-started|finished (ops/api.py)
    but nothing calls it. monitor/between-runs.md step 2, which also lists an
    ops section on the dashboard and replacing pause-trial.sh with a setting.

- [ ] **T-016 Phone approval notification: show the group** - app
  - verify: manual: an approval notification reads like "shop.example.org · north-branch"
  - notes: shop-android OrderNotifier.kt sets the title from the domain only;
    the group is in the request's tags. app-notes.md §2.

- [ ] **T-017 Deploy stamps on the host + drift check** - infra
  - verify: host: test -f ~/shop/.deployed/parser.json
  - verify: host: test -f ~/shop/deploys.jsonl
  - notes: T-009's root cause was a parser deploy that never happened, and
    nothing showed the host was behind the repo. Each deploy script
    (deploy.sh, deploy-app.sh, deploy-ops.sh) writes
    ~/shop/.deployed/<component>.json (commit, time, who: user/agent, files)
    and appends a line to ~/shop/deploys.jsonl. Then a read-only drift check
    per component (stamp commit == `git log -1 --format=%h -- <dir>`),
    runnable by `tasks check` and later the monitoring script. Also: deploys
    only through the logged scripts; ops/logs/ is on one machine and
    gitignored, so the stamp on the host is what others can see.

## Waiting On

- [ ] **T-006 One week of normal use after hardening** - infra, since 2026-11-20, due 2026-11-27
  - verify: manual: no SSH/VPN/deploy problems between 2026-11-20 and 2026-11-27
  - notes: things to notice: deploys, remote actions, phone sync, the
    dashboard over the VPN, the 03:00 imports.

- [ ] **T-007 SSH only over the VPN (close public port 22)** - infra
  - blocked-by: T-004, T-006
  - verify: local: ! nc -z -G 5 203.0.113.10 22
  - verify: local: nc -z -G 5 10.8.0.1 22
  - notes: every device that deploys must be a VPN peer first. Apply:
    `ufw allow in on vpn0 to 10.8.0.1 port 22 proto tcp`, then
    `ufw delete allow 22/tcp`, with a timer that undoes it unless confirmed
    (ops/actions/setup-firewall.sh does the same); the `shop` alias HostName
    becomes 10.8.0.1. Rollback, cheapest first: (1) tunnel works: ssh over it,
    `sudo ufw allow 22/tcp`. (2) no SSH at all: the provider's rescue system →
    mount the root disk → set ENABLED=no in etc/ufw/ufw.conf → `reboot`.

## Someday

## Done

- [x] ~~**T-005 Rotate the sudo password**~~ (2026-11-20) - infra
  - verify: manual: the sudo password was changed after 2026-11-20
  - notes: since T-003 it's only used for sudo. Change with `passwd` on the
    host, then update the password manager.
  - confirmed: manual by user 2026-11-20

- [x] ~~**T-001 Disable avahi on the shop host**~~ (2026-11-20) - infra
  - verify: host: ! systemctl is-active --quiet avahi-daemon.socket
  - verify: host: ! ss -ulnH | grep -q ':5353 '
  - notes: ops/actions/disable-avahi.sh (stopped, disabled, masked). Nothing
    used it; it listened on 0.0.0.0:5353.

- [x] ~~**T-002 Default-deny firewall on the shop host**~~ (2026-11-20) - infra
  - verify: host: grep -q '^ENABLED=yes' /etc/ufw/ufw.conf
  - notes: ops/actions/setup-firewall.sh + confirm-firewall.sh (a timer undoes
    it unless a new connection passed the checks). Open: SSH, the VPN, and on
    vpn0 only 10.8.0.1:7003 (sync) and :8095 (app installer). Undo:
    `sudo ufw disable`.

- [x] ~~**T-003 SSH: keys only, no root login**~~ (2026-11-20) - infra
  - verify: host: grep -q '^PasswordAuthentication no' /etc/ssh/sshd_config.d/10-hardening.conf
  - verify: host: grep -q '^PermitRootLogin no' /etc/ssh/sshd_config.d/10-hardening.conf
  - notes: ops/actions/harden-sshd.sh + confirm-sshd.sh. Deploy scripts use the
    key. fail2ban dropped (not needed with keys only). Undo:
    `sudo rm /etc/ssh/sshd_config.d/10-hardening.conf && sudo systemctl reload ssh`.

## Runners

- host: ssh -o BatchMode=yes shop.invalid bash -s
