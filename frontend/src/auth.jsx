import { createContext, useContext, useEffect, useState, useCallback } from "react";
import { api, tokens } from "./api";

const Ctx = createContext(null);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);

  const loadMe = useCallback(async () => {
    try { setUser(await api("/auth/me/")); } catch { tokens.clear(); setUser(null); }
  }, []);

  useEffect(() => { (tokens.get() ? loadMe() : Promise.resolve()).finally(() => setReady(true)); }, [loadMe]);

  const login = async (phone_number, password) => {
    const data = await api("/auth/login/", { method: "POST", body: { phone_number, password }, auth: false });
    tokens.set({ access: data.access, refresh: data.refresh });
    setUser(data.user);
  };
  const adopt = (data) => { tokens.set({ access: data.access, refresh: data.refresh }); setUser(data.user); };
  const logout = () => { tokens.clear(); setUser(null); };

  return <Ctx.Provider value={{ user, ready, login, adopt, logout, reload: loadMe }}>{children}</Ctx.Provider>;
}
