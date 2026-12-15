import { fromMarkdown } from 'mdast-util-from-markdown';
import { gfm } from 'micromark-extension-gfm';
import { gfmFromMarkdown } from 'mdast-util-gfm';
import type { Nodes } from 'mdast';

function plainText(node: Nodes): string {
  if (node.type === 'text' || node.type === 'inlineCode') {
    return node.value;
  }
  if (!('children' in node)) {
    return '';
  }
  const separate = node.type === 'root' || node.type === 'table' || node.type === 'tableRow';
  return node.children.map(plainText).join(separate ? ' ' : '');
}

/** The reader returns Markdown, including linked masthead images. Never render it as HTML. */
export function webSnippet(snippet?: string): string | undefined {
  if (!snippet || (!snippet.includes('](') && !snippet.includes('|'))) {
    return snippet;
  }
  const text = plainText(
    fromMarkdown(snippet.slice(0, 4096), {
      extensions: [gfm()],
      mdastExtensions: [gfmFromMarkdown()],
    }),
  );
  return text.replace(/\s+/g, ' ').trim() || undefined;
}
