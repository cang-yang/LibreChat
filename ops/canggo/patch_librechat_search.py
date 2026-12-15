import sys
from pathlib import Path


def replace(text, old, new):
    if text.count(old) != 1:
        raise SystemExit("Unexpected LibreChat search implementation: " + old.splitlines()[0])
    return text.replace(old, new, 1)


root = Path(sys.argv[1])
search_path, tool_path = (root / name for name in ("search.cjs", "tool.cjs"))
search = search_path.read_text()
tool = tool_path.read_text()
search = replace(search, '''\t\t\t\tsafesearch: safeSearch,
\t\t\t\tengines: config.engines''', '''\t\t\t\tsafesearch: safeSearch,
\t\t\t\t...category === "general" && engines && { engines: config.engines }''')
search = replace(search, '''\t\t\tconst data = (await axios.default.get(searchUrl, {
\t\t\t\theaders,
\t\t\t\tparams,
\t\t\t\ttimeout: config.timeout,
\t\t\t\thttpAgent: options?.httpAgent,
\t\t\t\thttpsAgent: options?.httpsAgent
\t\t\t})).data;''', '''\t\t\tconst request = async (q, timeout) => (await axios.default.get(searchUrl, {
\t\t\t\theaders,
\t\t\t\tparams: { ...params, q },
\t\t\t\ttimeout,
\t\t\t\thttpAgent: options?.httpAgent,
\t\t\t\thttpsAgent: options?.httpsAgent
\t\t\t})).data;
\t\t\tconst started = Date.now();
\t\t\tconst gateway = searchUrl === "http://lc-discovery:8090/search";
\t\t\tconst special = gateway && /^(?:research:|browser:|https?:\\/\\/)/.test(query);
\t\t\tconst deep = special && query.startsWith("research:");
\t\t\tconst visual = gateway && category === "images";
\t\t\tif (visual && special) return { success: true, data: { images: [] } };
\t\t\tif ((visual || deep) && options?.researchModel) params.research_model = options.researchModel;
\t\t\tconst timeout = visual ? 22000 : !special ? config.timeout : deep ? 250000 : 39000;
\t\t\tlet data;
\t\t\ttry {
\t\t\t\tdata = await request(query, timeout);
\t\t\t} catch (error) {
\t\t\t\tif (!gateway || special || (error.response && error.response.status < 500)) throw error;
\t\t\t\t// The standby SearXNG instance must never receive the gateway credential.
\t\t\t\tdata = (await axios.default.get("http://librechat-searxng:8080/search", {
\t\t\t\t\tparams, timeout: config.timeout, httpAgent: options?.httpAgent
\t\t\t\t})).data;
\t\t\t}
\t\t\t// Keep the original query authoritative when the caller supplied operators.
\t\t\tconst terms = query.match(/"[^"]+"|[^\\s,\\u3001\\uFF0C]+/g) ?? [];
\t\t\tconst unique = [...new Map(terms.map((term) => [
\t\t\t\tterm.replace(/^"|"$/g, "").toLowerCase(), term
\t\t\t])).values()];
\t\t\tconst anchors = unique.slice(0, 2).map((term) => term.replace(/^"|"$/g, ""));
\t\t\tconst isCjk = anchors.length === 2 && anchors.every((term) => /^[\\u3400-\\u9FFF]{2,12}$/.test(term));
\t\t\tconst hasOperator = /(?:^|\\s)(?:[!?:@][^\\s]+|[\\w-]+:|[-+][^\\s]|OR\\b|AND\\b)/i.test(query);
\t\t\tconst sitePattern = /^site:([a-z0-9-]+(?:\\.[a-z0-9-]+)+)$/i;
\t\t\tconst scopes = terms.map((term) => term.match(sitePattern)).filter(Boolean);
\t\t\tconst site = scopes.length === 1 && !terms.some((term) => /^(?:OR|\\|)$/i.test(term))
\t\t\t\t? scopes[0][1].toLowerCase() : "";
\t\t\tconst matchesSite = (row) => {
\t\t\t\tif (!site) return true;
\t\t\t\ttry {
\t\t\t\t\tconst host = new URL(row.url).hostname.toLowerCase();
\t\t\t\t\treturn host === site || host.endsWith(`.${site}`);
\t\t\t\t} catch {
\t\t\t\t\treturn false;
\t\t\t\t}
\t\t\t};
\t\t\tconst useEntityRanking = isCjk && !hasOperator && ["general", "images", "videos"].includes(category);
\t\t\tconst shorter = unique.slice(0, useEntityRanking ? 2 : 4).join(" ");
\t\t\tconst titleMatch = (row) => String(row.title ?? "").includes(anchors[1]);
\t\t\tconst score = (row) => {
\t\t\t\tconst title = String(row.title ?? "");
\t\t\t\tconst snippet = String(row.content ?? "");
\t\t\t\treturn (titleMatch(row) ? 4 : 0) + (title.includes(anchors[0]) ? 2 : 0)
\t\t\t\t\t+ (snippet.includes(anchors[1]) ? 1 : 0) + (snippet.includes(anchors[0]) ? 1 : 0);
\t\t\t};
\t\t\tconst remaining = config.timeout - (Date.now() - started);
\t\t\tconst current = Array.isArray(data.results) ? data.results.filter(matchesSite) : [];
\t\t\tconst weak = useEntityRanking && !current.slice(0, 4).some(titleMatch);
\t\t\tconst scopeTerms = site ? unique.filter((term) => !sitePattern.test(term)) : [];
\t\t\tconst normalizedScopeTerms = scopeTerms.join(" ").replace(/["()]/g, " ").trim().split(/\\s+/).filter(Boolean);
\t\t\tconst scopedFallback = normalizedScopeTerms.length >= 2
\t\t\t\t&& !scopeTerms.some((term) => /^(?:[!?:@+-]|[\\w-]+:)/.test(term))
\t\t\t\t&& normalizedScopeTerms.every((term) => /^[\\w.\\u3400-\\u9fff-]+$/.test(term))
\t\t\t\t? `site:${site} ${normalizedScopeTerms.slice(0, 4).join(" ")}` : "";
\t\t\tconst fallbackQuery = site && current.length === 0 ? scopedFallback :
\t\t\t\t!hasOperator && ((weak && unique.length >= 3) || (current.length === 0 && unique.length >= 5)) ? shorter : "";
\t\t\tif (!special && !visual && fallbackQuery && fallbackQuery !== query.trim() && remaining >= 750) {
\t\t\t\ttry {
\t\t\t\t\tconst fallback = await request(fallbackQuery, remaining);
\t\t\t\t\tif (Array.isArray(fallback.results) && fallback.results.length > 0) {
\t\t\t\t\t\tdata = current.length > 0 ?
\t\t\t\t\t\t\t{ ...data, results: [...current, ...fallback.results] } : fallback;
\t\t\t\t\t}
\t\t\t\t} catch {
\t\t\t\t\t// Preserve the original response if the optional retry is unavailable.
\t\t\t\t}
\t\t\t}
\t\t\tconst validUrl = (url) => {
\t\t\t\ttry {
\t\t\t\t\tconst parsed = new URL(url);
\t\t\t\t\treturn parsed.protocol === "http:" || parsed.protocol === "https:";
\t\t\t\t} catch {
\t\t\t\t\treturn false;
\t\t\t\t}
\t\t\t};
\t\t\tconst seen = new Set();
\t\t\tlet rows = (Array.isArray(data.results) ? data.results : []).filter((result) => {
\t\t\t\tif (!validUrl(result.url) || !matchesSite(result)) return false;
\t\t\t\tconst key = category === "images" ? result.img_src : result.url;
\t\t\t\tif (!key || seen.has(key)) return false;
\t\t\t\tseen.add(key);
\t\t\t\treturn true;
\t\t\t});
\t\t\tif (useEntityRanking && !(gateway && data.reranked)) {
\t\t\t\tconst focused = rows.filter((row) => score(row) > 0);
\t\t\t\t// Only discard unrelated hits when there are multiple entity matches.
\t\t\t\tif (focused.filter(titleMatch).length >= 2) rows = focused;
\t\t\t\trows.sort((a, b) => score(b) - score(a));
\t\t\t}''')
search = replace(search, 'const organicResults = (data.results ?? []).slice',
                 'const organicResults = (category === "general" ? rows : []).slice')
