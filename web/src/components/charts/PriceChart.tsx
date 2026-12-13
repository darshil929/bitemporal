"use client";

import {
  CandlestickSeries,
  type CandlestickSeriesPartialOptions,
  ColorType,
  createChart,
  CrosshairMode,
  type DeepPartial,
  type TimeChartOptions,
  LineStyle,
  type Time,
  TickMarkType,
} from "lightweight-charts";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";

import { ActionMarker } from "@/components/status/ActionMarker";
import { NullValue } from "@/components/values/NullValue";
import type { components } from "@/lib/api";
import {
  asText,
  formatBps,
  formatDate,
  formatMonth,
  formatPrice,
  formatPriceTick,
  formatVolumeTick,
} from "@/lib/format";
import type { Indicator } from "@/lib/indicators";

import {
  ACTION_LEGEND_LABELS,
  actionLegendKinds,
  chartActionMarkers,
  MARKER_STRIP_HEIGHT,
  placeActionMarkers,
  type PlacedActionMarker,
} from "./action-markers";
import {
  type ChartColours,
  chartColours,
  onThemeChange,
} from "./chart-colours";
import { CARD_WIDTH, CrosshairCard } from "./CrosshairCard";
import {
  addOverlayLines,
  type OverlayInk,
  type OverlayLabel,
  type OverlayStyle,
  overlayKeys,
  overlayLines,
} from "./overlay-lines";
import { addSpreadArea, SPREAD_LIMIT_BPS, spreadAxisTop } from "./spread-area";
import {
  type VolumeBar,
  type VolumeBarOptions,
  VolumeBars,
} from "./volume-bars";

type PriceDay = components["schemas"]["PriceDayResponse"];
type PriceHistory = components["schemas"]["PriceHistoryResponse"];
type CorporateAction = components["schemas"]["CorporateActionResponse"];

const PRICE_PANE_HEIGHT = 290;
// The volume and spread panes each hold a header above their plot.
const PANE_HEADER_HEIGHT = 28;
// Between a pane's header and the top of its plot.
const PANE_HEADER_GAP = 6;
const VOLUME_PANE_HEIGHT = PANE_HEADER_HEIGHT + 70;
const SPREAD_PANE_HEIGHT = PANE_HEADER_HEIGHT + 72;
const PANE_SEPARATOR_HEIGHT = 1;
const TIME_AXIS_HEIGHT = 28;
const AXIS_WIDTH = 64;
// Overlays are named in a column of their own beside the price axis.
const LABEL_COLUMN_WIDTH = 64;
const AXIS_FONT_SIZE = 11;
// The highest and lowest prices sit this far inside the price pane.
const PRICE_MARGIN = 0.06;
const NO_ACTIONS: readonly CorporateAction[] = [];
const NO_INDICATORS: readonly Indicator[] = [];

// Months, and years where a range crosses one; the days between are left unlabelled. The axis
// names a day as the data did, here `YYYY-MM-DD`, or as a business day.
function timeTick(time: Time, type: TickMarkType): string {
  const [year, month] =
    typeof time === "object"
      ? [time.year, time.month]
      : String(time).split("-").map(Number);
  if (type === TickMarkType.Year) {
    return String(year);
  }
  return type === TickMarkType.Month ? formatMonth(month) : "";
}

