import type { SearchResultData } from 'librechat-data-provider';

type Results = Record<string, SearchResultData>;
type Entry = { number: number; link: string; title: string };
const cache = new WeakMap<Results, Map<string, Entry>>();
const empty = new Map<string, Entry>();

/** Index a search snapshot once, not once per citation in a long answer. */
export function numberSources(results?: Results) {
  if (!results) return empty;
  const known = cache.get(results);
  if (known) return known;
  const entries = new Map<string, Entry>();
  for (const turn of Object.values(results)) {
    for (const group of [turn?.organic, turn?.references, turn?.topStories]) {
      for (const source of group ?? []) {
        const link = source.link;
        if (!link || !/^https?:\/\//i.test(link) || entries.has(link)) continue;
        if ('type' in source && (source.type === 'file' || source.type === 'image')) continue;
        entries.set(link, { number: entries.size + 1, link, title: source.title || link });
      }
    }
  }
  cache.set(results, entries);
  return entries;
}
