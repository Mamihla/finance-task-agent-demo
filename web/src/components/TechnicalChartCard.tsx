import {
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Customized,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type {
  TechnicalChartLatestSnapshot,
  TechnicalChartPayload,
} from "../types";

interface TechnicalChartCardProps {
  payload: TechnicalChartPayload;
}

interface TechnicalChartDatum {
  date: string;
  open?: number;
  high?: number;
  low?: number;
  close?: number;
  ma20?: number;
  ma60?: number;
  volume?: number;
  turnover?: number;
  macd_dif?: number;
  macd_dea?: number;
  macd_hist?: number;
  rsi14?: number;
}

interface TooltipPayloadRow {
  dataKey?: string;
  name?: string;
  color?: string;
  value?: number | string;
  payload?: TechnicalChartDatum;
}

interface AxisWithScale {
  scale?: ((value: number | string) => number) & { bandwidth?: () => number };
}

const TECHNICAL_CHART_COLORS = {
  grid: "rgba(148, 163, 184, 0.22)",
  gridSubtle: "rgba(148, 163, 184, 0.18)",
  tick: "#94a3b8",
  rising: "#34d399",
  falling: "#f87171",
  risingFill: "rgba(52, 211, 153, 0.22)",
  fallingFill: "rgba(248, 113, 113, 0.22)",
  ma20: "#22d3ee",
  ma60: "#f59e0b",
  rsi: "#a78bfa",
  reference: "rgba(203, 213, 225, 0.28)",
};

interface CustomizedLayerProps {
  data?: TechnicalChartDatum[];
  offset?: { left?: number; top?: number; width?: number; height?: number };
  xAxisMap?: Record<string, AxisWithScale>;
  yAxisMap?: Record<string, AxisWithScale>;
}

function mergeTechnicalChartData(payload: TechnicalChartPayload): TechnicalChartDatum[] {
  const byDate = new Map<string, TechnicalChartDatum>();

  const ensurePoint = (date: string) => {
    const existing = byDate.get(date);
    if (existing) {
      return existing;
    }
    const nextPoint: TechnicalChartDatum = { date };
    byDate.set(date, nextPoint);
    return nextPoint;
  };

  for (const item of payload.candles) {
    Object.assign(ensurePoint(item.date), item);
  }
  for (const item of payload.moving_averages) {
    Object.assign(ensurePoint(item.date), item);
  }
  for (const item of payload.volume_series) {
    Object.assign(ensurePoint(item.date), item);
  }
  for (const item of payload.indicator_series) {
    Object.assign(ensurePoint(item.date), item);
  }

  return Array.from(byDate.keys())
    .sort((left, right) => left.localeCompare(right))
    .map((date) => byDate.get(date) ?? { date });
}

function formatDateLabel(date: string) {
  const match = date.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) {
    return date;
  }
  return `${match[2]}/${match[3]}`;
}

function formatCompactNumber(value: number | string | null | undefined, digits = 2) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return "--";
  }
  const absoluteValue = Math.abs(value);
  if (absoluteValue >= 100000000) {
    return `${(value / 100000000).toFixed(digits)}亿`;
  }
  if (absoluteValue >= 10000) {
    return `${(value / 10000).toFixed(digits)}万`;
  }
  return value.toLocaleString("en-US", {
    maximumFractionDigits: digits,
    minimumFractionDigits: absoluteValue < 100 ? Math.min(digits, 2) : 0,
  });
}

function formatPrice(value: number | string | null | undefined) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return "--";
  }
  return value.toFixed(2);
}