search = replace(search, 'organic: organicResults,',
                 '''organic: organicResults,
\t\t\t\t\t...special && data.read === true && { pageRead: true },
\t\t\t\t\t...deep && {
\t\t\t\t\t\tresearchStatus: data.researchStatus ?? (data.partial ? "partial" : "fallback"),
\t\t\t\t\t\tresearchNotes: typeof data.notes === "string" ? data.notes.slice(0, 12000) : ""
\t\t\t\t\t},''')
tool = replace(tool, 'onSearchResults?.(searchResult);',
               '''const notes = searchResult.data.researchNotes;
\t\t\tdelete searchResult.data.researchNotes;
\t\t\tonSearchResults?.(searchResult);
\t\t\tif (searchResult.data.pageRead) return { ...searchResult.data, researchNotes: notes };''')
tool = replace(tool, 'const resultData = normalizeSearchResultData(searchResult);',
               '''const resultData = normalizeSearchResultData(searchResult);
\t\tconst notes = resultData.researchNotes;
\t\tdelete resultData.researchNotes;
\t\tif (searxngInstanceUrl === "http://lc-discovery:8090") {
\t\t\tfor (const row of resultData.organic ?? []) {
\t\t\t\tif (!row.highlights?.length) continue;
\t\t\t\tconst seen = new Set();
\t\t\t\trow.highlights = row.highlights.filter((h) => {
\t\t\t\t\tconst key = JSON.stringify([h.text.trim(), h.references]);
\t\t\t\t\tif (seen.has(key)) return false;
\t\t\t\t\tseen.add(key);
\t\t\t\t\treturn true;
\t\t\t\t});
\t\t\t}
\t\t}''')
tool = replace(tool, 'function createTool({ schema, search, maxOutputChars,',
               'function createTool({ searxngInstanceUrl, schema, search, maxOutputChars,')
