/** @jest-environment jsdom */
import { fireEvent, render, screen } from '@testing-library/react';
import type { ValidSource } from 'librechat-data-provider';
import { getUniqueDomainSources } from '../sources';
import Favicon, { StackedFavicons } from '../Favicon';

const sources = ['a', 'b', 'c', 'd', 'e'].map(
  (name) => ({ link: `https://www.${name}.example.com/page`, title: name }) as ValidSource,
);

const domains = (container: HTMLElement) =>
  [...container.querySelectorAll('img')].map((img) => img.getAttribute('alt'));

describe('StackedFavicons', () => {
  it('uses the cached icon route, preserves domain identity on error and handles a new site', () => {
    const { rerender } = render(<Favicon domain="docs.sample.org" />);
    const icon = screen.getByRole('img', { name: 'docs.sample.org' });
    expect(icon).toHaveAttribute('src', '/api/source-icon/docs.sample.org');
    fireEvent.error(icon);
    expect(screen.getByRole('img', { name: 'docs.sample.org' })).toHaveTextContent('D');
    rerender(<Favicon domain="second.org" />);
    expect(screen.getByRole('img')).toHaveAttribute('src', '/api/source-icon/second.org');
  });

  it('fills icon slots with distinct sites without conflating unrelated sibling hosts', () => {
    const links = ['sample.org', 'docs.sample.org', 'othersample.org', 'a.test.net', 'b.test.net'];
    const sites = links.map((name) => ({ link: `https://${name}`, title: name }) as ValidSource);
    expect(getUniqueDomainSources(sites, 4).map((item) => item.title)).toEqual([
      'sample.org',
      'othersample.org',
      'a.test.net',
      'b.test.net',
    ]);
  });

  it('shows the first three sources by default, each by its domain, overlapping after the first', () => {
    const { container } = render(<StackedFavicons sources={sources} />);
    expect(domains(container)).toEqual(['a.example.com', 'b.example.com', 'c.example.com']);
    const images = [...container.querySelectorAll('img')];
    expect(images[0].className).not.toContain('ms-[-0.375rem]');
    expect(images[1].className).toContain('ms-[-0.375rem]');
  });

  it('takes the last sources for a negative start, and a given range otherwise', () => {
    const last = render(<StackedFavicons sources={sources} start={-2} />);
    expect(domains(last.container)).toEqual(['d.example.com', 'e.example.com']);
    last.unmount();

    const range = render(<StackedFavicons sources={sources} start={1} end={2} />);
    expect(domains(range.container)).toEqual(['b.example.com']);
  });
});
