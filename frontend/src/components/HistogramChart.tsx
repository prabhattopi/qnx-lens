import { useEffect, useRef } from 'react';
import * as echarts from 'echarts';
import type { HistogramBucket } from '../types/qnx';

interface HistogramChartProps {
  buckets: HistogramBucket[];
}

export function HistogramChart({ buckets }: HistogramChartProps) {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;

    const chart = echarts.init(el);
    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0f172a',
        borderColor: '#334155',
        textStyle: { color: '#f8fafc', fontSize: 12 },
      },
      grid: { top: 20, left: 48, right: 16, bottom: 32 },
      xAxis: {
        type: 'category',
        data: buckets.map((b) => b.bucket),
        axisLabel: { color: '#cbd5e1', fontSize: 11 },
      },
      yAxis: {
        type: 'value',
        axisLabel: { color: '#94a3b8', fontSize: 11 },
        splitLine: { lineStyle: { color: '#1e293b' } },
      },
      series: [
        {
          name: 'Events',
          type: 'bar',
          barWidth: '52%',
          data: buckets.map((b, idx) => ({
            value: b.count,
            itemStyle: {
              borderRadius: [4, 4, 0, 0],
              color:
                idx >= 3
                  ? '#ef4444'
                  : idx === 2
                    ? '#f59e0b'
                    : '#10b981',
            },
          })),
        },
      ],
    });

    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      chart.dispose();
    };
  }, [buckets]);

  return <div ref={ref} className="h-[250px] w-full" />;
}
