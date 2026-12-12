import { useEffect, useRef } from 'react';
import * as echarts from 'echarts';
import type { IpcTransaction } from '../types/qnx';

interface IpcChartProps {
  samples: IpcTransaction[];
}

export function IpcChart({ samples }: IpcChartProps) {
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
        formatter: (params: unknown) => {
          const list = params as Array<{ dataIndex: number; value: number }>;
          const item = list?.[0];
          if (!item) return '';
          const tx = samples[item.dataIndex];
          if (!tx) return '';
          return [
            `<div class="font-semibold text-cyan-300">${tx.sender_label}</div>`,
            `<div>rcvid: <span class="font-mono">${tx.rcvid}</span></div>`,
            `<div>MsgSend → MsgReply: <b>${tx.roundtrip_us.toFixed(1)} µs</b></div>`,
          ].join('');
        },
      },
      grid: { top: 20, left: 52, right: 16, bottom: 32 },
      xAxis: {
        type: 'category',
        data: samples.map((s) => `${(s.start_us / 1000).toFixed(0)}ms`),
        axisLabel: { color: '#94a3b8', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        name: 'µs',
        nameTextStyle: { color: '#94a3b8', fontSize: 10 },
        axisLabel: { color: '#94a3b8', fontSize: 11 },
        splitLine: { lineStyle: { color: '#1e293b' } },
      },
      series: [
        {
          name: 'MsgSend Round-Trip (µs)',
          type: 'line',
          smooth: true,
          symbolSize: 5,
          data: samples.map((s) => s.roundtrip_us),
          lineStyle: { color: '#06b6d4', width: 2 },
          itemStyle: { color: '#22d3ee' },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: 'rgba(6, 182, 212, 0.32)' },
              { offset: 1, color: 'rgba(6, 182, 212, 0.02)' },
            ]),
          },
        },
      ],
    });

    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      chart.dispose();
    };
  }, [samples]);

  return <div ref={ref} className="h-[250px] w-full" />;
}
