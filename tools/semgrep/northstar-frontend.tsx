// Fixture for `semgrep --test`.
export function A(html: string, el: HTMLElement) {
  // ruleid: ns-inner-html-assignment
  el.innerHTML = html;
  // ruleid: ns-inner-html-assignment
  el.insertAdjacentHTML('beforeend', html);
  // ok: ns-inner-html-assignment
  el.textContent = html;
  // ruleid: ns-token-in-localstorage
  localStorage.setItem('auth_token', 'x');
  // ok: ns-token-in-localstorage
  localStorage.setItem('ui.density', 'compact');
  // ruleid: ns-eval
  eval(html);
  // ruleid: ns-dangerously-set-inner-html
  const unsafe = <div dangerouslySetInnerHTML={{ __html: html }} />;
  // ok: ns-dangerously-set-inner-html
  const safe = <SanitizedHtml dangerouslySetInnerHTML={{ __html: html }} />;
  return [unsafe, safe];
}
