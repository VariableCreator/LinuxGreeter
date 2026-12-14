# SDDM Greeter with HM Login (oidc-login)

Extension of the SDDM Greeter with a “HM Login” button.
This starts the web browser `oidc-login`, which performs
the OIDC login against `https://login.cs.hm.edu/labaccess`.

After successful login the following happens:
1. Network/Root release: `sudo /opt/oidc-login/check-and-grant.py <cookie>`
   enables network access and root privileges. *If the
   script is not present on the system, this step is skipped.*
2. Session Admin Account: The HM credentials (username + password) used in the
   login form are captured and a local account with sudo rights is created.
   The user logs into the Greeter with this account. The account will be connected to LRZ Cloud Storage and get the OIDC cookies from the login process copied to Firefox.

The account can be configured as temporary via config. It then does:
- Logout → PAM hook deletes the account (including home directory).
- Crash/restart without logout → Boot cleanup (`Xsetup`) removes all remnants.

## Installation

Generally: SDDM must be installed (it is standard on KDE; otherwise e.g. `sudo apt install sddm`). Only then does `install.sh` run correctly.

The QML plugin is built against the Qt version of the SDDM Greeter. Which Qt packages you need depends on your
distribution version:

**Qt5 Greeter (e.g. Ubuntu ≤ 24.04)** (Plugin = Qt5, Browser `oidc-login` = Qt6 → both needed):

```bash
# Build tools (one time)
sudo apt install build-essential cmake pkg-config \
                 qtbase5-dev qtdeclarative5-dev \
                 qt6-base-dev qt6-webengine-dev qt6-webchannel-dev \
                 qt6-tools-dev qt6-l10n-tools \
                 libxkbfile-dev libxkbcommon-dev xkb-data
```

**Debian 13 trixie / Ubuntu ≥ 25.10 / 26 – SDDM Greeter is Qt6** (Plugin = Qt6, Browser = Qt6 → only Qt6 needed):

```bash
# Build tools (one time)
sudo apt install build-essential cmake pkg-config \
                 qt6-base-dev qt6-declarative-dev \
                 qt6-webengine-dev qt6-webchannel-dev \
                 qt6-tools-dev qt6-l10n-tools \
                 libxkbfile-dev libxkbcommon-dev xkb-data
```

**Fedora 40+ / RHEL 9+ – SDDM Greeter is Qt6**:

```bash
# Build tools (one time)
sudo dnf install gcc-c++ cmake pkgconfig \
                 qt6-qtbase-devel qt6-qtdeclarative-devel \
                 qt6-qtwebengine-devel qt6-qtwebchannel-devel qt6-qttools-devel \
                 libxkbfile-devel libxkbcommon-devel
```

Then build and install:

```bash
# Build theme + plugin + session account helper, install and activate
sudo ./install.sh
```

`install.sh` does the following:
1. detects the Qt version of the SDDM Greeter and builds the QML plugin `GreeterProcess` with this version,
2. installs it to `$(qmake -query QT_INSTALL_QML)/GreeterProcess`,
3. copies the theme to `/usr/share/sddm/themes/maya-hm`,
4. builds `oidc-login` and installs it to `/usr/bin/oidc-login`,
5. activates the theme via `/etc/sddm.conf.d/99-maya-hm.conf`,
6. installs `oidc-session-account`, `oidc-session-cleanup`, `oidc-session-lockdown`
   and the `oidc-session-verify` session probe to `/usr/local/sbin`,
7. creates the sudoers rules for user `sddm`,
8. adds the PAM logout hook to the SDDM PAM services,
9. creates the tracking directory `/etc/oidc-login/` and the config,
10. installs the SSO cookie helper and the LRZ network drive helper,
11. ensures the Gio/GVFS stack for the network drive,
12. installs the login-script dispatcher (`/etc/autoexec.d`), the credential
    worker `oidc-cred` (root-owned grants, enforced consumer count) and the
    single autostart entry that starts them.

Options: `--qt 5|6` (force Qt variant, e.g. `sudo ./install.sh --qt 6`) and `--uninstall` (removes everything and
restores the previous display manager).

## Configuration File: `/etc/oidc-login/oidc-login.conf`

All relevant variables are in this config file. Configure and run install.sh.

## OIDC Account Creation Behaviour

