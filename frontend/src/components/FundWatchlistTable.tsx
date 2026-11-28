import { useState, type ComponentProps } from "react";
import { Button, Checkbox, Group, Pill, Text, TextInput } from "@mantine/core";
import { DataTable } from "@/components/DataTable";

// SearchForAlpha's named watchlist limits.
const MAX_SYMBOLS = 10;
const MAX_NAME_LENGTH = 40;

function watchlistSymbol(row: Record<string, unknown>): string | undefined {
  if (row["Type"] !== "Long" || typeof row["Ticker"] !== "string") return undefined;
  const symbol = row["Ticker"].trim().toUpperCase().replace(/\.([A-Z])$/, "-$1");
  if (["UNKNOWN", "NONE", "NAN", "NULL"].includes(symbol)) return undefined;
  return /^[A-Z][A-Z0-9.-]{0,14}$/.test(symbol) ? symbol : undefined;
}

type Props = ComponentProps<typeof DataTable> & { fund: string };

export function FundWatchlistTable({ fund, ...tableProps }: Props) {
  const [name, setName] = useState(fund.slice(0, MAX_NAME_LENGTH));
  const [symbols, setSymbols] = useState<string[]>([]);

  function toggle(symbol: string) {
    setSymbols((current) => {
      if (current.includes(symbol)) return current.filter((item) => item !== symbol);
      return current.length < MAX_SYMBOLS ? [...current, symbol] : current;
    });
  }

  const trimmedName = name.trim();
  const canDownload = Boolean(trimmedName && symbols.length);
  const file = JSON.stringify({ version: 1, name: trimmedName, symbols });
  const href = `data:application/json;charset=utf-8,${encodeURIComponent(file)}`;

  return (
    <>
      <Group align="flex-end" mb="xs">
        <TextInput
          label="Watchlist name"
          value={name}
          maxLength={MAX_NAME_LENGTH}
          onChange={(event) => setName(event.currentTarget.value)}
        />
        <Button
          component="a"
          href={canDownload ? href : undefined}
          download="searchforalpha-watchlist.json"
          disabled={!canDownload}
        >
          Download SearchForAlpha watchlist
        </Button>
      </Group>
      <Text size="sm" c="dimmed" mb="xs">
        Select up to {MAX_SYMBOLS} holdings with stock tickers. In SearchForAlpha, open Edit watchlist and choose Import watchlist.
      </Text>
      {symbols.length > 0 && (
        <Pill.Group mb="xs">
          {symbols.map((symbol) => (
            <Pill key={symbol} withRemoveButton onRemove={() => toggle(symbol)}
              removeButtonProps={{ "aria-label": `Remove ${symbol} from watchlist` }}>
              {symbol}
            </Pill>
          ))}
        </Pill.Group>
      )}
      <DataTable
        {...tableProps}
        rowSelection={(row) => {
          const symbol = watchlistSymbol(row);
          if (!symbol) return null;
          const checked = symbols.includes(symbol);
          return (
            <Checkbox
              aria-label={`Select ${symbol} for watchlist`}
              checked={checked}
              disabled={!checked && symbols.length >= MAX_SYMBOLS}
              onChange={() => toggle(symbol)}
            />
          );
        }}
      />
    </>
  );
}
