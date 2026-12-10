# RCATC.md: the RapidChange Remote Support client

## What this fork is for

Support staff take over a customer's PC during an attended session with **RapidChange Remote Support**, a branded
RustDesk client that connects only to our self-hosted RustDesk OSS server, `remote.rapidchangeatc.com`. This repo
builds that client for Windows x64, signs it as Greilick Industries LLC, and leaves it as a workflow artifact.

It is a fork of `bryangerlach/rdgen`. Upstream is a Django web app that dispatches generator workflows; **we use none
of the web app**. Our build is one workflow, `.github/workflows/rcatc-windows.yml`, and its settings live in
`rcatc/`:

| File | What it holds |
|---|---|
| `rcatc/client.json` | Server, server key, app and company name, file name, patch switches, brand colors: the values upstream's `secrets.json` carried. |
| `rcatc/custom.json` | The client's runtime config (`custom_.txt`): incoming-only, click-to-accept, one-time password, permissions. Key names as `generate_custom_client()` in `rdgenerator/views.py` writes them. The package job writes `custom_.txt` with `load_config.py --write-custom` (not from the environment) and `--check-custom` fails the build unless it decodes to `custom.json`, self-testing first that an empty file and a one-character change fail. |
| `rcatc/icon.png`, `rcatc/logo.png` | App icon and in-app logo. |
| `rcatc/scripts/` | `load_config.py` (turns the two JSON files into the build's environment, with upstream's defaults), `resize_icons.py` (the icon files, with Pillow pinned in `requirements-icons.txt`) and the signing scripts. |

What the client does: it only accepts incoming sessions (`conn-type: incoming`); the customer clicks to accept every
session (`approve-mode: click`); there is no permanent password; settings are locked; the update notice for stock
RustDesk is removed; the supporter may hide the customer's wallpaper during a session (`allow-remove-wallpaper`);
the theme follows the system with our brand colors. Its website link is `https://rapidchangeatc.com` (`urlLink`) and
its download link `https://lab.rapidchangeatc.com/support` (`downloadLink`), until a public download page exists.

## Running a build

1. GitHub → **Actions** → **RapidChange remote client (Windows)** → **Run workflow**.
2. **version**: a `rustdesk/rustdesk` tag, e.g. `1.5.4`. Required. **app_version** is optional and overrides the
   version string inside the client.
3. Approve the two signing jobs when GitHub asks (if the `code-signing` environment has a required reviewer).
4. When the run finishes, download the artifact **`rapidchange-remote-support-<version>`** (kept 30 days): the signed
   `RapidChangeRemoteSupport.exe` and `RapidChangeRemoteSupport.msi`.

The first job, **Check the build settings**, stops the run before anything builds if the server key in
`client.json` is empty or a setting is invalid. The **Sign the files built here** job's summary lists every PE file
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
| `sign-outer` | **yes** | Signs the final exe and msi; verifies. | `rapidchange-remote-support-<version>` (30 days) |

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
4. **The server key**: copy `id_ed25519.pub` from the RustDesk server into `"key"` in `rcatc/client.json` and
   commit it. It is the server's public key, not a secret.
5. **The icon and logo**: `rcatc/icon.png` and `rcatc/logo.png` are the real artwork. The icon must be square and
   256 px or larger; `resize_icons.py` stops the build otherwise.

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
   `rcatc/custom.json` or `rcatc/scripts/load_config.py` to match.
5. **Actions**: if upstream bumps an action in `bridge.yml` or `third-party-RustDeskTempTopMostWindow.yml`, re-pin it
   to the new tag's full commit SHA. Keep the pins in `rcatc-windows.yml` in step.
6. A new PE file in the package stops the build at **Sign the files built here**; classify it in
   `rcatc/scripts/Get-PackageSignList.ps1` (built here, or downloaded) once James has ruled.
