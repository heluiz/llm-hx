import test from 'node:test';
import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {fileURLToPath} from 'node:url';
test('Developer WSL isola projeto, rede, ambiente e relays locais sem usar GPU',{skip:process.platform!=='win32'},async()=>{
  const {stdout}=await promisify(execFile)(process.execPath,[fileURLToPath(new URL('../scripts/verify-developer-isolation.mjs',import.meta.url))],{windowsHide:true,timeout:50000,maxBuffer:65536});
  const result=Object.assign({},...stdout.trim().split('\n').map(line=>JSON.parse(line)));
  for(const key of ['projectWrite','externalFilesHidden','externalNetworkBlocked','privateApiBlocked','modelRelay','scopedMcpRelay','opencodeHelp','loopCommitAndPlan','failedPlanPreserved','noFalseCompletion'])assert.equal(result[key],true,key);
});
