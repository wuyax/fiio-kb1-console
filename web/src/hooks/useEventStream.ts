import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useWorkbenchStore } from "@/store/workbenchStore";
import type { KeyActivityEvent, RuntimeState } from "@/types/api";

export type StreamStatus = "connecting" | "connected" | "reconnecting";

export function useEventStream() {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const setKeyActivity = useWorkbenchStore((s) => s.setKeyActivity);
  const clearStaleKeyActivity = useWorkbenchStore((s) => s.clearStaleKeyActivity);

  useEffect(() => {
    if (typeof EventSource === "undefined") {
      return;
    }

    const es = new EventSource("/api/v1/events");

    es.onopen = () => {
      setStatus("connected");
    };

    es.onerror = () => {
      setStatus("reconnecting");
    };

    const onState = (evt: MessageEvent) => {
      try {
        const snap = JSON.parse(evt.data) as RuntimeState;
        queryClient.setQueryData(["state"], snap);
        setStatus("connected");
      } catch {
        // ignore malformed frame
      }
    };

    const onKeyActivity = (evt: MessageEvent) => {
      try {
        const data = JSON.parse(evt.data) as KeyActivityEvent;
        if (data?.key) {
          setKeyActivity(data.key, Boolean(data.down), Date.now());
        }
      } catch {
        // ignore
      }
    };

    es.addEventListener("state", onState as EventListener);
    es.addEventListener("key_activity", onKeyActivity as EventListener);

    const impulseCleanup = window.setInterval(() => {
      clearStaleKeyActivity(Date.now(), 350);
    }, 120);

    return () => {
      window.clearInterval(impulseCleanup);
      es.removeEventListener("state", onState as EventListener);
      es.removeEventListener("key_activity", onKeyActivity as EventListener);
      es.close();
    };
  }, [clearStaleKeyActivity, queryClient, setKeyActivity]);

  return status;
}