| Situation | Behaviour |
|-----------|-----------|
| Name free | Tracked, `useradd -m` (GECOS marker), Admin group, `chpasswd` |
| Name exists as tracked session account | Takeover: password updated, SSO cookies refreshed |
| Name exists as real account (not tracked by us) | session account created as `<name>-hm` (then `<name>-hm2`, … up to `<name>-hm20`) |

## Account Removal
`delete-user` deletes only tracked session accounts (account, home, tracking
entry); `cleanup-all` does that for all at once and keeps persistent
accounts (`OIDC_SESSION_TEMPORARY=false`) – use `cleanup-all --force` to delete
those too.

```bash
sudo /usr/local/sbin/oidc-session-account delete-user k12345
sudo /usr/local/sbin/oidc-session-account cleanup-all           # keeps persistent
sudo /usr/local/sbin/oidc-session-account cleanup-all --force   # deletes all
```

Running sessions and not tracked accounts remain untouched.

## Adding Custom Login Scripts (`/etc/autoexec.d`)

Graphical logins for HM session accounts automatically run `/usr/local/bin/oidc-autoexec`. It implements a `run-parts`-style runner over `/etc/autoexec.d` that executes all valid scripts in parallel as the logged-in session user, with a per-script timeout (`OIDC_AUTOEXEC_TIMEOUT`, default `120` s) and private log files under `~/.cache/oidc-login/logs/<script>.log` (mode `0600`).

Secrets are not exported into the environment or readable directly by the user. Instead, scripts that need the captured HM/LRZ password or HM SSO cookies request them through `/usr/local/bin/oidc-cred`.

### 1. Script requirements

Both `oidc-autoexec` and `oidc-cred` enforce the following rules on every file in `/etc/autoexec.d`:

* **Regular file directly in `/etc/autoexec.d`** — symlinks and subdirectories are ignored.
* **Owned by `root:root`, executable, and not group/world writable** — install with mode `0755` (`sudo install -m 0755 -o root -g root <file> /etc/autoexec.d/<name>`).
* **`run-parts`-compatible filename** — only `[A-Za-z0-9_.-]+` (no spaces or special characters).
* **Do not use `exec` in wrapper scripts that call `oidc-cred`** — `oidc-cred` authorizes callers by walking `/proc/<pid>/stat` upward to a trusted root-owned file in `/etc/autoexec.d`. Replacing the wrapper process with `exec /usr/local/bin/my-helper` breaks that ancestry chain and causes `oidc-cred` to deny access. Call `/usr/local/bin/my-helper "$@"` followed by `exit $?` instead (see `session-helpers/10-oidc-cloud-mount`).
* **Detached background processes** cannot call `oidc-cred` after their `/etc/autoexec.d` parent exits. Fetch the secret before detaching and pass it via `stdin`.

### 2. Declaring credentials & configuring `install.sh`

`install.sh` refuses to finish if the number of scripts in `/etc/autoexec.d` declaring a secret disagrees with the configured consumer limit.

* **If your script does NOT use credentials or cookies:** No declaration comment or config change is needed.
* **If your script DOES use credentials and/or cookies:**
  1. **Add a header comment** inside your script in `/etc/autoexec.d` declaring which secret(s) it consumes:
     ```sh
     # oidc-cred: cloud-storage
     ```
     ```sh
     # oidc-cred: sso-cookies
     ```
     Or comma-separated if a single script consumes both:
     ```sh
     # oidc-cred: cloud-storage,sso-cookies
     ```
  2. **Update the consumer count in `config/oidc-login.conf`** to match the **total** number of scripts in `/etc/autoexec.d` declaring that secret (including the two shipped scripts `10-oidc-cloud-mount` and `20-oidc-sso-cookie`):
     ```ini
     # Example: 10-oidc-cloud-mount + 1 custom script using cloud-storage
     OIDC_CRED_CONSUMES_CLOUD=2

     # Example: 20-oidc-sso-cookie + 1 custom script using sso-cookies
     OIDC_CRED_CONSUMES_SSO=2
     ```
  3. **Re-run `sudo ./install.sh`**.

> `install.sh` only overwrites its own `10-oidc-cloud-mount` and `20-oidc-sso-cookie` entries — custom scripts placed in `/etc/autoexec.d` are preserved across reinstalls.

### 3. Using `oidc-cred` and grant payload formats

Authorized scripts interact with `/usr/local/bin/oidc-cred`:

