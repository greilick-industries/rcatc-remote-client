# CLAUDE.md: rules for Claude Code in rcatc-remote-client

This is Greilick's fork of `bryangerlach/rdgen` (GPL-3.0). It builds one thing: the signed Windows x64 RapidChange
Remote Support client, which connects only to our RustDesk OSS server `remote.rapidchangeatc.com`. GREILICK.md says
what the fork is for and how to build.

## What is ours

- We use only `.github/workflows/greilick-windows.yml` and `greilick/` (settings, icon, logo, scripts).
- Everything else is untouched upstream code: the Django web app (`rdgen/`, `rdgenerator/`), upstream's
  `generator-*.yml` workflows, `fetch-encrypted-secrets.yml` and `.github/actions/decrypt-secrets/`. Don't edit them;
  port what applies into our workflow instead (GREILICK.md, "Taking an upstream merge"). The one exception: the
  action SHA pins in `bridge.yml` and `third-party-RustDeskTempTopMostWindow.yml`.
- `.github/patches/` and `printer-adapter/` are upstream files our build reads from this repo. Change them only by
  an upstream merge, reviewed.

## Build-time fetches

- Never re-add a fetch from `bryangerlach/*` (raw.githubusercontent.com, a checkout, a release) at build time. Our
  build reads this repo's own copies.
- Every action is pinned to a full commit SHA with its tag in a trailing comment. Verify a new SHA against the
  action's repo (`gh api repos/<owner>/<repo>/git/ref/tags/<tag>`); never invent one.

## Signing (Azure Artifact Signing, formerly Trusted Signing)

- The job that signs runs in the GitHub environment `code-signing` with `permissions: id-token: write`.
- It signs in with `azure/login` by OIDC from the environment secrets `SIGNING_AZURE_CLIENT_ID`,
  `SIGNING_AZURE_TENANT_ID` and `SIGNING_AZURE_SUBSCRIPTION_ID`. The environment variables `SIGNING_ENDPOINT`,
  `SIGNING_ACCOUNT_NAME` and `SIGNING_PROFILE_NAME` name what signs.
- No client secret, PFX or certificate file, anywhere.
- The dlib's metadata excludes every credential type but the Azure CLI session, so it uses only what `azure/login`
  opened and fails rather than trying another identity (`greilick/scripts/Install-ArtifactSigning.ps1`).
- SHA-256 digests, Microsoft's timestamp server (`http://timestamp.acs.microsoft.com`). Signer common name:
  `Greilick Industries LLC`.
- Sign only files this run compiled from source, then the final `.exe` and `.msi`. **Never sign a prebuilt
  third-party binary without James's ruling.** `greilick/scripts/Get-PackageSignList.ps1` holds the classification
  and fails on any PE file it doesn't know.
- `Assert-Signed.ps1` checks every signed file (Valid, our CN, timestamped) before upload. Keep it last before upload.

## Branches and commits

- Work on the branch you were pointed at. Don't create, rename or switch branches.
- Never push. Never enable Actions, dispatch a workflow, or change any GitHub or Azure setting.
- Commit finished work to that branch without asking.
