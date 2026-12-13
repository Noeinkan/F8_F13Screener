import { useQuery } from "@tanstack/react-query";
import { Text } from "@mantine/core";
import { apiGet } from "@/api/client";

type AutoUpdate = {
  state: "ok" | "running" | "failed" | "missed" | "unknown";
  detail: string;
  last_success_at: string | null;
  last_attempt_at: string | null;
  next_run_at: string | null;
};

/** "today 15:01", "yesterday 23:01", "tomorrow 15:00" or "02/12/2026 23:00", in the reader's own time. */
export function formatMoment(iso: string | null, now = new Date()): string | null {
  if (!iso) return null;
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return null;
  const time = when.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  for (const [offset, label] of [[0, "today"], [-1, "yesterday"], [1, "tomorrow"]] as const) {
    const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset);
    if (when.toDateString() === day.toDateString()) return `${label} ${time}`;
  }
  return `${when.toLocaleDateString("en-GB")} ${time}`;
}

/** The scheduled updates' own line, so nobody presses Refresh "just in case". */
export function AutoUpdateStatus() {
  const { data } = useQuery({
    queryKey: ["auto-update"],
    queryFn: () => apiGet<AutoUpdate>("/api/updates/status"),
    refetchInterval: 5 * 60 * 1000,
  });
  if (!data) return null;

  const last = formatMoment(data.last_success_at);
  const next = formatMoment(data.next_run_at);
  const late = data.state === "failed" || data.state === "missed";
  return (
    <div style={{ marginTop: 8 }}>
      <Text size="xs" c={late ? "red.8" : "dimmed"} fw={late ? 700 : 400}>
        {data.state === "running" ? "Automatic update running now" : `Last automatic update: ${last ?? "none yet"}`}
      </Text>
      {late || data.state === "unknown" ? (
        <Text size="xs" c={late ? "red.8" : "dimmed"}>
          {data.detail}
        </Text>
      ) : null}
      {next ? (
        <Text size="xs" c="dimmed">
          Next: {next}
        </Text>
      ) : null}
    </div>
  );
}
