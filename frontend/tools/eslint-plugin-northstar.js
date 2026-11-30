/**
 * Design-system lint rules (DESIGN_SYSTEM §12, §14; FRONTEND_ARCHITECTURE §8).
 * - logical-classes: Tailwind utilities must be logical (ms/me/ps/pe/start/end/text-start), never left/right.
 * - no-raw-colors: no hex/rgb/hsl colours in components; use semantic tokens (bg-surface, text-ink...).
 */
const PHYSICAL =
  /^-?(m|p)(l|r)-|^(left|right)-|^-(left|right)-|^text-(left|right)$|^float-(left|right)$|^border-(l|r)(-|$)|^rounded-(l|r|tl|tr|bl|br)(-|$)|^scroll-(m|p)(l|r)-/;
const RAW_COLOR = /#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(|\[(#|rgb|hsl)/;

function classTokens(text) {
  return text
    .split(/\s+/)
    .filter(Boolean)
    .map((token) => token.slice(token.lastIndexOf(':') + 1).replace(/^!/, ''));
}

function stringsIn(node) {
  if (!node) return [];
  if (node.type === 'Literal' && typeof node.value === 'string') return [[node, node.value]];
  if (node.type === 'TemplateLiteral') return node.quasis.map((q) => [q, q.value.cooked ?? '']);
  if (node.type === 'JSXExpressionContainer') return stringsIn(node.expression);
  if (node.type === 'ConditionalExpression') return [...stringsIn(node.consequent), ...stringsIn(node.alternate)];
  if (node.type === 'LogicalExpression') return [...stringsIn(node.left), ...stringsIn(node.right)];
  if (node.type === 'CallExpression') return node.arguments.flatMap(stringsIn);
  if (node.type === 'ObjectExpression') return node.properties.flatMap((p) => (p.value ? stringsIn(p.value) : []));
  return [];
}

const logicalClasses = {
  meta: {
    type: 'problem',
    messages: {
      physical: 'Physical class "{{token}}": use the logical equivalent (ms-/me-/ps-/pe-/start-/end-/text-start).',
    },
  },
  create(context) {
    const check = (node) => {
      for (const [where, text] of stringsIn(node)) {
        for (const token of classTokens(text)) {
          if (PHYSICAL.test(token)) context.report({ node: where, messageId: 'physical', data: { token } });
        }
      }
    };
    return {
      JSXAttribute(node) {
        if (['className', 'class'].includes(node.name.name)) check(node.value);
      },
      CallExpression(node) {
        if (node.callee.type === 'Identifier' && node.callee.name === 'cn') node.arguments.forEach(check);
      },
    };
  },
};

const noRawColors = {
  meta: { type: 'problem', messages: { raw: 'Raw colour value: use a semantic token from @northstar/ui.' } },
  create(context) {
    const check = (node, text) => {
      if (RAW_COLOR.test(text)) context.report({ node, messageId: 'raw' });
    };
    return {
      Literal(node) {
        if (typeof node.value === 'string') check(node, node.value);
      },
      TemplateElement(node) {
        check(node, node.value.cooked ?? '');
      },
    };
  },
};

export default { rules: { 'logical-classes': logicalClasses, 'no-raw-colors': noRawColors } };