function chartOptions(
  colours: ChartColours,
  fontFamily: string,
  axisWidth: number,
): DeepPartial<TimeChartOptions> {
  return {
    autoSize: true,
    handleScroll: false,
    handleScale: false,
    layout: {
      background: { type: ColorType.Solid, color: colours.surfaceRaised },
      textColor: colours.textSubtle,
      fontSize: AXIS_FONT_SIZE,
      fontFamily,
      // The page credits the library in its footer, without a logo on the chart.
      attributionLogo: false,
      panes: { separatorColor: colours.border, enableResize: false },
    },
    grid: {
      vertLines: { visible: false },
      horzLines: { color: colours.border },
    },
    rightPriceScale: {
      borderVisible: false,
      minimumWidth: axisWidth,
      entireTextOnly: true,
    },
    timeScale: {
      borderVisible: false,
      fixLeftEdge: true,
      fixRightEdge: true,
      tickMarkFormatter: timeTick,
    },
    crosshair: {
      mode: CrosshairMode.Normal,
      horzLine: { visible: false, labelVisible: false },
      vertLine: {
        color: colours.textMuted,
        width: 1,
        style: LineStyle.Solid,
        labelVisible: false,
      },
    },
  };
}

function candleColours(colours: ChartColours): CandlestickSeriesPartialOptions {
  return {
    upColor: colours.up,
    downColor: colours.down,
    wickUpColor: colours.up,
    wickDownColor: colours.down,
  };
}

function volumeColours(colours: ChartColours): Partial<VolumeBarOptions> {
  return {
    deliveredColor: colours.textMuted,
    notDeliveredColor: colours.borderStrong,
    noFigureColor: colours.textSubtle,
  };
}

function volumeBar(day: PriceDay): VolumeBar {
  return {
    time: day.trade_date,
    volume: day.volume,
    delivered: day.delivery_quantity,
  };
}

function candle({ trade_date: time, open, high, low, close }: PriceDay) {
  return open === null || high === null || low === null || close === null
    ? { time }
    : { time, open, high, low, close };
}

type PriceChartProps = Readonly<{
  /** The range's days at one venue, oldest first, as the price history read returns them. */
  history: PriceHistory;
  /** The instrument's actions, which name what adjusts a day's prices. */
  actions?: readonly CorporateAction[];
  /** The overlays drawn on the price axis, from the API's figures for each day. */
  indicators?: readonly Indicator[];
  /** The choice between this chart and a table of its values. */
  viewSwitch?: ReactNode;
}>;

