import { useMemo } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { TrendingUp } from "lucide-react";
import type { ChartSpec, QueryExecutionResult } from "../types/api";

const SERIES_COLORS = ["#00BBCB", "#F59E0B", "#151515", "#646567"];
const AXIS_COLOR = "#646567";
const GRID_COLOR = "#F0F0F0";
const MAX_BAR_CATEGORIES = 20;

const TOOLTIP_STYLE = {
  borderRadius: 10,
  border: "1px solid #E5E5E5",
  fontSize: 12,
  fontFamily: "var(--font-mono)",
  boxShadow: "0 8px 24px -12px rgba(21,21,21,0.25)",
} as const;

interface ResultChartProps {
  spec: ChartSpec;
  result: QueryExecutionResult;
}

function toNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value.trim().replace(/,/g, ""));
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

export function ResultChart({ spec, result }: ResultChartProps) {
  const xIndex = result.columns.indexOf(spec.x_key);
  const yIndexes = spec.y_keys
    .map((key) => ({ key, index: result.columns.indexOf(key) }))
    .filter((entry) => entry.index >= 0);

  const records = useMemo(() => {
    const rows =
      spec.type === "bar" && spec.truncated
        ? result.rows.slice(0, MAX_BAR_CATEGORIES)
        : result.rows;

    return rows.map((row) => {
      const record: Record<string, unknown> = {
        [spec.x_key]: xIndex >= 0 ? row[xIndex] : null,
      };
      for (const { key, index } of yIndexes) {
        record[key] = toNumber(row[index]);
      }
      return record;
    });
  }, [result.rows, spec, xIndex, yIndexes]);

  const scatterData = useMemo(() => {
    if (spec.type !== "scatter" || yIndexes.length === 0) return [];
    const yIndex = yIndexes[0].index;
    return result.rows
      .map((row) => ({
        x: toNumber(xIndex >= 0 ? row[xIndex] : null),
        y: toNumber(row[yIndex]),
      }))
      .filter((point): point is { x: number; y: number } => point.x !== null && point.y !== null);
  }, [result.rows, spec.type, xIndex, yIndexes]);

  if (yIndexes.length === 0 || (spec.type === "scatter" ? scatterData.length === 0 : records.length === 0)) {
    return null;
  }

  const commonAxes = (
    <>
      <CartesianGrid strokeDasharray="3 3" stroke={GRID_COLOR} vertical={false} />
      <XAxis
        dataKey="x"
        tick={{ fontSize: 11, fill: AXIS_COLOR }}
        tickLine={false}
        axisLine={{ stroke: GRID_COLOR }}
      />
      <YAxis
        dataKey="y"
        tick={{ fontSize: 11, fill: AXIS_COLOR }}
        tickLine={false}
        axisLine={{ stroke: GRID_COLOR }}
        width={48}
      />
      <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ strokeDasharray: "3 3" }} />
    </>
  );

  return (
    <div className="surface-hairline overflow-hidden rounded-xl">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E5E5] bg-[#FBFBFB] px-4 py-3">
        <div className="flex items-center gap-2">
          <TrendingUp className="h-4 w-4 text-[#00BBCB]" strokeWidth={1.75} />
          <h3 className="font-mono text-[12px] font-medium tracking-wider text-[#151515] uppercase">
            {spec.title || "Chart View"}
          </h3>
        </div>
        {spec.truncated && (
          <span className="rounded border border-[#E5E5E5] bg-white px-2.5 py-0.5 font-mono text-[12px] text-[#646567]">
            truncated to {MAX_BAR_CATEGORIES} categories
          </span>
        )}
      </div>

      <div className="h-[340px] w-full bg-white px-2 py-4">
        <ResponsiveContainer width="100%" height="100%">
          {spec.type === "line" ? (
            <LineChart data={records} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={GRID_COLOR} vertical={false} />
              <XAxis
                dataKey={spec.x_key}
                tick={{ fontSize: 11, fill: AXIS_COLOR }}
                tickLine={false}
                axisLine={{ stroke: GRID_COLOR }}
              />
              <YAxis
                tick={{ fontSize: 11, fill: AXIS_COLOR }}
                tickLine={false}
                axisLine={{ stroke: GRID_COLOR }}
                width={48}
              />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              {spec.y_keys.map((key, index) => (
                <Line
                  key={key}
                  type="monotone"
                  dataKey={key}
                  stroke={SERIES_COLORS[index % SERIES_COLORS.length]}
                  strokeWidth={2}
                  dot={records.length <= 30}
                  activeDot={{ r: 4 }}
                />
              ))}
            </LineChart>
          ) : spec.type === "bar" ? (
            <BarChart data={records} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={GRID_COLOR} vertical={false} />
              <XAxis
                dataKey={spec.x_key}
                tick={{ fontSize: 11, fill: AXIS_COLOR }}
                tickLine={false}
                axisLine={{ stroke: GRID_COLOR }}
              />
              <YAxis
                tick={{ fontSize: 11, fill: AXIS_COLOR }}
                tickLine={false}
                axisLine={{ stroke: GRID_COLOR }}
                width={48}
              />
              <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "#F4F7F7" }} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              {spec.y_keys.map((key, index) => (
                <Bar
                  key={key}
                  dataKey={key}
                  fill={SERIES_COLORS[index % SERIES_COLORS.length]}
                  radius={[4, 4, 0, 0]}
                  maxBarSize={48}
                />
              ))}
            </BarChart>
          ) : (
            <ScatterChart margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
              {commonAxes}
              <ZAxis range={[64, 64]} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Scatter
                name={`${spec.y_keys[0]} vs ${spec.x_key}`}
                data={scatterData}
                fill={SERIES_COLORS[0]}
              />
            </ScatterChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  );
}
