interface ScoreBadgeProps {
  score: number;
  size?: 'sm' | 'lg';
}

export function getScoreStyle(score: number) {
  if (score >= 80) return 'border-rose-500/40 bg-rose-500/15 text-rose-300';
  if (score >= 60) return 'border-orange-500/40 bg-orange-500/15 text-orange-300';
  if (score >= 40) return 'border-amber-500/40 bg-amber-500/15 text-amber-300';
  if (score >= 20) return 'border-sky-500/40 bg-sky-500/15 text-sky-300';
  return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300';
}

export function ScoreBadge({ score, size = 'sm' }: ScoreBadgeProps) {
  const cls = getScoreStyle(score);
  return (
    <span
      className={`inline-flex items-center rounded border font-semibold mono-num ${cls} ${
        size === 'lg' ? 'px-3 py-1.5 text-lg' : 'px-2 py-0.5 text-xs'
      }`}
    >
      {score.toFixed(1)} / 100
    </span>
  );
}

export function SeverityPill({ severity }: { severity: string }) {
  const styles: Record<string, string> = {
    critical: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
    high: 'bg-orange-500/20 text-orange-300 border-orange-500/40',
    moderate: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
    low: 'bg-slate-700/60 text-slate-300 border-slate-600',
  };
  return (
    <span
      className={`inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-medium uppercase tracking-wider ${
        styles[severity] ?? styles.low
      }`}
    >
      {severity}
    </span>
  );
}
