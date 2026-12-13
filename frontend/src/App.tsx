import { useEffect, useState } from 'react';
import { buildUrl, authHeaders } from './services/client';

type Tab = 'overview' | 'workflows' | 'agents' | 'hardware' | 'knowledge' | 'audit';

interface AgentSpec {
  agent_name: string;
  display_name: string;
  domain: string;
  description: string;
  supported_operations: string[];
  required_roles: string[];
  limitations: string[];
}

interface FleetSummary {
  counts: Record<string, number>;
  total_assets: number;
  total_power_watts: number;
  avg_gpu_utilization_pct: number | null;
  active_anomalies: number;
  critical_anomalies: number;
  firmware_incompatible: number;
  driver_incompatible: number;
}

interface AuditItem {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  resource: string;
  outcome: string;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(buildUrl(path), {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...authHeaders(),
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${await res.text()}`);
  }
  return (await res.json()) as T;
}

export default function App() {
  const [tab, setTab] = useState<Tab>('overview');
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [agents, setAgents] = useState<AgentSpec[]>([]);
  const [fleet, setFleet] = useState<FleetSummary | null>(null);
  const [audit, setAudit] = useState<AuditItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Workflow execution state
  const [wfTask, setWfTask] = useState('Inspect GPU thermal anomalies and firmware compatibility on rack R01');
  const [wfOrchestrator, setWfOrchestrator] = useState<'langgraph' | 'crewai'>('langgraph');
  const [requireApproval, setRequireApproval] = useState(true);
  const [wfResult, setWfResult] = useState<Record<string, unknown> | null>(null);

  // Knowledge RAG state
  const [ragQuery, setRagQuery] = useState('GPU temperature overheating fan');
  const [ragResult, setRagResult] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [h, a, f, au] = await Promise.all([
          fetchJson<Record<string, unknown>>('/health'),
          fetchJson<{ agents: AgentSpec[] }>('/api/v1/agents'),
          fetchJson<{ summary: FleetSummary }>('/api/v1/hardware/fleet/summary'),
          fetchJson<{ entries: AuditItem[] }>('/api/v1/audit'),
        ]);
        if (!cancelled) {
          setHealth(h);
          setAgents(a.agents);
          setFleet(f.summary);
          setAudit(au.entries);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setError(`Backend offline or unreachable (${(err as Error).message}). Start FastAPI on port 8000.`);
        }
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  async function runWorkflow() {
    setError(null);
    try {
      const res = await fetchJson<Record<string, unknown>>('/api/v1/workflows/execute', {
        method: 'POST',
        body: JSON.stringify({
          workflow: 'engineering_triage',
          task: wfTask,
          orchestrator: wfOrchestrator,
          require_approval: requireApproval,
        }),
      });
      setWfResult(res);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function resumeWorkflow(approved: boolean) {
    if (!wfResult?.execution_id) return;
    setError(null);
    try {
      const res = await fetchJson<Record<string, unknown>>(
        `/api/v1/workflows/${String(wfResult.execution_id)}/resume`,
        {
          method: 'POST',
          body: JSON.stringify({ approved, approver: 'console-operator', orchestrator: wfOrchestrator }),
        },
      );
      setWfResult(res);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function runRagQuery() {
    setError(null);
    try {
      const res = await fetchJson<Record<string, unknown>>('/api/v1/knowledge/query', {
        method: 'POST',
        body: JSON.stringify({ query: ragQuery, mode: 'hybrid', top_k: 5 }),
      });
      setRagResult(res);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const tabs: { id: Tab; label: string }[] = [
    { id: 'overview', label: 'Overview' },
    { id: 'workflows', label: 'Orchestration' },
    { id: 'agents', label: `Agents (${agents.length})` },
    { id: 'hardware', label: 'Hardware Fleet' },
    { id: 'knowledge', label: 'Knowledge RAG' },
    { id: 'audit', label: `Audit (${audit.length})` },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 font-sans">
      <header className="border-b border-slate-800 bg-slate-900/80 px-6 py-4 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-cyan-400">SiliconForge AI</h1>
          <p className="text-xs text-slate-400">
            Enterprise Agentic Engineering Intelligence Platform — Intelligent Automation Across Hardware, Software and Infrastructure
          </p>
        </div>
        <span className="text-xs px-2.5 py-1 rounded bg-slate-800 border border-slate-700 text-emerald-400">
          API: {health ? String(health.status) : 'disconnected'}
        </span>
      </header>

      <nav className="border-b border-slate-800 px-6 flex gap-2 bg-slate-900/40">
        {tabs.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`px-4 py-3 text-sm font-medium border-b-2 transition-colors ${
              tab === t.id
                ? 'border-cyan-400 text-cyan-300'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <main className="max-w-6xl mx-auto p-6 space-y-6">
        {error && (
          <div className="p-4 rounded-lg border border-amber-500/40 bg-amber-950/40 text-amber-200 text-sm">
            {error}
          </div>
        )}

        {tab === 'overview' && (
          <section className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="p-4 rounded-lg bg-slate-900 border border-slate-800">
              <div className="text-xs text-slate-400">Registered Agents</div>
              <div className="text-2xl font-bold text-cyan-300 mt-1">{agents.length}</div>
            </div>
            <div className="p-4 rounded-lg bg-slate-900 border border-slate-800">
              <div className="text-xs text-slate-400">Hardware Assets</div>
              <div className="text-2xl font-bold text-slate-100 mt-1">{fleet?.total_assets ?? '—'}</div>
            </div>
            <div className="p-4 rounded-lg bg-slate-900 border border-slate-800">
              <div className="text-xs text-slate-400">Critical Anomalies</div>
              <div className="text-2xl font-bold text-rose-400 mt-1">{fleet?.critical_anomalies ?? '—'}</div>
            </div>
            <div className="p-4 rounded-lg bg-slate-900 border border-slate-800">
              <div className="text-xs text-slate-400">Cluster Power Draw</div>
              <div className="text-2xl font-bold text-amber-300 mt-1">
                {fleet ? `${fleet.total_power_watts} W` : '—'}
              </div>
            </div>
          </section>
        )}

        {tab === 'workflows' && (
          <section className="space-y-4">
            <div className="p-5 rounded-lg bg-slate-900 border border-slate-800 space-y-4">
              <h2 className="text-base font-semibold">Execute Engineering Workflow</h2>
              <textarea
                value={wfTask}
                onChange={(e) => setWfTask(e.target.value)}
                rows={3}
                className="w-full rounded bg-slate-950 border border-slate-700 p-3 text-sm text-slate-100"
              />
              <div className="flex flex-wrap items-center gap-4 text-sm">
                <select
                  value={wfOrchestrator}
                  onChange={(e) => setWfOrchestrator(e.target.value as 'langgraph' | 'crewai')}
                  className="rounded bg-slate-950 border border-slate-700 px-3 py-2"
                >
                  <option value="langgraph">LangGraph (Native StateGraph)</option>
                  <option value="crewai">CrewAI (Sequential / Hierarchical)</option>
                </select>
                <label className="flex items-center gap-2 text-slate-300">
                  <input
                    type="checkbox"
                    checked={requireApproval}
                    onChange={(e) => setRequireApproval(e.target.checked)}
                  />
                  Require Human Approval Gate
                </label>
                <button
                  onClick={runWorkflow}
                  className="px-4 py-2 rounded bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-medium"
                >
                  Execute Workflow
                </button>
              </div>
            </div>

            {wfResult && (
              <div className="p-5 rounded-lg bg-slate-900 border border-slate-800 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium">
                    Status: <code className="text-cyan-300">{String(wfResult.status)}</code>
                  </span>
                  {wfResult.status === 'interrupted' && (
                    <div className="flex gap-2">
                      <button
                        onClick={() => resumeWorkflow(true)}
                        className="px-3 py-1.5 rounded bg-emerald-500 text-slate-950 text-xs font-semibold"
                      >
                        Approve &amp; Resume
                      </button>
                      <button
                        onClick={() => resumeWorkflow(false)}
                        className="px-3 py-1.5 rounded bg-rose-500 text-slate-950 text-xs font-semibold"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
                <pre className="text-xs bg-slate-950 p-3 rounded overflow-x-auto text-slate-300">
                  {JSON.stringify(wfResult, null, 2)}
                </pre>
              </div>
            )}
          </section>
        )}

        {tab === 'agents' && (
          <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {agents.map((a) => (
              <div key={a.agent_name} className="p-4 rounded-lg bg-slate-900 border border-slate-800 space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="font-semibold text-cyan-300">{a.display_name}</h3>
                  <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-300">{a.domain}</span>
                </div>
                <p className="text-xs text-slate-300">{a.description}</p>
                <div className="text-xs text-slate-400">
                  Operations: <span className="text-slate-200">{a.supported_operations.join(', ')}</span>
                </div>
              </div>
            ))}
          </section>
        )}

        {tab === 'hardware' && (
          <section className="p-5 rounded-lg bg-slate-900 border border-slate-800 space-y-3">
            <h2 className="text-base font-semibold">Semiconductor Cluster Fleet Telemetry</h2>
            <pre className="text-xs bg-slate-950 p-3 rounded overflow-x-auto text-slate-300">
              {JSON.stringify(fleet, null, 2)}
            </pre>
          </section>
        )}

        {tab === 'knowledge' && (
          <section className="p-5 rounded-lg bg-slate-900 border border-slate-800 space-y-4">
            <h2 className="text-base font-semibold">Hybrid RAG Knowledge Query</h2>
            <div className="flex gap-2">
              <input
                value={ragQuery}
                onChange={(e) => setRagQuery(e.target.value)}
                className="flex-1 rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm"
              />
              <button
                onClick={runRagQuery}
                className="px-4 py-2 rounded bg-cyan-500 text-slate-950 text-sm font-medium"
              >
                Query
              </button>
            </div>
            {ragResult && (
              <pre className="text-xs bg-slate-950 p-3 rounded overflow-x-auto text-slate-300">
                {JSON.stringify(ragResult, null, 2)}
              </pre>
            )}
          </section>
        )}

        {tab === 'audit' && (
          <section className="p-5 rounded-lg bg-slate-900 border border-slate-800 space-y-3">
            <h2 className="text-base font-semibold">Immutable Audit Trail</h2>
            {audit.length === 0 ? (
              <p className="text-xs text-slate-400">No audit events recorded yet.</p>
            ) : (
              <div className="space-y-2">
                {audit.map((e) => (
                  <div key={e.id} className="text-xs bg-slate-950 p-2.5 rounded border border-slate-800 flex justify-between">
                    <span>
                      <strong className="text-cyan-300">{e.action}</strong> on <code>{e.resource}</code> by {e.actor}
                    </span>
                    <span className="text-slate-400">{e.outcome}</span>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
