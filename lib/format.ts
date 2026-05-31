export function formatMoney(v: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  }).format(v);
}

export function formatNumber(v: number, d = 2): string {
  return Number(v).toLocaleString("en-US", {
    minimumFractionDigits: d,
    maximumFractionDigits: d,
  });
}

export function formatPercent(v: number, d = 2): string {
  return `${v >= 0 ? "+" : ""}${formatNumber(v, d)}%`;
}
