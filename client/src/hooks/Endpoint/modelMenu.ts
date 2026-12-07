import type { TModelMenuRule } from 'librechat-data-provider';

export function applyModelMenu(models: string[], rules: TModelMenuRule[]) {
  const byModel = new Map(rules.map((rule) => [rule.model, rule]));
  const labels = new Map(
    rules.flatMap(({ model, label }) => (label ? [[model, label] as const] : [])),
  );
  // Unranked models follow the ranked ones in the order returned by the catalog.
  const rank = (model: string) => byModel.get(model)?.rank ?? Number.MAX_SAFE_INTEGER;
  const visible = models
    .filter((model) => !byModel.get(model)?.hidden)
    .sort((a, b) => rank(a) - rank(b));
  return { labels, visible };
}
