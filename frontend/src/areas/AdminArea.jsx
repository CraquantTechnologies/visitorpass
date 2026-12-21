import { useLanguage } from '../i18n/context.js';

export default function AdminArea() {
  const { t } = useLanguage();
  return (
    <main>
      <h1>{t('admin.title')}</h1>
    </main>
  );
}
