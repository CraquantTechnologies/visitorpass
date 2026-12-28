import { createContext, useContext } from 'react';

/** What every signed-in admin screen needs: { choices, clock }. Frame.jsx provides it. */
export const AdminContext = createContext(null);

export function useAdmin() {
  return useContext(AdminContext);
}
