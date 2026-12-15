/** Select page passages locally. The gateway already ranks URLs; without a
 * passage ranker the SDK sends just the beginning of every page. */
const searchPassages = {
  provider: 'local',
  async rerank(query, documents, limit) {
    const terms = new Set(
      Array.from(
        query.toLowerCase().matchAll(/[\p{Script=Latin}\d_]{2,}|(?=(\p{Script=Han}{2}))/gu),
        (m) => m[1] ?? m[0],
      ).slice(0, 100),
    );
    const ranked = documents.map((text, index) => {
      const content = text.toLowerCase();
      let score = 0;
      for (const term of terms) {
        if (content.includes(term)) {
          score++;
        }
      }
      return { text, index, score: score / Math.max(1, terms.size) };
    });
    ranked.sort((a, b) => b.score - a.score);
    const kept = [];
    for (const candidate of ranked) {
      if (kept.length >= limit) break;
      // The SDK expands each selected passage to include adjacent text.
      if (kept.some((p) => Math.abs(p.index - candidate.index) <= 1 || p.text === candidate.text)) {
        continue;
      }
      kept.push(candidate);
    }
    return kept.map(({ text, score }) => ({ text, score }));
  },
};

module.exports = searchPassages;
