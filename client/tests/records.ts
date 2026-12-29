import type { ModelCall } from '@/types/models';
import { http, HttpResponse } from 'msw';
import type { LumiRecord, Note, Project, Task } from '@/types/api';
import { BACKEND, errorAnswer, server } from './server';

export const RECORDS_URL = `${BACKEND}/api/v1/records`;

const saved = {
  version: 1,
  created_at: '2026-01-01T09:00:00Z',
  updated_at: '2026-01-01T09:00:00Z',
};

export const alpha: Project = { ...saved, kind: 'project', id: 'p-alpha', title: 'Alpha' };

export function makeTask(id: string, more: Partial<Task> = {}): Task {
  return {
    ...saved,
    kind: 'task',
    id,
    title: id,
    status: 'open',
    priority: 'medium',
    due: null,
    project_id: null,
    notes: '',
    ...more,
  };
}

export function makeNote(id: string, more: Partial<Note> = {}): Note {
  return { ...saved, kind: 'note', id, title: id, text: '', tags: [], pinned: false, ...more };
}

interface Save {
  save_id: string;
  base_version: number;
  record: LumiRecord;
  changes: Partial<Omit<Task, 'kind'> & Omit<Note, 'kind'>>;
}

/** A small backend in memory that lists, saves and deletes as the real one does. */
export function startRecords(start: LumiRecord[]) {
  const records = new Map(start.map((record) => [record.id, record]));
  const versions = new Map(start.map((record) => [record.id, [record]])); // Oldest first
  const trash = new Map<string, LumiRecord>();
  const log = { lists: [] as URLSearchParams[], saves: [] as Save[] };
  const answers = new Map<string, LumiRecord>(); // By save id

  function finish(saveId: string, record: LumiRecord) {
    records.set(record.id, record);
    versions.set(record.id, [...(versions.get(record.id) ?? []), record]);
    answers.set(saveId, record);
    return HttpResponse.json({ record });
  }

  server.use(
    http.get(RECORDS_URL, ({ request }) => {
      const query = new URL(request.url).searchParams;
      log.lists.push(query);
      const words = (query.get('q') ?? '').toLowerCase();
      const found = [...records.values()].filter(
        (record) =>
          record.kind === query.get('kind') &&
          `${record.title} ${'text' in record ? record.text : ''}`.toLowerCase().includes(words) &&
          (!query.get('pinned') || ('pinned' in record && record.pinned)) &&
          (!query.get('status') || ('status' in record && record.status === query.get('status'))),
      );
      const offset = Number(query.get('offset') ?? 0);
      const items = found.slice(offset, offset + Number(query.get('limit') ?? 20));
      return HttpResponse.json({
        total: found.length,
        items: items.map((record) => ({
          record,
          title: [{ text: record.title, is_match: words !== '' }],
          extract: [],
          old_version: null,
        })),
      });
    }),
    http.post(RECORDS_URL, async ({ request }) => {
      const body = (await request.json()) as Save;
      log.saves.push(body);
      const before = answers.get(body.save_id);
      if (before) return HttpResponse.json({ record: before });
      const { kind } = body.record;
      const base =
        kind === 'task'
          ? makeTask(body.save_id)
          : kind === 'note'
            ? makeNote(body.save_id, { title: '' })
            : alpha;
      return finish(body.save_id, { ...base, ...body.record, id: body.save_id } as LumiRecord);
    }),
    http.get(`${RECORDS_URL}/:id/linked`, () => HttpResponse.json({ count: 3 })),
    http.get(`${RECORDS_URL}/:id/versions`, ({ params }) =>
      HttpResponse.json({
        versions: (versions.get(String(params.id)) ?? [])
          .map(({ version, updated_at: savedAt }) => ({
            number: version,
            saved_at: savedAt,
            author: 'user',
            remark: null,
          }))
          .reverse(),
      }),
    ),
    http.get(`${RECORDS_URL}/:id/versions/:n`, ({ params }) =>
      HttpResponse.json({ record: versions.get(String(params.id))?.[Number(params.n) - 1] }),
    ),
    http.post(`${RECORDS_URL}/:id/versions/:n/restore`, async ({ params, request }) => {
      const { save_id: saveId } = (await request.json()) as Save;
      const all = versions.get(String(params.id)) ?? [];
      const old = all[Number(params.n) - 1] as LumiRecord;
      return finish(saveId, { ...old, version: all.length + 1 } as LumiRecord);
    }),
    http.get(`${RECORDS_URL}/:id`, ({ params }) => {
      const record = records.get(String(params.id));
      return record
        ? HttpResponse.json({ record })
        : errorAnswer(404, 'not_found', 'This item does not exist or is in the trash.');
    }),
    http.patch(`${RECORDS_URL}/:id`, async ({ params, request }) => {
      const body = (await request.json()) as Save;
      log.saves.push(body);
      const record = records.get(String(params.id));
      if (!record) return errorAnswer(404, 'not_found', 'This item does not exist.');
      const next = { ...record, ...body.changes, version: record.version + 1 } as LumiRecord;
      return finish(body.save_id, next);
    }),
    http.delete(`${RECORDS_URL}/:id`, ({ params }) => {
      const record = records.get(String(params.id));
      if (record) trash.set(record.id, record);
      records.delete(String(params.id));
      return new HttpResponse(null, { status: 204 });
    }),
    http.get(`${BACKEND}/api/v1/trash`, () => {
      const dates = { since: '2026-01-02T09:00:00Z', until: '2026-02-01T09:00:00Z' };
      return HttpResponse.json({
        items: [...trash.values()].map((record) => ({ record, ...dates })),
        expiring: [...records.values()]
          .filter((record) => record.kind === 'task' && record.status === 'done')
          .map((record) => ({ record, ...dates })),
        trash_days: 30,
      });
    }),
    http.post(`${RECORDS_URL}/:id/restore`, ({ params }) => {
      const record = trash.get(String(params.id));
      if (!record) return errorAnswer(404, 'not_found', 'This item was removed for good.');
      trash.delete(record.id);
      records.set(record.id, record);
      return HttpResponse.json({ record });
    }),
  );
  return { records, trash, log };
}

/** One try with a model that did not answer, and one with a model that did. */
export const failedCall: ModelCall = {
  id: 'call-1',
  model: 'a/big',
  purpose: 'reply',
  result: 'timeout',
  detail: 'no answer in time',
  started_at: '2026-01-01T09:00:00Z',
  ms: 20_000,
  messages: 2,
  input_tokens: 0,
  cached_tokens: 0,
  output_tokens: 0,
  is_estimate: false,
  usd: '0.00',
};

export const goodCall: ModelCall = {
  ...failedCall,
  id: 'call-2',
  model: 'b/quick',
  result: 'ok',
  detail: '',
  ms: 3_100,
  input_tokens: 400,
  output_tokens: 12,
  usd: '0.006',
};
