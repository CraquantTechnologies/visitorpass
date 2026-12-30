import { useLanguage } from '../../i18n/context.js';
import Icon from '../../ui/Icon.jsx';
import Screen from '../Screen.jsx';
import StepButtons from './StepButtons.jsx';

export function InsideSince({ inside }) {
  const { t, formatTime } = useLanguage();
  const time = formatTime(inside.since);
  return (
    <p className="notice wait">
      <Icon name="clock" />
      <span>{t('inside.since', { time, gate: inside.gate_name })}</span>
    </p>
  );
}

/** The server refused the entry: this person has an open visit here. The only way on is out. */
export default function AlreadyInside({ entry, go, cancel, onCheckOut }) {
  const { t } = useLanguage();
  return (
    <Screen title={t('inside.title')} error={entry.inside ? null : 'already_checked_in'}>
      <p>
        <strong>{entry.form.name.trim()}</strong>
      </p>
      {entry.inside && <InsideSince inside={entry.inside} />}
      <button type="button" className="primary" onClick={onCheckOut}>
        {t('home.checkOut')}
      </button>
      <StepButtons onBack={() => go('details')} onCancel={cancel} />
    </Screen>
  );
}
