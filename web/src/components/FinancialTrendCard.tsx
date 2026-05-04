import { useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type {
  FinancialTrendChartPayload,
  FinancialTrendMetric,
  FinancialTrendPoint,
  FinancialTrendSourceRef,
} from "../types";

interface FinancialTrendCardProps {
  payload: FinancialTrendChartPayload;
}

interface TrendRow {
  point: FinancialTrendPoint;
  sourceRef: FinancialTrendSourceRef | null;
}

const CHART_COLORS = {
  grid: "rgba(148, 163, 184, 0.24)",
  tick: "#94a3b8",
  primary: "#22d3ee",
  active: "#f59e0b",
  pointStroke: "#071013",
};

function formatAxisValue(value: number) {
  const absoluteValue = Math.abs(value);
  if (absoluteValue >= 100000000) {
    return `${(value / 100000000).toFixed(1)}e8`;
  }
  if (absoluteValue >= 10000) {
    return `${(value / 10000).toFixed(1)}e4`;
  }
  return value.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

function formatPageLabel(sourceRef: FinancialTrendSourceRef | null) {
  if (!sourceRef || !Number.isFinite(sourceRef.page_number)) {
    return "Page n/a";
  }
  return `Page ${sourceRef.page_number}`;
}

function buildTrendRows(metric: FinancialTrendMetric): TrendRow[] {
  const sourceRefById = new Map<string, FinancialTrendSourceRef>();
  for (const sourceRef of metric.source_refs) {
    sourceRefById.set(sourceRef.source_ref_id, sourceRef);
  }
  return metric.points.map((point) => ({
    point,
    sourceRef: sourceRefById.get(point.source_ref_id) ?? null,
  }));
}

function TrendTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ payload?: FinancialTrendPoint }>;
  label?: string | number;
}) {
  if (!active || !payload || payload.length <= 0) {
    return null;
  }
  const point = payload[0]?.payload;
  if (!point) {
    return null;
  }

  return (
    <div className="trend-tooltip">
      <strong>{`${label}`}</strong>
      <span>{point.value_display}</span>
    </div>
  );
}

function BaseTrendChart({
  activeMetric,
  data,
  width,
  height,
}: {
  activeMetric: FinancialTrendMetric;
  data: FinancialTrendPoint[];
  width?: number;
  height: number;
}) {
  return (
    <LineChart data={data} width={width} height={height} margin={{ top: 12, right: 18, bottom: 4, left: 4 }}>
      <CartesianGrid strokeDasharray="3 3" stroke={CHART_COLORS.grid} />
      <XAxis
        dataKey="year"
        tickLine={false}
        axisLine={false}
        tick={{ fill: CHART_COLORS.tick, fontSize: 12 }}
      />
      <YAxis
        tickFormatter={formatAxisValue}
        tickLine={false}
        axisLine={false}
        width={72}
        tick={{ fill: CHART_COLORS.tick, fontSize: 12 }}
      />
      <Tooltip content={<TrendTooltip />} />
      <Line
        type="monotone"
        dataKey="value"
        stroke={CHART_COLORS.primary}
        strokeWidth={3}
        dot={{ r: 4, fill: CHART_COLORS.primary, stroke: CHART_COLORS.pointStroke, strokeWidth: 2 }}
        activeDot={{ r: 6, fill: CHART_COLORS.active, stroke: CHART_COLORS.pointStroke, strokeWidth: 2 }}
        name={activeMetric.label}
      />
    </LineChart>
  );
}

function TrendLineChart({
  activeMetric,
  data,
}: {
  activeMetric: FinancialTrendMetric;
  data: FinancialTrendPoint[];
}) {
  if (typeof ResizeObserver === "undefined") {
    return <BaseTrendChart activeMetric={activeMetric} data={data} width={640} height={280} />;
  }

  return (
    <ResponsiveContainer width="100%" height={280}>
      <BaseTrendChart activeMetric={activeMetric} data={data} height={280} />
    </ResponsiveContainer>
  );
}

export function FinancialTrendCard({ payload }: FinancialTrendCardProps) {
  const [activeMetricName, setActiveMetricName] = useState(payload.default_metric);

  useEffect(() => {
    const fallbackMetric = payload.metrics[0]?.metric_name ?? "";
    const nextMetricName = payload.metrics.some((metric) => metric.metric_name === payload.default_metric)
      ? payload.default_metric
      : fallbackMetric;
    setActiveMetricName(nextMetricName);
  }, [payload.default_metric, payload.metrics]);

  const activeMetric =
    payload.metrics.find((metric) => metric.metric_name === activeMetricName) ?? payload.metrics[0] ?? null;

  if (!activeMetric) {
    return null;
  }

  const trendRows = buildTrendRows(activeMetric);

  return (
    <section className="financial-trend-card" data-testid="financial-trend-card">
      <div className="financial-trend-card-header">
        <div>
          <p className="financial-trend-kicker">Financial Trend</p>
          <h3>{payload.title}</h3>
          {payload.subtitle ? <p className="financial-trend-subtitle">{payload.subtitle}</p> : null}
        </div>
        <div className="financial-trend-range">
          <span>{`${payload.start_year} - ${payload.end_year}`}</span>
        </div>
      </div>

      <div className="financial-trend-metric-tabs" role="tablist" aria-label="Metric tabs">
        {payload.metrics.map((metric) => (
          <button
            key={metric.metric_name}
            type="button"
            className={`financial-trend-tab ${metric.metric_name === activeMetric.metric_name ? "active" : ""}`.trim()}
            onClick={() => setActiveMetricName(metric.metric_name)}
          >
            {metric.label}
          </button>
        ))}
      </div>

      <div className="financial-trend-chart-shell" data-testid="financial-trend-chart">
        <TrendLineChart activeMetric={activeMetric} data={activeMetric.points} />
      </div>

      <div className="financial-trend-summary">
        <span className="financial-trend-summary-label">{activeMetric.label}</span>
        <span className="financial-trend-summary-unit">{`Unit: ${activeMetric.unit}`}</span>
      </div>

      <div className="financial-trend-table-wrap">
        <table className="financial-trend-table">
          <thead>
            <tr>
              <th>Year</th>
              <th>Value</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody>
            {trendRows.map(({ point, sourceRef }) => (
              <tr key={point.source_ref_id}>
                <td>{point.year}</td>
                <td>{point.value_display}</td>
                <td>{sourceRef ? `${sourceRef.announcement_title} · ${formatPageLabel(sourceRef)}` : "Source missing"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="financial-trend-source-list">
        {trendRows.map(({ point, sourceRef }) => (
          <article key={`${activeMetric.metric_name}-${point.source_ref_id}`} className="financial-trend-source-item">
            <div className="financial-trend-source-top">
              <strong>{point.year}</strong>
              <span>{sourceRef ? formatPageLabel(sourceRef) : "Page n/a"}</span>
            </div>
            <p>{point.value_display}</p>
            <p className="financial-trend-source-preview">
              {sourceRef?.content_preview || sourceRef?.source_text || "No preview available."}
            </p>
          </article>
        ))}
      </div>
    </section>
  );
}
