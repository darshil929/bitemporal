// The overlays the price chart offers, in the order its menu lists them. Each shares the price axis;
// an oscillator has a scale of its own and is not offered.
export const INDICATORS = [
  { id: "sma_20", label: "SMA 20", group: "Moving averages" },
  { id: "sma_50", label: "SMA 50", group: "Moving averages" },
  { id: "sma_200", label: "SMA 200", group: "Moving averages" },
  { id: "ema_20", label: "EMA 20", group: "Moving averages" },
  { id: "ema_50", label: "EMA 50", group: "Moving averages" },
  { id: "bollinger_20", label: "Bollinger 20, 2", group: "Bands" },
] as const;

export type Indicator = (typeof INDICATORS)[number]["id"];

export const INDICATOR_GROUPS = ["Moving averages", "Bands"] as const;

const SHOWN_AS: Partial<Record<Indicator, string>> = {
  bollinger_20: "Bollinger",
};

export function indicatorLabel(indicator: Indicator): string {
  return INDICATORS.find(({ id }) => id === indicator)?.label ?? indicator;
}

/** The indicators an address names, in the menu's order; a name it does not offer is passed over. */
export function addressIndicators(
  named: string | string[] | undefined,
): Indicator[] {
  const names = new Set([named ?? []].flat().join(",").split(","));
  return INDICATORS.filter(({ id }) => names.has(id)).map(({ id }) => id);
}

/** The chosen indicators as the select shows them, or None. */
export function indicatorsShown(chosen: readonly Indicator[]): string {
  return chosen.length === 0
    ? "None"
    : chosen.map((id) => SHOWN_AS[id] ?? indicatorLabel(id)).join(", ");
}

/** The choice with one indicator added or taken away, in the menu's order. */
export function toggleIndicator(
  chosen: readonly Indicator[],
  indicator: Indicator,
): Indicator[] {
  const next = new Set(chosen);
  if (!next.delete(indicator)) {
    next.add(indicator);
  }
  return INDICATORS.filter(({ id }) => next.has(id)).map(({ id }) => id);
}
