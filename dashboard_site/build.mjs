import { mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import { join } from "node:path";

const [dataDirectory = "snapshot"] = process.argv.slice(2);

async function assets(directory, prefix = "/") {
  const entries = await readdir(directory, { withFileTypes: true });
  const groups = await Promise.all(entries.map(async (entry) => {
    const path = join(directory, entry.name);
    const route = prefix + entry.name;
    return entry.isDirectory()
      ? assets(path, route + "/")
      : [[route, await readFile(path, "utf8")]];
  }));
  return groups.flat();
}

const publicFiles = await assets("public");
const dataFiles = await assets(dataDirectory);
const source = await readFile("worker.mjs", "utf8");
await mkdir("dist/server", { recursive: true });
await writeFile("dist/server/index.js", `const files = ${JSON.stringify(Object.fromEntries([...publicFiles, ...dataFiles]))};\n${source}`);
