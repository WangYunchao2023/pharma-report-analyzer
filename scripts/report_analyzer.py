#!/usr/bin/env python3
"""
药品研究报告分析核心处理器 (v1.6.0)
功能：读取报告文件 → 提取文本与表格 → 识别元数据 → 准备目录环境
说明：本脚本仅负责预处理，核心逻辑分析由 Main Agent 完成。
"""

import os
import sys
import json
import shutil
import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# 配置路径
BASE_DIR = Path.home() / "Documents" / "工作"
REPORT_ANALYSIS_DIR = BASE_DIR / "药品报告分析"
DRUG_INFO_DIR = BASE_DIR / "药品数据信息库"

# 支持的文件类型
SUPPORTED_EXTENSIONS = ['.pdf', '.docx', '.doc', '.xlsx', '.xls', '.html', '.txt', '.md']


class ReportAnalyzer:
    """药品研究报告预处理器"""
    
    def __init__(self):
        self.report_content = ""
        self.report_info = {}
        self.analysis_result = {}
        self.drug_info = {}
        
    def generate_report_id(self, drug_name: str, report_type: str, file_path: str = "") -> str:
        """生成唯一报告ID"""
        date_str = datetime.now().strftime("%Y%m%d")
        # 加入文件名哈希确保唯一性
        filename_hash = hashlib.md5(Path(file_path).stem.encode()).hexdigest()[:4] if file_path else date_str
        return f"RPT_{date_str}_{filename_hash}"
    
    def extract_text_from_pdf(self, file_path: str) -> Tuple[str, Dict]:
        """从PDF提取文本，支持表格提取并记录页码"""
        text_content = {}
        page_stats = {"text": [], "image": [], "tables": 0}
        
        try:
            import pdfplumber
            with pdfplumber.open(file_path) as pdf:
                for i, page in enumerate(pdf.pages):
                    page_num = i + 1
                    text = page.extract_text()
                    
                    # 识别表格
                    tables = page.extract_tables()
                    table_md = ""
                    if tables:
                        page_stats["tables"] += len(tables)
                        for table in tables:
                            # 简单的表格转markdown逻辑
                            for row in table:
                                table_md += "| " + " | ".join([str(cell).replace('\n', ' ') if cell else "" for cell in row]) + " |\n"
                            table_md += "\n"

                    if text and len(text.strip()) > 50:
                        page_stats["text"].append(page_num)
                        content = f"## 第{page_num}页 内容\n\n{text}\n\n"
                        if table_md:
                            content += f"### 页面表格 (来源: 第{page_num}页)\n\n{table_md}"
                        text_content[page_num] = content
                    else:
                        if table_md:
                            page_stats["text"].append(page_num)
                            text_content[page_num] = f"## 第{page_num}页 [扫描页-含表格]\n\n{table_md}"
                        else:
                            page_stats["image"].append(page_num)
                            text_content[page_num] = f"## 第{page_num}页 [扫描页-需OCR]\n\n[该页无有效文本，请使用OCR识别]"
                            
        except Exception as e:
            return f"[PDF读取失败: {str(e)}]", {"error": str(e)}
        
        full_text = "\n\n---\n\n".join(text_content[p] for p in sorted(text_content.keys()))
        return full_text, {"total_pages": len(text_content), "stats": page_stats}
    
    def extract_text_from_docx(self, file_path: str) -> Tuple[str, Dict]:
        """从Word文档提取文本"""
        try:
            from docx import Document
            
            doc = Document(file_path)
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
            full_text = "\n\n".join(paragraphs)
            
            # 提取表格
            tables = []
            for table in doc.tables:
                table_data = []
                for row in table.rows:
                    row_data = [cell.text.strip() for cell in row.cells]
                    table_data.append(row_data)
                if table_data:
                    tables.append(table_data)
            
            info = {"paragraph_count": len(paragraphs), "table_count": len(tables)}
            
            # 格式化表格为MD
            if tables:
                table_section = "\n\n## 提取的表格\n\n"
                for i, table in enumerate(tables):
                    table_section += f"### 表格 {i+1}\n\n"
                    for row in table:
                        table_section += "| " + " | ".join(row) + " |\n"
                    table_section += "\n"
                full_text += table_section
                
            return full_text, info
            
        except Exception as e:
            return f"[Word读取失败: {str(e)}]", {"error": str(e)}
    
    def extract_text_from_file(self, file_path: str) -> Tuple[str, Dict]:
        """根据文件类型提取文本"""
        ext = Path(file_path).suffix.lower()
        
        if ext == '.pdf':
            return self.extract_text_from_pdf(file_path)
        elif ext in ['.docx', '.doc']:
            return self.extract_text_from_docx(file_path)
        elif ext in ['.txt', '.md']:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                return f.read(), {"type": "text"}
        else:
            return f"[不支持的文件类型: {ext}]", {"error": f"unsupported type: {ext}"}
    
    def save_intermediate_markdown(self, file_path: str, text_content: str, output_dir: Path) -> Path:
        """保存标准化的中间markdown文件，包含表格重构信息"""
        original_name = Path(file_path).stem
        md_path = output_dir / f"{original_name}.md"
        
        header = f"""# 原始报告内容提取 (Standardized Intermediate Content)
# 文件: {Path(file_path).name}
# 提取时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
# 说明: 本文件包含重构的表格和页码索引，用于LLM逻辑分析及因果推导。

---
"""
        md_path.write_text(header + text_content, encoding='utf-8')
        return md_path
    
    SKIP_DIRS = ['文档', 'Documents', '工作', '药品', '报告', 'reports', 'files', 'data', 'download', 'Downloads']
    
    def extract_drug_from_path(self, file_path: str) -> Dict:
        """从目录结构识别药品名称"""
        path = Path(file_path)
        parts = path.parts
        for part in reversed(parts[:-1]):
            part_clean = part.strip()
            if part_clean in self.SKIP_DIRS or part_clean.startswith('.') or re.match(r'^\d{4,}$', part_clean):
                continue
            return {"drug_name": part_clean, "source": "目录结构"}
        return {"drug_name": "", "source": "目录结构"}
    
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
        """从文件名提取药品名称和报告类型"""
        name_without_ext = Path(filename).stem
        report_type = "未知"
        for keyword, report_type_name in self.REPORT_TYPE_KEYWORDS.items():
            if keyword in name_without_ext:
                report_type = report_type_name
                break
        
        drug_name = name_without_ext
        prefixes_to_remove = [r'^\d+[\.\-_]', r'^附件\d+[\：:]']
        for prefix in prefixes_to_remove:
            drug_name = re.sub(prefix, '', drug_name)
        
        for keyword in self.REPORT_TYPE_KEYWORDS.keys():
            pattern = f'^(.+?){keyword}'
            match = re.match(pattern, name_without_ext)
            if match:
                drug_name = match.group(1).strip()
                drug_name = re.sub(r'[-_]+$', '', drug_name)
                break
        
        return {"drug_name": drug_name, "report_type": report_type, "source": "文件名"}
    
    def extract_drug_from_content(self, text_content: str) -> Dict:
        """从文件内容中提取药品名称"""
        sample_text = text_content[:3000]
        drug_patterns = [
            r'[\u4e00-\u9fa5]{2,10}(?:注射液|胶囊|片|颗粒|丸|口服液|凝胶|软膏|贴剂)',
            r'(?:药品|药物|制剂)[\s:：]+([^\n]{2,20})',
            r'(?:商品名|通用名)[\s:：]+([^\n]{2,20})',
        ]
        for pattern in drug_patterns:
            match = re.search(pattern, sample_text)
            if match:
                candidate = match.group(1) if match.lastindex else match.group(0)
                candidate = candidate.strip()
                if len(candidate) >= 2:
                    return {"drug_name": candidate, "source": "文件内容"}
        return {"drug_name": "", "source": "文件内容"}
    
    def resolve_drug_name(self, file_path: str, text_content: str, filename: str) -> Dict:
        """交叉核对识别药品名称"""
        path_res = self.extract_drug_from_path(file_path)
        file_res = self.extract_drug_from_filename(filename)
        cont_res = self.extract_drug_from_content(text_content)
        
        final_drug = file_res.get('drug_name') or cont_res.get('drug_name') or path_res.get('drug_name') or "未知"
        return {"drug_name": final_drug, "source": "综合识别", "all_results": {"文件名": file_res, "文件内容": cont_res, "目录结构": path_res}}
    
    def analyze_report(self, file_path: str, drug_name: str = None, report_type: str = None, indication: str = None):
        """分析报告预处理流程 - 增强版"""
        
        print(f"\n📄 开始预处理 (v1.6.0+): {file_path}")
        filename = Path(file_path).name
        
        # 1. 文本与表格提取
        print("  📑 提取文本与表格结构...")
        text_content, file_info = self.extract_text_from_file(file_path)
        
        # 2. 识别元数据
        print("  🔍 识别元数据...")
        drug_result = self.resolve_drug_name(file_path, text_content, filename)
        drug_name = drug_name or drug_result.get('drug_name', '未知')
        indication = indication or "未知"
        
        # 3. 确定报告类型
        detected_type = drug_result.get('all_results', {}).get('文件名', {}).get('report_type', '未知报告')
        if detected_type == "未知报告":
            if "临床" in text_content[:2000]: detected_type = "临床试验报告"
            elif "稳定性" in text_content[:2000]: detected_type = "稳定性研究报告"
        
        report_info = {
            'drug_name': drug_name,
            'report_type': report_type or detected_type,
            'indication': indication,
            'source_file': filename,
            'report_date': datetime.now().strftime('%Y%m%d')
        }
        
        report_id = self.generate_report_id(report_info['drug_name'], report_info['report_type'], file_path)
        
        # 4. 强制创建双库目录
        analysis_base = REPORT_ANALYSIS_DIR / report_info['drug_name']
        analysis_dir = analysis_base / f"{report_id}_{report_info['report_type']}_{report_info['indication']}_{datetime.now().strftime('%Y%m%d')}"
        original_dir = analysis_base / "报告原文"
        info_lib_dir = DRUG_INFO_DIR / report_info['drug_name'] / "reports" / report_id
        
        for d in [analysis_dir, original_dir, info_lib_dir]:
            d.mkdir(parents=True, exist_ok=True)
        
        # 5. 保存原始文件副本和中间MD
        dest_file = original_dir / f"{report_id}_{filename}"
        shutil.copy2(file_path, dest_file)
        md_path = self.save_intermediate_markdown(file_path, text_content, original_dir)
        
        print(f"  ✅ 预处理完成。")
        print(f"  📂 分析库路径: {analysis_dir}")
        print(f"  📄 中间文件已生成: {md_path.name}")
        
        ocr_pages = file_info.get('stats', {}).get('image', [])
        return {
            "status": "ready_for_llm",
            "report_id": report_id,
            "report_info": report_info,
            "text_content": text_content,
            "analysis_dir": str(analysis_dir),
            "info_lib_dir": str(info_lib_dir),
            "md_path": str(md_path),
            "ocr_required_pages": ocr_pages
        }


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('file')
    parser.add_argument('--drug', '-d')
    args = parser.parse_args()
    analyzer = ReportAnalyzer()
    analyzer.analyze_report(args.file, args.drug)

if __name__ == "__main__":
    main()
