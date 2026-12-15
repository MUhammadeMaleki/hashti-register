"use client";

import { useEffect, useState } from "react";
import { auth, type SessionInfo } from "@/lib/api";

let inFlightSession: Promise<SessionInfo> | null = null;
let lastResetEvent: Event | null = null;

function fetchSession(): Promise<SessionInfo> {
  if (!inFlightSession) {
    const request = auth.session().finally(() => {
      if (inFlightSession === request) inFlightSession = null;
    });
    inFlightSession = request;
  }
  return inFlightSession;
}

export function useSession() {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    const refresh = () => {
      setLoading(true);
      fetchSession().then((value) => { if (active) setSession(value); })
        .catch(() => { if (active) setSession(null); })
        .finally(() => { if (active) setLoading(false); });
    };
    const onSessionChanged = (event: Event) => {
      if (lastResetEvent !== event) {
        lastResetEvent = event;
        inFlightSession = null;
      }
      refresh();
    };
    refresh();
    window.addEventListener("hashti:session-changed", onSessionChanged);
    return () => { active = false; window.removeEventListener("hashti:session-changed", onSessionChanged); };
  }, []);
  return { session, loading };
}
