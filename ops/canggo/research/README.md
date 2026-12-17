# LibreChat discovery services

Install this directory as `/opt/librechat/research`. Keep `research/.env` mode 600,
containing only `SEARCH_SERVICE_TOKEN=` followed by a new random 32-byte hex
value. Do not store provider credentials there. The parent `.env` supplies the
existing `LC_NEW_API_KEY`. No public port or additional chat endpoint is needed.

For authenticated web results, create `research/.providers/keys.json` on the
server only. `exa` and `keenable` each accept a single key or a list of
authorized keys. Disable automatic top-up for free-tier use. Use root:65534
ownership, mode 0710 for the directory and 0440 for the file. Only `search`
mounts this directory, read-only. Recreate `search` after a key change.
Without the file, discovery uses SearXNG alone. Never put keys in build
arguments, images, URLs, or chat client settings.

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

`LC_DISCOVERY_ENDPOINT` selects the single trusted New API endpoint using the
same server key as this gateway. `LC_NATIVE_SEARCH_MODELS` is the older static
fallback for other deployments. `LC_RESEARCH_GATEWAY` enables the
additional tool instructions. The search function accepts plain queries, public
URLs, `browser:<URL>` and `research:<topic>`. Prefer hosted search when available;
the local function supplies images, public reads and focused follow-ups. The
last mode is retained for compatibility, not requested by default. It starts a bounded
investigation with request-local evidence, two concurrent investigations maximum.
The evidence review checks for outstanding questions and can open up to two
same-host detail links through the isolated reader. Only links extracted from
the reader's bounded page text are selectable. Only successful detail reads
trigger one more evidence check (12 s maximum); no recursive crawl. New pages
come first in the results. Initial gaps remain unless the reviewer supplies
matching direct evidence from a new page. `complete` means no outstanding gap
reported and at least one directly supporting excerpt matched; it is not a
guarantee of correctness. When a section fragment matches a heading or symbol,
long page reads prioritize that section over the opening table of contents.
GitHub blob reads accept `#Lstart-Lend` fragments. Long blobs include a partial
symbol index and line labels so the caller can request another range.
Planning, reranking and quote selection use the configured New API account outside
LibreChat per-user metering. Restrict web search to trusted accounts.

Image searches with `research_model` can make one additional billable New API
call per batch, outside per-user metering. The reviewer receives the query,
source titles and up to five public Bing/Baidu thumbnails (256 KiB each),
not the conversation. Only reviewed matches carry visual observations.
An explicit no-match removes the candidates; unavailable review, including
a 14 s timeout, leaves ordinary image results without observations. Page
reads and `research:` requests never start a parallel image lookup.

Ordinary web queries go to SearXNG and the configured providers in parallel.
One such lookup can consume one Exa Auto and one Keenable search request.
Date-limited, local-only and image queries stay on SearXNG. Each worker
distributes requests round-robin across distinct configured keys, starting
with slot 1 on restart. A 401 pauses only the affected slot; a 402, 403 or
429 pauses the whole provider. No failed call is replayed with another key.
Provider logs include one-based slot numbers, never key text.
Page reads use an isolated reader via a public-only proxy with authenticated
Keenable as fallback. Only send public queries and URLs to search providers.
Public GitHub links use anonymous
REST by default. GitHub MCP requires a dedicated public-only read token supplied
to the search service independently. Never provide a personal developer token.
Never run the reader outside the isolated network. Never expose Squid publicly.

## Release checks

Before switching the search container, run the following in `research/`:

```sh
docker compose --env-file ../.env --env-file .env build search
docker run --rm --network none -i lc-research:1 python - <check_gateway.py
```

`RESEARCH_MODELS` and `RESEARCH_MODEL` are preferred workers. The service
refreshes the authorized catalog on demand (180 s). It prefers the selected
eligible model, then configured workers, then numbered GPT text candidates.
Other model families require explicit approval in the worker list. A rejected
model gets a cooldown. An empty pool means regular search, not a chat-model
switch. Native verification runs only on demand for eligible GPT routes with
a public test query (potentially billable, no chat content). Successful checks
last six hours in process; active routes renew on demand in the last 15 minutes.
Cold requests use local search; HTTP 200 alone does
not qualify. Normal chat is never replayed. A recognized Responses rejection
suppresses automatic activation for 15 minutes on that API process.
`SEARCH_RERANK_MODEL` is optional. Ranking uses the New API rerank endpoint for
public search terms and extracts, and preserves candidate order on failure.

After release, `SMOKE_MODEL=gpt-6.3-astra python3 -u smoke.py off native git cn browser deep`
creates a temporary user and uses live inference. Run `python3 smoke.py delete`
after the test even if a case fails. Do not check in credentials or output.
`docker exec -i librechat-research-search-1 python - <check_sources.py` exercises
30 public site-scoped queries three times using local sources only (no Exa quota).
Review top titles as well as counts;
a site match does not prove relevance. Reranking may incur provider charges.
For unavailable public Reddit and Tieba threads, direct URL lookups can return a
clearly marked index excerpt matching the exact thread ID. These excerpts are
never used as the body of a scraped page or fed into quote verification.
`python3 evaluate.py answers.jsonl` collects nine user tasks in separate chats.
Pass case IDs after the file name to repeat only disputed tasks. Output files
are private and must not already exist. First result is a backend event, not
time to the first helpful sentence.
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
