import type { SearchResultData } from 'librechat-data-provider';
import { numberSources } from './numbering';
import { useLocalize } from '~/hooks';

export default function Footnotes({ results }: { results?: Record<string, SearchResultData> }) {
  const localize = useLocalize();
  const sources = numberSources(results);
  if (!sources.size) return null;
  return (
    <details className="text-text-secondary mt-3 text-sm">
      <summary className="focus-visible:ring-text-primary w-fit cursor-pointer rounded py-1 focus-visible:ring-2">
        {localize('com_sources_region_label')} · {sources.size}
      </summary>
      <ol className="list-decimal space-y-1 py-2 ps-7">
        {Array.from(sources.values(), ({ link, title }) => (
          <li key={link}>
            <a
              href={link}
              target="_blank"
              rel="noopener noreferrer"
              className="break-words hover:underline"
            >
              {title}
            </a>
          </li>
        ))}
      </ol>
    </details>
  );
}