// One venue's candles, adjusted for every later split and bonus, with the shares traded under
// them and, where both venues list the instrument, the spread between their closes; the row above
// reads the day under the crosshair, or the newest day.
export function PriceChart({
  history,
  actions = NO_ACTIONS,
  indicators = NO_INDICATORS,
  viewSwitch,
}: PriceChartProps) {
  const { venue, days, venue_spread_median_bps: spreadMedian } = history;
  const hasSpread = spreadMedian !== null;
  const markerGroups = useMemo(
    () => chartActionMarkers(days, actions),
    [days, actions],
  );
  const legendKinds = useMemo(
    () => actionLegendKinds(markerGroups),
    [markerGroups],
  );
  const lines = useMemo(() => overlayLines(indicators), [indicators]);
  const axisWidth =
    lines.length > 0 ? AXIS_WIDTH + LABEL_COLUMN_WIDTH : AXIS_WIDTH;
  const container = useRef<HTMLDivElement>(null);
  const [overlayLabels, setOverlayLabels] = useState<readonly OverlayLabel[]>(
    [],
  );
  const [hovered, setHovered] = useState<{ index: number; left: number }>();
  const [placedMarkers, setPlacedMarkers] = useState<
    readonly PlacedActionMarker[]
  >([]);

  useEffect(() => {
    const element = container.current;
    if (!element) {
      return;
    }
    const colours = chartColours();
    const chart = createChart(
      element,
      chartOptions(colours, getComputedStyle(element).fontFamily, axisWidth),
    );
    const candles = chart.addSeries(CandlestickSeries, {
      ...candleColours(colours),
      borderVisible: false,
      priceLineVisible: false,
      lastValueVisible: false,
      priceFormat: { type: "custom", formatter: formatPriceTick },
    });
    candles.priceScale().applyOptions({
      scaleMargins: {
        top: PRICE_MARGIN,
        bottom:
          markerGroups.length > 0
            ? MARKER_STRIP_HEIGHT / PRICE_PANE_HEIGHT + PRICE_MARGIN
            : PRICE_MARGIN,
      },
    });
    const volume = chart.addCustomSeries(
      new VolumeBars(),
      {
        ...volumeColours(colours),
        priceLineVisible: false,
        lastValueVisible: false,
        priceFormat: { type: "custom", formatter: formatVolumeTick },
      },
      1,
    );
    volume.priceScale().applyOptions({
      scaleMargins: {
        top: PANE_HEADER_HEIGHT / VOLUME_PANE_HEIGHT,
        bottom: 0,
      },
    });
    const spread = hasSpread
      ? addSpreadArea(chart, days, 2, PANE_HEADER_HEIGHT / SPREAD_PANE_HEIGHT)
      : undefined;
    const overlays =
      lines.length > 0 ? addOverlayLines(chart, days, lines) : undefined;
    overlays?.paint(colours);
    candles.setData(days.map(candle));
    volume.setData(days.map(volumeBar));
    spread?.paint(colours);
    // The container holds the panes' heights exactly, so shares of it give each its own.
    const heights = [PRICE_PANE_HEIGHT, VOLUME_PANE_HEIGHT, SPREAD_PANE_HEIGHT];
    chart
      .panes()
      .forEach((pane, index) => pane.setStretchFactor(heights[index]));
    const timeScale = chart.timeScale();
    timeScale.fitContent();
    const place = () => {
      setOverlayLabels(overlays?.labels() ?? []);
      if (markerGroups.length === 0) {
        setPlacedMarkers([]);
        return;
      }
      const plotWidth =
        timeScale.width?.() ?? Math.max(0, element.clientWidth - axisWidth);
      setPlacedMarkers(
        placeActionMarkers(
          markerGroups,
          (tradeDate) =>
            timeScale.timeToCoordinate?.(tradeDate as Time) ?? null,
          plotWidth,
        ),
      );
    };
    const frame = requestAnimationFrame(place);
    timeScale.subscribeSizeChange?.(place);
    chart.subscribeCrosshairMove(({ logical, point }) =>
      setHovered(
        logical === undefined || point === undefined
          ? undefined
          : {
              index: Math.round(logical),
              left: cardLeft(point.x, element.clientWidth, axisWidth),
            },
      ),
    );
    const stopWatching = onThemeChange(() => {
      const next = chartColours();
      chart.applyOptions(
        chartOptions(next, getComputedStyle(element).fontFamily, axisWidth),
      );
      candles.applyOptions(candleColours(next));
      overlays?.paint(next);
      volume.applyOptions(volumeColours(next));
      spread?.paint(next);
    });
    return () => {
      cancelAnimationFrame(frame);
      timeScale.unsubscribeSizeChange?.(place);
      stopWatching();
      chart.remove();
    };
  }, [days, hasSpread, markerGroups, lines, axisWidth]);

  const hoveredDay = hovered ? days[hovered.index] : undefined;
  const shown = hoveredDay ?? days.at(-1);

  return (
    <section className="flex flex-col gap-3 rounded-sm border border-border bg-surface-raised p-card">
      <div className="flex flex-wrap items-center gap-4">
        <h2 className="text-heading text-text">Price</h2>
        <div className="flex flex-wrap items-center gap-3.5 text-header font-normal text-text-muted">
          <span className="flex items-center gap-1.5">
            <svg aria-hidden="true" width="18" height="12" viewBox="0 0 18 12">
              <rect x="2" y="2" width="6" height="8" className="fill-up" />
              <rect x="10" y="3" width="6" height="7" className="fill-down" />
            </svg>
            {venue}
          </span>
          {overlayKeys(indicators).map((key) => (
            <span key={key.label} className="flex items-center gap-1.5">
              <LineKey ink={key.ink} style={key.style} width={16} />
              {key.label}
            </span>
          ))}
          {legendKinds.map((kind) => (
            <span key={kind} className="flex items-center gap-[5px]">
              <span aria-hidden="true" className="inline-flex">
                <ActionMarker actionType={kind} />
              </span>
              {ACTION_LEGEND_LABELS[kind]}
            </span>
          ))}
        </div>
        {viewSwitch ? <div className="ml-auto">{viewSwitch}</div> : null}
      </div>
      {shown ? <DayReadout day={shown} /> : null}
      <div
        className="relative"
        style={{
          height:
            PRICE_PANE_HEIGHT +
            PANE_SEPARATOR_HEIGHT +
            VOLUME_PANE_HEIGHT +
            (hasSpread ? PANE_SEPARATOR_HEIGHT + SPREAD_PANE_HEIGHT : 0) +
            TIME_AXIS_HEIGHT,
        }}
      >
        <div ref={container} className="absolute inset-0" />
        {markerGroups.length > 0 && placedMarkers.length > 0 ? (
          <ActionMarkerOverlay placed={placedMarkers} />
        ) : null}
        {overlayLabels.length > 0 ? (
          <OverlayNames labels={overlayLabels} />
        ) : null}
        {hovered && hoveredDay ? (
          <CrosshairCard
            day={hoveredDay}
            venue={venue}
            hasSpread={hasSpread}
            actions={actions}
            left={hovered.left}
          />
        ) : null}
        <PaneHeader
          top={PRICE_PANE_HEIGHT + PANE_SEPARATOR_HEIGHT}
          title="Volume"
          caption="Shares traded each day, adjusted for splits and bonuses"
        >
          <VolumeKeys />
        </PaneHeader>
        {hasSpread ? (
          <PaneHeader
            top={
              PRICE_PANE_HEIGHT +
              PANE_SEPARATOR_HEIGHT +
              VOLUME_PANE_HEIGHT +
              PANE_SEPARATOR_HEIGHT
            }
            title="Venue spread"
            caption={spreadCaption(spreadMedian, days)}
          />
        ) : null}
      </div>
    </section>
  );
}

