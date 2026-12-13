import { z } from 'zod';

export const HealthSchema = z.object({
  status: z.string(),
  version: z.string().optional(),
  components: z.record(z.string()).optional(),
});
export type Health = z.infer<typeof HealthSchema>;

export const AgentSchema = z.object({
  name: z.string(),
  description: z.string().default(''),
  operations: z.array(z.string()).default([]),
  status: z.enum(['healthy', 'degraded', 'down', 'unknown']).default('unknown'),
  p95_latency_ms: z.number().optional(),
  success_rate: z.number().optional(),
  invocations_24h: z.number().optional(),
});
export type Agent = z.infer<typeof AgentSchema>;
export const AgentListSchema = z.union([
  z.array(AgentSchema),
  z.object({ agents: z.array(AgentSchema) }).transform((v) => v.agents),
]);

export const AgentExecutionSchema = z.object({
  agent: z.string(),
  operation: z.string(),
  status: z.string(),
  result: z.unknown(),
  duration_ms: z.number().optional(),
  requires_approval: z.boolean().optional(),
  approval_id: z.string().optional().nullable(),
});
export type AgentExecution = z.infer<typeof AgentExecutionSchema>;

export const StepStatusSchema = z.enum(['pending', 'running', 'completed', 'failed', 'waiting_approval', 'skipped']);
export type StepStatus = z.infer<typeof StepStatusSchema>;

export const WorkflowStepSchema = z.object({
  id: z.string(),
  agent: z.string(),
  operation: z.string().optional(),
  status: StepStatusSchema,
  started_at: z.string().optional().nullable(),
  finished_at: z.string().optional().nullable(),
  output: z.unknown().optional(),
  depends_on: z.array(z.string()).default([]),
});
export type WorkflowStep = z.infer<typeof WorkflowStepSchema>;

export const WorkflowSchema = z.object({
  id: z.string(),
  task: z.string(),
  status: z.enum(['pending', 'running', 'completed', 'failed', 'waiting_approval']),
  created_at: z.string(),
  updated_at: z.string().optional(),
  steps: z.array(WorkflowStepSchema).default([]),
  result: z.unknown().optional(),
});
export type Workflow = z.infer<typeof WorkflowSchema>;

export const WorkflowEventSchema = z.object({
  type: z.enum(['step_started', 'step_completed', 'step_failed', 'tool_call', 'approval_required', 'workflow_completed', 'workflow_failed', 'log']),
  workflow_id: z.string(),
  step_id: z.string().optional(),
  agent: z.string().optional(),
  tool: z.string().optional(),
  message: z.string().optional(),
  data: z.unknown().optional(),
  timestamp: z.string(),
});
export type WorkflowEvent = z.infer<typeof WorkflowEventSchema>;

export const CitationSchema = z.object({
  id: z.string(),
  source: z.string(),
  title: z.string().optional(),
  snippet: z.string(),
  score: z.number(),
  url: z.string().optional().nullable(),
});
export type Citation = z.infer<typeof CitationSchema>;

export const RetrievalMode = z.enum(['hybrid', 'vector', 'lexical']);
export type RetrievalMode = z.infer<typeof RetrievalMode>;

export const KnowledgeAnswerSchema = z.object({
  answer: z.string(),
  citations: z.array(CitationSchema).default([]),
  mode: RetrievalMode.optional(),
  latency_ms: z.number().optional(),
  groundedness: z.number().optional(),
});
export type KnowledgeAnswer = z.infer<typeof KnowledgeAnswerSchema>;

export const IngestResultSchema = z.object({
  document_id: z.string(),
  chunks: z.number(),
  source: z.string(),
});
export type IngestResult = z.infer<typeof IngestResultSchema>;

export const ApprovalSchema = z.object({
  id: z.string(),
  workflow_id: z.string().optional().nullable(),
  agent: z.string(),
  action: z.string(),
  risk: z.enum(['low', 'medium', 'high', 'critical']).default('medium'),
  requested_by: z.string().default('system'),
  requested_at: z.string(),
  status: z.enum(['pending', 'approved', 'rejected']),
  details: z.record(z.unknown()).optional(),
});
export type Approval = z.infer<typeof ApprovalSchema>;
export const ApprovalListSchema = z.union([
  z.array(ApprovalSchema),
  z.object({ approvals: z.array(ApprovalSchema) }).transform((v) => v.approvals),
]);

