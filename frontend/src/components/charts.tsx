"use client";

import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { MetricsDay } from "@/lib/types";

export function WeekChart({ days }: { days: MetricsDay[] }) {
  const data = days.map((d) => ({ day: d.day.slice(5), found: d.found, qualified: d.qualified, sent: d.sent, replies: d.replies, meetings: d.meetings }));
  if (!data.length) return <div className="text-faint text-sm p-6 text-center">No activity recorded yet.</div>;
  return (
    <div className="h-56">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey="day" tick={{ fontSize: 11, fill: "var(--fg-muted)" }} axisLine={false} tickLine={false} />
          <YAxis tick={{ fontSize: 11, fill: "var(--fg-muted)" }} axisLine={false} tickLine={false} allowDecimals={false} />
          <Tooltip contentStyle={{ background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12 }} />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="found" name="Found" fill="var(--fg-faint)" radius={[3, 3, 0, 0]} />
          <Bar dataKey="qualified" name="Qualified" fill="var(--purple)" radius={[3, 3, 0, 0]} />
          <Bar dataKey="sent" name="Sent" fill="var(--accent)" radius={[3, 3, 0, 0]} />
          <Bar dataKey="replies" name="Replies" fill="var(--warning)" radius={[3, 3, 0, 0]} />
          <Bar dataKey="meetings" name="Calls" fill="var(--success)" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
