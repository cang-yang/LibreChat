import { webSnippet } from '../webSnippet';

describe('web citation previews', () => {
  it('removes masthead images and keeps linked evidence as plain text', () => {
    const content =
      '![Logo](https://a.example/logo.png) [![Home](https://a.example/home.png)](https://a.example/)\n\n' +
      '## 备案信息\n\n[公司名称](https://a.example/details?id=123) 成立于 2025 年';
    expect(webSnippet(content)).toBe('备案信息 公司名称 成立于 2025 年');
  });

  it('omits image-only snippets', () => {
    expect(webSnippet('![Logo](https://example.org/logo.png)')).toBeUndefined();
  });

  it('preserves values but not Markdown table separators', () => {
    expect(webSnippet('| Company | Record |\n| --- | --- |\n| Example | 42 |')).toBe(
      'Company Record Example 42',
    );
  });

  it('leaves plain text alone', () => {
    expect(webSnippet('A [1] < 3')).toBe('A [1] < 3');
    expect(webSnippet()).toBeUndefined();
  });
});
