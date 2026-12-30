import { useLanguage } from '../../i18n/context.js';
import Badge from '../Badge.jsx';
import Screen from '../Screen.jsx';
import { InsideSince } from './AlreadyInside.jsx';
import StepButtons from './StepButtons.jsx';

/**
 * People can share a mobile, so the guard says which of them this is. Someone who is already
 * inside cannot be picked (docs/decisions/0011).
 */
export default function PickVisitor({ entry, go, cancel, onCheckOut }) {
  const { t } = useLanguage();

  function pick(visitor) {
    if (visitor.id === entry.visitorId) return go('photo'); // keep what was edited
    const name = visitor.name;
    const company = visitor.company ?? '';
    return go('photo', { visitorId: visitor.id, form: { ...entry.form, name, company } });
  }

  function pickNew() {
    if (entry.visitorId === null) return go('photo');
    return go('photo', { visitorId: null, form: { ...entry.form, name: '', company: '' } });
  }

  return (
    <Screen title={t('pick.title')}>
      <ul className="people">
        {entry.visitors.map((visitor) => (
          <li key={visitor.id}>
            {visitor.inside ? (
              <div className="card">
                <strong>{visitor.name}</strong>
                {visitor.company && <small>{visitor.company}</small>}
                <Badge state="inside" />
                <InsideSince inside={visitor.inside} />
                <button
                  type="button"
                  aria-label={`${t('home.checkOut')}: ${visitor.name}`}
                  onClick={onCheckOut}
                >
                  {t('home.checkOut')}
                </button>
              </div>
            ) : (
              <button type="button" onClick={() => pick(visitor)}>
                {visitor.name}{' '}
                {visitor.company && <small>{visitor.company}</small>}
              </button>
            )}
          </li>
        ))}
      </ul>
      <button type="button" className="primary" onClick={pickNew}>
        {t('pick.new')}
      </button>
      <StepButtons onBack={() => go('mobile')} onCancel={cancel} />
    </Screen>
  );
}
