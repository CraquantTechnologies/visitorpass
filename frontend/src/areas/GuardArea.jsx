import { useLanguage } from '../i18n/context.js';

export default function GuardArea() {
  const { t } = useLanguage();
  return (
    <main>
      <h1>{t('guard.title')}</h1>
    </main>
  );
}
