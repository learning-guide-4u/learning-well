import type { Message } from '@/types/work';
import type {
  ArrivedFlow,
  Difference,
  Extensions,
  FlowCheck,
  FlowItem,
  FlowOptions,
  FlowProblem,
  FlowRun,
  OpenFlowRun,
  ToolMode,
  ToolSet,
  Workflow,
} from '@/types/workflows';
import { localZone } from '@/utils/dates';
import { lumiApi } from './lumiApi';

const V1 = '/api/v1';
/** A model writes the draft, perhaps in several tries. */
const DESCRIBE_TIMEOUT_MS = 180_000;
/** Some tool servers download something at their first start. */
const CONNECT_TIMEOUT_MS = 90_000;

const refreshTools = (_: unknown, error: unknown) => (error ? [] : (['Extensions'] as const));
const refreshFlows = (_: unknown, error: unknown) =>
  error ? [] : (['FlowRuns', 'Records', 'Work'] as const);

/** The calls for workflows and their runs, and for what the user adds to Lumi. */
export const workflowsApi = lumiApi.injectEndpoints({
  endpoints: (build) => ({
    getExtensions: build.query<Extensions, void>({
      query: () => ({ path: `${V1}/extensions` }),
      providesTags: ['Extensions', 'Records', 'Rules'],
    }),
    addPlugin: build.mutation<ToolSet, string>({
      query: (folder) => ({ path: `${V1}/plugins`, method: 'POST', body: { folder } }),
      invalidatesTags: refreshTools,
    }),
    addToolServer: build.mutation<ToolSet, { title: string; command: string }>({
      query: (body) => ({
        path: `${V1}/tool-servers`,
        method: 'POST',
        body,
        timeoutMs: CONNECT_TIMEOUT_MS,
      }),
      invalidatesTags: refreshTools,
    }),
    changeTools: build.mutation<ToolSet, { id: string; is_on?: boolean; mode?: ToolMode }>({
      query: ({ id, ...body }) => ({ path: `${V1}/tools/${id}`, method: 'PATCH', body }),
      invalidatesTags: refreshTools,
    }),
    lookAgain: build.mutation<ToolSet, string>({
      query: (id) => ({
        path: `${V1}/tools/${id}/look`,
        method: 'POST',
        timeoutMs: CONNECT_TIMEOUT_MS,
      }),
      invalidatesTags: refreshTools,
    }),
    removeTools: build.mutation<void, string>({
      query: (id) => ({ path: `${V1}/tools/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshTools,
    }),
    forgetCorrection: build.mutation<void, string>({
      query: (id) => ({ path: `${V1}/corrections/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshTools,
    }),
    /** Sends the same message to another assistant. Lumi remembers it for the next time. */
    correctReply: build.mutation<
      { message: Message; reply: Message },
      { id: string; saveId: string; assistant: string }
    >({
      query: ({ id, saveId, assistant }) => ({
        path: `${V1}/replies/${id}/correct`,
        method: 'POST',
        body: { save_id: saveId, assistant, zone: localZone() },
      }),
      invalidatesTags: (_, error) => (error ? [] : ['Messages', 'Extensions']),
    }),

    getWorkflows: build.query<FlowItem[], void>({
      query: () => ({ path: `${V1}/workflows` }),
      transformResponse: (response: { workflows: FlowItem[] }) => response.workflows,
      providesTags: ['Records', 'FlowRuns', 'Extensions'],
    }),
    getWorkflow: build.query<Workflow, string>({
      query: (id) => ({ path: `${V1}/records/${encodeURIComponent(id)}` }),
      transformResponse: (response: { record: Workflow }) => response.record,
      providesTags: ['Record'],
    }),
    getFlowOptions: build.query<FlowOptions, void>({
      query: () => ({ path: `${V1}/workflows/options` }),
      providesTags: ['Extensions', 'Records'],
    }),
    /** Also for a workflow that is not saved yet. */
    checkWorkflow: build.query<FlowCheck, Workflow>({
      query: (workflow) => ({ path: `${V1}/workflows/check`, method: 'POST', body: { workflow } }),
      keepUnusedDataFor: 5,
      providesTags: ['Extensions', 'FlowRuns', 'Files'],
    }),
    describeWorkflow: build.mutation<
      { workflow: Workflow; problems: FlowProblem[] },
      { text: string; workflow?: Workflow }
    >({
      query: (body) => ({
        path: `${V1}/workflows/describe`,
        method: 'POST',
        body: { ...body, zone: localZone() },
        timeoutMs: DESCRIBE_TIMEOUT_MS,
      }),
      invalidatesTags: ['Usage'],
    }),
    compareFlows: build.query<Difference[], { id: string; one: number; two: number }>({
      query: ({ id, one, two }) => ({
        path: `${V1}/workflows/${id}/compare?one=${one}&two=${two}`,
      }),
      transformResponse: (response: { items: Difference[] }) => response.items,
    }),
    shareWorkflow: build.query<object, string>({
      query: (id) => ({ path: `${V1}/workflows/${id}/share` }),
      keepUnusedDataFor: 0,
    }),
    /** Without a save id, Lumi only says what would arrive. */
    receiveWorkflow: build.mutation<ArrivedFlow, { shared: object; saveId?: string }>({
      query: ({ shared, saveId = null }) => ({
        path: `${V1}/workflows/receive`,
        method: 'POST',
        body: { shared, save_id: saveId, zone: localZone() },
      }),
      invalidatesTags: (_, error, { saveId }) => (error || !saveId ? [] : ['Records']),
    }),

    startFlow: build.mutation<
      FlowRun,
      {
        saveId: string;
        values: Record<string, string>;
        /** A saved one, or for a simulation also one that is only on the screen. */
        what: { workflow_id: string } | { workflow: Workflow };
        isDry?: boolean;
        askModels?: boolean;
      }
    >({
      query: ({ saveId, values, what, isDry = false, askModels = true }) => ({
        path: `${V1}/workflow-runs`,
        method: 'POST',
        body: { save_id: saveId, values, is_dry: isDry, ask_models: askModels, ...what },
      }),
      invalidatesTags: refreshFlows,
    }),
    getFlowRuns: build.query<
      { runs: FlowRun[]; has_more: boolean },
      { workflow_id: string; limit: number }
    >({
      query: ({ workflow_id: id, limit }) => ({
        path: `${V1}/workflow-runs?workflow_id=${encodeURIComponent(id)}&limit=${limit}`,
      }),
      providesTags: ['FlowRuns'],
    }),
    getFlowRun: build.query<OpenFlowRun, string>({
      query: (id) => ({ path: `${V1}/workflow-runs/${encodeURIComponent(id)}` }),
      providesTags: ['FlowRuns', 'Approvals'],
    }),
    changeFlowRun: build.mutation<FlowRun, { id: string; what: 'stop' | 'resume' | 'undo' }>({
      query: ({ id, what }) => ({ path: `${V1}/workflow-runs/${id}/${what}`, method: 'POST' }),
      invalidatesTags: refreshFlows,
    }),
  }),
});

export const {
  useGetExtensionsQuery,
  useAddPluginMutation,
  useAddToolServerMutation,
  useChangeToolsMutation,
  useLookAgainMutation,
  useRemoveToolsMutation,
  useForgetCorrectionMutation,
  useCorrectReplyMutation,
  useGetWorkflowsQuery,
  useGetWorkflowQuery,
  useGetFlowOptionsQuery,
  useCheckWorkflowQuery,
  useDescribeWorkflowMutation,
  useCompareFlowsQuery,
  useLazyShareWorkflowQuery,
  useReceiveWorkflowMutation,
  useStartFlowMutation,
  useGetFlowRunsQuery,
  useGetFlowRunQuery,
  useChangeFlowRunMutation,
} = workflowsApi;
