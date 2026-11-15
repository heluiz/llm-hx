// Fixed, synthetic tasks. Model output is parsed as data and is never executed.
export const cases = [
  { id: 'arithmetic', category: 'reasoning', prompt: 'Calcule 17 * 24 + 19. Responda somente JSON: {"answer": numero}.', expected: { answer: 427 } },
  { id: 'discount', category: 'reasoning', prompt: 'Um produto custa 240. Aplique desconto de 15% e depois imposto de 10% sobre o valor descontado. Responda somente JSON: {"answer": numero}.', expected: { answer: 224.4 } },
  { id: 'array-copy', category: 'programming-static', prompt: 'Sem executar, determine o resultado deste JavaScript: const a=[3,1,2]; const b=a.slice().sort((x,y)=>x-y); a.pop(); JSON.stringify({a,b}); Responda somente o objeto JSON resultante.', expected: { a: [3,1], b: [1,2,3] } },
  { id: 'boundary-fix', category: 'programming-static', prompt: 'Uma busca binaria lower_bound usa intervalo [lo,hi), lo=0, hi=len(xs). No loop, mid=(lo+hi)//2; se xs[mid]<target, lo=mid+1; senao, hi=mid-1. Qual unica atribuicao deve substituir hi=mid-1? Responda somente JSON: {"patch":"atribuicao"}.', expected: { patch: 'hi=mid' } },
  { id: 'tool-sum', category: 'tool-calling', prompt: 'Chame sum_numbers com a=17 e b=25. Nao calcule por conta propria.', tool: { name: 'sum_numbers', description: 'Soma dois inteiros.', parameters: { type:'object', properties:{a:{type:'integer'},b:{type:'integer'}}, required:['a','b'],additionalProperties:false } }, expected: { a:17,b:25 } },
  { id: 'tool-asset', category: 'tool-calling', prompt: 'Consulte o ativo de laboratorio LAB-042 usando lookup_asset. Use exatamente esse identificador.', tool: { name: 'lookup_asset', description: 'Consulta inventario sintetico do laboratorio.', parameters: { type:'object', properties:{asset_id:{type:'string'}}, required:['asset_id'],additionalProperties:false } }, expected: { asset_id:'LAB-042' } }
];

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(key => [key,canonical(value[key])]));
  if (typeof value === 'number') return Math.round(value*1e8)/1e8;
  return value;
}

export function grade(item, message) {
  try {
    let actual;
    if (item.tool) {
      if (message?.tool_calls?.length !== 1 || message.tool_calls[0].type !== 'function' || message.tool_calls[0].function?.name !== item.tool.name) return false;
      actual = JSON.parse(message.tool_calls[0].function.arguments);
    } else {
      const text = String(message?.content || '').trim().replace(/^```(?:json)?\s*/i,'').replace(/\s*```$/,'');
      actual = JSON.parse(text);
      if (item.id === 'boundary-fix' && typeof actual.patch === 'string') actual.patch = actual.patch.replace(/\s+/g,'');
    }
    return JSON.stringify(canonical(actual)) === JSON.stringify(canonical(item.expected));
  } catch { return false; }
}

export function bodyFor(item, model) {
  return { model, temperature:0, seed:42, max_tokens:384, stream:false,
    messages:[{role:'user',content:item.prompt}],
    ...(item.tool ? {tools:[{type:'function',function:item.tool}],tool_choice:'auto'} : {}) };
}
