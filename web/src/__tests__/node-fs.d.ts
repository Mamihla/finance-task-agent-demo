declare module "node:fs" {
  export function readFileSync(path: string | URL, options: { encoding: "utf-8" }): string;
}
