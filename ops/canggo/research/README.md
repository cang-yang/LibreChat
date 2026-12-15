# LibreChat discovery services

Install this directory as `/opt/librechat/research`. Keep `research/.env` mode 600,
containing only `SEARCH_SERVICE_TOKEN=` followed by a new random 32-byte hex
value. Do not store provider credentials there. The parent `.env` supplies the
existing `LC_NEW_API_KEY`. No public port or additional chat endpoint is needed.

From `/opt/librechat`, after reviewing the endpoint and model in compose.yaml:

```sh
docker compose --env-file .env --env-file research/.env -f research/compose.yaml up -d --build --wait
python3 research/configure.py
docker compose up -d --no-deps --pull never api
```

The application release workflow deploys only the API image. Rebuild the separate
services explicitly when their files change. The configuration step prints a
backup directory. To roll back the search configuration restore `librechat.yaml`
and the API environment settings from that backup, retaining the current image
digest if a new image has since been deployed, then recreate only `api`.

`LC_NATIVE_SEARCH_MODELS` is a comma-separated list of verified endpoint/model
pairs; empty disables provider-hosted search. `LC_RESEARCH_GATEWAY` enables the
additional tool instructions. The search function accepts plain queries, public
URLs, `browser:<URL>` and `research:<topic>`. Only the last mode starts Open Deep
Research, one at a time, billed through the configured New API account, outside
LibreChat per-user metering. Restrict web search to trusted accounts.

Queries go to SearXNG and public Exa; page reads use an isolated reader via a
public-only proxy with Keenable as fallback. Public GitHub links use anonymous
REST by default. GitHub MCP requires a dedicated public-only read token supplied
to the search service independently. Never provide a personal developer token.
Never run the reader outside the isolated network. Never expose Squid publicly.
