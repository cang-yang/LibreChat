import { applyModelMenu } from './modelMenu';

describe('applyModelMenu', () => {
  it('only changes the menu: keeps exact IDs and shows new upstream models by default', () => {
    const models = ['vendor/one.2', 'embed', '__proto__', 'new-model'];
    const rules = [
      { model: 'embed', hidden: true },
      { model: '__proto__', rank: 0, label: 'Friendly name' },
      { model: 'retired-model', rank: 1 },
    ];
    const menu = applyModelMenu(models, rules);
    expect(menu.visible).toEqual(['__proto__', 'vendor/one.2', 'new-model']);
    expect(menu.labels.get('__proto__')).toBe('Friendly name');
    expect(models).toEqual(['vendor/one.2', 'embed', '__proto__', 'new-model']);
  });

  it('retains the display name of a hidden model for an existing chat', () => {
    const menu = applyModelMenu(
      ['old-model'],
      [{ model: 'old-model', hidden: true, label: 'Old model' }],
    );
    expect(menu.visible).toEqual([]);
    expect(menu.labels.get('old-model')).toBe('Old model');
  });
});
