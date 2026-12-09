import { cjkFriendlyExtension } from 'micromark-extension-cjk-friendly';
import type { Extension } from 'micromark-util-types';

/** Register only the parser extension; the chat client does not serialize Markdown. */
export default function remarkCjkFriendly(this: { data(): object }): void {
  const data = this.data() as { micromarkExtensions?: Extension[] };
  (data.micromarkExtensions ??= []).push(cjkFriendlyExtension());
}
