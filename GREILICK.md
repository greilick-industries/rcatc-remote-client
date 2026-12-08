# GREILICK.md: the RapidChange Remote Support client

## What this fork is for

Support staff take over a customer's PC during an attended session with **RapidChange Remote Support**, a branded
RustDesk client that connects only to our self-hosted RustDesk OSS server, `remote.rapidchangeatc.com`. This repo
builds that client for Windows x64, signs it as Greilick Industries LLC, and leaves it as a workflow artifact.

It is a fork of `bryangerlach/rdgen`. Upstream is a Django web app that dispatches generator workflows; **we use none
of the web app**. Our build is one workflow, `.github/workflows/greilick-windows.yml`, and its settings live in
`greilick/`:

| File | What it holds |
|---|---|
| `greilick/client.json` | Server, server key, app and company name, file name, patch switches, brand colors: the values upstream's `secrets.json` carried. |
| `greilick/custom.json` | The client's runtime config (`custom_.txt`): incoming-only, click-to-accept, one-time password, permissions. Key names as `generate_custom_client()` in `rdgenerator/views.py` writes them. |
| `greilick/icon.png`, `greilick/logo.png` | App icon and in-app logo. |
| `greilick/scripts/` | `load_config.py` (turns the two JSON files into the build's environment, with upstream's defaults) and the signing scripts. |

What the client does: it only accepts incoming sessions (`conn-type: incoming`); the customer clicks to accept every
session (`approve-mode: click`); there is no permanent password; settings are locked; the update notice for stock
RustDesk is removed; the theme follows the system with our brand colors.

## Running a build

1. GitHub → **Actions** → **Greilick remote client (Windows)** → **Run workflow**.
2. **version**: a `rustdesk/rustdesk` tag, e.g. `1.5.4`. Required. **app_version** is optional and overrides the
   version string inside the client.
3. When the run finishes, download the artifact **`rapidchange-remote-support-<version>`** (kept 30 days): the signed
   `RapidChangeRemoteSupport.exe` and `RapidChangeRemoteSupport.msi`.

The first job, **Check the build settings**, stops the run before anything builds if the server key in
`client.json` is empty or a setting is invalid. The build job's summary lists every PE file in the package, where it
came from, and whether it was signed.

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
   Same values as RCATC.Services' `code-signing` environment.
3. **Enable Actions** on this repo.
4. **The server key**: copy `id_ed25519.pub` from the RustDesk server into `"key"` in `greilick/client.json` and
   commit it. It is the server's public key, not a secret.
5. **The icon and logo**: `greilick/icon.png` (square, 256 px or larger) and `greilick/logo.png` are placeholders
   until the real artwork is committed.

## Taking an upstream merge

Upstream changes reach our build only by hand. After merging `bryangerlach/rdgen`:

1. **`.github/patches/`**: read every change. Our workflow runs these files from this repo, so a merged change is
   live in the next build.
2. **`printer-adapter/`**: read every change; our build compiles it and signs the DLL.
3. **`generator-windows.yml`**: diff it against the previous upstream version and port what applies to
   `greilick-windows.yml`: new build steps, new patch scripts, version bumps (Flutter, Rust, vcpkg, LLVM). Skip
   anything that fetches from the web app, from `bryangerlach/*`, or signs through `SIGN_BASE_URL`.
4. **`rdgenerator/views.py`, `generate_custom_client()`**: if it changes a key name or a default, update
   `greilick/custom.json` or `greilick/scripts/load_config.py` to match.
5. **Actions**: if upstream bumps an action in `bridge.yml` or `third-party-RustDeskTempTopMostWindow.yml`, re-pin it
   to the new tag's full commit SHA. Keep the pins in `greilick-windows.yml` in step.
6. A new PE file in the package stops the build at **Sign the files built here**; classify it in
   `greilick/scripts/Get-PackageSignList.ps1` (built here, or downloaded) once James has ruled.