| Command | Behavior |
|---|---|
| `oidc-cred get <secret>` | Claims `<secret>` (`cloud-storage` or `sso-cookies`) for this script and writes the raw payload to `stdout`. Exit `0` = ok, `1` = unavailable/denied (treat as fail-soft), `4` = broker unavailable. |
| `oidc-cred done <secret>` | Marks this script's claim as completed. Once all `OIDC_CRED_CONSUMES_*` scripts report `done`, the grant file in `/run/oidc-login/grants/<account>/` is deleted immediately. |
| `oidc-cred release <secret>` | Releases the claim without consuming the slot (use when an attempt failed transiently, e.g. network down). |
| `oidc-cred status` | Shows claim counts and state for the current account. |

If you write your new login script in Python, you do not need to call `/usr/local/bin/oidc-cred` manually. A wrapper (used by `oidc-cloud-mount` and `oidc-sso-cookie` themselves) is already installed at `/etc/oidc-login/oidc_cred.py`. It handles calling `oidc-cred`, timeouts, and quiet error handling for you — returning `bytes` on success or `None` when no grant is available so your script can fail soft cleanly:

```python
import sys
sys.path.insert(0, "/etc/oidc-login")
from oidc_cred import cred_get, cred_finish

payload = cred_get("cloud-storage")
# ... use payload ...
cred_finish("cloud-storage", used=True)  # True -> done, False -> release
```

#### Payload format: `cloud-storage`

Three `key=value` lines (Base64 is used for safe line framing):

```text
user_b64=<base64 of HM username>
lrz_user=<LRZ login, e.g. hm-k12345>
pass_b64=<base64 of HM/LRZ password>
```

#### Payload format: `sso-cookies`

One tab-separated (`\t`) line per captured cookie (up to 32 lines):

```text
<name_b64>	<value_b64>	<host>	<path>	<expiry>	<secure>	<httponly>
```

`expiry` is a Unix timestamp in seconds (`0` for session cookies); `secure` and `httponly` are `0` or `1`.

### 4. Examples

#### Example A: Plain login script (no credentials)

No `# oidc-cred:` header and no change to `config/oidc-login.conf` required:

```bash
#!/bin/sh
# /etc/autoexec.d/30-welcome-dir
mkdir -p "$HOME/Workspace"
```

```bash
sudo install -m 0755 -o root -g root 30-welcome-dir /etc/autoexec.d/30-welcome-dir
```

#### Example B: Shell script using `cloud-storage` (username + password)

```bash
#!/bin/bash
# /etc/autoexec.d/30-custom-vpn
# oidc-cred: cloud-storage
set -euo pipefail

payload="$(/usr/local/bin/oidc-cred get cloud-storage)" || exit 0

hm_user=""
lrz_user=""
hm_pass=""
while IFS='=' read -r k v; do
    case "$k" in
        user_b64) hm_user="$(printf '%s' "$v" | base64 -d)" ;;
        lrz_user) lrz_user="$v" ;;
        pass_b64) hm_pass="$(printf '%s' "$v" | base64 -d)" ;;
    esac
done <<< "$payload"
unset payload

# Pass secrets via stdin
if printf '%s\n' "$hm_pass" | /usr/local/bin/my-vpn-connect --user "$hm_user"; then
    unset hm_pass
    /usr/local/bin/oidc-cred done cloud-storage
else
    unset hm_pass
    /usr/local/bin/oidc-cred release cloud-storage
fi
```

Install the script, configure `OIDC_CRED_CONSUMES_CLOUD=2` in `config/oidc-login.conf`, and run `sudo ./install.sh`:

```bash
sudo install -m 0755 -o root -g root 30-custom-vpn /etc/autoexec.d/30-custom-vpn
# Set OIDC_CRED_CONSUMES_CLOUD=2 in config/oidc-login.conf, then:
sudo ./install.sh
```

#### Example C: Python script using `sso-cookies`

```python
#!/usr/bin/env python3
# /etc/autoexec.d/40-custom-sso-import
# oidc-cred: sso-cookies
import base64
import sys

sys.path.insert(0, "/etc/oidc-login")
from oidc_cred import cred_get, cred_finish

raw = cred_get("sso-cookies")
if not raw:
    sys.exit(0)  # fail-soft when no grant is available

cookies = []
for line in raw.decode("utf-8", "replace").splitlines():
    parts = line.split("\t")
    if len(parts) < 7:
        continue
    cookies.append({
        "name": base64.b64decode(parts[0]).decode("utf-8", "replace"),
        "value": base64.b64decode(parts[1]).decode("utf-8", "replace"),
        "host": parts[2],
        "path": parts[3],
        "expiry": int(parts[4] or 0),
        "secure": parts[5] == "1",
        "httponly": parts[6] == "1",
    })

ok = True
try:
    # Import `cookies` into your target browser or tool here
    pass
except Exception:
    ok = False
finally:
    cred_finish("sso-cookies", used=ok)
```

