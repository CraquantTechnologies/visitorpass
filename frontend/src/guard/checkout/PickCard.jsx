import { useLanguage } from '../../i18n/context.js';
import StepButtons from '../entry/StepButtons.jsx';
import Screen from '../Screen.jsx';
import VisitSummary from '../VisitSummary.jsx';

/** Several people with this mobile are inside. No photos here: each view is recorded. */
export default function PickCard({ draft, go, cancel, onPick }) {
  const { t } = useLanguage();
  return (
    <Screen title={t('out.pick')}>
      <ul className="people">
        {draft.visits.map((visit) => (
          <li key={visit.visit_id} className="card">
            <VisitSummary visit={visit} />
            <button
              type="button"
              aria-label={`${t('out.pickThis')}: ${visit.visitor_name}`}
              onClick={() => onPick(visit)}
            >
              {t('out.pickThis')}
            </button>
          </li>
        ))}
      </ul>
      <StepButtons
        onBack={() => go('mobile')}
        onCancel={cancel}
        cancelLabel={t('common.cancel')}
      />
    </Screen>
  );
}
