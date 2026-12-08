# Security policy

[Home](README.md)

## Reporting a vulnerability

Please report security problems privately, not in a public issue: use **[Report a vulnerability](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/security/advisories/new)** on this repository's Security tab. Include what you found, how to reproduce it and what it affects. You will get a reply within a week.

Please do not test against the live demos in ways that would disrupt other visitors (load testing, filling the waiting line, or automated scanning at volume).

## Scope

| In scope | Where |
|---|---|
| The Vision-RL Pick-and-Place code, its server and its live demo | [`projects/vision-rl-pickplace`](projects/vision-rl-pickplace) |
| This repository's CI workflows and scripts | [`.github`](.github) |

Yodha's code lives in its own repository, [tiny-llm-jetson](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson); report issues with it there. Its security controls are described in [Yodha security](projects/telugu-voice-assistant/docs/security.md).

## How this repository is checked

| Check | What it catches | When |
|---|---|---|
| **pip-audit** | Known vulnerabilities in the live server's pinned Python dependencies | Every pull request, and weekly |
| **Trivy image scan** | Known HIGH or CRITICAL vulnerabilities with a fix, in the server image's system and Python packages | Every pull request that touches the robot project, and weekly |
| **CodeQL** (security-extended) | Insecure patterns in the Python server, the browser page and the workflows | Every pull request, and weekly |
| **Dependabot** | Outdated server dependencies, the image's base, the diagram check's npm packages and GitHub Actions, as weekly grouped pull requests | Weekly |

Everything the build and CI download is pinned and verified:

| What | Pinned by |
|---|---|
| The server's Python packages | A hash lock (`deploy/requirements.txt`, from `deploy/requirements.in` via `deploy/lock.sh`), installed with `--require-hashes` |
| The server image's base | Image digest |
| GitHub Actions and the Trivy scanner | Commit SHA / image digest |
| The diagram check's Mermaid and Playwright | `package-lock.json` integrity hashes, installed with `npm ci` |

The server's own controls (token, Origin check, rate, size and per-address limits, security headers, non-root container) are described in [Remote control: how it stays responsive and safe](projects/vision-rl-pickplace/docs/remote-control.md#how-it-stays-responsive-and-safe), and what they defend against, and what is left, in its [threat model](projects/vision-rl-pickplace/docs/remote-control.md#threat-model).
