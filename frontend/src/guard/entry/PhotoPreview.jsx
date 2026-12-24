import { useEffect, useRef } from 'react';

import { useLanguage } from '../../i18n/context.js';

export default function PhotoPreview({ photo, className = 'photo' }) {
  const { t } = useLanguage();
  const image = useRef(null);

  useEffect(() => {
    const url = URL.createObjectURL(photo);
    image.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  return <img ref={image} className={className} alt={t('photo.alt')} />;
}