Install the script, configure `OIDC_CRED_CONSUMES_SSO=2` in `config/oidc-login.conf`, and run `sudo ./install.sh`:

```bash
sudo install -m 0755 -o root -g root 40-custom-sso-import /etc/autoexec.d/40-custom-sso-import
# Set OIDC_CRED_CONSUMES_SSO=2 in config/oidc-login.conf, then:
sudo ./install.sh
```

## Directories

| Path                                   | Content                                              |
|----------------------------------------|-----------------------------------------------------|
| `sddm-theme/`                          | Theme maya-hm  |
| `greeter-process/`                     | Qt5-/Qt6-QML-Plugin |
| `session-account/`                     | Root scripts  |
| `session-helpers/`                     | Login-script dispatcher (`oidc-autoexec`), credential worker (`oidc-cred`) and the `/etc/autoexec.d` entries |
| `selinux/`                             | SELinux policy for Fedora |
| `oidc-login/`                          | The browser application          |
| `cloud-mount/`                         | Helper: maps LRZ Cloud Storage as network drive |
| `sso-cookie/`                          | Helper: imports SSO cookies spoofed during HM login into Firefox |
| `install.sh`                           | Build + Installation + Activation                  |

## Flow: HM Login and Account Creation (Sequence Diagram)

From clicking “HM Login” to the finished session account.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant T as Theme Main.qml
    participant P as GreeterProcess Plugin
    participant O as oidc-login Browser
    participant W as CredentialBridge + Capture-JS
    participant H as HM Login Server
    participant C as check-and-grant.py via sudo
    participant A as oidc-session-account via sudo
    participant S as SDDM + PAM

    U->>T: Click on "HM Login"
    T->>T: launchHmLogin: instance already running? then abort
    T->>P: set program/arguments, Process.start()
    P->>O: QProcess starts /usr/bin/oidc-login as user sddm
    O->>O: Window fullscreen, WebChannel bridge and capture script registered
    O->>O: target page reached - cookieAdded watcher installed
    O->>H: HTTPS GET start URL login.cs.hm.edu/labaccess
    H-->>O: Login page stage 1 - ID
    U->>H: Enter ID, password and optionally 2FA and submit
    H-->>W: Form events of the login page
    W-->>O: j_username/j_password exactly captured
    Note over U,O: Before the cookie, abort possible at any time - Exit 3
    H-->>O: Set-Cookie mod_auth_openidc_session
    O->>O: Cookie name matches - reactOnSessionCookieFound (only on first event)
    O-->>T: postLoginStarted - Cancel button disabled
    O->>C: sudo -n /opt/oidc-login/check-and-grant.py COOKIE
    C-->>O: Exit 0 = network release active, otherwise no dialog (account creation omitted)
    O->>W: username() and password() read from bridge
    alt Credentials incomplete
        O-->>T: Browser terminated
    else Credentials complete
        O->>A: sudo -n oidc-session-account create
        O->>A: stdin base64(user) TAB base64(pass) + cookies
        A->>H: GET OIDC_VERIFY_URL with the RP cookie (no redirects)
        H-->>A: HTTP 200 = logged in<br/>302/303 = not logged in, 500 = invalid session
        Note over A: Anything but 200 aborts with exit 14/15<br/>BEFORE useradd/chpasswd - nothing is written
        A->>A: Name free: track, useradd -m (GECOS marker), Admin group, chpasswd
        Note over A: Name occupied and ours: update password (takeover)<br/>Name occupied and real account: create own account NAME-hm
        A-->>O: Exit 0 and stdout "OIDC_ACCOUNT: NAME"
        O-->>T: stdout "OIDC_ACCOUNT: NAME" + "OIDC_AUTOLOGIN: user TAB pass", Exit 0, browser window closes
    end
    T->>T: onHmLoginFinished: parse OIDC_AUTOLOGIN, clear buffer (clearHmOutput)
    T->>T: startAutoLogin: prefill maya_username, password not visible
    T->>S: sddm.login(user, pass, session)   [automatic, without click]
    S-->>U: Session starts as local user
```
