# CLAUDE.md: Sun elevation

A Home Assistant app (a Supervisor-managed container, formerly an add-on). It publishes the sun's elevation to Home Assistant over MQTT, creates its entities through MQTT discovery, and serves a status page through ingress. The `ha-app` skills generated it (source in `~/Documents/Claude/ha-app-skills`), and it is their end-to-end test app. The user installs it on their Home Assistant OS VM from `https://github.com/JDDNet/sun-elevation`.

## Change it through the skills

The job skills know this layout, so reach for them first:
- `ha-app-extend`: add a capability or an option.
- `ha-app-harden`: change permissions, AppArmor or the security rating.
- `ha-app-publish`: CI, releases and Renovate.

`/ha-app` lists all of them. When a problem comes from the template or a skill rather than this app, fix it in `ha-app-skills` too, so the next app doesn't get it.

## Layout

- `sun-elevation/`: the app.
  - `config.yaml`, `Dockerfile`, `pyproject.toml` and `uv.lock`.
  - The S6 service in `rootfs/etc/s6-overlay/`.
  - The code in `src/sun_elevation/`, and its tests in `tests/`.
  - `DOCS.md`, `CHANGELOG.md`, `translations/en.yaml` and `apparmor.txt`.
- `repository.yaml` and `README.md`: what Home Assistant reads when a user adds the repository URL.
- `.github/workflows/`: `ci.yaml` (checks and both architecture builds, on every pull request and push to `main`) and `release.yaml` (runs on a `vX.Y.Z` tag).
- `renovate.json`: Renovate's configuration.

## Done means

`~/.claude/skills/ha-app/scripts/check.sh .` prints six `PASS` rows: lock and build, linter, hadolint, shellcheck, ruff, pytest. Inside `sun-elevation/`, run Python tools with `uv run --locked`, and change dependencies with `uv add` so `uv.lock` follows.

## Rules

- **Leave `image:` in `config.yaml` commented out.** The release workflow uncomments it once the image is public. While it is set, Home Assistant pulls that image instead of building from the Dockerfile, and installs fail until a release exists.
- **Release only when the user asks.** Pushing a `vX.Y.Z` tag publishes public images. Write changes under `## Unreleased` in `CHANGELOG.md`; the release workflow sets `version` and the heading. Steps: `~/.claude/skills/ha-app-publish/release.md`.
- **Leave VM testing to the user.** Their checklist is `~/.claude/skills/ha-app/reference/vm-testing.md`. The app stops at startup without the Mosquitto broker app (`services: mqtt:need`).

## Agent skills

### Issue tracker

GitHub Issues on `JDDNet/sun-elevation`, through the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context, with the vocabulary borrowed from `ha-app-skills`' `GLOSSARY.md`. See `docs/agents/domain.md`.
