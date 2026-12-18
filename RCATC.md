# RCATC.md: the RapidChange remote support clients

## What this fork is for

Support staff take over a customer's PC during an attended session. Two branded RustDesk clients, both connecting
only to our self-hosted RustDesk OSS server, `remote.rapidchangeatc.com`, make up a session:

- **RapidChange Remote Support** (`remote-support`), on the customer's PC: incoming only.
- **RapidChange Support Console** (`support-console`), on the staff PC: outgoing only, so a staff PC can't be
  connected to through it.

This repo builds either one for Windows x64, signs it as Greilick Industries LLC, and leaves it as a workflow
artifact.

It is a fork of `bryangerlach/rdgen`. Upstream is a Django web app that dispatches generator workflows; **we use none
of the web app**. Our build is one workflow, `.github/workflows/rcatc-windows.yml`; its `app` input picks which client
to build, and each client's settings live in its own folder under `rcatc/`:

| File | What it holds |
|---|---|
| `rcatc/<app>/client.json` | Server, server key, app and company name, file name, patch switches, brand colors: the values upstream's `secrets.json` carried. |
| `rcatc/<app>/custom.json` | The client's runtime config (`custom_.txt`): direction, locked settings, and for Remote Support the incoming-side permissions. Key names as `generate_custom_client()` in `rdgenerator/views.py` writes them. The package job writes `custom_.txt` with `load_config.py --write-custom` (not from the environment) and `--check-custom` fails the build unless it decodes to the app's `custom.json`, self-testing first that an empty file and a one-character change fail. |
| `rcatc/<app>/icon.png`, `rcatc/logo.png` | `rcatc/<app>/icon.png` is that app's icon; `rcatc/logo.png` is the in-app logo, shared by both apps. |
| `rcatc/scripts/` | `load_config.py --app <app>` (turns that app's two JSON files into the build's environment, with upstream's defaults, and cross-checks them), `resize_icons.py` (the icon files, with Pillow pinned in `requirements-icons.txt`) and the signing scripts. |

`<app>` is `remote-support` or `support-console`. The two `client.json` files differ only in `appname` and
`filename`; server, key, company name, links and theme colors must stay the same in both.

What **Remote Support** does: it only accepts incoming sessions (`conn-type: incoming`); the customer clicks to accept
every session (`approve-mode: click`); there is no permanent password; settings are locked; the update notice for
stock RustDesk is removed; the supporter may hide the customer's wallpaper during a session
(`allow-remove-wallpaper`); the theme follows the system with our brand colors. Its website link is
`https://rapidchangeatc.com` (`urlLink`) and its download link `https://lab.rapidchangeatc.com/support`
(`downloadLink`), until a public download page exists.

What **Support Console** does: it only makes outgoing sessions (`conn-type: outgoing`): it never registers with the
server or listens for connections, and its msi installs no service. Settings are locked; the ID server and key are
built in and also locked in `custom.json` (`override-settings`: `custom-rendezvous-server`, `key`). It carries none
of Remote Support's incoming-side settings (permissions, approve mode, LAN discovery, direct IP, verification
method), which an outgoing-only client never reads. Logo, theme, company name and links are Remote Support's.

`load_config.py` cross-checks each `custom.json` against its `client.json`: an incoming one must set
`custom-rendezvous-server` to the server, an outgoing one must set `custom-rendezvous-server` and `key` to the server
and key, and any other `conn-type` (or none) fails the build.

**Both apps can be installed on one PC.** RustDesk keys its config folder, IPC pipe, Windows service, install folder,
uninstall and file-type registry keys, URL scheme, tray mutex and firewall rules to the app name in `custom.json`, and
the msi's UpgradeCode to the exe name, so different names keep the two apart.

**`app-name` has no spaces and equals `filename`** (`RapidChangeRemoteSupport`, `RapidChangeSupportConsole`);
`load_config.py` fails the build otherwise. RustDesk's in-app Install rejects a name with a space (it passes the
name unquoted to `reg add` and `sc create`), and its "is this installed?" check looks for
`%ProgramFiles%\<app-name>\<app-name>.exe` and the msi's `InstallState\<app-name>` registry key, which the msi
writes under the space-free exe name. With a spaced `app-name` an msi-installed client was never found, so the
Console showed the Install banner.

## Running a build

1. GitHub → **Actions** → **RapidChange remote client (Windows)** → **Run workflow**.
2. **app**: `remote-support` (the default) or `support-console`. Required.
3. **version**: a `rustdesk/rustdesk` tag, e.g. `1.5.4`. Required. **app_version** is optional and overrides the
   version string inside the client.
4. Approve the two signing jobs when GitHub asks (if the `code-signing` environment has a required reviewer).
5. When the run finishes, download the artifact (kept 30 days):
   - `remote-support`: **`rapidchange-remote-support-<version>`**, the signed `RapidChangeRemoteSupport.exe` and
     `RapidChangeRemoteSupport.msi`;
   - `support-console`: **`rapidchange-support-console-<version>`**, the signed `RapidChangeSupportConsole.exe` and
     `RapidChangeSupportConsole.msi`.

One run builds one app; dispatch it once per app.

The first job, **Check the build settings**, stops the run before anything builds if the `app` input is not one of
the two, the server key in that app's `client.json` is empty, or a setting is invalid. The **Sign the files built here** job's summary lists every PE file
in the package, where it came from, and whether it was signed.

## How the build is split