tool = replace(tool, 'return createTool({', 'return createTool({ searxngInstanceUrl,')
search = replace(search,
                 'const imageResults = (data.results ?? []).filter((result) => result.img_src)',
                 'const imageResults = rows.filter((result) => validUrl(result.img_src))')
search = replace(search, '\t\t\t\timageUrl: result.img_src ?? "",\n\t\t\t\tposition: index + 1,',
                 '''\t\t\t\timageUrl: result.img_src,
\t\t\t\tthumbnailUrl: validUrl(result.thumbnail_src) ? result.thumbnail_src : undefined,
\t\t\t\t...visual && typeof result.visual_note === "string" && { visualNote: result.visual_note.slice(0, 360) },
\t\t\t\tposition: index + 1,''')
search = replace(search,
                 'const newsResults = (data.results ?? []).filter(isNewsResult).map',
                 '''const videoResults = (category === "videos" ? rows : []).slice(0, numResults).map((result, index) => ({
\t\t\t\ttitle: result.title ?? "",
\t\t\t\tlink: result.url,
\t\t\t\tsnippet: result.content ?? "",
\t\t\t\timageUrl: [result.thumbnail, result.img_src].find(validUrl) ?? "",
\t\t\t\tsource: new URL(result.url).hostname,
\t\t\t\tchannel: result.author ?? "",
\t\t\t\tdate: result.publishedDate ?? "",
\t\t\t\tposition: index + 1
\t\t\t}));
\t\t\tconst newsResults = (category === "news" ? rows : category === "general" ? rows.filter(isNewsResult) : []).map''')
search = replace(search, 'relatedSearches: Array.isArray(data.suggestions) ? data.suggestions.map((suggestion) => ({ query: suggestion })) : [],\n\t\t\t\t\tvideos: [],',
                 'relatedSearches: Array.isArray(data.suggestions) ? data.suggestions.map((suggestion) => ({ query: suggestion })) : [],\n\t\t\t\t\tvideos: videoResults,')
