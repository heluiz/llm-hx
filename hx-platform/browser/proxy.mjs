import http from 'node:http';
import net from 'node:net';
import {randomBytes} from 'node:crypto';
import {once} from 'node:events';
import {publicIPv4} from './policy.mjs';

export async function publicProxy(targets,{dial=options=>net.connect(options),maxBytes=6*1024*1024}={}){
  if(!targets.size||[...targets.values()].some(ip=>!publicIPv4(ip)))throw Error('Proxy exige destinos publicos fixados');
  const username='hx',password=randomBytes(24).toString('hex'),authorization='Basic '+Buffer.from(username+':'+password).toString('base64');
  const sockets=new Set();let connections=0,bytes=0,closed=false;
  const track=socket=>{sockets.add(socket);socket.on('error',()=>{});socket.once('close',()=>sockets.delete(socket));return socket;};
  const server=http.createServer((req,res)=>{res.writeHead(403).end();});
  server.maxConnections=24;server.headersTimeout=5000;server.requestTimeout=5000;
  server.on('connection',socket=>{track(socket);socket.setTimeout(20000,()=>socket.destroy());});
  server.on('connect',(req,client,head)=>{
    if(req.headers['proxy-authorization']!==authorization){client.end('HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm="HX"\r\nConnection: close\r\n\r\n');return;}
    const match=/^([a-z0-9.-]+):443$/.exec(req.url||'');const address=match&&targets.get(match[1]);
    if(closed||!address||connections>=12){client.end('HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n');return;}
    connections++;
    const upstream=track(dial({host:address,port:443}));upstream.setTimeout(15000,()=>upstream.destroy());
    const count=data=>{bytes+=data.length;if(bytes>maxBytes)for(const socket of sockets)socket.destroy();};
    client.on('data',count);upstream.on('data',count);
    client.once('close',()=>upstream.destroy());upstream.once('close',()=>client.destroy());
    upstream.once('connect',()=>{if(closed)return upstream.destroy();client.write('HTTP/1.1 200 Connection Established\r\n\r\n');if(head.length){count(head);upstream.write(head);}client.pipe(upstream);upstream.pipe(client);});
  });
  server.listen(0,'127.0.0.1');await once(server,'listening');
  return {settings:{server:`http://127.0.0.1:${server.address().port}`,username,password},metrics:()=>({connections,bytes}),close:async()=>{if(closed)return;closed=true;for(const socket of sockets)socket.destroy();await new Promise(resolve=>server.close(resolve));}};
}
