import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

const styles = readFileSync("src/styles.css", { encoding: "utf-8" });

function extractMediaBlocks(css: string, query: string) {
  const blocks: string[] = [];
  let searchFrom = 0;

  while (searchFrom < css.length) {
    const mediaStart = css.indexOf(`@media (${query})`, searchFrom);
    if (mediaStart === -1) {
      break;
    }

    const blockStart = css.indexOf("{", mediaStart);
    let depth = 0;

    for (let index = blockStart; index < css.length; index += 1) {
      if (css[index] === "{") {
        depth += 1;
      } else if (css[index] === "}") {
        depth -= 1;
      }

      if (depth === 0) {
        blocks.push(css.slice(blockStart + 1, index));
        searchFrom = index + 1;
        break;
      }
    }
  }

  return blocks.join("\n");
}

function expectRule(css: string, selector: string, declarations: RegExp[]) {
  const escapedSelector = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const ruleMatch = css.match(new RegExp(`${escapedSelector}\\s*\\{(?<body>[^}]*)\\}`, "m"));

  expect(ruleMatch, `${selector} should have a CSS rule`).not.toBeNull();

  const body = ruleMatch?.groups?.body ?? "";
  for (const declaration of declarations) {
    expect(body, `${selector} should include ${declaration}`).toMatch(declaration);
  }
}

describe("professional report terminal CSS", () => {
  it("bounds the desktop terminal and keeps main and side rail in a two-column workstation layout", () => {
    expectRule(styles, ".professional-terminal", [
      /min-width:\s*0/,
      /max-width:\s*100%/,
      /max-height:\s*clamp\(440px,\s*calc\(100dvh\s*-\s*420px\),\s*680px\)/,
      /overflow:\s*hidden/,
    ]);
    expectRule(styles, ".professional-terminal-body", [
      /grid-template-columns:\s*minmax\(0,\s*1fr\)\s*minmax\(280px,\s*320px\)/,
      /min-width:\s*0/,
      /min-height:\s*0/,
    ]);
    expectRule(styles, ".professional-terminal-main", [
      /grid-template-columns:\s*minmax\(0,\s*1fr\)/,
      /min-width:\s*0/,
      /overflow-y:\s*auto/,
      /overscroll-behavior:\s*contain/,
    ]);
    expectRule(styles, ".professional-terminal-side", [
      /grid-template-columns:\s*minmax\(0,\s*1fr\)/,
      /min-width:\s*0/,
      /overflow-y:\s*auto/,
      /border-left:/,
    ]);
  });

  it("collapses to one natural-scroll column on mobile", () => {
    const mobileCss = extractMediaBlocks(styles, "max-width: 720px");

    expectRule(mobileCss, ".professional-terminal", [/max-height:\s*none/, /overflow:\s*visible/]);
    expectRule(mobileCss, ".professional-terminal-body", [/grid-template-columns:\s*1fr/]);
    expectRule(mobileCss, ".professional-terminal-main,\n  .professional-terminal-side", [
      /overflow:\s*visible/,
      /max-height:\s*none/,
    ]);
    expectRule(mobileCss, ".professional-terminal-tabs", [
      /min-width:\s*0/,
      /max-width:\s*100%/,
      /overflow-x:\s*auto/,
      /white-space:\s*nowrap/,
    ]);
    expectRule(mobileCss, ".professional-terminal-metric-grid", [
      /min-width:\s*0/,
      /max-width:\s*100%/,
      /display:\s*flex/,
      /overflow-x:\s*auto/,
    ]);
  });
});
