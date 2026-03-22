#!/usr/bin/env python3
"""
药品研究报告分析核心处理器 (v1.6.1)
功能：文本提取 → 元数据识别 → OCR触发 → 目录创建 → 准备数据给 Main Agent
说明：本脚本仅负责预处理，核心逻辑分析由 Main Agent 完成（需先读取 references/prompt_template.md）。
"""

import os
import sys
import json
import shutil
import hashlib
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# 配置路径
BASE_DIR = Path.home() / "Documents" / "工作"
REPORT_ANALYSIS_DIR = BASE_DIR / "药品报告分析"
DRUG_INFO_DIR = BASE_DIR / "药品数据信息库"

SUPPORTED_EXTENSIONS = ['.pdf', '.docx', '.doc', '.xlsx', '.xls', '.html', '.htm', '.txt', '.md']

# 跳过的目录名（药品名识别时过滤）
SKIP_DIRS = ['文档', 'Documents', '工作', '药品', '报告', 'reports',
             'files', 'data', 'download', 'Downloads', '.git', '__pycache__']


class ReportAnalyzer:
    """药品研究报告预处理器 v1.6.1"""

    def __init__(self):
        self.report_content = ""
        self.report_info = {}
        self.analysis_result = {}
        self.drug_info = {}

    # ─────────────────────────────────────────────────────────────
    # ID 生成
    # ─────────────────────────────────────────────────────────────
    def generate_report_id(self, drug_name: str, report_type: str, file_path: str = "") -> str:
        date_str = datetime.now().strftime("%Y%m%d")
        if file_path:
            # 加入文件名哈希确保唯一性
            raw = Path(file_path).stem.encode('utf-8')
            filename_hash = hashlib.md5(raw).hexdigest()[:4]
        else:
            filename_hash = date_str
        return f"RPT_{date_str}_{filename_hash}"

    # ─────────────────────────────────────────────────────────────
    # 文本提取
    # ─────────────────────────────────────────────────────────────
    def extract_text_from_pdf(self, file_path: str) -> Tuple[str, Dict]:
        """从 PDF 提取文本，支持表格提取并记录页码"""
        text_content = {}
        page_stats = {"text": [], "image": [], "tables": 0}

        try:
            import pdfplumber
            with pdfplumber.open(file_path) as pdf:
                total_pages = len(pdf.pages)
                for i, page in enumerate(pdf.pages):
                    page_num = i + 1
                    text = page.extract_text() or ""

                    # 识别表格
                    tables = page.extract_tables()
                    table_md = ""
                    if tables:
                        page_stats["tables"] += len(tables)
                        for table in tables:
                            rows = []
                            for row in table:
                                clean_row = [str(cell).replace('\n', ' ').replace('|', '｜').strip() if cell else "" for cell in row]
                                rows.append(clean_row)
                            # 构建 markdown 表格
                            if rows:
                                table_md += "| " + " | ".join(rows[0]) + " |\n"
                                table_md += "| " + " | ".join(["---"] * len(rows[0])) + " |\n"
                                for row in rows[1:]:
                                    table_md += "| " + " | ".join(row) + " |\n"
                            table_md += "\n"

                    effective_text_len = len(text.strip())
                    if effective_text_len > 50:
                        page_stats["text"].append(page_num)
                        content = f"## 第{page_num}页 内容\n\n{text}\n\n"
                        if table_md:
                            content += f"### 页面表格（来源：第{page_num}页）\n\n{table_md}"
                        text_content[page_num] = content
                    elif table_md:
                        page_stats["text"].append(page_num)
                        text_content[page_num] = f"## 第{page_num}页 [扫描页-含表格]\n\n{table_md}"
                    else:
                        page_stats["image"].append(page_num)
                        text_content[page_num] = f"## 第{page_num}页 [扫描页-需OCR]\n\n[该页无有效文本，请使用OCR识别]"

        except Exception as e:
            return f"[PDF读取失败: {str(e)}]", {"total_pages": 0, "stats": page_stats, "error": str(e)}

        full_text = "\n\n---\n\n".join(text_content[p] for p in sorted(text_content.keys()))
        return full_text, {"total_pages": len(text_content), "stats": page_stats}

    def extract_text_from_docx(self, file_path: str) -> Tuple[str, Dict]:
        """从 Word 文档提取文本"""
        try:
            from docx import Document
            doc = Document(file_path)
            paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            full_text = "\n\n".join(paragraphs)

            # 提取表格
            tables_out = []
            for table in doc.tables:
                rows = []
                for row in table.rows:
                    row_data = [cell.text.strip().replace('|', '｜') for cell in row.cells]
                    rows.append(row_data)
                if rows:
                    tables_out.append(rows)

            info = {"paragraph_count": len(paragraphs), "table_count": len(tables_out)}

            # 格式化表格为 markdown
            if tables_out:
                table_section = "\n\n## 提取的表格\n\n"
                for i, rows in enumerate(tables_out):
                    table_section += f"### 表格 {i+1}\n\n"
                    if rows:
                        table_section += "| " + " | ".join(rows[0]) + " |\n"
                        table_section += "| " + " | ".join(["---"] * len(rows[0])) + " |\n"
                        for row in rows[1:]:
                            table_section += "| " + " | ".join(row) + " |\n"
                    table_section += "\n"
                full_text += table_section

            return full_text, info

        except Exception as e:
            return f"[Word读取失败: {str(e)}]", {"error": str(e)}

    def extract_text_from_xlsx(self, file_path: str) -> Tuple[str, Dict]:
        """从 Excel 文件提取表格数据"""
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_path, data_only=True)
            sheets_text = []
            total_rows = 0
            total_cols = 0

            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows_data = []
                for row in ws.iter_rows(values_only=True):
                    if any(cell is not None for cell in row):
                        clean_row = [str(cell) if cell is not None else "" for cell in row]
                        rows_data.append(clean_row)

                if rows_data:
                    total_rows += len(rows_data)
                    total_cols = max(total_cols, len(rows_data[0]))
                    sheet_text = f"\n\n## 工作表：{sheet_name}\n\n"
                    # 转为 markdown 表格
                    sheet_text += "| " + " | ".join(rows_data[0]) + " |\n"
                    sheet_text += "| " + " | ".join(["---"] * len(rows_data[0])) + " |\n"
                    for row in rows_data[1:]:
                        sheet_text += "| " + " | ".join(row) + " |\n"
                    sheets_text.append(sheet_text)

            full_text = "\n\n".join(sheets_text)
            info = {"sheet_count": len(wb.sheetnames), "total_rows": total_rows, "total_cols": total_cols}
            return full_text, info

        except Exception as e:
            return f"[Excel读取失败: {str(e)}]", {"error": str(e)}

    def extract_text_from_html(self, file_path: str) -> Tuple[str, Dict]:
        """从 HTML 文件提取文本"""
        try:
            from bs4 import BeautifulSoup
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                soup = BeautifulSoup(f.read(), 'html.parser')

            # 移除脚本和样式
            for tag in soup(['script', 'style', 'nav', 'footer', 'header']):
                tag.decompose()

            text = soup.get_text(separator='\n\n', strip=True)
            # 清理多余空行
            lines = [line.strip() for line in text.split('\n') if line.strip()]
            full_text = '\n\n'.join(lines)
            info = {"type": "html"}
            return full_text, info

        except Exception as e:
            return f"[HTML读取失败: {str(e)}]", {"error": str(e)}

    def extract_text_from_file(self, file_path: str) -> Tuple[str, Dict]:
        """根据文件类型提取文本（统一入口）"""
        ext = Path(file_path).suffix.lower()

        if ext == '.pdf':
            return self.extract_text_from_pdf(file_path)
        elif ext in ['.docx', '.doc']:
            return self.extract_text_from_docx(file_path)
        elif ext in ['.xlsx', '.xls']:
            return self.extract_text_from_xlsx(file_path)
        elif ext in ['.html', '.htm']:
            return self.extract_text_from_html(file_path)
        elif ext in ['.txt', '.md']:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    return f.read(), {"type": "text"}
            except:
                with open(file_path, 'r', encoding='gbk', errors='ignore') as f:
                    return f.read(), {"type": "text"}
        else:
            return f"[不支持的文件类型: {ext}]", {"error": f"unsupported type: {ext}"}

    # ─────────────────────────────────────────────────────────────
    # OCR 集成
    # ─────────────────────────────────────────────────────────────
    OCR_SKILL_PATH = Path.home() / ".openclaw" / "skills" / "ocr" / "scripts"

    def run_ocr_on_pages(self, file_path: str, page_nums: List[int]) -> Dict[int, str]:
        """
        对指定页码列表运行 OCR（调用 PaddleOCR）。
        返回 {页码: OCR文本} 的字典。
        """
        if not page_nums:
            return {}

        print(f"  🔍 检测到 {len(page_nums)} 页需要 OCR（页码: {page_nums[:5]}{'...' if len(page_nums) > 5 else ''}）")
        print(f"  ⏳ 正在调用 OCR（PaddleOCR）...")

        # 构造页码范围字符串
        page_str = ",".join(str(p) for p in page_nums)
        tmp_output = f"/tmp/_ocr_out_{Path(file_path).stem}_{datetime.now().strftime('%H%M%S')}.txt"

        ocr_script = self.OCR_SKILL_PATH / "pdf_ocr.py"
        if not ocr_script.exists():
            print(f"  ⚠️ OCR skill 不存在（{ocr_script}），跳过 OCR")
            return {pg: f"[OCR待处理-页{pg}]" for pg in page_nums}

        try:
            result = subprocess.run(
                [sys.executable, str(ocr_script), file_path, "--pages", page_str, "-o", tmp_output],
                capture_output=True, text=True, timeout=300
            )
            if Path(tmp_output).exists():
                text = Path(tmp_output).read_text(encoding='utf-8', errors='ignore')
                # 按页拆分（假设每5页一个标记，可按实际调整）
                # pdf_ocr.py 输出纯文本，按 "Page X" 或 "第X页" 分割
                pages_text = {}
                current_page = None
                current_content = []

                for line in text.split('\n'):
                    # 匹配页码标记
                    m = re.match(r'^(?:Page|第\\s*页)\\s*[：:]?\\s*(\\d+)', line.strip())
                    if m:
                        if current_page is not None and current_content:
                            pages_text[current_page] = '\n'.join(current_content).strip()
                        current_page = int(m.group(1))
                        current_content = []
                    elif current_page is not None:
                        current_content.append(line)

                if current_page is not None and current_content:
                    pages_text[current_page] = '\n'.join(current_content).strip()

                # 清理临时文件
                Path(tmp_output).unlink(missing_ok=True)

                # 只返回请求的页码
                found = {pg: pages_text.get(pg, f"[OCR结果为空-页{pg}]") for pg in page_nums}
                success_count = sum(1 for v in found.values() if v and not v.startswith("[OCR"))
                print(f"  ✅ OCR 完成，成功 {success_count}/{len(page_nums)} 页")
                return found
            elif result.returncode != 0:
                print(f"  ⚠️ OCR 失败（exit {result.returncode}）: {result.stderr[:200]}")
        except subprocess.TimeoutExpired:
            print(f"  ⚠️ OCR 超时（5分钟），跳过")
        except Exception as e:
            print(f"  ⚠️ OCR 异常: {e}")

        return {pg: f"[OCR待处理-页{pg}]" for pg in page_nums}

    # ─────────────────────────────────────────────────────────────
    # 药品名称识别（三源优先级 + 别名归一化）
    # ─────────────────────────────────────────────────────────────

    # 药品别名映射表（自动归一化）
    DRUG_ALIAS_MAP = {
        "丽珠参芪注射液": "参芪扶正注射液",
        "丽珠参芪": "参芪扶正注射液",
        "参芪扶正": "参芪扶正注射液",
        "参芪扶正注射液": "参芪扶正注射液",
        "丽珠医药参芪扶正": "参芪扶正注射液",
    }

    def normalize_drug_name(self, name: str) -> str:
        """将药品别名归一化为标准名称"""
        if not name or name == "未知":
            return name
        return self.DRUG_ALIAS_MAP.get(name.strip(), name.strip())

    REPORT_TYPE_KEYWORDS = {
        "药物经济学评价": "药物经济学报告",
        "统计报告": "统计报告",
        "真实世界": "真实世界研究",
        "临床I期": "临床I期报告",
        "临床II期": "临床II期报告",
        "临床III期": "临床III期报告",
        "临床总结": "临床总结报告",
        "总结评估报告": "总结评估报告",
        "药学研究": "药学研究报告",
        "稳定性研究": "稳定性研究报告",
        "方法学验证": "方法学验证报告",
        "GMP": "GMP检查报告",
        "偏差调查": "偏差调查报告",
        "CAPA": "CAPA报告",
    }

    def extract_drug_from_filename(self, filename: str) -> Dict:
        """从文件名提取药品名称和报告类型（优先级1）"""
        name = Path(filename).stem
        report_type = "未知"

        # 第一步：识别报告类型
        for keyword, rt in self.REPORT_TYPE_KEYWORDS.items():
            if keyword in name:
                report_type = rt
                break

        # 第二步：提取药品名称（直接找药品核心词干）
        # 常见药品名后缀模式：按优先级匹配
        drug_patterns = [
            r'((?:丽珠)?参芪扶正注射液)',     # 参芪系列
            r'([\u4e00-\u9fa5]{2,10}注射液)', # 通用注射液
            r'([\u4e00-\u9fa5]{2,10}胶囊)',
            r'([\u4e00-\u9fa5]{2,10}片)',
            r'([\u4e00-\u9fa5]{2,10}颗粒)',
        ]
        drug_name = name
        for pattern in drug_patterns:
            match = re.search(pattern, name)
            if match:
                drug_name = match.group(1)
                break

        # 清理前缀（序号等）
        drug_name = re.sub(r'^\d+[\.\-_]', '', drug_name)

        return {"drug_name": drug_name.strip(), "report_type": report_type, "source": "文件名"}

        return {"drug_name": drug_name, "report_type": report_type, "source": "文件名"}

    def extract_drug_from_content(self, text_content: str) -> Dict:
        """从文件内容提取药品名称（优先级2）"""
        sample = text_content[:5000]
        patterns = [
            r'((?:丽珠)?参芪扶正注射液)',
            r'[\u4e00-\u9fa5]{2,10}(?:注射液|胶囊|片|颗粒|丸|口服液|凝胶|软膏|贴剂|乳膏)',
            r'(?:药品|药物|制剂|受试品)[\s:：]+([^\n]{2,20})',
            r'(?:商品名|通用名|药品名)[\s:：]+([^\n]{2,20})',
        ]
        for pattern in patterns:
            match = re.search(pattern, sample)
            if match:
                candidate = match.group(1) if match.lastindex else match.group(0)
                candidate = candidate.strip()
                if len(candidate) >= 2:
                    return {"drug_name": candidate, "source": "文件内容"}
        return {"drug_name": "", "source": "文件内容"}

    def extract_drug_from_path(self, file_path: str) -> Dict:
        """从目录结构提取药品名称（优先级3）"""
        parts = Path(file_path).parts
        for part in reversed(parts[:-1]):
            part_clean = part.strip()
            if part_clean in SKIP_DIRS or part_clean.startswith('.') or re.match(r'^\d{4,}$', part_clean):
                continue
            return {"drug_name": part_clean, "source": "目录结构"}
        return {"drug_name": "", "source": "目录结构"}

    def resolve_drug_name(self, file_path: str, text_content: str, filename: str) -> Dict:
        """
        三源交叉核对，优先级：文件名 > 文件内容 > 目录结构
        不一致时以文件名结果为准。
        """
        file_res = self.extract_drug_from_filename(filename)
        cont_res = self.extract_drug_from_content(text_content)
        path_res = self.extract_drug_from_path(file_path)

        # 优先级：文件名 > 文件内容 > 目录结构
        final_drug = (
            file_res.get('drug_name') or
            cont_res.get('drug_name') or
            path_res.get('drug_name') or
            "未知"
        )
        # 别名归一化
        final_drug = self.normalize_drug_name(final_drug)
        return {
            "drug_name": final_drug,
            "source": "综合识别",
            "priority_used": "文件名>文件内容>目录结构",
            "all_results": {
                "文件名": file_res,
                "文件内容": cont_res,
                "目录结构": path_res
            }
        }

    # ─────────────────────────────────────────────────────────────
    # 中间文件保存
    # ─────────────────────────────────────────────────────────────
    def save_intermediate_markdown(self, file_path: str, text_content: str, output_dir: Path) -> Path:
        """保存标准化的中间 markdown 文件（包含表格和页码索引）"""
        original_name = Path(file_path).stem
        md_path = output_dir / f"{original_name}.md"

        header = f"""# 原始报告内容提取 (Intermediate Content)
# 文件: {Path(file_path).name}
# 提取时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
# 说明: 本文件包含提取的文本、表格和页码索引，用于 Main Agent 逻辑分析。

---
"""
        md_path.write_text(header + text_content, encoding='utf-8')
        return md_path

    # ─────────────────────────────────────────────────────────────
    # JSON 模板生成
    # ─────────────────────────────────────────────────────────────
    def generate_json_template(self, report_id: str, report_info: Dict,
                               info_lib_dir: str, analysis_dir: str,
                               original_copy: Path, md_path: Path,
                               file_info: Dict) -> str:
        """生成结构化 JSON 模板（预填元数据，Main Agent 负责补充 data_points/conclusions/issues）"""
        import uuid
        drug_name = report_info['drug_name']
        date_str = datetime.now().strftime('%Y%m%d')

        template = {
            "library_version": "2.0",
            "schema_version": "2026.03.22",
            "drug_info": {
                "drug_id": f"DRUG_{hash(drug_name) % 1000:03d}",
                "drug_name": drug_name,
                "drug_code": "",
                "generic_name": drug_name,
                "brand_names": [drug_name.split("注射液")[0]] if "注射液" in drug_name else [],
                "target": "",
                "mechanism": "",
                "drug_type": "中药注射剂" if "中药" in drug_name or "参芪" in drug_name else "",
                "manufacturer": "",
                "indications": [report_info.get('indication', '未知')],
                "dosage_form": "注射液" if "注射" in drug_name else "",
                "specifications": [],
                "first_analysis_date": date_str,
                "last_analysis_date": date_str,
                "total_reports_count": 1
            },
            "report_meta": {
                "report_id": report_id,
                "report_type": report_info.get('report_type', '未知'),
                "indication": report_info.get('indication', '未知'),
                "version": "1.0",
                "previous_version": None,
                "analysis_date": date_str,
                "report_date": report_info.get('report_date', date_str),
                "source": report_info.get('source_file', ''),
                "source_type": "",
                "review_stage": "",
                "original_filename": report_info.get('source_file', ''),
                "file_path": str(original_copy),
                "completeness": "待评估",
                "confidence_level": "中",
                "data_source_quality": file_info.get('type', '')
            },
            "retrieval_tags": {
                "disease_areas": [],
                "therapeutic_areas": [],
                "study_phases": [],
                "endpoints": [],
                "keywords": [],
                "regulatory_tags": [],
                "custom_tags": []
            },
            "data_points": [],
            "conclusions": [],
            "issues": [],
            "regulatory_references": [],
            "relationships": {
                "drug_to_reports": [report_id],
                "linked_drugs": [],
                "conflicts_with": []
            },
            "metadata": {
                "created_by": "pharma-report-analyzer",
                "created_date": date_str,
                "last_modified": date_str,
                "analysis_date": date_str,
                "report_date": report_info.get('report_date', date_str),
                "report_date_source": "文件名/正文",
                "modification_history": [{"date": date_str, "action": "created", "details": "JSON模板由预处理器生成，Main Agent负责补充 data_points/conclusions/issues"}],
                "data_status": "active",
                "file_paths": {
                    "original_report": str(original_copy),
                    "analysis_report": str(Path(analysis_dir) / f"📋 数据结论分析表_{drug_name}_{report_info.get('report_type','未知')}_{report_info.get('indication','未知')}_{date_str}.md"),
                    "summary": str(Path(analysis_dir) / f"📄 简要汇总_{drug_name}_{report_info.get('report_type','未知')}_{report_info.get('indication','未知')}_{date_str}.md"),
                    "issue_list": str(Path(analysis_dir) / f"⚠️ 问题清单_{drug_name}_{report_info.get('report_type','未知')}_{report_info.get('indication','未知')}_{date_str}.md"),
                    "json_output": str(Path(info_lib_dir) / f"report_{report_id}_v1.json")
                }
            }
        }
        return json.dumps(template, ensure_ascii=False, indent=2)

    # ─────────────────────────────────────────────────────────────
    # 单文件分析预处理
    # ─────────────────────────────────────────────────────────────
    def analyze_report(self, file_path: str,
                       drug_name: str = None,
                       report_type: str = None,
                       indication: str = None,
                       run_ocr: bool = True) -> Dict:
        """
        预处理单个报告文件。

        返回 Dict 包含：
          - status: "ready_for_llm" / "error"
          - report_id: str
          - report_info: dict
          - text_content: str（OCR后或原始文本）
          - analysis_dir: str
          - info_lib_dir: str
          - md_path: str
          - ocr_pages: list[int]（需要OCR的页码，已处理的会在text_content中替换）
          - all_text: str（用于 Main Agent 分析的完整文本）
        """
        file_path = str(Path(file_path).resolve())
        filename = Path(file_path).name
        print(f"\n📄 预处理报告 (v1.6.1): {filename}")

        # ── 1. 文本提取 ──
        print("  📑 提取文本与表格...")
        text_content, file_info = self.extract_text_from_file(file_path)
        if file_info.get("error"):
            print(f"  ❌ 提取失败: {file_info['error']}")
            return {"status": "error", "message": file_info["error"], "file": file_path}

        # ── 2. OCR 处理 ──
        ocr_pages = file_info.get("stats", {}).get("image", []) if "stats" in file_info else []
        if ocr_pages and run_ocr:
            ocr_results = self.run_ocr_on_pages(file_path, ocr_pages)
            # 将 OCR 结果回填到 text_content
            if ocr_results and "[OCR待处理" not in text_content[:500]:
                # 替换标记为实际 OCR 文本
                for pg, ocr_txt in ocr_results.items():
                    marker = f"## 第{pg}页 [扫描页-需OCR]"
                    replacement = f"## 第{pg}页 [OCR识别结果]"
                    text_content = text_content.replace(marker + "\n\n[该页无有效文本，请使用OCR识别]",
                                                         replacement + f"\n\n{ocr_txt}")
        elif ocr_pages:
            print(f"  ⏭ 跳过 OCR（run_ocr=False），{len(ocr_pages)} 页待人工处理")

        # ── 3. 元数据识别 ──
        print("  🔍 识别元数据...")
        drug_result = self.resolve_drug_name(file_path, text_content, filename)
        resolved_drug = self.normalize_drug_name(drug_name) if drug_name else self.normalize_drug_name(drug_result.get('drug_name', '未知'))

        # 报告类型
        detected_type = drug_result.get('all_results', {}).get('文件名', {}).get('report_type', '未知')
        if report_type:
            detected_type = report_type
        elif detected_type == '未知':
            # 基于内容关键词推断
            if "临床" in text_content[:2000]:
                detected_type = "临床试验报告"
            elif "稳定性" in text_content[:2000]:
                detected_type = "稳定性研究报告"
            elif "GMP" in text_content[:2000]:
                detected_type = "GMP检查报告"

        report_info = {
            'drug_name': resolved_drug,
            'report_type': detected_type,
            'indication': indication or "未知",
            'source_file': filename,
            'report_date': datetime.now().strftime('%Y%m%d'),
            'file_info': file_info,
        }

        report_id = self.generate_report_id(report_info['drug_name'], report_info['report_type'], file_path)

        # ── 4. 强制创建目录 ──
        print("  📂 创建目录结构...")
        analysis_base = REPORT_ANALYSIS_DIR / report_info['drug_name']
        date_str = datetime.now().strftime('%Y%m%d')
        analysis_dir = analysis_base / f"{report_id}_{report_info['report_type']}_{report_info['indication']}_{date_str}"
        original_dir = analysis_base / "报告原文"
        info_lib_dir = DRUG_INFO_DIR / report_info['drug_name'] / "reports" / report_id

        for d in [analysis_dir, original_dir, info_lib_dir]:
            d.mkdir(parents=True, exist_ok=True)

        # ── 5. 保存原始副本和中间 MD ──
        dest_file = original_dir / f"{report_id}_{filename}"
        shutil.copy2(file_path, dest_file)
        md_path = self.save_intermediate_markdown(file_path, text_content, original_dir)

        print(f"  ✅ 预处理完成")
        print(f"  📂 分析目录: {analysis_dir}")
        print(f"  📄 中间文件: {md_path.name}")
        if ocr_pages:
            print(f"  📑 OCR 页: {ocr_pages}")

        # ── 6. 生成结构化 JSON 模板（含元数据，供 Main Agent 填充 data_points/conclusions/issues）──
        json_template = self.generate_json_template(report_id, report_info, info_lib_dir, analysis_dir, dest_file, md_path, file_info)
        json_path_in_lib = Path(info_lib_dir) / f"report_{report_id}_v1.json"
        json_path_in_analysis = Path(analysis_dir) / f"📊 结构化数据_{report_info['drug_name']}_{report_info['report_type']}_{report_info['indication']}_{date_str}.json"
        for p in [json_path_in_lib, json_path_in_analysis]:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json_template, encoding='utf-8')
        print(f"  📊 JSON 模板已生成: {json_path_in_lib.name}")

        return {
            "status": "ready_for_llm",
            "report_id": report_id,
            "report_info": report_info,
            "text_content": text_content,
            "all_text": text_content,          # Main Agent 使用此字段
            "analysis_dir": str(analysis_dir),
            "info_lib_dir": str(info_lib_dir),
            "md_path": str(md_path),
            "original_copy": str(dest_file),
            "ocr_pages": ocr_pages,
            "json_path_in_lib": str(json_path_in_lib),
            "json_path_in_analysis": str(json_path_in_analysis),
        }

    # ─────────────────────────────────────────────────────────────
    # 批量分析
    # ─────────────────────────────────────────────────────────────
    def analyze_folder(self, folder_path: str,
                       drug_name: str = None,
                       report_type: str = None,
                       indication: str = None,
                       run_ocr: bool = True) -> Dict:
        """
        批量分析文件夹（含子文件夹递归）。
        返回汇总统计。
        """
        folder_path = Path(folder_path)
        print(f"\n📁 批量分析文件夹: {folder_path}")

        # 递归扫描所有支持的文件
        all_files = []
        for ext in SUPPORTED_EXTENSIONS:
            all_files.extend(folder_path.rglob(f"*{ext}"))

        total = len(all_files)
        print(f"  🔍 找到 {total} 个支持的文件")

        if total == 0:
            return {"status": "no_files", "message": f"在 {folder_path} 中未找到支持的文件"}

        results = []
        success = 0
        failed = 0
        skipped = 0

        for i, file_path in enumerate(all_files, 1):
            print(f"\n  [{i}/{total}] 处理: {Path(file_path).name}")
            try:
                res = self.analyze_report(
                    str(file_path),
                    drug_name=drug_name,
                    report_type=report_type,
                    indication=indication,
                    run_ocr=run_ocr
                )
                if res.get("status") == "ready_for_llm":
                    results.append(res)
                    success += 1
                else:
                    results.append({"file": str(file_path), "status": "error", "message": res.get("message", "unknown")})
                    failed += 1
            except Exception as e:
                results.append({"file": str(file_path), "status": "error", "message": str(e)})
                failed += 1

        # ── 生成批量汇总 ──
        summary = {
            "total_files": total,
            "success": success,
            "failed": failed,
            "results": results,
            "analysis_date": datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }

        # 保存汇总报告
        summary_path = folder_path / f"批量分析汇总_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        print(f"\n{'='*50}")
        print(f"📊 批量分析汇总")
        print(f"{'='*50}")
        print(f"  总文件数: {total}")
        print(f"  ✅ 成功:   {success}")
        print(f"  ❌ 失败:   {failed}")
        print(f"  📄 汇总:   {summary_path}")
        if failed > 0:
            print(f"\n  失败列表:")
            for r in results:
                if r.get("status") == "error":
                    print(f"    - {Path(r['file']).name}: {r.get('message', 'unknown')}")

        return summary


