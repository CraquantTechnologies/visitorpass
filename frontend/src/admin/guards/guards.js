// What the guard screens share. A PIN, a backup code and a mobile are only ever in memory.

/** The API takes no other user code. It is saved in small letters, without spaces around it. */
export const USER_CODE = '\\s*[A-Za-z0-9\\-]{2,20}\\s*';

/** A site by its ID, or null for one added since this tab was opened. */
export function siteName(t, { sites }, id) {
  const site = sites.find((one) => one.id === id);
  if (!site) return null;
  return site.active ? site.name : t('admin.filters.inactive', { name: site.name });
}

/** Only the details that differ from the saved guard. */
export function changesOf(guard, { name, site }) {
  return {
    ...(name.trim() !== guard.name && { name: name.trim() }),
    ...(site !== guard.site_id && { site_id: site }),
  };
}

/** Enough of the ID to tell two phones apart. The same phone has the same one for every guard. */
export const phoneOf = ({ device_uid: id }) => id.slice(0, 8);
