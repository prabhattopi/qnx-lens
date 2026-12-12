import { useState, type FormEvent } from 'react';
import { Bot, Cpu, Send, Sparkles, Terminal } from 'lucide-react';
import { askCopilot } from '../api/client';
import type { CopilotResponse } from '../types/qnx';

interface CopilotPanelProps {
  traceId: string;
  compareWith: string | null;
  ollamaOnline: boolean;
  modelName: string;
}

interface ChatEntry {
  role: 'user' | 'assistant';
  text: string;
  meta?: CopilotResponse;
}

const PRESET_PROMPTS = [
  'Why did safety_ctrl miss its deadline and how do I fix it?',
  'Summarize the worst MsgSend IPC bottlenecks and THMUTEX stalls.',
  'Compare demo_inversion vs demo_fixed and quantify jitter improvement.',
];

export function CopilotPanel({
  traceId,
  compareWith,
  ollamaOnline,
  modelName,
}: CopilotPanelProps) {
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);

  async function submitQuestion(question: string) {
    const trimmed = question.trim();
    if (!trimmed || loading) return;

    setMessages((prev) => [...prev, { role: 'user', text: trimmed }]);
    setInput('');
    setLoading(true);

    try {
      const resp = await askCopilot({
        question: trimmed,
        trace_id: traceId,
        compare_with: compareWith,
      });
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: resp.answer, meta: resp },
      ]);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Request failed';
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: `Error querying QNX-Lens Copilot: ${msg}` },
      ]);
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submitQuestion(input);
  }

  return (
    <section className="flex flex-col rounded-2xl border border-slate-800 bg-slate-900/70 p-4 shadow-xl">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-400">
            <Bot className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              QNX-Lens AI Kernel Copilot (MCP-Grounded)
            </h2>
            <p className="text-xs text-slate-400">
              Queries verified QNX 8.0 MCP tools before answering — zero log hallucination
            </p>
          </div>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
            ollamaOnline
              ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
              : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
          }`}
        >
          <Cpu className="h-3.5 w-3.5" />
          {ollamaOnline ? `Ollama: ${modelName}` : 'Deterministic Fallback Mode'}
        </span>
      </div>

      <div className="mb-3 flex flex-wrap gap-2">
        {PRESET_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            disabled={loading}
            onClick={() => void submitQuestion(prompt)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-2.5 py-1.5 text-left text-xs text-slate-200 transition hover:border-emerald-500/50 hover:bg-slate-800 disabled:opacity-50"
          >
            <Sparkles className="h-3 w-3 shrink-0 text-emerald-400" />
            <span>{prompt}</span>
          </button>
        ))}
      </div>

      <div className="mb-3 max-h-[340px] min-h-[180px] flex-1 space-y-3 overflow-y-auto rounded-xl border border-slate-800/80 bg-slate-950/60 p-3">
        {messages.length === 0 ? (
          <div className="flex h-36 flex-col items-center justify-center text-center text-xs text-slate-400">
            <Terminal className="mb-2 h-5 w-5 text-slate-500" />
            Ask a question above or click a quick prompt to diagnose{' '}
            <span className="font-mono text-emerald-300">{traceId}</span>.
          </div>
        ) : (
          messages.map((m, idx) => (
            <div
              key={idx}
              className={`rounded-xl p-3 text-xs leading-relaxed ${
                m.role === 'user'
                  ? 'ml-auto max-w-[85%] bg-emerald-600/20 text-emerald-100 border border-emerald-500/30'
                  : 'mr-auto max-w-[95%] bg-slate-900 text-slate-200 border border-slate-800'
              }`}
            >
              <div className="whitespace-pre-wrap font-sans">{m.text}</div>
              {m.meta && (
                <div className="mt-2.5 border-t border-slate-800 pt-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] font-medium text-slate-400">
                      MCP Tools:
                    </span>
                    {m.meta.tools_called.map((tc, i) => (
                      <span
                        key={`${tc.tool}-${i}`}
                        title={tc.result_preview}
                        className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300"
                      >
                        {tc.tool}
                      </span>
                    ))}
                    <span className="ml-auto text-[10px] text-slate-500">
                      {m.meta.used_ollama ? `via ${m.meta.model}` : 'deterministic fallback'}
                    </span>
                  </div>
                </div>
              )}
            </div>
          ))
        )}
        {loading && (
          <div className="flex items-center gap-2 text-xs text-emerald-300 animate-pulse">
            <Cpu className="h-4 w-4 animate-spin" />
            Running QNX-Lens MCP tools & synthesizing diagnosis...
          </div>
        )}
      </div>

      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={`Ask QNX-Lens about ${traceId} (e.g., "Which thread starved safety_ctrl?")`}
          className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" />
          Ask
        </button>
      </form>
    </section>
  );
}