# ─────────────────────────────────────────────────────────────────
# Main Agent 使用指南（注释在脚本中，供 AI 参考）
# ─────────────────────────────────────────────────────────────────
"""
## Main Agent 返回协议（v1.6.1）

当用户要求分析报告时：

1. **调用预处理**：运行 `report_analyzer.py analyze_report`
   ```bash
   python3 scripts/report_analyzer.py /path/to/report.pdf -d "药品名" -t "报告类型" -i "适应症"
   ```
   或在 Python 中：
   ```python
   from scripts.report_analyzer import ReportAnalyzer
   analyzer = ReportAnalyzer()
   res = analyzer.analyze_report("/path/to/report.pdf", drug_name="...", report_type="...", indication="...")
   ```

2. **接收数据**：从返回值中获取：
   - `res["all_text"]` → 完整文本（包含 OCR 结果）
   - `res["report_info"]` → 药品名、报告类型等元数据
   - `res["analysis_dir"]` → 输出目录
   - `res["md_path"]` → 中间 markdown 路径

3. **执行核心分析**：读取 `references/prompt_template.md`，使用其中的指令对 `all_text` 进行分析

4. **写回结果**：按 prompt_template.md 的输出格式，将结果写入 `analysis_dir`：
   - 📋 数据结论分析表_{药品}_{类型}_{适应症}_{日期}.md
   - 📄 简要汇总_{药品}_{类型}_{适应症}_{日期}.md
   - ⚠️ 问题清单_{药品}_{类型}_{适应症}_{日期}.md
   - 📊 结构化数据_{药品}_{类型}_{适应症}_{日期}.json（到 info_lib_dir）
"""