function ActionMarkerOverlay({
  placed,
}: Readonly<{ placed: readonly PlacedActionMarker[] }>) {
  const stripCenter = PRICE_PANE_HEIGHT - MARKER_STRIP_HEIGHT / 2;
  return (
    <div
      data-testid="action-markers"
      className="pointer-events-none absolute inset-x-0 top-0 z-[5]"
      style={{ height: PRICE_PANE_HEIGHT }}
    >
      {placed.map((marker) => (
        <div
          key={`line:${marker.exDate}`}
          data-tone={marker.hasUnhandled ? "flag" : "neutral"}
          className={`absolute top-0 w-px ${marker.hasUnhandled ? "bg-flag" : "bg-border-strong"}`}
          style={{ left: marker.lineX, height: stripCenter }}
        />
      ))}
      {placed.flatMap((marker) =>
        marker.badges.map((badge) => (
          <span
            key={`${marker.exDate}:${badge.type}`}
            className="absolute inline-flex -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface-raised"
            style={{ left: badge.x, top: stripCenter }}
          >
            <ActionMarker actionType={badge.type} />
          </span>
        )),
      )}
    </div>
  );
}

const INK_CLASSES: Record<OverlayInk, string> = {
  text: "text-text",
  textMuted: "text-text-muted",
  textSubtle: "text-text-subtle",
};
const DASHES: Partial<Record<LineStyle, string>> = {
  [LineStyle.Dashed]: "5 3",
  [LineStyle.SparseDotted]: "1.5 3",
};

function LineKey({
  ink,
  style,
  width,
}: OverlayStyle & Readonly<{ width: number }>) {
  return (
    <svg
      aria-hidden="true"
      width={width}
      height="12"
      viewBox={`0 0 ${width} 12`}
      className={INK_CLASSES[ink]}
    >
      <line
        x1="1"
        y1="6"
        x2={width - 1}
        y2="6"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeDasharray={DASHES[style]}
      />
    </svg>
  );
}

