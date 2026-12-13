export interface ChartPoint {
  x: number;
  y: number;
  v: number;
}

export interface ChartSeriesView<T extends string = string> {
  id: T;
  label: string;
  value: number;
  color: string;
  hint: string;
  strokeWidth: number;
  showArea: boolean;
  line: string;
  area: string;
  points: ChartPoint[];
  last: ChartPoint;
  w: number;
  h: number;
}

export interface ChartSeriesDef<T extends string = string> {
  id: T;
  label: string;
  value: number;
  color: string;
  data: number[];
  hint: string;
  strokeWidth: number;
  showArea: boolean;
}

export function scaleTrendToValue(trend: number[], currentValue: number): number[] {
  const anchor = trend[trend.length - 1] || 1;
  if (currentValue === 0) {
    return trend.map(() => 0);
  }
  const factor = currentValue / anchor;
  return trend.map((v) => Math.max(0, Math.round(v * factor)));
}

export function buildChartSeriesGeometries<T extends string>(
  series: ChartSeriesDef<T>[],
  w: number,
  h: number
): ChartSeriesView<T>[] {
  const padX = 10;
  const padY = 10;
  const allValues = series.flatMap((s) => s.data);
  const max = Math.max(...allValues, 1);
  const min = 0;
  const range = max - min || 1;

  const toPoints = (data: number[]): ChartPoint[] =>
    data.map((v, i) => ({
      x: padX + (i / Math.max(data.length - 1, 1)) * (w - padX * 2),
      y: padY + (1 - (v - min) / range) * (h - padY * 2),
      v,
    }));

  return series.map((s) => {
    const points = toPoints(s.data);
    const line = points.map((p) => `${p.x},${p.y}`).join(' ');
    const area = s.showArea
      ? `${points[0].x},${h - 2} ${line} ${points[points.length - 1].x},${h - 2}`
      : '';

    return {
      id: s.id,
      label: s.label,
      value: s.value,
      color: s.color,
      hint: s.hint,
      strokeWidth: s.strokeWidth,
      showArea: s.showArea,
      line,
      area,
      points,
      last: points[points.length - 1],
      w,
      h,
    };
  });
}

export function totalAmountParts(total: number): { prefix: string; accent: string } {
  const value = String(total);
  if (value.length <= 1) {
    return { prefix: '', accent: value };
  }
  return { prefix: value.slice(0, -1), accent: value.slice(-1) };
}
