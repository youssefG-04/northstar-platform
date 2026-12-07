import { api } from './client';

/** Uploads one file straight to storage (ADR-0009) and answers with its id. The server scans it afterwards. */
export async function uploadFile(file: File, context: string): Promise<string> {
  const { data } = await api.POST('/api/v1/files/upload-intents', {
    body: { name: file.name, content_type: file.type || 'application/octet-stream', size: file.size, context },
  });
  if (!data) throw new Error('no upload intent');
  const form = new FormData();
  for (const [name, value] of Object.entries(data.upload.fields)) form.append(name, value);
  form.append('file', file); // storage ignores fields after the file
  // The answer is unreadable without CORS rules on the bucket, and not needed: `complete` checks what arrived.
  await fetch(data.upload.url, { method: 'POST', body: form, mode: 'no-cors' });
  await api.POST('/api/v1/files/{file_id}/complete', { params: { path: { file_id: data.file_id } } });
  return data.file_id;
}