// Each overlay named beside the price axis at the height its line ends.
function OverlayNames({
  labels,
}: Readonly<{ labels: readonly OverlayLabel[] }>) {
  return (
    <div
      data-testid="overlay-names"
      className="pointer-events-none absolute top-0 right-0 z-[5]"
      style={{ width: LABEL_COLUMN_WIDTH, height: PRICE_PANE_HEIGHT }}
    >
      {labels.map((label) => (
        <span
          key={label.label}
          className="absolute left-0 flex -translate-y-1/2 items-center gap-1 text-caption whitespace-nowrap text-text"
          style={{ top: label.y }}
        >
          <LineKey ink={label.ink} style={label.style} width={10} />
          {label.label}
        </span>
      ))}
    </div>
  );
}

// The card sits right of the crosshair, or left of it where the right would run past the chart.
const CARD_OFFSET = 14;

function cardLeft(x: number, width: number, axisWidth: number): number {
  return x + CARD_OFFSET + CARD_WIDTH <= width - axisWidth
    ? x + CARD_OFFSET
    : x - CARD_OFFSET - CARD_WIDTH;
}

function DayReadout({ day }: Readonly<{ day: PriceDay }>) {
  const prices = [
    ["O", day.open],
    ["H", day.high],
    ["L", day.low],
    ["C", day.close],
  ] as const;
  return (
    <p className="flex items-center gap-3 text-header">
      <span className="text-text">{formatDate(day.trade_date)}</span>
      {prices.map(([label, value]) => (
        <span key={label} className="flex gap-1 font-normal">
          <span className="text-text-subtle">{label}</span>
          <span className="text-text tabular-nums">
            {value === null ? (
              <NullValue reason="No price for this day" />
            ) : (
              formatPrice(value).text
            )}
          </span>
        </span>
      ))}
    </p>
  );
}

const VOLUME_KEYS = [
  ["fill-text-muted", "Delivered"],
  ["fill-border-strong", "Not delivered"],
  ["fill-text-subtle", "No delivery figure"],
] as const;

function VolumeKeys() {
  return (
    <span className="flex items-center gap-3.5 text-header font-normal text-text-muted">
      {VOLUME_KEYS.map(([fill, label]) => (
        <span key={label} className="flex items-center gap-[5px]">
          <svg aria-hidden="true" width="10" height="12" viewBox="0 0 10 12">
            <rect x="2" y="1" width="6" height="10" className={fill} />
          </svg>
          {label}
        </span>
      ))}
    </span>
  );
}

// The range's median spread, and the limit where the axis stops short of it.
function spreadCaption(median: number, days: readonly PriceDay[]): string {
  const widest = Math.max(...days.map((day) => day.venue_spread_bps ?? 0));
  const limit =
    spreadAxisTop(widest) >= SPREAD_LIMIT_BPS
      ? ""
      : ` Limit ${SPREAD_LIMIT_BPS} bps, beyond the axis`;
  return `Median ${asText(formatBps(median))} over the range.${limit}`;
}

type PaneHeaderProps = Readonly<{
  top: number;
  title: string;
  caption: string;
  children?: ReactNode;
}>;

// Sits over the top of a pane, which the chart leaves empty for it.
function PaneHeader({ top, title, caption, children }: PaneHeaderProps) {
  return (
    <div
      className="pointer-events-none absolute inset-x-0 z-10 flex items-center justify-between gap-4 bg-surface-raised"
      style={{ top, height: PANE_HEADER_HEIGHT - PANE_HEADER_GAP }}
    >
      <div className="flex items-center gap-4">
        <span className="text-cell font-medium text-text">{title}</span>
        {children}
      </div>
      <span className="text-caption text-text-subtle">{caption}</span>
    </div>
  );
}
