# GitHub Workflows

This fork builds, tests and publishes Docker images entirely on GitHub, using only
the built-in `GITHUB_TOKEN` (no Docker Hub, no extra secrets). Images are pushed to
the GitHub Container Registry (GHCR) as `ghcr.io/<owner>/<repo>/<image>` (lowercase),
for example `ghcr.io/yorch/baserow/backend`.

Published images: `backend`, `web-frontend`, `baserow` (all-in-one), `cloudron` and
`embeddings` (see `publish-embeddings-image.yml`, versioned separately).
Intermediate CI images (`backend_dev`, `web-frontend_dev`) are pushed under the same
path.

## `ci.yml` - CI Pipeline

Runs on pushes to `main`, `develop` and `master`, on pull requests and on manual
dispatch.

- Builds the backend and web-frontend CI images, then runs linting, backend, frontend,
  Zapier, MJML, helm and end-to-end tests (jobs are skipped by path filtering when
  unrelated to the change). `CI Status` is the single required status check.
- Pull requests from forks never push to GHCR; their CI images are passed between jobs
  as workflow artifacts.
- On pushes to `main`/`develop`/`master` (and manual dispatch), once tests pass, it
  builds the production images and pushes them as `<image>:ci-tested-<commit sha>`.
- On pushes to `main` or `develop` it additionally tags the tested images as
  `<image>:develop-latest`, the rolling tag the deploy compose files pull. On `main`
  it also tags them `<image>:latest`.

Optional (non blocking) checks can be configured with the `OPTIONAL_CHECKS` repository
variable (comma separated job names).

## `publish-images.yml` - Publish Images

Runs manually (`workflow_dispatch`). Builds and pushes `backend`, `web-frontend`,
`baserow` (all-in-one) and `cloudron` for the selected ref without waiting for the
test jobs, using the same tags as `ci.yml`: `<image>:ci-tested-<commit sha>` always,
plus `<image>:develop-latest` on `develop`/`main` and `<image>:latest` on `main` when
`publish_rolling` is enabled. A release can later be published from that commit with
`publish-release-images.yml`.

## `publish-embeddings-image.yml` - Publish Embeddings Image

Builds `embeddings/Dockerfile` and pushes `embeddings:<version>` and `embeddings:latest` to
GHCR on pushes to `main`/`develop`/`master` that touch `embeddings/`, or manually. The
version in the workflow must match `baserow-embeddings.image.tag` in the Helm chart
values.

## `publish-release-images.yml` - Publish Release Images

Runs when a git tag is pushed. It requires that the tagged commit already went through
`ci.yml` (so that `<image>:ci-tested-<sha>` exists) and fails early with a clear message
otherwise. It then builds the arm64 variants on `ubuntu-24.04-arm` runners and creates
multi-arch (amd64 + arm64) manifests.

Tag mapping (a leading `v` is stripped):

| Git tag     | Image tags               |
| ----------- | ------------------------ |
| `1.2.3`     | `1.2.3`, `1.2`, `latest` |
| `v1.2.3`    | `1.2.3`, `1.2`, `latest` |
| `1.2.3-rc1` | `1.2.3-rc1` only         |

## `pages.yml` - Deploy GitHub Pages

Publishes the static site in `site/` to GitHub Pages on pushes to `main` that touch
`site/`, or manually. There is no build step: the folder is uploaded as the Pages
artifact and deployed with `actions/deploy-pages`. The site's repository settings must
use **GitHub Actions** as the Pages source.

## `daily-backend-tests.yml`, `run-backend-tests.yml`, `build-backend-ci-image.yml`

Reusable building blocks: `build-backend-ci-image.yml` builds the backend CI image,
`run-backend-tests.yml` runs the sharded backend test suite, and
`daily-backend-tests.yml` runs it nightly (including tests marked as once-per-day).

## Repository settings

- Settings > Actions > General > Workflow permissions: "Read and write permissions"
  is recommended, although the workflows request `packages: write` explicitly where
  needed.
- GHCR packages are private by default after the first publish. Make each package
  public (Package settings > Change visibility) to pull without logging in, and make
  sure each package is linked to the repository / grants it Actions write access so
  `GITHUB_TOKEN` can push to it.
