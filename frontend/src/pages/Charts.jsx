// Tiny dependency-free SVG charts (no chart library to keep the bundle small).
const W = 560, H = 170, PAD = { l: 34, r: 10, t: 10, b: 24 };

function axes(max, labels) {
  const ticks = [0, Math.ceil(max / 2), max];
  const inner = W - PAD.l - PAD.r;
  return (
    <>
      {ticks.map((t, i) => {
        const y = PAD.t + (H - PAD.t - PAD.b) * (1 - (max ? t / max : 0));
        return (
          <g key={i}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y} y2={y} stroke="var(--border)" />
            <text x={PAD.l - 6} y={y + 4} textAnchor="end" fontSize="10" fill="var(--muted)">{t}</text>
          </g>
        );
      })}
      {labels.map((l, i) => (
        i % 2 === 0 && (
          <text key={i} x={PAD.l + (inner / labels.length) * (i + 0.5)} y={H - 6} textAnchor="middle" fontSize="10" fill="var(--muted)">{l}</text>
        )
      ))}
    </>
  );
}

export function BarChart({ data, color = "var(--primary)", title, unit = "" }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  const inner = W - PAD.l - PAD.r, step = inner / data.length;
  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title}>
        {axes(Math.ceil(max), data.map((d) => d.label))}
        {data.map((d, i) => {
          const h = (H - PAD.t - PAD.b) * (d.value / Math.ceil(max));
          return (
            <rect key={i} x={PAD.l + step * i + step * 0.18} width={step * 0.64}
              y={H - PAD.b - h} height={h} rx="2" fill={color}>
              <title>{`${d.label}: ${d.value}${unit}`}</title>
            </rect>
          );
        })}
      </svg>
    </figure>
  );
}

export function LineChart({ data, color = "var(--primary)", title }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  const inner = W - PAD.l - PAD.r, step = inner / data.length;
  const pts = data.map((d, i) => [
    PAD.l + step * (i + 0.5),
    PAD.t + (H - PAD.t - PAD.b) * (1 - d.value / max),
  ]);
  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title}>
        {axes(max, data.map((d) => d.label))}
        <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" stroke={color} strokeWidth="2.5" />
        {pts.map(([x, y], i) => (
          <circle key={i} cx={x} cy={y} r="3.5" fill={color}><title>{`${data[i].label}: ${data[i].value}`}</title></circle>
        ))}
      </svg>
    </figure>
  );
}

export function HBars({ data, title }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      {data.map((d) => (
        <div className="hbar" key={d.label}>
          <span>{d.label}</span>
          <div className="bar"><div style={{ width: `${(100 * d.value) / max}%`, background: d.color }} /></div>
          <strong>{d.value}</strong>
        </div>
      ))}
    </figure>
  );
}
