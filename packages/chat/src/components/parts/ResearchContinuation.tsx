import { useId, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { Button, useLocalize } from '@librechat/client';
import { ContentTypes, Tools, isOpaqueReasoning, readableReasoning } from 'librechat-data-provider';
import type { StoredContentPart, TAttachment, SearchResultData } from 'librechat-data-provider';
import { parseJsonField } from '../../core/parts/parseJsonField';
import { getStandardToolCall } from './phase/activity';
import { collectSources } from './sources';
import { isSafeUrl } from '../../core/url';

export default function ResearchContinuation({
  parts,
  attachments,
}: {
  parts: StoredContentPart[];
  attachments?: TAttachment[];
}): React.JSX.Element {
  const localize = useLocalize();
  const id = useId();
  const [open, setOpen] = useState(false);
  const first = parts[0];
  const thinking = first.type === ContentTypes.THINK;
  const reasoning =
    thinking && (typeof first.think === 'string' ? first.think : first.think?.value);
  const queries = new Set(
    parts.map((p) => parseJsonField(getStandardToolCall(p)?.args, 'query').trim()).filter(Boolean),
  );
  const results: Record<string, SearchResultData> = {};
  for (const a of attachments ?? []) {
    if (a.type === Tools.web_search && a.web_search)
      results[JSON.stringify([a.toolCallId, a.agentId, a.stepId, a.web_search.turn])] =
        a.web_search;
  }
  const sources = collectSources(results).filter((s) => isSafeUrl(s.link));
  const pending = parts.some(
    (p) =>
      !getStandardToolCall(p)?.output &&
      !attachments?.some((a) => a.toolCallId === getStandardToolCall(p)?.id),
  );
  let label = localize('com_ui_web_searched');
  if (thinking) label = localize('com_ui_thinking');
  else if (pending) label = localize('com_ui_web_searching');
  return (
    <div data-testid="research-continuation">
      <Button
        type="button"
        variant="disclosure"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        {label}
        <ChevronDown aria-hidden="true" size={14} />
      </Button>
      <div id={id} hidden={!open}>
        {open && thinking && (
          <p>
            {reasoning && !isOpaqueReasoning(reasoning)
              ? readableReasoning(reasoning, true)
              : localize('com_ui_reasoning_encrypted_description')}
          </p>
        )}
        {open && Array.from(queries, (q) => <p key={q}>{q}</p>)}
        {open &&
          sources.map((s) => (
            <a key={s.link} href={s.link} target="_blank" rel="noopener noreferrer">
              {s.title || s.link}
            </a>
          ))}
      </div>
    </div>
  );
}
