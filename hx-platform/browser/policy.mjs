import {PublicError} from '../errors.mjs';
import {isIPv4,isIP} from 'node:net';
import {Resolver} from 'node:dns/promises';

export function documentUrl(value){
  if(typeof value!=='string'||value.length>2048)throw new PublicError('URL invalida');
  let url;try{url=new URL(value);}catch{throw new PublicError('URL invalida');}
  if(url.protocol!=='https:'||url.port||url.username||url.password||url.search||isIP(url.hostname)||!url.hostname.includes('.')||!/^([a-z0-9-]+\.)+[a-z0-9-]+$/.test(url.hostname)||/\.(localhost|local|internal|home|lan|test|invalid)$/.test(url.hostname))throw new PublicError('Autorize somente paginas HTTPS publicas, sem parametros ou credenciais');
  url.hash='';if(url.pathname.length>1)url.pathname=url.pathname.replace(/\/+$/,'');if(url.href.length>2048)throw new PublicError('URL normalizada excessiva');return url.href;
}
export function researchScope(input){
  if(input==null)return null;
  if(input.allowRead!==true||!Array.isArray(input.urls)||input.urls.length<1||input.urls.length>4)throw new PublicError('Autorize de uma a quatro paginas de documentacao');
  return {allowRead:true,urls:[...new Set(input.urls.map(documentUrl))]};
}
export function publicIPv4(address){
  if(!isIPv4(address))return false;
  const [a,b,c]=address.split('.').map(Number);
  return !(a===0||a===10||a===127||a>=224||(a===100&&b>=64&&b<=127)||(a===169&&b===254)||(a===172&&b>=16&&b<=31)||(a===192&&(b===168||b===0||b===88&&c===99))||(a===198&&(b===18||b===19||b===51&&c===100))||(a===203&&b===0&&c===113));
}
export async function publicTargets(urls,lookup=host=>new Resolver({timeout:3000,tries:1}).resolve4(host)){
  const targets=new Map();
  for(const url of urls){const host=new URL(documentUrl(url)).hostname;if(targets.has(host))continue;
    const addresses=await lookup(host);
    if(!Array.isArray(addresses)||!addresses.length||addresses.some(address=>!publicIPv4(address)))throw new PublicError('DNS privado, especial ou sem IPv4 publico foi recusado');
    targets.set(host,addresses[0]);
  }
  return targets;
}