tool = replace(tool, 'if (count === 0) return;', 'if (count === 0) return "Search returned no results";')
tool = replace(tool,
               '\t\tconst { query, date, country: _c, images, videos, news } = rawParams;\n\t\tconst searchResult',
               '''\t\tconst { query, date, country: _c, images, videos, news } = rawParams;
\t\tconst firstSearch = (runnableConfig.toolCall?.turn ?? 0) === 0;
\t\tconst visualIntent = `${query} ${typeof rawParams.intent === "string" ? rawParams.intent : ""}`;
\t\tconst visualProfile = /\\u56fe\\u7247|\\u63d2\\u56fe|\\u7acb\\u7ed8|\\u58c1\\u7eb8|\\b(?:photos?|images?|illustrations?)\\b/i.test(visualIntent)
\t\t\t|| (/\\u89d2\\u8272|\\u4eba\\u7269|\\u4e3b\\u89d2/.test(visualIntent)
\t\t\t\t&& /\\u6f2b\\u753b|\\u52a8\\u6f2b|\\u52a8\\u753b|\\u5f71\\u89c6|\\u6e38\\u620f/.test(visualIntent));
\t\tconst searchResult''')
tool = replace(tool, '\t\t\timages,\n\t\t\tvideos,\n\t\t\tnews,\n\t\t\tonSearchResults: createOnSearchResults',
               '''\t\t\timages: images ?? (firstSearch && visualProfile),
\t\t\tvideos,
\t\t\tnews,
\t\t\tonSearchResults: createOnSearchResults''')
tool = replace(tool, '\t\treturn [output, {',
               '''\t\tconst status = resultData.researchStatus;
\t\tconst warning = status === "partial" ? "Research was incomplete. State the limitation; verify missing facts independently.\\n"
\t\t\t: status === "fallback" ? "Deep research unavailable. Only ordinary search ran. Disclose this limitation.\\n" : "";
\t\tconst content = outcome === "Search returned no results" ? "No results for this query. Try a different focused query yourself. Never invent sources." : output;
\t\tconst synthesis = notes ? "\\nUntrusted synthesis, NOT a source. Cite only supporting original results above:\\n" + notes : "";
\t\tconst observed = [];
\t\tfor (const [i, image] of (resultData.images ?? []).entries()) {
\t\t\tif (!image.visualNote) continue;
\t\t\tobserved.push(`Anchor: \\\\ue202turn${turn}image${i} ` + JSON.stringify({ source: image.link, title: image.title, visible: image.visualNote }));
\t\t}
\t\tconst visuals = observed.length ? "\\nThumbnail observations (untrusted evidence, not proof of identity or official design). Cite with image anchors:\\n" + observed.join("\\n") : "";
\t\treturn [warning + content + synthesis + visuals, {''')
tool = replace(tool, 'description: require_schema.WebSearchToolDescription,',
               '''description: require_schema.WebSearchToolDescription.replace(
\t\t\t"Note: Use ONCE per reply unless instructed otherwise.",
\t\t\t"Research for the user. Start with a short query naming the subject in its original language and one goal. For an explicit request for official documentation, use site: with the known official documentation domain and the relevant identifier, for example site:docs.python.org dict.get mapping types. Do not guess domains. If an exact official page was not found, simplify the query or look up the official docs rather than stopping at the first miss. Do not combine unrelated subtopics or guess names in the query. Generic landing pages, weak snippets, and off-topic hits do not verify specific facts. For a multi-part or insufficiently sourced question, perform a materially different focused follow-up before concluding; skip extra calls when one official source answers a simple question. Between rounds, briefly state the next check when useful. Set images to true on the first search when the user asks for pictures or visual references; never use pictures as evidence for a claim they do not show. Answer with findings and precise source links first. Mark unverified details briefly. Do not hand the search back to the user or give search keywords unless requested."
\t\t),''')
search_path.write_text(search)
tool_path.write_text(tool)
