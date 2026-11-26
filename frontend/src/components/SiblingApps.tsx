import { Menu } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useLocation, useSearchParams } from "react-router-dom";

import {
  type SiblingKey,
  arrivedFrom,
  configuredSiblings,
  siblingLabel,
  siblingUrl,
} from "@/config/siblingApps";
import { useDemoSession } from "@/demo/useDemoSession";

type OwnerSession = { login_required: boolean; authenticated: boolean };

/**
 * `/api/session` answers only the owner: behind the production login
 * (F8_LOGIN_REQUIRED) it is 401 until signed in, and with the login off it is
 * the owner's own machine. On the demo the route does not exist.
 */
export function useOwnerSession() {
  return useQuery({
    queryKey: ["owner-session"],
    queryFn: async (): Promise<OwnerSession | null> => {
      const response = await fetch("/api/session", { credentials: "include" });
      return response.ok ? ((await response.json()) as OwnerSession) : null;
    },
    staleTime: Infinity,
    retry: false,
  });
}

/**
 * The sibling apps this viewer may open: none on the public demo (nor while
 * either check is loading), none unless `/api/session` says this is the owner,
 * and only those with a URL.
 */
export function useSiblingApps(): SiblingKey[] {
  const demo = useDemoSession();
  const owner = useOwnerSession();
  return useMemo(
    () =>
      demo.data && demo.data.demo === false && owner.data?.authenticated === true
        ? configuredSiblings()
        : [],
    [demo.data, owner.data],
  );
}

// `q` on Holdings Search is free text ("apple berkshire"); only an
// upper-case ticker-shaped query is passed on to the siblings.
const TICKER_SHAPE = /^[A-Z][A-Z0-9.-]{0,5}$/;

function useCurrentTicker(): string {
  const [searchParams] = useSearchParams();
  const q = (searchParams.get("q") ?? "").trim();
  return TICKER_SHAPE.test(q) ? q : "";
}

/**
 * Header cluster: "← Back to …" when the owner came from a sibling app, and an
 * Apps menu that opens the siblings on the searched ticker. Same tab. Renders an
 * empty spacer when there is nothing to show, so the pills keep their place.
 */
export function SiblingApps() {
  const siblings = useSiblingApps();
  const owner = useOwnerSession();
  const location = useLocation();
  const ticker = useCurrentTicker();
  const from = useMemo(() => arrivedFrom(location.search), [location.search]);
  const backUrl = from && siblings.includes(from) ? siblingUrl(from, ticker) : null;

  return (
    <div className="f8-topbar-siblings">
      {owner.data?.login_required ? (
        // A full page load: /logout is a server route, not a React one.
        <a href="/logout" className="f8-topbar-back" data-testid="owner-sign-out">
          Sign out
        </a>
      ) : null}
      {backUrl && from ? (
        <a href={backUrl} className="f8-topbar-back" data-testid="sibling-back-link">
          ← Back to {siblingLabel(from)}
        </a>
      ) : null}
      {siblings.length > 0 ? (
        <Menu position="bottom-end" withinPortal>
          <Menu.Target>
            <button
              type="button"
              className="f8-topbar-pill apps-button"
              aria-label="Open a sibling dashboard"
              data-testid="sibling-apps-trigger"
            >
              <span className="f8-topbar-pill-label">Apps</span>
              <span aria-hidden="true">▾</span>
            </button>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Label>{ticker ? `Open ${ticker} in` : "Open"}</Menu.Label>
            {siblings.map((key) => (
              <Menu.Item
                key={key}
                component="a"
                href={siblingUrl(key, ticker) ?? undefined}
                data-testid={`sibling-apps-${key}`}
              >
                {siblingLabel(key)}
              </Menu.Item>
            ))}
          </Menu.Dropdown>
        </Menu>
      ) : null}
    </div>
  );
}
