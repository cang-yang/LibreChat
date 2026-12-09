# LibreChat production fork

`production` started at LibreChat `v0.8.9` (`d4e85d22`).
The running instance's translated client, search previews, author row,
image-tool adapter and attachment delivery are source controlled. The locked
`@librechat/agents` package is external; its search patch is applied during
image build and deliberately fails if the expected code no longer matches.

Pushing `production` builds and tests an image on GitHub Actions and publishes
it to GHCR with its commit SHA. The production environment's restricted SSH
key may invoke only the preinstalled `deploy.py`. It pulls the exact digest,
checks the revision, preserves site configuration, and recreates only `api`.
The six superseded code mounts are removed; configuration, database, uploads,
image credentials and external services remain on the host. Failed health
checks restore the previous Compose file. The server-side release receiver is
admin-installed: pushing a change to this file does not replace it on the host.

To update, merge an upstream stable tag into a maintenance branch and review
database migrations, dependency patch applicability and the UI tests before
merging to `production`. Take a verified data backup before a schema migration:
rolling back the image does not roll back the database. For a manual app
rollback restore the corresponding `docker-compose.override.before-*.yaml`
in `/opt/librechat`, validate with `docker compose config --quiet`, then run
`docker compose up -d --no-deps --pull never api`.

`librechat.example.yaml` is sanitized documentation rather than a replacement
for the live file. The optional Python sandbox and thumbnail cache are separate
services; application releases never restart or overwrite them.

The release image supplies the unmodified EmotionPrompt EP10 as
`LC_CHAT_INSTRUCTIONS` for the primary chat model. Override it with
`endpoints.agents.chatInstructions` in `librechat.yaml`; an empty string
turns it off. Existing agent, project and tool instructions remain in place.
