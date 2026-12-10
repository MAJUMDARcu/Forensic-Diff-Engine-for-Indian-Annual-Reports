import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { FinancialMetric } from '../types/api';

export function RatioComparisonChart({ metrics }: { metrics: FinancialMetric[] }) {
  const chartData = metrics
    .filter(
      (m) =>
        m.previous_value !== null &&
        m.current_value !== null &&
        m.unit !== 'amount' &&
        !m.unit.startsWith('INR') &&
        ['improved', 'deteriorated', 'stable'].includes(m.status ?? 'stable')
    )
    .slice(0, 8)
    .map((m) => ({
      name: m.metric_name.replace(' Ratio', '').replace('Turnover', 'Turn.'),
      Previous: Number((m.previous_value ?? 0).toFixed(2)),
      Current: Number((m.current_value ?? 0).toFixed(2)),
    }));

  if (chartData.length === 0) {
    return (
      <div className="flex h-56 items-center justify-center text-xs text-slate-400">
        Insufficient tabular ratio pairs extracted for chart rendering.
      </div>
    );
  }

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 20 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
          <XAxis dataKey="name" stroke="#94a3b8" fontSize={10} angle={-18} textAnchor="end" height={45} />
          <YAxis stroke="#94a3b8" fontSize={11} />
          <Tooltip
            contentStyle={{
              backgroundColor: '#0f172a',
              borderColor: '#334155',
              color: '#f8fafc',
              fontSize: '12px',
            }}
          />
          <Legend wrapperStyle={{ fontSize: '12px' }} />
          <Bar dataKey="Previous" fill="#64748b" radius={[3, 3, 0, 0]} />
          <Bar dataKey="Current" fill="#38bdf8" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
