import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

const CATEGORY_LABELS: Record<string, string> = {
  auditor_concerns: 'Auditor (25%)',
  related_party: 'Related Party (15%)',
  accounting_policies: 'Policies (15%)',
  contingent_liabilities: 'Contingent (15%)',
  financial_language: 'NLP Tone (15%)',
  financial_ratios: 'Ratios + ML (15%)',
};

export function CategoryBreakdownChart({ scores }: { scores: Record<string, number> }) {
  const data = Object.entries(CATEGORY_LABELS).map(([key, label]) => ({
    name: label,
    score: Number((scores[key] ?? 0).toFixed(1)),
  }));

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 8, right: 20, left: 28, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
          <XAxis type="number" domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
          <YAxis type="category" dataKey="name" stroke="#cbd5e1" fontSize={11} width={115} />
          <Tooltip
            contentStyle={{
              backgroundColor: '#0f172a',
              borderColor: '#334155',
              color: '#f8fafc',
              fontSize: '12px',
            }}
          />
          <Bar dataKey="score" radius={[0, 4, 4, 0]}>
            {data.map((entry, idx) => (
              <Cell
                key={idx}
                fill={
                  entry.score >= 60
                    ? '#f97316'
                    : entry.score >= 40
                    ? '#eab308'
                    : '#38bdf8'
                }
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
