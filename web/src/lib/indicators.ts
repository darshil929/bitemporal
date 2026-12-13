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

export function indicatorLabel(indicator: Indicator): string {
  return INDICATORS.find(({ id }) => id === indicator)?.label ?? indicator;
}
