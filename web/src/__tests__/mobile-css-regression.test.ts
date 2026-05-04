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

  expect(ruleMatch, `${selector} should have a mobile rule`).not.toBeNull();

  const body = ruleMatch?.groups?.body ?? "";
  for (const declaration of declarations) {
    expect(body, `${selector} should include ${declaration}`).toMatch(declaration);
  }
}

describe("mobile CSS overflow safeguards", () => {
  it("keeps sidebar cards, copy, selects, and quick buttons inside narrow viewports", () => {
    const mobileCss = extractMediaBlocks(styles, "max-width: 720px");

    expectRule(mobileCss, ".app-shell", [/max-width:\s*100%/, /overflow-x:\s*clip/]);
    expectRule(mobileCss, ".info-sidebar", [/width:\s*100%/, /max-width:\s*100%/, /min-width:\s*0/]);
    expectRule(mobileCss, ".brand-card,\n  .info-card", [/max-width:\s*100%/, /min-width:\s*0/, /overflow-wrap:\s*anywhere/]);
    expectRule(mobileCss, ".timeline-company-select", [/max-width:\s*100%/, /min-width:\s*0/]);
    expectRule(mobileCss, ".market-state-quick-button,\n  .professional-research-quick-button", [
      /width:\s*100%/,
      /max-width:\s*100%/,
      /white-space:\s*normal/,
      /overflow-wrap:\s*anywhere/,
    ]);
  });
});
