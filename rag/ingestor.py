"""PDF 文本提取入口。

当前先实现子任务 1：
1. 读取本地 PDF
2. 把每一页可提取的文本拼成一个超长字符串
3. 打印长度、前 500 个字符、后 500 个字符做人工验收

后续如果继续做 chunk / embedding / 建索引，可以继续在这个文件里往下扩展。
"""

import argparse
import math
from pathlib import Path
import re
from typing import List

import fitz

DEFAULT_PDF_PATH = Path(__file__).resolve().parent.parent / "PDF" / "喻晨洋-毕业论文终稿.pdf"


def extract_text_from_pdf(file_path: str) -> str:
    """暴力提取 PDF 全文，不处理排版，只把每页文本直接拼接起来。"""
    full_text = ""

    with fitz.open(file_path) as pdf_document:
        for page in pdf_document:
            full_text += page.get_text()

    return full_text


def clean_text(raw_text: str) -> str:
    """清洗 PDF 提取文本，尽量修复换行和多余空白带来的排版噪声。"""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")

    # 修复英文单词被断行拆开的情况，例如 "trans-\nformer" -> "transformer"
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)

    # 中文句子常常在页边距处被硬换行，前后都是中文时直接拼接更自然。
    text = re.sub(r"(?<=[\u4e00-\u9fff])\n(?=[\u4e00-\u9fff])", "", text)

    # 其他单个换行通常也只是排版换行，改成空格，避免句子被切碎。
    text = re.sub(r"\n+", " ", text)

    # 把连续空白压成一个空格。
    text = re.sub(r"\s+", " ", text)

    # 如果前一步在中文之间留下空格，再额外去掉。
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)

    return text.strip()


def chunk_text(text: str, chunk_size: int, overlap: int) -> List[str]:
    """把长文本切成带重叠的多个块。"""
    if chunk_size <= 0:
        raise ValueError("chunk_size 必须大于 0")
    if overlap < 0:
        raise ValueError("overlap 不能小于 0")
    if overlap >= chunk_size:
        raise ValueError("overlap 必须小于 chunk_size")

    chunks = []
    step = chunk_size - overlap
    start = 0

    # 每次取一个长度为 chunk_size 的窗口，然后向前滑动 step 个字符。
    # 因为 step 小于 chunk_size，所以相邻窗口天然会有重叠。
    while start < len(text):
        chunk = text[start:start + chunk_size]
        if not chunk:
            break

        chunks.append(chunk)

        if start + chunk_size >= len(text):
            break

        start += step

    return chunks


def print_text_preview(text: str, preview_chars: int = 500) -> None:
    """打印长度、开头片段、结尾片段，用于和原 PDF 手工对照。"""
    print("===== 提取结果验收 =====")
    print("总字符数:", len(text))
    print()
    print("前 {} 个字符:".format(preview_chars))
    print(text[:preview_chars])
    print()
    print("后 {} 个字符:".format(preview_chars))
    print(text[-preview_chars:])


def print_cleaning_validation(raw_text: str, cleaned_text: str) -> None:
    """打印一段真实跨行句子的清洗前后对照，便于人工验收。"""
    validation_phrase = "是本人在指导老师的指导"
    raw_index = raw_text.find(validation_phrase)
    cleaned_index = cleaned_text.find(validation_phrase)

    print()
    print("===== 清洗结果验收 =====")

    if raw_index == -1 or cleaned_index == -1:
        print("未找到验收短语，暂时无法展示跨行对照。")
        return

    raw_preview = raw_text[raw_index:raw_index + 100]
    cleaned_preview = cleaned_text[cleaned_index:cleaned_index + 100]

    print("原始片段:")
    print(raw_preview)
    print()
    print("清洗后片段:")
    print(cleaned_preview)


def print_chunk_validation(test_text: str, chunk_size: int = 300, overlap: int = 50) -> None:
    """打印切块结果，并验证相邻块的重叠区是否完全一致。"""
    chunks = chunk_text(test_text, chunk_size=chunk_size, overlap=overlap)
    step = chunk_size - overlap

    if len(test_text) <= chunk_size:
        expected_count = 1
    else:
        expected_count = 1 + math.ceil((len(test_text) - chunk_size) / step)

    print()
    print("===== 切块结果验收 =====")
    print("测试文本长度:", len(test_text))
    print("chunk_size:", chunk_size)
    print("overlap:", overlap)
    print("step:", step)
    print("返回的 chunk 数量:", len(chunks))
    print("预期 chunk 数量:", expected_count)

    if len(chunks) >= 2:
        left_overlap = chunks[0][-overlap:]
        right_overlap = chunks[1][:overlap]

        print()
        print("chunk[0] 最后 {} 个字符:".format(overlap))
        print(left_overlap)
        print()
        print("chunk[1] 最前 {} 个字符:".format(overlap))
        print(right_overlap)
        print()
        print("重叠区是否一致:", left_overlap == right_overlap)

        assert left_overlap == right_overlap, "相邻 chunk 的重叠部分不一致"


def main() -> None:
    parser = argparse.ArgumentParser(description="从 PDF 中提取全文文本")
    parser.add_argument(
        "file_path",
        nargs="?",
        default=str(DEFAULT_PDF_PATH),
        help="本地 PDF 文件路径，默认使用项目 PDF 目录中的论文文件",
    )
    args = parser.parse_args()

    raw_text = extract_text_from_pdf(args.file_path)
    cleaned_text = clean_text(raw_text)
    test_text = cleaned_text[:1000]

    print_text_preview(cleaned_text)
    print_cleaning_validation(raw_text, cleaned_text)
    print_chunk_validation(test_text, chunk_size=300, overlap=50)


if __name__ == "__main__":
    main()
