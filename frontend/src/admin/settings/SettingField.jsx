import { useId } from 'react';

import { useLanguage } from '../../i18n/context.js';
import Field from '../Field.jsx';
import { limitsOf, shown } from './settings.js';

/** One setting: its field, then what is saved, the default, the limits and what else to know. */
export default function SettingField({ name, setting, note, text, problem, onChange }) {
  const { t } = useLanguage();
  const id = useId();
  const label = t(`admin.settings.${name}`);
  const about = {
    'aria-describedby': problem ? `${id}-problem ${id}` : id,
    'aria-invalid': problem ? true : undefined,
  };
  return (
    <>
      {typeof setting.value === 'boolean' ? (
        <label className="field">
          {label}
          <select {...about} value={text} onChange={(event) => onChange(event.target.value)}>
            <option value="on">{t('admin.settings.on')}</option>
            <option value="off">{t('admin.settings.off')}</option>
          </select>
        </label>
      ) : (
        <Field
          {...about}
          label={label}
          autoComplete="off"
          maxLength={100}
          // A phone's number pad has no + and no comma.
          inputMode={Array.isArray(setting.value) ? 'text' : 'numeric'}
          value={text}
          onChange={onChange}
        />
      )}
      {problem && (
        <div className="alert">
          <p id={`${id}-problem`}>
            {t('admin.settings.problem', { setting: label, reason: problem })}
          </p>
        </div>
      )}
      <p id={id} className="hint">
        {[
          t('admin.settings.now', { value: shown(t, name, setting.value) }),
          t('admin.settings.default', { value: shown(t, name, setting.default) }),
          limitsOf(t, name, setting),
        ]
          .filter(Boolean)
          .join(' ')}
      </p>
      {note && <p className="hint">{t(`admin.settings.${name}.note`)}</p>}
    </>
  );
}
