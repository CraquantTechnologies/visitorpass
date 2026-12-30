import { useLanguage } from '../i18n/context.js';
import Icon from '../ui/Icon.jsx';

const ICONS = { inside: 'person', left: 'leave' };

/** Where the visitor is, inside or left: always a word and an icon, never only a colour. */
export default function Badge({ state }) {
  const { t } = useLanguage();
  return (
    <span className={`badge ${state}`}>
      <Icon name={ICONS[state]} />
      {t(`badge.${state}`)}
    </span>
  );
}
