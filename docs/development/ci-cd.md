# Baserow CI/CD overview

This fork builds, tests and publishes everything with GitHub Actions, using only the
built-in `GITHUB_TOKEN`. There is no Docker Hub account, no extra secret and no
deployment to a hosted service. The workflow files are in `.github/workflows/` and are
described in detail in
[`.github/workflows/README.md`](../../.github/workflows/README.md).

## Published images

Images are pushed to the GitHub Container Registry (GHCR) as
`ghcr.io/<owner>/<repo>/<image>`, in lowercase. For this repository:

| Image                                | Contents                                      |
| ------------------------------------ | --------------------------------------------- |
| `ghcr.io/yorch/baserow/baserow`      | All-in-one image (backend, frontend, caddy)   |
| `ghcr.io/yorch/baserow/backend`      | Backend service image (gunicorn, celery, ...) |
| `ghcr.io/yorch/baserow/web-frontend` | Web-frontend (Nuxt) image                     |
| `ghcr.io/yorch/baserow/cloudron`     | Cloudron image                                |

The intermediate CI images `backend_dev` and `web-frontend_dev` are pushed to the same
path.

## What runs when

| Event                                | What happens                                                                                                                                                          |
| ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Pull request                         | `ci.yml` builds the CI images and runs the lint and test jobs the changed paths need. Pull requests from forks never push to GHCR, images travel as artifacts.        |
| Push to `develop`, `master`, `main`  | The same, followed by the production images pushed as `<image>:ci-tested-<commit sha>`.                                                                               |
| Push to `develop` or `main`          | The tested images are also tagged `<image>:develop-latest`. On `main` they are tagged `<image>:latest` too.                                                            |
| Manual `Publish Images` run          | Builds and publishes the production images without waiting for the tests, using the same tags (see below).                                                            |
| Git tag pushed (for example `3.0.1`) | `publish-release-images.yml` checks that `ci-tested-<sha>` exists for the tagged commit, builds the arm64 variants and publishes multi-arch release tags (see below). |
| Nightly                              | `daily-backend-tests.yml` runs the whole backend suite, including tests marked as once per day.                                                                       |

`CI Status` is the single required status check of `ci.yml`.

## Publishing images without the full pipeline

`publish-images.yml` builds and publishes `backend`, `web-frontend`, `baserow` and
`cloudron` from the selected ref with `workflow_dispatch`. It skips the test jobs, so it is
the way to get images while CI is not green or to republish the rolling tags. It always
pushes `<image>:ci-tested-<commit sha>`; with `publish_rolling` enabled it also moves
`<image>:develop-latest` on `develop` and `main`, and `<image>:latest` on `main`.

## Release tags

A leading `v` is stripped from the git tag.

| Git tag     | Image tags               |
| ----------- | ------------------------ |
| `1.2.3`     | `1.2.3`, `1.2`, `latest` |
| `v1.2.3`    | `1.2.3`, `1.2`, `latest` |
| `1.2.3-rc1` | `1.2.3-rc1` only         |

To release a new version, merge to the default branch, wait for `CI Pipeline` to be green
for the commit and push a tag on that exact commit. A tag on a commit that did not pass
CI fails early with a clear message.

## Making packages pullable

GHCR packages are private after the first publish. Make each package public (package
settings, **Change visibility**) so anyone can pull without logging in, and make sure
the package grants this repository Actions write access so `GITHUB_TOKEN` can push to
it.

## Building images locally

See [Building and running production images](building-and-running-production-images.md).
