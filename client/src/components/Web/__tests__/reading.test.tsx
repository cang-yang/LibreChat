import React from 'react';
import remarkGfm from 'remark-gfm';
import Markdown from 'react-markdown';
import { renderToStaticMarkup } from 'react-dom/server';
import remarkCjkFriendly from '~/utils/remarkCjkFriendly';
import { numberSources } from '../numbering';
import { unicodeCitation } from '../plugin';

test('CJK emphasis respects inline code and escaped delimiters', () => {
  const render = (s: string) =>
    renderToStaticMarkup(<Markdown remarkPlugins={[remarkGfm, remarkCjkFriendly]}>{s}</Markdown>);
  expect(render('读成**“豆蔻年华的少女，风度翩翩的青年”**就好')).toContain(
    '<strong>“豆蔻年华的少女，风度翩翩的青年”</strong>',
  );
  expect(render('读成`**“示例”**`就好')).toContain('<code>**“示例”**</code>');
  expect(render(String.raw`读成\*\*“示例”\*\*就好`)).not.toContain('<strong>');
});

test('numbers exact pages across turns, not domains', () => {
  const first = { title: 'Guide', link: 'https://example.org/guide', type: 'link' as const };
  const second = { ...first, link: 'https://example.org/faq' };
  const sources = numberSources({ 0: { references: [first] }, 1: { references: [first, second] } });
  expect(Array.from(sources.values(), (s) => [s.number, s.link])).toEqual([
    [1, first.link],
    [2, second.link],
  ]);
});

test('groups neighboring citations but not citations on separate claims', () => {
  const tree = {
    type: 'root',
    children: [{ type: 'text', value: 'A\ue202turn0search0 \ue202turn1ref1 B\ue202turn0search2' }],
  };
  unicodeCitation()(tree);
  expect(tree.children.map((child) => child.type)).toEqual([
    'text',
    'composite-citation',
    'text',
    'citation',
  ]);
});
