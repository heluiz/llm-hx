import test from 'node:test';
import assert from 'node:assert/strict';
import {codeCases,codeInputs,expectedValues,gradeExecution} from '../evaluation/code-cases.mjs';
test('oraculos de codigo usam casos repetiveis, vazios, limites e intervalos encostados',()=>{
  for(const item of codeCases){const inputs=codeInputs(item);assert.equal(inputs.length,50);assert.deepEqual(inputs,codeInputs(item));assert.equal(expectedValues(item,inputs).length,50);}
  assert.deepEqual(expectedValues(codeCases[0],[[[],1],[[1,1,2],1],[[1,2],3]]),[0,0,2]);assert.deepEqual(expectedValues(codeCases[1],[[[]],[[[2,3],[1,2],[5,5]]]]),[[],[[1,3],[5,5]]]);
});
test('correcao exige resultado completo sem mutacao e recusa saida ou processo incompleto',()=>{
  const good={code:0,reason:'exit',output:JSON.stringify([{value:2,unchanged:true}])};assert.equal(gradeExecution(good,[2]),true);for(const bad of [{...good,code:1},{...good,reason:'timeout'},{...good,output:'[]'},{...good,output:'extra\n'+good.output},{...good,output:'[{"value":2,"unchanged":false}]'}])assert.equal(gradeExecution(bad,[2]),false);
});