**No step that can request the Azure OIDC token runs third-party code.** The token (`id-token: write`) and the
`code-signing` environment exist only on the two signing jobs, whose steps are limited to `actions/checkout` (this
repo), `actions/download-artifact`, `actions/upload-artifact`, `actions/setup-dotnet`, `azure/login`, our own
`rcatc/scripts/` and two pinned NuGet packages (`Microsoft.Windows.SDK.BuildTools` for `signtool.exe`,
`Microsoft.ArtifactSigning.Client` for the dlib only; each pinned by version and SHA-256 in
`Install-ArtifactSigning.ps1`). Nothing from the RustDesk checkout or a downloaded artifact runs
there; files are only classified, signed and verified.

| Job | Token | Does | Passes on |
|---|---|---|---|
| `config` | no | Checks the settings and version inputs. | — |
| `generate-bridge`, `build-topmostwindow` | no | The Flutter bridge; `WindowInjection.dll`. | `bridge-artifact`, `topmostwindow-artifacts` |
| `build` | no | Everything up to the unsigned app folder, and `CustomActions.dll`. | `unsigned-build`, `package-sources` |
| `sign-inner` | **yes** | Classifies the PE files; signs those built here and `CustomActions.dll`; verifies. | `signed-inner` |
| `package` | no | Packs the self-extracting exe; builds the msi around the signed `CustomActions.dll` without rebuilding it (a SHA-256 check stops the run if it changes). | `unsigned-final` |
| `sign-outer` | **yes** | Signs the final exe and msi; verifies. | `rapidchange-<app>-<version>` (30 days) |

The intermediate artifacts are kept one day.

The custom Flutter engine (`rustdesk/engine`, `main` release) is pinned by SHA-256 in `ENGINE_SHA256` on the build job's engine step. To update it, download the new zip, run `Get-FileHash -Algorithm SHA256`, and change the value, as a deliberate change made alongside a RustDesk version change.

The Flutter SDK is installed by our own `Install flutter` step (not `subosito/flutter-action`, whose `setup.sh` needs `unzip`, missing on some Windows runner images, and still reports success when the extract fails). It downloads `flutter_windows_<FLUTTER_VERSION>-stable.zip` from Google's release storage and checks it against `FLUTTER_SHA256` on that step. The pin sits beside the engine pin, and a Flutter version change updates `FLUTTER_VERSION`, `FLUTTER_SHA256` (from `releases_windows.json`, confirmed by hashing the zip) and the engine pin together.

## Before the first build

1. **Azure.** On the app registration the signing uses (the one `RCATC.Services` signs Lab with), add a federated
   credential: issuer `https://token.actions.githubusercontent.com`, subject
   `repo:greilick-industries/rcatc-remote-client:environment:code-signing`, audience `api://AzureADTokenExchange`.
   The app's service principal needs the **Artifact Signing Certificate Profile Signer** role (formerly "Trusted
   Signing Certificate Profile Signer") on the certificate profile or its account; it already has it if Lab signs
   with the same profile.
2. **This repo: the `code-signing` environment**, with
   - secrets `SIGNING_AZURE_CLIENT_ID`, `SIGNING_AZURE_TENANT_ID`, `SIGNING_AZURE_SUBSCRIPTION_ID`;
   - variables `SIGNING_ENDPOINT` (e.g. `https://eus.codesigning.azure.net`, matching the account's region),
     `SIGNING_ACCOUNT_NAME`, `SIGNING_PROFILE_NAME`.
   Same values as RCATC.Services' `code-signing` environment. Under **Deployment branches**, allow `master` only.
   Optionally add James as a **required reviewer**: that means one approval per signing job, so two per build.
3. **Enable Actions** on this repo.
4. **The server key**: copy `id_ed25519.pub` from the RustDesk server into `"key"` in both
   `rcatc/remote-support/client.json` and `rcatc/support-console/client.json`, and into `override-settings.key` in
   `rcatc/support-console/custom.json`, and commit them. It is the server's public key, not a secret.
5. **The icons and logo**: each app has its own icon, `rcatc/<app>/icon.png`, and both share `rcatc/logo.png`; all are
   the real artwork. Each icon must be square and 256 px or larger; `resize_icons.py` stops the build otherwise.

## Taking an upstream merge

Upstream changes reach our build only by hand. After merging `bryangerlach/rdgen`:

1. **`.github/patches/`**: read every change. Our workflow runs these files from this repo, so a merged change is
   live in the next build.
2. **`printer-adapter/`**: read every change; our build compiles it and signs the DLL.
3. **`generator-windows.yml`**: diff it against the previous upstream version and port what applies to
   `rcatc-windows.yml`: new build steps, new patch scripts, version bumps (Flutter, Rust, vcpkg, LLVM). Skip
   anything that fetches from the web app, from `bryangerlach/*`, or signs through `SIGN_BASE_URL`. A new build
   step goes in `build` or `package`, never in a signing job; a new `magick` command goes into `resize_icons.py`.
   Don't port seds that point the updater at `downloadLink` (`src/updater.rs`, `update_progress.dart`): it's a link
   only.
4. **`rdgenerator/views.py`, `generate_custom_client()`**: if it changes a key name or a default, update
   both `rcatc/<app>/custom.json` files or `rcatc/scripts/load_config.py` to match.
5. **Actions**: if upstream bumps an action in `bridge.yml` or `third-party-RustDeskTempTopMostWindow.yml`, re-pin it
   to the new tag's full commit SHA. Keep the pins in `rcatc-windows.yml` in step.
6. A new PE file in the package stops the build at **Sign the files built here**; classify it in
   `rcatc/scripts/Get-PackageSignList.ps1` (built here, or downloaded) once James has ruled.
