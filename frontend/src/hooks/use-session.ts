"use client";

import { useEffect, useState } from "react";
import { auth, type SessionInfo } from "@/lib/api";

export function useSession() {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    const refresh = () => {
      setLoading(true);
      auth.session().then((value) => { if (active) setSession(value); })
        .catch(() => { if (active) setSession(null); })
        .finally(() => { if (active) setLoading(false); });
    };
    refresh();
    window.addEventListener("hashti:session-changed", refresh);
    return () => { active = false; window.removeEventListener("hashti:session-changed", refresh); };
  }, []);
  return { session, loading };
}