function formatPercent(value: number | string | null | undefined) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return "--";
  }
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${value.toFixed(2)}%`;
}

function buildSnapshotItems(snapshot: TechnicalChartLatestSnapshot) {
  return [
    { label: "Close", value: formatPrice(snapshot.close) },
    { label: "Change", value: formatPercent(snapshot.change_pct) },
    { label: "MA20", value: formatPrice(snapshot.ma20) },
    { label: "MA60", value: formatPrice(snapshot.ma60) },
    { label: "Volume", value: formatCompactNumber(snapshot.volume, 1) },
    { label: "Turnover", value: formatCompactNumber(snapshot.turnover, 1) },
    { label: "MACD Hist", value: formatPrice(snapshot.macd_hist) },
    { label: "RSI14", value: formatPrice(snapshot.rsi14) },
  ];
}

function SnapshotStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="technical-chart-stat">
      <span className="technical-chart-stat-label">{label}</span>
      <strong className="technical-chart-stat-value">{value}</strong>
    </div>
  );
}

function CandlestickLayer({ data = [], xAxisMap, yAxisMap }: CustomizedLayerProps) {
  const xAxis = Object.values(xAxisMap ?? {})[0];
  const yAxis = Object.values(yAxisMap ?? {})[0];
  const xScale = xAxis?.scale;
  const yScale = yAxis?.scale;
  if (!xScale || !yScale || data.length <= 0) {
    return null;
  }

  const bandwidth = typeof xScale.bandwidth === "function" ? xScale.bandwidth() : 0;
  const candleWidth = Math.max(4, Math.min(14, (bandwidth || 18) * 0.58));

  return (
    <g className="technical-chart-candles">
      {data.map((point) => {
        if (
          typeof point.open !== "number" ||
          typeof point.high !== "number" ||
          typeof point.low !== "number" ||
          typeof point.close !== "number"
        ) {
          return null;
        }

        const scaledX = xScale(point.date);
        const centerX = Number(scaledX) + (bandwidth ? bandwidth / 2 : 0);
        const yOpen = Number(yScale(point.open));
        const yClose = Number(yScale(point.close));
        const yHigh = Number(yScale(point.high));
        const yLow = Number(yScale(point.low));
        if ([centerX, yOpen, yClose, yHigh, yLow].some((value) => !Number.isFinite(value))) {
          return null;
        }

        const bodyTop = Math.min(yOpen, yClose);
        const bodyHeight = Math.max(1.5, Math.abs(yClose - yOpen));
        const rising = point.close >= point.open;
        const color = rising ? TECHNICAL_CHART_COLORS.rising : TECHNICAL_CHART_COLORS.falling;

        return (
          <g key={point.date}>
            <line
              x1={centerX}
              x2={centerX}
              y1={yHigh}
              y2={yLow}
              stroke={color}
              strokeWidth={1.2}
              strokeLinecap="round"
            />
            <rect
              x={centerX - candleWidth / 2}
              y={bodyTop}
              width={candleWidth}
              height={bodyHeight}
              rx={2}
              fill={rising ? TECHNICAL_CHART_COLORS.risingFill : TECHNICAL_CHART_COLORS.fallingFill}
              stroke={color}
              strokeWidth={1.2}
            />
          </g>
        );
      })}
    </g>
  );
}

function PriceTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: TooltipPayloadRow[];
  label?: string | number;
}) {
  const point = payload?.[0]?.payload;
  if (!active || !point) {
    return null;
  }

  return (
    <div className="trend-tooltip">
      <strong>{label}</strong>
      <span>{`O ${formatPrice(point.open)} · H ${formatPrice(point.high)} · L ${formatPrice(point.low)} · C ${formatPrice(point.close)}`}</span>
      <span>{`MA20 ${formatPrice(point.ma20)} · MA60 ${formatPrice(point.ma60)}`}</span>
    </div>
  );
}

function VolumeTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: TooltipPayloadRow[];
  label?: string | number;
}) {
  const point = payload?.[0]?.payload;
  if (!active || !point) {
    return null;
  }

  return (
    <div className="trend-tooltip">
      <strong>{label}</strong>
      <span>{`Volume ${formatCompactNumber(point.volume, 1)}`}</span>
      <span>{`Turnover ${formatCompactNumber(point.turnover, 1)}`}</span>
    </div>
  );
}

function IndicatorTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: TooltipPayloadRow[];
  label?: string | number;
}) {
  const point = payload?.[0]?.payload;
  if (!active || !point) {
    return null;
  }

  return (
    <div className="trend-tooltip">
      <strong>{label}</strong>
      <span>{`DIF ${formatPrice(point.macd_dif)} · DEA ${formatPrice(point.macd_dea)} · Hist ${formatPrice(point.macd_hist)}`}</span>
      <span>{`RSI14 ${formatPrice(point.rsi14)}`}</span>
    </div>
  );
}

function BasePriceChart({ data, width }: { data: TechnicalChartDatum[]; width?: number }) {
  const priceValues = data.flatMap((point) => [point.low, point.high]).filter((value): value is number => typeof value === "number");
  const minPrice = priceValues.length > 0 ? Math.min(...priceValues) : 0;
  const maxPrice = priceValues.length > 0 ? Math.max(...priceValues) : 0;
  const pricePadding = Math.max((maxPrice - minPrice) * 0.08, 1);

  return (
    <ComposedChart data={data} width={width} height={280} margin={{ top: 16, right: 16, bottom: 8, left: 4 }}>
      <CartesianGrid strokeDasharray="3 3" stroke={TECHNICAL_CHART_COLORS.grid} />
      <XAxis
        dataKey="date"
        tickFormatter={formatDateLabel}
        tickLine={false}
        axisLine={false}
        tick={{ fill: TECHNICAL_CHART_COLORS.tick, fontSize: 12 }}
        minTickGap={24}
      />
      <YAxis
        domain={[minPrice - pricePadding, maxPrice + pricePadding]}
        tickFormatter={formatPrice}
        tickLine={false}
        axisLine={false}
        width={60}
        tick={{ fill: TECHNICAL_CHART_COLORS.tick, fontSize: 12 }}
      />
      <Tooltip content={<PriceTooltip />} />
      <Customized component={<CandlestickLayer />} />
      <Line type="monotone" dataKey="ma20" stroke={TECHNICAL_CHART_COLORS.ma20} dot={false} strokeWidth={2.2} name="MA20" />
      <Line type="monotone" dataKey="ma60" stroke={TECHNICAL_CHART_COLORS.ma60} dot={false} strokeWidth={2.2} name="MA60" />
    </ComposedChart>
  );
}

function PriceChart({ data }: { data: TechnicalChartDatum[] }) {
  if (typeof ResizeObserver === "undefined") {
    return <BasePriceChart data={data} width={720} />;
  }
  return (
    <ResponsiveContainer width="100%" height={280}>
      <BasePriceChart data={data} />
    </ResponsiveContainer>
  );
}

function BaseVolumeChart({ data, width }: { data: TechnicalChartDatum[]; width?: number }) {
  return (
    <ComposedChart data={data} width={width} height={144} margin={{ top: 12, right: 16, bottom: 8, left: 4 }}>
      <CartesianGrid strokeDasharray="3 3" stroke={TECHNICAL_CHART_COLORS.gridSubtle} />
      <XAxis
        dataKey="date"
        tickFormatter={formatDateLabel}
        tickLine={false}
        axisLine={false}
        tick={{ fill: TECHNICAL_CHART_COLORS.tick, fontSize: 12 }}
        minTickGap={24}
      />
      <YAxis
        tickFormatter={(value) => formatCompactNumber(value, 1)}
        tickLine={false}
        axisLine={false}
        width={60}
        tick={{ fill: TECHNICAL_CHART_COLORS.tick, fontSize: 12 }}
      />
      <Tooltip content={<VolumeTooltip />} />
      <Bar dataKey="volume" radius={[6, 6, 2, 2]} fill={TECHNICAL_CHART_COLORS.ma60} name="Volume">
        {data.map((point) => (
          <Cell
            key={`volume-${point.date}`}
            fill={
              typeof point.close === "number" && typeof point.open === "number" && point.close >= point.open
                ? TECHNICAL_CHART_COLORS.rising
                : TECHNICAL_CHART_COLORS.falling
            }
            fillOpacity={0.74}
          />
        ))}
      </Bar>
    </ComposedChart>
  );
}

function VolumeChart({ data }: { data: TechnicalChartDatum[] }) {
  if (typeof ResizeObserver === "undefined") {
    return <BaseVolumeChart data={data} width={720} />;
  }
  return (
    <ResponsiveContainer width="100%" height={144}>
      <BaseVolumeChart data={data} />
    </ResponsiveContainer>
  );
}

function BaseIndicatorChart({ data, width }: { data: TechnicalChartDatum[]; width?: number }) {
  return (
    <ComposedChart data={data} width={width} height={196} margin={{ top: 12, right: 16, bottom: 8, left: 4 }}>
      <CartesianGrid strokeDasharray="3 3" stroke={TECHNICAL_CHART_COLORS.gridSubtle} />
      <XAxis
        dataKey="date"
        tickFormatter={formatDateLabel}
        tickLine={false}
        axisLine={false}
        tick={{ fill: TECHNICAL_CHART_COLORS.tick, fontSize: 12 }}
        minTickGap={24}
      />
      <YAxis
        yAxisId="macd"
        tickFormatter={(value) => formatPrice(value)}
        tickLine={false}
        axisLine={false}
        width={56}
        tick={{ fill: TECHNICAL_CHART_COLORS.tick, fontSize: 12 }}
      />
      <YAxis
        yAxisId="rsi"
        orientation="right"
        domain={[0, 100]}
        tickFormatter={(value) => formatPrice(value)}
        tickLine={false}
        axisLine={false}
        width={44}
        tick={{ fill: TECHNICAL_CHART_COLORS.tick, fontSize: 12 }}
      />
      <Tooltip content={<IndicatorTooltip />} />
      <ReferenceLine yAxisId="macd" y={0} stroke={TECHNICAL_CHART_COLORS.reference} />
      <Bar yAxisId="macd" dataKey="macd_hist" radius={[4, 4, 0, 0]} name="MACD Hist">
        {data.map((point) => (
          <Cell
            key={`macd-${point.date}`}
            fill={
              typeof point.macd_hist === "number" && point.macd_hist >= 0
                ? TECHNICAL_CHART_COLORS.rising
                : TECHNICAL_CHART_COLORS.falling
            }
            fillOpacity={0.78}
          />
        ))}
      </Bar>
      <Line yAxisId="macd" type="monotone" dataKey="macd_dif" stroke={TECHNICAL_CHART_COLORS.ma20} dot={false} strokeWidth={2} name="DIF" />
      <Line yAxisId="macd" type="monotone" dataKey="macd_dea" stroke={TECHNICAL_CHART_COLORS.ma60} dot={false} strokeWidth={2} name="DEA" />
      <Line yAxisId="rsi" type="monotone" dataKey="rsi14" stroke={TECHNICAL_CHART_COLORS.rsi} dot={false} strokeWidth={2} name="RSI14" />
    </ComposedChart>
  );
}

function IndicatorChart({ data }: { data: TechnicalChartDatum[] }) {
  if (typeof ResizeObserver === "undefined") {
    return <BaseIndicatorChart data={data} width={720} />;
  }
  return (
    <ResponsiveContainer width="100%" height={196}>
      <BaseIndicatorChart data={data} />
    </ResponsiveContainer>
  );
}

export function TechnicalChartCard({ payload }: TechnicalChartCardProps) {
  const mergedData = mergeTechnicalChartData(payload);
  if (mergedData.length <= 0) {
    return null;
  }

  return (
    <section className="technical-chart-card" data-testid="technical-chart-card">
      <div className="technical-chart-card-header">
        <div>
          <p className="technical-chart-kicker">Technical Chart</p>
          <h3>{payload.title}</h3>
          {payload.subtitle ? <p className="technical-chart-subtitle">{payload.subtitle}</p> : null}
        </div>
        <div className="technical-chart-range">
          <span>{`${payload.window_start} - ${payload.window_end}`}</span>
        </div>
      </div>

      <div className="technical-chart-stats">
        {buildSnapshotItems(payload.latest_snapshot).map((item) => (
          <SnapshotStat key={item.label} label={item.label} value={item.value} />
        ))}
      </div>

      <section className="technical-chart-panel">
        <div className="technical-chart-panel-header">
          <span>Price / MA</span>
          <span>{payload.company_name}</span>
        </div>
        <div className="technical-chart-panel-shell" data-testid="technical-chart-price-panel">
          <PriceChart data={mergedData} />
        </div>
      </section>

      <section className="technical-chart-panel">
        <div className="technical-chart-panel-header">
          <span>Volume</span>
          <span>{`Turnover in tooltip`}</span>
        </div>
        <div className="technical-chart-panel-shell technical-chart-panel-shell-volume">
          <VolumeChart data={mergedData} />
        </div>
      </section>

      <section className="technical-chart-panel">
        <div className="technical-chart-panel-header">
          <span>MACD / RSI</span>
          <span>{`RSI threshold 0-100`}</span>
        </div>
        <div className="technical-chart-panel-shell technical-chart-panel-shell-indicator">
          <IndicatorChart data={mergedData} />
        </div>
      </section>
    </section>
  );
}
