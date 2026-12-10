# CLAUDE.md: rules for Claude Code in rcatc-remote-client

This is RapidChange ATC's fork of `bryangerlach/rdgen` (GPL-3.0). It builds two signed Windows x64 RustDesk clients
from one workflow, both connecting only to our RustDesk OSS server `remote.rapidchangeatc.com`: RapidChange Remote
Support (customers, incoming only) and RapidChange Support Console (staff, outgoing only). RCATC.md says what the
fork is for and how to build.

## What is ours

- We use only `.github/workflows/rcatc-windows.yml` and `rcatc/` (settings, icon, logo, scripts).
- Everything else is untouched upstream code: the Django web app (`rdgen/`, `rdgenerator/`), upstream's
  `generator-*.yml` workflows, `fetch-encrypted-secrets.yml` and `.github/actions/decrypt-secrets/`. Don't edit them;
  port what applies into our workflow instead (RCATC.md, "Taking an upstream merge"). The one exception: the
  action SHA pins in `bridge.yml` and `third-party-RustDeskTempTopMostWindow.yml`.
- `.github/patches/` and `printer-adapter/` are upstream files our build reads from this repo. Change them only by
  an upstream merge, reviewed.

## Build-time fetches

- Never re-add a fetch from `bryangerlach/*` (raw.githubusercontent.com, a checkout, a release) at build time. Our
  build reads this repo's own copies.
- Every action is pinned to a full commit SHA with its tag in a trailing comment. Verify a new SHA against the
  action's repo (`gh api repos/<owner>/<repo>/git/ref/tags/<tag>`); never invent one.

## Brand and entity

- RapidChange ATC (RCATC) is the brand and every namespace: `rcatc/`, `rcatc-windows.yml`, `RCATC.md`, job and
  artifact names. Greilick Industries LLC is the legal entity and appears only as the signer CN that
  `Assert-Signed.ps1` checks and as `compname` (the copyright line), plus the GitHub org in URLs.

## Signing (Azure Artifact Signing, formerly Trusted Signing)

- **No step that can request the Azure OIDC token runs third-party code.** Only the two signing jobs,
  `sign-inner` and `sign-outer`, have `permissions: id-token: write` and the `code-signing` environment. Their steps
  are limited to `actions/checkout` (this repo), `actions/download-artifact`, `actions/upload-artifact`,
  `actions/setup-dotnet`, `azure/login`, our own `rcatc/scripts/` and the pinned signing package. Nothing from the
  RustDesk checkout or any downloaded artifact is executed there; files are only classified, signed and verified.
  A step that needs anything else goes in a job without the token, or to James.
- The job shape: `build` (no token: everything up to the unsigned app folder, plus `CustomActions.dll`) →
  `sign-inner` (signs the files built here and `CustomActions.dll`) → `package` (no token: packs the
  self-extracting exe and builds the msi from the signed files, without rebuilding `CustomActions.dll`; a hash check
  stops it if it changes) → `sign-outer` (signs the final `.exe` and `.msi`). The header of `rcatc-windows.yml` has
  the graph and the artifacts passed between jobs.
- They sign in with `azure/login` by OIDC from the environment secrets `SIGNING_AZURE_CLIENT_ID`,
  `SIGNING_AZURE_TENANT_ID` and `SIGNING_AZURE_SUBSCRIPTION_ID`. The environment variables `SIGNING_ENDPOINT`,
  `SIGNING_ACCOUNT_NAME` and `SIGNING_PROFILE_NAME` name what signs.
- No client secret, PFX or certificate file, anywhere.
- The dlib's metadata excludes every credential type but the Azure CLI session, so it uses only what `azure/login`
  opened and fails rather than trying another identity (`rcatc/scripts/Install-ArtifactSigning.ps1`).
- SHA-256 digests, Microsoft's timestamp server (`http://timestamp.acs.microsoft.com`). Signer common name:
  `Greilick Industries LLC`.
- Sign only files this run compiled from source, then the final `.exe` and `.msi`. **Never sign a prebuilt
  third-party binary without James's ruling.** `rcatc/scripts/Get-PackageSignList.ps1` holds the classification
  and fails on any PE file it doesn't know.
- `Assert-Signed.ps1` checks every signed file (Valid, our CN, timestamped) before upload. Keep it last before upload.

## Branches and commits

- Work on the branch you were pointed at. Don't create, rename or switch branches.
- Never push. Never enable Actions, dispatch a workflow, or change any GitHub or Azure setting.
- Commit finished work to that branch without asking.
