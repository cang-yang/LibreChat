import { useState } from 'react';
import { cn } from '@librechat/client';
import { apiBaseUrl } from 'librechat-data-provider';
import type { ValidSource } from 'librechat-data-provider';
import { getCleanDomain } from './sources';

const colors = [
  'bg-teal-700',
  'bg-blue-700',
  'bg-rose-700',
  'bg-indigo-700',
  'bg-emerald-700',
  'bg-amber-800',
];

/** The icon of a site a search read or a citation points at. */
export default function Favicon({
  domain,
  className = '',
}: {
  domain: string;
  className?: string;
}): React.JSX.Element {
  const [failed, setFailed] = useState<string>();
  const style = cn('size-4 shrink-0 rounded-full', className);
  if (!domain || failed === domain) {
    const key = Array.from(domain).reduce((hash, c) => (hash * 31 + c.charCodeAt(0)) >>> 0, 0);
    return (
      <span
        role="img"
        aria-label={domain}
        title={domain}
        className={cn(
          style,
          'inline-flex items-center justify-center text-[10px] leading-none font-semibold text-white',
          colors[key % colors.length],
        )}
      >
        {domain.charAt(0).toUpperCase() || '?'}
      </span>
    );
  }

  // The same-origin handler discards upstream 404s that still contain a decodable globe PNG.
  return (
    <img
      src={`${apiBaseUrl()}/api/source-icon/${encodeURIComponent(domain)}`}
      alt={domain}
      title={domain}
      className={cn(style, 'object-contain text-[0px]')}
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      onError={() => setFailed(domain)}
    />
  );
}

/**
 * The icons of a few sources, overlapping, for a row that names how many sites were read. `start`
 * and `end` pick the sources to show; a negative `start` takes the last ones.
 */
export function StackedFavicons({
  sources,
  start = 0,
  end = 3,
}: {
  sources: ValidSource[];
  start?: number;
  end?: number;
}): React.JSX.Element {
  const shown = start < 0 ? sources.slice(start) : sources.slice(start, end);
  return (
    <div className="relative flex">
      {shown.map((source, i) => (
        <Favicon
          key={`icon-${i}`}
          domain={getCleanDomain(source.link)}
          className={i > 0 ? 'ms-[-0.375rem]' : ''}
        />
      ))}
    </div>
  );
}
