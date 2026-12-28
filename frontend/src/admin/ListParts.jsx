import { useLanguage } from '../i18n/context.js';
import { useAdmin } from './context.js';

// Parts of every list in the admin area. shown comes from useFiltered().

export function RefreshButton({ shown }) {
  const { t } = useLanguage();
  const failed = shown.failure && !shown.failure.more;
  return (
    <button type="button" disabled={!shown.canLoad} onClick={shown.refresh}>
      {failed ? t('common.retry') : t('onSite.refresh')}
    </button>
  );
}

export function ListStatus({ shown, empty }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  const { busy, list } = shown;
  return (
    <p role="status">
      {busy && t('common.wait')}
      {!busy && list && t('onSite.updated', { time: clock.formatClock(list.updatedAt) })}
      {!busy && list?.rows.length === 0 && ` ${empty}`}
    </p>
  );
}

export function MoreButton({ shown }) {
  const { t } = useLanguage();
  if (!shown.list?.nextCursor) return null;
  return (
    <button type="button" disabled={shown.busy} onClick={shown.more}>
      {shown.failure?.more ? t('common.retry') : t('onSite.more')}
    </button>
  );
}

export function Time({ at }) {
  const { clock } = useAdmin();
  return at ? <time dateTime={at}>{clock.formatTime(at)}</time> : null;
}

/**
 * Cards on a phone, a table on a wide screen. columns are [label, cell(row)], the first one naming
 * the row.
 */
export function RowTable({ rows, keyOf, columns }) {
  if (rows.length === 0) return null;
  const [[, name], ...others] = columns;
  return (
    <table className="register">
      <thead>
        <tr>
          {columns.map(([label]) => (
            <th key={label} scope="col">
              {label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={keyOf(row)}>
            <th scope="row">{name(row)}</th>
            {/* On a card there is no heading row, so each value carries its label. */}
            {others.map(([label, cell]) => (
              <td key={label} data-label={label}>
                {cell(row)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
