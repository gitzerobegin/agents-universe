---
slug: "integration/github-pages-publisher"
description: "Create, maintain, and validate workflow-based GitHub Pages publishing configuration, with support for a self-hosted runner"
---

# Skill: GitHub Pages Publisher

## Applicable Scenarios

- Need to create a new workflow-based GitHub Pages publishing YAML.
- Need to switch GitHub Pages from `Deploy from a branch` to `GitHub Actions` mode.
- Need to assign a free self-hosted runner for the Pages publishing flow.
- Need to maintain `.github/workflows/pages.yml` or troubleshoot a failed Pages deployment.

## Current Repository Conventions

- The GitHub Pages static-content directory is `docs/`.
- The workflow file path is `.github/workflows/pages.yml`.
- The self-hosted runner label is `ubuntu-latest`.
- The publishing mode should be switched to GitHub Pages `GitHub Actions` mode rather than branch-based mode.

## Target Output

When the user asks to create a GitHub Pages workflow, the standard output of this skill should include:

1. An executable `.github/workflows/pages.yml`
2. The correct self-hosted runner configuration `runs-on: ubuntu-latest`
3. Pages artifact upload configuration that points to `docs/`
4. A short validation note telling the user to switch Settings -> Pages to `GitHub Actions`

## Standard Workflow Structure

The Pages workflow should follow this structure:

1. Trigger on `push` to the default branch
2. Support `workflow_dispatch`
3. Configure `permissions`
4. Configure `concurrency`
5. Define the `build` job
6. Define the `deploy` job

## Required Actions

1. `actions/checkout`
2. `actions/configure-pages`
3. `actions/upload-pages-artifact`
4. `actions/deploy-pages`

## Workflow Requirements

- Both `build` and `deploy` jobs use `runs-on: ubuntu-latest` by default.
- The triggers must include at least:
  - push to the default branch
  - `workflow_dispatch`
- The workflow must declare these permissions:
  - `contents: read`
  - `pages: write`
  - `id-token: write`
- Concurrency control should be enabled to prevent multiple Pages deployments from overwriting each other.
- The artifact upload path must be `./docs`.
- The `deploy` job should set `environment.name: github-pages`.
- The `deploy` job should expose `page_url`.

## Default Template

```yaml
name: Deploy GitHub Pages

on:
  push:
    branches:
      - main
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: true

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Configure Pages
        uses: actions/configure-pages@v5

      - name: Upload Pages artifact
        uses: actions/upload-pages-artifact@v3
        with:
          path: ./docs

  deploy:
    runs-on: ubuntu-latest
    needs: build
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - name: Deploy to GitHub Pages
        id: deployment
        uses: actions/deploy-pages@v4
```

## Execution Steps

When the user asks for Pages publishing, execute in this order:

1. Confirm that the static site directory is `docs/`.
2. Confirm whether `.github/workflows/pages.yml` already exists.
3. If it does not exist, create it from the default template.
4. If it already exists, make only the minimum necessary changes to avoid breaking other workflow behavior.
5. Validate that the YAML file has no obvious syntax errors.
6. Remind the user to switch Settings -> Pages -> Source to `GitHub Actions`.
7. If the user asks to push the code, commit and push separately.

## Validation Checklist

1. `.github/workflows/pages.yml` exists and contains the required content.
2. The workflow uses the `ubuntu-latest` runner.
3. The `Upload Pages artifact` step actually uploads the `docs/` directory.
4. The `Deploy to GitHub Pages` step exists and includes `id: deployment`.
5. The repository Pages Source has been switched to `GitHub Actions`.
6. After a successful workflow run, a valid `page_url` is returned.
7. The site is accessible through the repository's corresponding Pages URL.

## Default User-Facing Delivery Points

After completion, the default user-facing response should make three things explicit:

1. The workflow file has been created or updated.
2. The runner in use is `ubuntu-latest`.
3. A repository administrator or site maintainer still needs to switch the Pages Source to `GitHub Actions`.

## Common Issues

- If Pages is still in branch-based mode, the workflow may exist but will not become the actual publishing source.
- If the runner label is not `ubuntu-latest`, the job may be sent to the wrong runner pool or fail to schedule.
- If the publish directory is not `docs/`, the site may deploy successfully but be empty or not contain the latest pages.
- If the workflow already exists, do not rewrite the entire file indiscriminately; preserve the repository's existing conventions and make only the minimum necessary changes.
