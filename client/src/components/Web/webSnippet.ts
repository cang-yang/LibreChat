import { fromMarkdown } from 'mdast-util-from-markdown';
import type { Nodes } from 'mdast';

function plainText(node: Nodes): string {
  if (node.type === 'text' || node.type === 'inlineCode') {
    return node.value;
  }
  if (!('children' in node)) {
    return '';
  }
  return node.children.map(plainText).join(node.type === 'root' ? ' ' : '');
}

/** The reader returns Markdown, including linked masthead images. Never render it as HTML. */
export function webSnippet(snippet?: string): string | undefined {
  if (!snippet || !snippet.includes('](')) {
    return snippet;
  }
  const text = plainText(fromMarkdown(snippet.slice(0, 4096)));
  return text.replace(/\s+/g, ' ').trim() || undefined;
}
