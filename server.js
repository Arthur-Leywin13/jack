import http from "node:http";
import { readFile, stat } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL(".", import.meta.url));
const publicDir = join(root, "public");
const types = {".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",".js":"text/javascript; charset=utf-8",".png":"image/png",".svg":"image/svg+xml",".m4a":"audio/mp4"};
const server = http.createServer(async (req,res) => {
  try {
    const pathname = decodeURIComponent(new URL(req.url, "http://localhost").pathname);
    if (pathname === "/health") { res.writeHead(200,{"content-type":"text/plain"}); return res.end("ok"); }
    const base = pathname === "/carol.m4a" ? root : publicDir;
    const relative = pathname === "/carol.m4a" ? "carol.m4a" : (pathname === "/" ? "index.html" : pathname.replace(/^\/+/, ""));
    const file = normalize(join(base, relative));
    if (!file.startsWith(base)) { res.writeHead(403); return res.end("Forbidden"); }
    await stat(file);
    const data = await readFile(file);
    res.writeHead(200,{"content-type":types[extname(file)] || "application/octet-stream","cache-control":"no-cache"});
    res.end(data);
  } catch { res.writeHead(404,{"content-type":"text/plain"}); res.end("Not found"); }
});
const port = Number(process.env.PORT || 3000);
server.listen(port,"0.0.0.0",()=>console.log("Christmas Tree web listening on "+port));