import { describe, expect, it } from 'vitest';

import { applyPolicy, problemFrom, setRequestLanguage } from './http';

describe('request policy', () => {
  it('adds CSRF only on unsafe methods and always sends the UI language', () => {
    document.cookie = 'csrftoken=abc123';
    setRequestLanguage('ar');
    const post = applyPolicy(new Request('http://x/api/v1/organizations', { method: 'POST' }));
    const get = applyPolicy(new Request('http://x/api/v1/me'));
    expect(post.headers.get('X-CSRFToken')).toBe('abc123');
    expect(get.headers.get('X-CSRFToken')).toBeNull();
    expect(get.headers.get('Accept-Language')).toBe('ar');
  });

  it('turns Problem Details into a typed error', async () => {
    const response = new Response(
      JSON.stringify({ code: 'auth.step_up_required', title: 'Confirm', request_id: 'r1' }),
      {
        status: 403,
        headers: { 'Content-Type': 'application/problem+json' },
      },
    );
    const error = await problemFrom(response);
    expect([error.status, error.code, error.requestId]).toEqual([403, 'auth.step_up_required', 'r1']);
  });
});
