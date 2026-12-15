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
URLs, `browser:<URL>` and `research:<topic>`. The last mode starts a bounded
investigation with request-local evidence, two concurrent investigations maximum.
Planning, reranking and quote selection use the configured New API account outside
LibreChat per-user metering. Restrict web search to trusted accounts.

Queries go to SearXNG and public Exa; page reads use an isolated reader via a
public-only proxy with Keenable as fallback. Public GitHub links use anonymous
REST by default. GitHub MCP requires a dedicated public-only read token supplied
to the search service independently. Never provide a personal developer token.
Never run the reader outside the isolated network. Never expose Squid publicly.

## Release checks

Before switching the search container, run the following in `research/`:

```sh
docker compose --env-file ../.env --env-file .env build search
docker run --rm --network none -i lc-research:1 python - <check_gateway.py
```

`RESEARCH_MODELS` limits the New API models eligible for background investigation;
other models use `RESEARCH_MODEL`. Hosted search has a separate, endpoint-scoped
allowlist. Before adding a model, verify an actual completed hosted search event
and a citation both alone and with the local tool present. A 200 is not proof.
`SEARCH_RERANK_MODEL` is optional. Ranking uses the New API rerank endpoint for
public search terms and extracts, and preserves candidate order on failure.

After release, `SMOKE_MODEL=gpt-6.3-astra python3 -u smoke.py off native git cn browser deep`
creates a temporary user and uses live inference. Run `python3 smoke.py delete`
after the test even if a case fails. Do not check in credentials or output.
Inspect the actual answer, not just tool selection. Check:

- No search or citations with the toggle off. On: distinguish a native citation
  from a local tool result. Compare a short identifier with the fully qualified
  question; for `dict.popitem`, check the LIFO change, not just its introduction.
- Compare GitHub script text and dynamically rendered text with the source. Count
  nonempty media lists separately from visible, successfully loaded thumbnails.
- For research, look for a finding between tool calls, worker outcomes, source
  excerpts for each material claim and distinct primary and community evidence.
  `complete` is execution status, never proof of entailment. `partial` is missing
  work or evidence. `fallback` is a regular search without the research pass.
- For comparison with another assistant, reuse the same natural prompts in fresh
  chats, randomize answer order, and score verified facts, coverage, unsupported
  claims, follow-up burden, first useful output, completion time and billed usage.
