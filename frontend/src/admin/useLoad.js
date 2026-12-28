import { useEffect, useRef, useState } from 'react';

import { useAction } from '../guard/useAction.js';

/** Runs request() once when the screen opens, and again only with reload(). */
export function useLoad(request) {
  const { busy, error, run } = useAction();
  const [data, setData] = useState(null);

  const reload = () => run(async () => setData(await request()));
  const first = useRef(reload);
  useEffect(() => {
    // The timer keeps React's double mount in development from sending it twice: opening a visit
    // is audited each time.
    const timer = setTimeout(() => first.current(), 0);
    return () => clearTimeout(timer);
  }, []);

  return { data, busy, error, reload };
}
