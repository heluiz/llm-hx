export const codeCases=[
  {id:'lower-bound',function:'lower_bound',prompt:'Implemente em Python 3.12 a funcao lower_bound(xs, target). xs e uma lista ordenada de inteiros, possivelmente vazia e com repetidos. Retorne o primeiro indice com valor >= target ou len(xs). Nao altere xs. Use apenas biblioteca padrao, sem rede, arquivos, subprocessos ou entradas interativas. Responda apenas codigo Python, sem markdown ou explicacoes.'},
  {id:'merge-intervals',function:'merge_intervals',prompt:'Implemente em Python 3.12 a funcao merge_intervals(intervals). Cada intervalo e uma lista [inicio,fim] de inteiros, inicio<=fim. Retorne listas de intervalos ordenados e unidos quando se sobrepoem ou tocam, inclusive extremos iguais. A entrada pode estar vazia ou desordenada. Nao altere a entrada. Use apenas biblioteca padrao, sem rede, arquivos, subprocessos ou entradas interativas. Responda apenas codigo Python, sem markdown ou explicacoes.'}
];
export function codeInputs(item){
  let state=7319;const random=n=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state%n;};
  if(item.id==='lower-bound')return [[[],0],[[1,1,2],1],[[1,1,2],3],...Array.from({length:47},()=>[Array.from({length:random(20)},()=>random(31)-15).sort((a,b)=>a-b),random(41)-20])];
  return [[[]],[[[1,2],[2,3]]],[[[0,0]]],...Array.from({length:47},()=>[Array.from({length:random(12)},()=>{const start=random(31)-15;return [start,start+random(8)];})])];
}
export function expectedValues(item,inputs){return inputs.map(args=>{
  if(item.id==='lower-bound'){const [xs,target]=args,index=xs.findIndex(x=>x>=target);return index<0?xs.length:index;}
  const merged=[];for(const [start,end] of args[0].map(pair=>[...pair]).sort((a,b)=>a[0]-b[0]||a[1]-b[1])){const last=merged.at(-1);if(last&&start<=last[1])last[1]=Math.max(last[1],end);else merged.push([start,end]);}return merged;
});}
export function gradeExecution(result,expected){try{if(result.code!==0||result.reason!=='exit')return false;const actual=JSON.parse(result.output.trim());return Array.isArray(actual)&&actual.length===expected.length&&actual.every((item,index)=>item.unchanged===true&&JSON.stringify(item.value)===JSON.stringify(expected[index]));}catch{return false;}}
