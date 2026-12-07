import { createContext, useContext, useMemo } from 'react';
import type { TAttachment } from 'librechat-data-provider';

export const CodePreviewContext = createContext<ReadonlySet<TAttachment>>(new Set());

/** One decision for a tool's own panel and every surrounding activity group. */
export function useCodePreviewFiles(files?: TAttachment[]) {
  const previews = useContext(CodePreviewContext);
  return useMemo(
    () => ({
      local: files?.filter((file) => previews.has(file)),
      visible: files?.filter((file) => !previews.has(file)),
    }),
    [files, previews],
  );
}
