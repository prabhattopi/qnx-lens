import { useEffect, useMemo, useRef } from 'react';
import * as echarts from 'echarts';
import type { TimelineSpan } from '../types/qnx';

interface TimelineChartProps {
  spans: TimelineSpan[];
}

const STATE_COLORS: Record<string, string> = {
  THRUNNING: '#10b981', // emerald-500
  THREADY: '#f59e0b', // amber-500
  THMUTEX: '#ef4444', // red-500
  THREPLY: '#06b6d4', // cyan-500
  THSEND: '#8b5cf6', // violet-500
  THRECEIVE: '#3b82f6', // blue-500
  THNANOSLEEP: '#475569', // slate-600
  THSEM: '#ec4899', // pink-500
};

export function TimelineChart({ spans }: TimelineChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  const { categories, seriesData, minTime, maxTime } = useMemo(() => {
    const labelSet = new Set<string>();
    let minT = Number.POSITIVE_INFINITY;
    let maxT = 0;

    for (const s of spans) {
      labelSet.add(s.thread_label);
      if (s.start_us < minT) minT = s.start_us;
      if (s.end_us > maxT) maxT = s.end_us;
    }

    const cats = Array.from(labelSet).slice(0, 18);
    const catIdx = new Map(cats.map((c, idx) => [c, idx]));

    const rows: Array<{
      name: string;
      value: [number, number, number, number, string, number];
      itemStyle: { color: string };
    }> = [];

    for (const s of spans) {
      const idx = catIdx.get(s.thread_label);
      if (idx === undefined) continue;
      rows.push({
        name: s.state,
        value: [idx, s.start_us, s.end_us, s.duration_us, s.thread_label, s.cpu],
        itemStyle: {
          color: STATE_COLORS[s.state] ?? '#64748b',
        },
      });
    }

    return {
      categories: cats,
      seriesData: rows,
      minTime: Number.isFinite(minT) ? minT : 0,
      maxTime: maxT > 0 ? maxT : 1000,
    };
  }, [spans]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = echarts.init(el);

    const option: echarts.EChartsOption = {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        backgroundColor: '#0f172a',
        borderColor: '#334155',
        textStyle: { color: '#f8fafc', fontSize: 12 },
        formatter: (params: unknown) => {
          const p = params as {
            name: string;
            value: [number, number, number, number, string, number];
          };
          if (!p?.value) return '';
          const [, startUs, endUs, durUs, label, cpu] = p.value;
          return [
            `<div class="font-semibold text-emerald-300">${label}</div>`,
            `<div>State: <b>${p.name}</b> (CPU ${cpu})</div>`,
            `<div>Window: ${(startUs / 1000).toFixed(3)} ms → ${(endUs / 1000).toFixed(3)} ms</div>`,
            `<div>Duration: <b>${durUs.toFixed(1)} µs</b></div>`,
          ].join('');
        },
      },
      dataZoom: [
        {
          type: 'slider',
          filterMode: 'weakFilter',
          showDataShadow: false,
          bottom: 8,
          height: 20,
          borderColor: '#1e293b',
          backgroundColor: '#0f172a',
          fillerColor: 'rgba(16, 185, 129, 0.18)',
          handleStyle: { color: '#10b981' },
          textStyle: { color: '#94a3b8' },
          labelFormatter: (val: number) => `${(val / 1000).toFixed(1)} ms`,
        },
        {
          type: 'inside',
          filterMode: 'weakFilter',
        },
      ],
      grid: {
        top: 16,
        left: 210,
        right: 24,
        bottom: 52,
      },
      xAxis: {
        type: 'value',
        min: minTime,
        max: maxTime,
        scale: true,
        axisLabel: {
          color: '#94a3b8',
          fontSize: 11,
          formatter: (val: number) => `${(val / 1000).toFixed(1)} ms`,
        },
        splitLine: { lineStyle: { color: '#1e293b' } },
      },
      yAxis: {
        type: 'category',
        data: categories,
        axisLabel: {
          color: '#cbd5e1',
          fontSize: 11,
          width: 195,
          overflow: 'truncate',
        },
        splitLine: { show: true, lineStyle: { color: '#0f172a' } },
      },
      series: [
        {
          type: 'custom',
          renderItem: (_params, api) => {
            const categoryIndex = api.value(0) as number;
            const start = api.coord([api.value(1) as number, categoryIndex]);
            const end = api.coord([api.value(2) as number, categoryIndex]);
            const height = ((api.size?.([0, 1]) as number[] | undefined)?.[1] ?? 18) * 0.62;
            const coordSys = _params.coordSys as unknown as {
              x: number;
              y: number;
              width: number;
              height: number;
            };
            const rectShape = echarts.graphic.clipRectByRect(
              {
                x: start[0],
                y: start[1] - height / 2,
                width: Math.max(2, end[0] - start[0]),
                height,
              },
              {
                x: coordSys.x,
                y: coordSys.y,
                width: coordSys.width,
                height: coordSys.height,
              }
            );
            return (
              rectShape && {
                type: 'rect',
                transition: ['shape'],
                shape: rectShape,
                style: {
                  fill: api.visual('color') as string,
                },
              }
            );
          },
          itemStyle: { opacity: 0.92 },
          encode: { x: [1, 2], y: 0 },
          data: seriesData,
        },
      ],
    };

    chart.setOption(option);
    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      chart.dispose();
    };
  }, [categories, seriesData, minTime, maxTime]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-300">
        {Object.entries(STATE_COLORS).map(([state, color]) => (
          <span key={state} className="inline-flex items-center gap-1.5">
            <span
              className="inline-block h-2.5 w-2.5 rounded-sm"
              style={{ backgroundColor: color }}
            />
            <span className="font-mono">{state}</span>
          </span>
        ))}
      </div>
      <div ref={containerRef} className="h-[340px] w-full" />
    </div>
  );
}
