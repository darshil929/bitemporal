import {
  type IChartApi,
  LineSeries,
  LineStyle,
  type Time,
} from "lightweight-charts";

import type { components } from "@/lib/api";
import { formatPriceTick } from "@/lib/format";
import { type Indicator, indicatorLabel } from "@/lib/indicators";

import type { ChartColours } from "./chart-colours";

type PriceDay = components["schemas"]["PriceDayResponse"];
type OverlayField =
  | "sma_20"
  | "sma_50"
  | "sma_200"
  | "ema_20"
  | "ema_50"
  | "bollinger_20_upper"
  | "bollinger_20_lower";
export type OverlayInk = "text" | "textMuted" | "textSubtle";
export type OverlayStyle = Readonly<{ ink: OverlayInk; style: LineStyle }>;
export type OverlayLine = OverlayStyle &
  Readonly<{ label: string; field: OverlayField }>;
export type OverlayLabel = OverlayStyle &
  Readonly<{ label: string; y: number }>;

// Simple averages solid, exponential averages dashed and the band dotted, in the neutral inks, the
// shorter period the darker.
const STYLES: Readonly<Record<Indicator, OverlayStyle>> = {
  sma_20: { ink: "text", style: LineStyle.Solid },
  sma_50: { ink: "textMuted", style: LineStyle.Solid },
  sma_200: { ink: "textSubtle", style: LineStyle.Solid },
  ema_20: { ink: "text", style: LineStyle.Dashed },
  ema_50: { ink: "textMuted", style: LineStyle.Dashed },
  bollinger_20: { ink: "textSubtle", style: LineStyle.SparseDotted },
};
// The band draws both its edges; every other overlay is one line under its own name.
const BAND_EDGES = [
  ["BB upper", "bollinger_20_upper"],
  ["BB lower", "bollinger_20_lower"],
] as const;
// The library draws whole pixel widths.
const LINE_WIDTH = 2;
// Names closer than this beside the axis are pushed apart, the lower one down.
const LABEL_STEP = 20;

export function overlayLines(indicators: readonly Indicator[]): OverlayLine[] {
  return indicators.flatMap<OverlayLine>((indicator) =>
    indicator === "bollinger_20"
      ? BAND_EDGES.map(([label, field]) => ({
          ...STYLES[indicator],
          label,
          field,
        }))
      : [
          {
            ...STYLES[indicator],
            label: indicatorLabel(indicator),
            field: indicator,
          },
        ],
  );
}

/** The legend's keys: one per indicator, the band named once. */
export function overlayKeys(
  indicators: readonly Indicator[],
): (OverlayStyle & Readonly<{ label: string }>)[] {
  return indicators.map((indicator) => ({
    ...STYLES[indicator],
    label: indicatorLabel(indicator),
  }));
}

/** Each name at its line's last point, none closer to the one above it than a step. */
export function spreadLabels(labels: readonly OverlayLabel[]): OverlayLabel[] {
  const placed: OverlayLabel[] = [];
  for (const label of [...labels].sort((a, b) => a.y - b.y)) {
    const above = placed.at(-1);
    placed.push(
      above && label.y < above.y + LABEL_STEP
        ? { ...label, y: above.y + LABEL_STEP }
        : label,
    );
  }
  return placed;
}

// Each overlay as a line on the price axis, a day without its figure left open.
export function addOverlayLines(
  chart: IChartApi,
  days: readonly PriceDay[],
  lines: readonly OverlayLine[],
): {
  paint: (colours: ChartColours) => void;
  labels: () => OverlayLabel[];
} {
  const drawn = lines.map((line) => {
    const series = chart.addSeries(LineSeries, {
      lineWidth: LINE_WIDTH,
      lineStyle: line.style,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
      priceFormat: { type: "custom", formatter: formatPriceTick },
    });
    series.setData(
      days.map((day) => {
        const value = day[line.field];
        const time: Time = day.trade_date;
        return value === null ? { time } : { time, value };
      }),
    );
    const last = days.findLast((day) => day[line.field] !== null)?.[line.field];
    return { line, series, last };
  });
  return {
    paint(colours) {
      for (const { line, series } of drawn) {
        series.applyOptions({ color: colours[line.ink] });
      }
    },
    labels() {
      return spreadLabels(
        drawn.flatMap(({ line, series, last }) => {
          const y =
            last === undefined || last === null
              ? null
              : series.priceToCoordinate(last);
          return y === null
            ? []
            : [{ label: line.label, ink: line.ink, style: line.style, y }];
        }),
      );
    },
  };
}
