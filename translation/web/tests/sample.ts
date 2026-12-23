export const SAMPLE = {
  grids: [
    {
      id: 'g1',
      label: { de: 'Start', en: 'Home' },
      gridElements: [
        { label: { de: 'Igel', en: 'Hedgehog' }, pronunciation: {}, image: { id: 'x' }, wordForms: [] },
        {
          label: { de: 'Apfel' },
          wordForms: [{ lang: 'de', tags: ['PLURAL'], value: 'Äpfel', pronunciation: 'epfl' }, { value: 'neutral' }],
        },
        { label: { en: 'Only English' }, actions: [{ speakText: { de: 'Hallo' }, speakLanguage: 'de' }] },
      ],
    },
  ],
  metadata: { localeConfig: { contentLang: 'de' } },
};