export const AuditEntrySchema = z.object({
  id: z.string(),
  timestamp: z.string(),
  actor: z.string(),
  action: z.string(),
  resource: z.string(),
  outcome: z.enum(['success', 'failure', 'denied']).default('success'),
  details: z.record(z.unknown()).optional(),
});
export type AuditEntry = z.infer<typeof AuditEntrySchema>;
export const AuditListSchema = z.union([
  z.array(AuditEntrySchema),
  z.object({ entries: z.array(AuditEntrySchema) }).transform((v) => v.entries),
]);

// ---- Domain views (served by backend when available, otherwise synthetic) ----
export const TimeseriesPointSchema = z.object({ t: z.string() }).catchall(z.number());
export type TimeseriesPoint = z.infer<typeof TimeseriesPointSchema>;

export const OverviewSchema = z.object({
  workflow_success_rate: z.number(),
  workflows_24h: z.number(),
  p95_latency_ms: z.number(),
  active_users: z.number(),
  hours_saved_week: z.number(),
  series: z.array(TimeseriesPointSchema),
  adoption: z.array(z.object({ team: z.string(), users: z.number(), runs: z.number() })),
});
export type Overview = z.infer<typeof OverviewSchema>;

export const IncidentSchema = z.object({
  id: z.string(),
  title: z.string(),
  severity: z.enum(['sev1', 'sev2', 'sev3', 'sev4']),
  status: z.enum(['open', 'investigating', 'mitigated', 'resolved']),
  service: z.string(),
  opened_at: z.string(),
  summary: z.string(),
  root_cause: z.string().optional().nullable(),
});
export type Incident = z.infer<typeof IncidentSchema>;

export const HardwareNodeSchema = z.object({
  id: z.string(),
  hostname: z.string(),
  gpu_model: z.string(),
  gpu_count: z.number(),
  rack: z.string(),
  status: z.enum(['healthy', 'degraded', 'offline']),
  temp_c: z.number(),
  util_pct: z.number(),
  power_w: z.number(),
  ecc_errors: z.number(),
});
export type HardwareNode = z.infer<typeof HardwareNodeSchema>;

export const TimingViolationSchema = z.object({
  id: z.string(),
  path: z.string(),
  startpoint: z.string(),
  endpoint: z.string(),
  clock: z.string(),
  slack_ns: z.number(),
  type: z.enum(['setup', 'hold']),
  corner: z.string(),
});
export type TimingViolation = z.infer<typeof TimingViolationSchema>;

export const VerificationResultSchema = z.object({
  id: z.string(),
  testbench: z.string(),
  module: z.string(),
  status: z.enum(['pass', 'fail', 'x-prop', 'timeout']),
  coverage_pct: z.number(),
  assertions_failed: z.number(),
  duration_s: z.number(),
});
export type VerificationResult = z.infer<typeof VerificationResultSchema>;

export const PipelineSchema = z.object({
  id: z.string(),
  repo: z.string(),
  branch: z.string(),
  status: z.enum(['success', 'failed', 'running', 'cancelled']),
  duration_s: z.number(),
  started_at: z.string(),
  failed_stage: z.string().optional().nullable(),
  failure_summary: z.string().optional().nullable(),
  suspected_cause: z.string().optional().nullable(),
});
export type Pipeline = z.infer<typeof PipelineSchema>;

export const RepoFindingSchema = z.object({
  id: z.string(),
  repo: z.string(),
  category: z.enum(['security', 'complexity', 'dependency', 'test-gap', 'style']),
  severity: z.enum(['low', 'medium', 'high']),
  file: z.string(),
  message: z.string(),
});
export type RepoFinding = z.infer<typeof RepoFindingSchema>;

export const PodIssueSchema = z.object({
  id: z.string(),
  namespace: z.string(),
  pod: z.string(),
  reason: z.string(),
  restarts: z.number(),
  node: z.string(),
  diagnosis: z.string(),
  remediation: z.string(),
});
export type PodIssue = z.infer<typeof PodIssueSchema>;

export const VectorBenchSchema = z.object({
  backend: z.string(),
  p50_ms: z.number(),
  p95_ms: z.number(),
  recall_at_10: z.number(),
  qps: z.number(),
  index_size_mb: z.number(),
});
export type VectorBench = z.infer<typeof VectorBenchSchema>;

export const EvalRunSchema = z.object({
  run: z.string(),
  date: z.string(),
  groundedness: z.number(),
  recall_at_k: z.number(),
  ndcg: z.number(),
  answer_relevance: z.number(),
  faithfulness: z.number(),
});
export type EvalRun = z.infer<typeof EvalRunSchema>;

export const UserSchema = z.object({
  id: z.string(),
  name: z.string(),
  email: z.string(),
  role: z.enum(['admin', 'engineer', 'approver', 'viewer']),
  last_active: z.string(),
});
export type User = z.infer<typeof UserSchema>;