# ─────────────────────────────────────────────────────────────────
# CLI 入口
# ─────────────────────────────────────────────────────────────────
def main():
    import argparse
    parser = argparse.ArgumentParser(description="药品研究报告预处理器 v1.6.1")
    sub = parser.add_subparsers(dest="cmd")

    # 单文件
    sp = sub.add_parser("analyze", help="预处理单个报告")
    sp.add_argument('file', help="报告文件路径")
    sp.add_argument('-d', '--drug', '--drug-name', dest='drug', help="药品名称")
    sp.add_argument('-t', '--type', '--report-type', dest='rtype', help="报告类型")
    sp.add_argument('-i', '--indication', help="适应症")
    sp.add_argument('--no-ocr', action='store_true', help="跳过OCR")

    # 批量
    bp = sub.add_parser("batch", help="批量预处理文件夹")
    bp.add_argument('folder', help="文件夹路径")
    bp.add_argument('-d', '--drug', '--drug-name', dest='drug', help="药品名称")
    bp.add_argument('-t', '--type', '--report-type', dest='rtype', help="报告类型")
    bp.add_argument('-i', '--indication', help="适应症")
    bp.add_argument('--no-ocr', action='store_true', help="跳过OCR")

    args = parser.parse_args()

    analyzer = ReportAnalyzer()
    if args.cmd == "analyze":
        res = analyzer.analyze_report(
            args.file,
            drug_name=args.drug,
            report_type=args.rtype,
            indication=args.indication,
            run_ocr=not args.no_ocr
        )
        if res.get("status") == "ready_for_llm":
            print("\n✅ 预处理完成，Main Agent 可使用以下数据：")
            print(f"   text_content 长度: {len(res['all_text'])} 字符")
            print(f"   report_id: {res['report_id']}")
            print(f"   药品名: {res['report_info']['drug_name']}")
            print(f"   报告类型: {res['report_info']['report_type']}")
            print(f"   输出目录: {res['analysis_dir']}")
            print(f"   中间文件: {res['md_path']}")
            if res.get('ocr_pages'):
                print(f"   OCR页码: {res['ocr_pages']}")
        else:
            print(f"\n❌ 预处理失败: {res.get('message')}")
    elif args.cmd == "batch":
        res = analyzer.analyze_folder(
            args.folder,
            drug_name=args.drug,
            report_type=args.rtype,
            indication=args.indication,
            run_ocr=not args.no_ocr
        )
        print(f"\n✅ 批量预处理完成: {res['success']}/{res['total_files']} 成功")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
