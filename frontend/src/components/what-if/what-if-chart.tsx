"use client";

import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { formatValue, type WhatIfPoint } from "@/lib/what-if";

function shortDate(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

function Key({ color, label }: Readonly<{ color: string; label: string }>) {
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className="h-0.5 w-4 rounded-full" style={{ background: color }} />
      {label}
    </span>
  );
}

type TipProps = { active?: boolean; payload?: ReadonlyArray<{ payload?: WhatIfPoint }> };

function Tip({ active, payload }: TipProps) {
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  return (
    <div className="rounded-chip border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-[13px] shadow-sm">
      <p className="text-[var(--muted)]">Week of {shortDate(point.time)}</p>
      <p className="mt-1">
        <strong>{formatValue(point.value, "currency")}</strong> <Key color="var(--accent)" label="What if" />
      </p>
      {point.low !== point.high ? (
        <p className="text-[var(--muted)]">
          {formatValue(point.low, "currency")} to {formatValue(point.high, "currency")}
        </p>
      ) : null}
      <p>
        <strong>{formatValue(point.actual, "currency")}</strong> <Key color="var(--muted)" label="Actual" />
      </p>
    </div>
  );
}

export function WhatIfChart({ series }: Readonly<{ series: WhatIfPoint[] }>) {
  // Round steps of £5k, and a scale that only moves when it has to while a slider is dragged.
  const steps = Math.max(1, Math.ceil(Math.max(0, ...series.flatMap((p) => [p.actual, p.high])) / 5000));
  const ticks = Array.from({ length: steps + 1 }, (_, i) => i * 5000);
  const tick = { fill: "var(--muted)", fontSize: 13 };
  return (
    <figure>
      <figcaption className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <span className="font-medium">Revenue each week</span>
        <span className="flex gap-4 text-[13px] text-[var(--muted)]">
          <Key color="var(--accent)" label="What if" />
          <Key color="var(--muted)" label="Actual" />
        </span>
      </figcaption>
      <div className="mt-3 h-64" role="img" aria-label="Actual and what-if revenue for each week. The same numbers are in the table below.">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={series} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis dataKey="time" tickFormatter={shortDate} tick={tick} tickLine={false} axisLine={false} minTickGap={56} />
            <YAxis
              tickFormatter={(v: number) => (v === 0 ? "£0" : `£${v / 1000}k`)}
              tick={tick}
              tickLine={false}
              axisLine={false}
              width={44}
              ticks={ticks}
              domain={[0, steps * 5000]}
            />
            <Tooltip content={<Tip />} cursor={{ stroke: "var(--muted)", strokeWidth: 1 }} />
            <Area
              dataKey={(p: WhatIfPoint) => [p.low, p.high]}
              fill="var(--accent)"
              fillOpacity={0.18}
              stroke="none"
              activeDot={false}
              isAnimationActive={false}
            />
            <Line dataKey="actual" stroke="var(--muted)" strokeWidth={2} dot={false} isAnimationActive={false} />
            <Line dataKey="value" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-3 text-[13px]">
        <summary className="cursor-pointer text-[var(--muted)]">Show as a table</summary>
        <div className="mt-2 max-h-64 overflow-auto">
          <table className="w-full text-left tabular-nums">
            <thead>
              <tr className="border-b border-[var(--border)]">
                <th className="py-1.5 font-medium">Week</th>
                <th className="py-1.5 text-right font-medium">Actual</th>
                <th className="py-1.5 text-right font-medium">What if</th>
                <th className="py-1.5 text-right font-medium">Likely range</th>
              </tr>
            </thead>
            <tbody>
              {series.map((p) => (
                <tr key={p.time} className="border-b border-[var(--border)]">
                  <td className="py-1.5">{p.time}</td>
                  <td className="py-1.5 text-right">{formatValue(p.actual, "currency")}</td>
                  <td className="py-1.5 text-right">{formatValue(p.value, "currency")}</td>
                  <td className="py-1.5 text-right">
                    {formatValue(p.low, "currency")} to {formatValue(p.high, "currency")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
