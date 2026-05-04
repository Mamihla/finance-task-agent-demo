import { X } from "lucide-react";

import type { SelectedReference } from "../types";

interface ReferenceDrawerProps {
  selectedReference: SelectedReference | null;
  onClose: () => void;
}

export function ReferenceDrawer({ selectedReference, onClose }: ReferenceDrawerProps) {
  const block = selectedReference?.block;

  return (
    <aside className={`reference-drawer ${selectedReference ? "open" : ""}`} data-testid="reference-drawer">
      <div className="drawer-header">
        <div>
          <p className="drawer-kicker">资料抽屉</p>
          <h2>内容块对应证据</h2>
        </div>
        <button type="button" className="drawer-close" onClick={onClose}>
          <X size={16} aria-hidden="true" />
          关闭
        </button>
      </div>

      {!block ? (
        <div className="drawer-empty" data-testid="reference-drawer-empty">
          <p>点击回答句子右侧的资料按钮，即可在这里查看关联证据。</p>
          <p>单引用显示链路图标，多引用显示链路图标与聚合数量。</p>
        </div>
      ) : (
        <div className="drawer-body" data-testid="reference-drawer-body">
          <section className="drawer-focus">
            <span className="drawer-label">当前内容块</span>
            <p>{block.text}</p>
          </section>

          {block.tool_names.length > 0 ? (
            <section className="drawer-section">
              <span className="drawer-label">关联步骤</span>
              <div className="drawer-tag-list">
                {block.tool_names.map((toolName) => (
                  <span key={toolName} className="drawer-tag">
                    {toolName}
                  </span>
                ))}
              </div>
            </section>
          ) : null}

          {block.key_facts.length > 0 ? (
            <section className="drawer-section">
              <span className="drawer-label">关键证据</span>
              <ul className="drawer-facts">
                {block.key_facts.map((fact) => (
                  <li key={fact}>{fact}</li>
                ))}
              </ul>
            </section>
          ) : null}

          <section className="drawer-section">
            <span className="drawer-label">引用资料</span>
            <div className="reference-card-list">
              {block.reference_items.map((item) => (
                <article key={`${item.marker}-${item.document_title}-${item.page_text}`} className="reference-card">
                  <div className="reference-card-top">
                    <span className="reference-marker">{item.markers.join(" ")}</span>
                    <span className="reference-page">{item.page_text}</span>
                  </div>
                  <h3>{item.document_title || "未命名资料"}</h3>
                  <p className="reference-meta">
                    {[item.company_name, item.announcement_date].filter(Boolean).join(" · ")}
                  </p>
                  <p className="reference-preview">{item.preview_text || "当前资料暂无可展示片段。"}</p>
                  {item.snippet_is_fallback ? <span className="fallback-chip">fallback 片段</span> : null}
                </article>
              ))}
            </div>
          </section>
        </div>
      )}
    </aside>
  );
}
