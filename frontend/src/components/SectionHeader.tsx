import { ReactNode, useLayoutEffect, useRef, useState } from "react";
import { ActionIcon, Group } from "@mantine/core";

type SectionHeaderProps = {
  title: string;
  caption?: ReactNode;
  right?: ReactNode;
};

function Chevron({ opened }: { opened: boolean }) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      style={{ transform: opened ? undefined : "rotate(-90deg)", transition: "transform 150ms" }}
      aria-hidden
    >
      <polyline points="6 9 12 15 18 9" />
    </svg>
  );
}

/**
 * Title row of a panel. Every titled panel is a Mantine Paper whose first child
 * is this header, so the header doubles as the panel's minimise control: the
 * chevron marks the parent Paper `data-f8-collapsed`, and styles.css hides
 * everything in it except this header. Callers need no change. Outside a Paper
 * the chevron is not shown.
 */
export function SectionHeader({ title, caption, right }: SectionHeaderProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [inPanel, setInPanel] = useState(false);
  const [opened, setOpened] = useState(true);

  useLayoutEffect(() => {
    const parent = ref.current?.parentElement;
    setInPanel(Boolean(parent?.classList.contains("mantine-Paper-root")));
  }, []);

  useLayoutEffect(() => {
    const parent = ref.current?.parentElement;
    if (!inPanel || !parent) return;
    if (opened) parent.removeAttribute("data-f8-collapsed");
    else parent.setAttribute("data-f8-collapsed", "true");
  }, [inPanel, opened]);

  const toggle = () => setOpened((value) => !value);

  return (
    <div ref={ref} className="f8-section-header" style={{ marginBottom: "0.5rem" }}>
      {/* wrap: on a phone the export links drop below the title instead of
          pushing the page wider than the screen. */}
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="md">
        <div
          style={{
            display: "flex",
            alignItems: "flex-start",
            gap: 6,
            cursor: inPanel ? "pointer" : undefined,
          }}
          onClick={inPanel ? toggle : undefined}
        >
          {inPanel ? (
            <ActionIcon
              variant="subtle"
              color="gray"
              size="sm"
              mt={2}
              aria-label={opened ? `Minimise ${title}` : `Expand ${title}`}
              aria-expanded={opened}
              onClick={(event) => {
                event.stopPropagation();
                toggle();
              }}
            >
              <Chevron opened={opened} />
            </ActionIcon>
          ) : null}
          <div>
            <h2 className="f8-section-title">{title}</h2>
            {caption && opened ? <p className="f8-section-caption">{caption}</p> : null}
          </div>
        </div>
        {/* maxWidth, not flexShrink 0: a row of several links must be free to
            wrap onto two lines at phone width rather than overflow. */}
        {right && opened ? <div style={{ maxWidth: "100%", minWidth: 0 }}>{right}</div> : null}
      </Group>
    </div>
  );
}
