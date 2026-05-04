import {
  BarChart3,
  FileText,
  Play,
  ScanLine,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

interface DemoShowcaseProps {
  companyName: string;
  prompt: string;
  disabled: boolean;
  onRun: () => void;
}

export function DemoShowcase({ companyName, prompt, disabled, onRun }: DemoShowcaseProps) {
  const previewItems = [
    { label: "基本面", status: "待实时分析", Icon: ShieldCheck },
    { label: "公告事件", status: "运行后生成", Icon: FileText },
    { label: "技术面", status: "待实时分析", Icon: BarChart3 },
  ];

  return (
    <section className="demo-showcase" data-testid="demo-showcase" aria-label="推荐演示">
      <div className="demo-showcase-header">
        <div>
          <p className="eyebrow">
            <Sparkles size={14} aria-hidden="true" />
            推荐演示
          </p>
          <h3>{companyName ? `${companyName} 市场状态工作台` : "市场状态工作台"}</h3>
        </div>
        <span className="demo-showcase-chip">
          <ScanLine size={14} aria-hidden="true" />
          推荐入口
        </span>
      </div>

      <p className="demo-showcase-copy">以真实会话运行市场状况研究，结果由实时工具调用生成。</p>
      <div className="demo-showcase-preview-strip" aria-label="三维预览状态">
        {previewItems.map(({ label, status, Icon }) => (
          <div key={label} className="demo-showcase-preview-item">
            <span className="demo-showcase-preview-label">
              <Icon size={15} aria-hidden="true" />
              {label}
            </span>
            <span className="demo-showcase-preview-status">{status}</span>
          </div>
        ))}
      </div>
      <div className="demo-showcase-prompt">{prompt}</div>

      <button type="button" className="demo-showcase-run" disabled={disabled} onClick={onRun}>
        <Play size={16} aria-hidden="true" />
        运行推荐演示
      </button>
    </section>
  );
}
