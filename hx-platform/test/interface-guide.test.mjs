import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {guides,groups,routeLabels,resolvePage} from '../public/guide-data.js';
test('guia cobre todas as areas reais e a navegacao preserva destinos validos sem interpretar chave como pagina',async()=>{
  const html=await readFile(new URL('../public/index.html',import.meta.url),'utf8'),ids=[...html.matchAll(/<section id="([^"]+)"/g)].map(match=>match[1]);assert.deepEqual(Object.keys(routeLabels).sort(),ids.sort());assert.deepEqual(groups.flatMap(group=>group.ids).sort(),Object.keys(guides).sort());
  for(const [id,guide] of Object.entries(guides)){assert.ok(guide.title&&guide.goal&&guide.requires&&guide.result&&guide.limit,id);assert.equal(guide.steps.length,3);assert.equal(resolvePage('#'+id),id);}
  for(const hash of ['', '#unknown', '#windows-key='+'a'.repeat(64), '#%E0%A4%A'])assert.equal(resolvePage(hash),'start');assert.equal(resolvePage('#%63hat'),'chat');assert.ok(guides.models.requires.includes('C:\\LLM'));
  const allIds=[...html.matchAll(/\bid="([^"]+)"/g)].map(match=>match[1]);assert.equal(new Set(allIds).size,allIds.length,'IDs de controles devem ser unicos');for(const match of html.matchAll(/href="#([^"]+)"/g))assert.ok(Object.hasOwn(routeLabels,match[1]),match[1]);
});
test('tipos de teste e limites essenciais estao visiveis nos guias corretos',async()=>{
  const html=await readFile(new URL('../public/index.html',import.meta.url),'utf8');for(const value of ['web-task','web-access-fields','web-lab-fields','access-status','menu-toggle','main-navigation'])assert.ok(html.includes('id="'+value+'"'));assert.ok(guides.backup.limit.includes('projetos WSL'));assert.ok(guides.credentials.limit.includes('cofre não entra no backup'));assert.ok(guides.security.limit.includes('não comprovam'));assert.ok(guides.developer.limit.includes('kernel WSL')&&guides.developer.limit.includes('atalhos antigos'));assert.ok(guides.services.limit.includes('não inicia'));
});
