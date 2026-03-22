#!/usr/bin/env python3
"""
药品研究报告分析核心处理器 (v1.6.3)
功能：文本提取 → 全局ID注册 → 药品信息维护 → 结果一键保存
说明：本脚本负责预处理及最终结果的持久化，确保双库同步和数据一致性。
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
REGISTRY_FILE = DRUG_INFO_DIR / ".registry.json"

SUPPORTED_EXTENSIONS = ['.pdf', '.docx', '.doc', '.xlsx', '.xls', '.html', '.htm', '.txt', '.md']
SKIP_DIRS = ['文档', 'Documents', '工作', '药品', '报告', 'reports', 'files', 'data', 'download', '.git']

class RegistryManager:
    """全局 ID 注册管理器"""
    @staticmethod
    def get_next_drug_id(drug_name: str) -> str:
        DRUG_INFO_DIR.mkdir(parents=True, exist_ok=True)
        registry = {}
        if REGISTRY_FILE.exists():
            try:
                registry = json.loads(REGISTRY_FILE.read_text(encoding='utf-8'))
            except: pass
        
        # 如果药品已注册，返回原 ID
        if drug_name in registry:
            return registry[drug_name]
        
        # 否则分配新 ID
        existing_ids = registry.values()
        max_num = 0
        for rid in existing_ids:
            if rid.startswith("DRUG_"):
                try: max_num = max(max_num, int(rid.split("_")[1]))
                except: pass
        
        new_id = f"DRUG_{max_num + 1:03d}"
        registry[drug_name] = new_id
        REGISTRY_FILE.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding='utf-8')
        return new_id

class ReportAnalyzer:
    """药品研究报告核心处理器 v1.6.3"""

    def __init__(self):
        self.OCR_SKILL_PATH = Path.home() / ".openclaw" / "skills" / "ocr" / "scripts"
        # 别名映射
        self.DRUG_ALIAS_MAP = {
            "丽珠参芪注射液": "参芪扶正注射液",
            "丽珠参芪": "参芪扶正注射液",
            "参芪扶正": "参芪扶正注射液",
            "参芪扶正注射液": "参芪扶正注射液",
            "丽珠医药参芪扶正": "参芪扶正注射液",
        }

    def normalize_drug_name(self, name: str) -> str:
        if not name or name == "未知": return name
        return self.DRUG_ALIAS_MAP.get(name.strip(), name.strip())

    def generate_report_id(self, drug_name: str, file_path: str) -> str:
        date_str = datetime.now().strftime("%Y%m%d")
        fname_hash = hashlib.md5(Path(file_path).stem.encode('utf-8')).hexdigest()[:4]
        return f"RPT_{date_str}_{fname_hash}"

    # ─────────────────────────────────────────────────────────────
    # 文本提取逻辑 (PDF/Docx/Xlsx/HTML)
    # ─────────────────────────────────────────────────────────────
    def extract_text_from_file(self, file_path: str) -> Tuple[str, Dict]:
        ext = Path(file_path).suffix.lower()
        if ext == '.pdf': return self._extract_pdf(file_path)
        if ext in ['.docx', '.doc']: return self._extract_docx(file_path)
        if ext in ['.xlsx', '.xls']: return self._extract_xlsx(file_path)
        if ext in ['.html', '.htm']: return self._extract_html(file_path)
        if ext in ['.txt', '.md']:
            for enc in ['utf-8', 'gbk']:
                try: return Path(file_path).read_text(encoding=enc), {"type": "text"}
                except: continue
        return f"[不支持格式: {ext}]", {"error": "unsupported"}

    def _extract_pdf(self, file_path: str) -> Tuple[str, Dict]:
        text_content = {}
        stats = {"text": [], "image": [], "tables": 0}
        try:
            import pdfplumber
            with pdfplumber.open(file_path) as pdf:
                for i, page in enumerate(pdf.pages):
                    pg_num = i + 1
                    txt = page.extract_text() or ""
                    tables = page.extract_tables()
                    table_md = ""
                    if tables:
                        stats["tables"] += len(tables)
                        for table in tables:
                            rows = [[str(c).replace('\n', ' ').strip() if c else "" for c in r] for row in table if (r := row)]
                            if rows:
                                table_md += "| " + " | ".join(rows[0]) + " |\n| " + " | ".join(["---"]*len(rows[0])) + " |\n"
                                for r in rows[1:]: table_md += "| " + " | ".join(r) + " |\n"
                                table_md += "\n"
                    
                    if len(txt.strip()) > 50:
                        stats["text"].append(pg_num)
                        text_content[pg_num] = f"## 第{pg_num}页 内容\n\n{txt}\n\n" + (f"### 页面表格\n\n{table_md}" if table_md else "")
                    elif table_md:
                        stats["text"].append(pg_num)
                        text_content[pg_num] = f"## 第{pg_num}页 [含表格]\n\n{table_md}"
                    else:
                        stats["image"].append(pg_num)
                        text_content[pg_num] = f"## 第{pg_num}页 [扫描页-需OCR]\n\n[该页无有效文本]"
            return "\n\n---\n\n".join(text_content[p] for p in sorted(text_content.keys())), {"stats": stats}
        except Exception as e: return f"[PDF读取失败: {e}]", {"error": str(e)}

    def _extract_docx(self, file_path: str) -> Tuple[str, Dict]:
        try:
            from docx import Document
            doc = Document(file_path)
            full_text = "\n\n".join([p.text.strip() for p in doc.paragraphs if p.text.strip()])
            for i, table in enumerate(doc.tables):
                full_text += f"\n\n### 表格 {i+1}\n\n"
                rows = [[c.text.strip().replace('|', '｜') for c in row.cells] for row in table.rows]
                if rows:
                    full_text += "| " + " | ".join(rows[0]) + " |\n| " + " | ".join(["---"]*len(rows[0])) + " |\n"
                    for r in rows[1:]: full_text += "| " + " | ".join(r) + " |\n"
            return full_text, {"type": "docx"}
        except Exception as e: return f"[Word读取失败: {e}]", {"error": str(e)}

    def _extract_xlsx(self, file_path: str) -> Tuple[str, Dict]:
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_path, data_only=True)
            res = []
            for name in wb.sheetnames:
                ws = wb[name]
                res.append(f"## 工作表: {name}\n")
                rows = [[str(c.value) if c.value is not None else "" for c in row] for row in ws.iter_rows()]
                if rows:
                    res.append("| " + " | ".join(rows[0]) + " |\n| " + " | ".join(["---"]*len(rows[0])) + " |\n")
                    for r in rows[1:]: res.append("| " + " | ".join(r) + " |\n")
            return "\n".join(res), {"type": "xlsx"}
        except Exception as e: return f"[Excel读取失败: {e}]", {"error": str(e)}

    def _extract_html(self, file_path: str) -> Tuple[str, Dict]:
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(Path(file_path).read_text(encoding='utf-8', errors='ignore'), 'html.parser')
            for s in soup(['script', 'style']): s.decompose()
            return soup.get_text(separator='\n\n', strip=True), {"type": "html"}
        except Exception as e: return f"[HTML读取失败: {e}]", {"error": str(e)}

    # ─────────────────────────────────────────────────────────────
    # 全局药品信息维护
    # ─────────────────────────────────────────────────────────────
    def update_global_drug_info(self, drug_name: str, drug_id: str, report_info: Dict):
        """维护数据信息库下的全局 drug_info.json"""
        drug_path = DRUG_INFO_DIR / drug_name
        drug_path.mkdir(parents=True, exist_ok=True)
        info_file = drug_path / "drug_info.json"
        
        data = {
            "drug_id": drug_id,
            "drug_name": drug_name,
            "drug_type": "中药注射剂" if "参芪" in drug_name else "未知",
            "first_analysis_date": datetime.now().strftime("%Y%m%d"),
            "last_modified": datetime.now().strftime("%Y%m%d"),
            "total_reports_count": 0,
            "indications": []
        }
        
        if info_file.exists():
            try: data = json.loads(info_file.read_text(encoding='utf-8'))
            except: pass
        
        data["total_reports_count"] += 1
        data["last_modified"] = datetime.now().strftime("%Y%m%d")
        if report_info.get('indication') and report_info['indication'] not in data["indications"]:
            data["indications"].append(report_info['indication'])
        
        info_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        return data

    # ─────────────────────────────────────────────────────────────
    # 单文件预处理
    # ─────────────────────────────────────────────────────────────
    def analyze_report(self, file_path: str, drug_name: str = None, report_type: str = None, indication: str = None) -> Dict:
        file_path = str(Path(file_path).resolve())
        print(f"\n📄 预处理 (v1.6.3): {Path(file_path).name}")
        
        # 1. 提取
        text, info = self.extract_text_from_file(file_path)
        
        # 2. 药名归一化与注册
        # 简易元数据识别
        name_stem = Path(file_path).stem
        detected_drug = drug_name or self.normalize_drug_name(re.sub(r'^\d+[\.\-_]', '', name_stem).split('_')[0])
        drug_id = RegistryManager.get_next_drug_id(detected_drug)
        
        report_info = {
            'drug_name': detected_drug,
            'drug_id': drug_id,
            'report_type': report_type or "研究报告",
            'indication': indication or "未知",
            'report_date': datetime.now().strftime("%Y%m%d")
        }
        report_id = self.generate_report_id(detected_drug, file_path)
        
        # 3. 更新全局信息
        self.update_global_drug_info(detected_drug, drug_id, report_info)
        
        # 4. 创建目录
        ana_dir = REPORT_ANALYSIS_DIR / detected_drug / f"{report_id}_{report_info['report_type']}_{datetime.now().strftime('%Y%m%d')}"
        info_dir = DRUG_INFO_DIR / detected_drug / "reports" / report_id
        orig_dir = REPORT_ANALYSIS_DIR / detected_drug / "报告原文"
        for d in [ana_dir, info_dir, orig_dir]: d.mkdir(parents=True, exist_ok=True)
        
        # 5. 保存原文 MD
        md_path = orig_dir / f"{Path(file_path).stem}.md"
        md_path.write_text(f"# 提取内容\n# 文件: {Path(file_path).name}\n---\n{text}", encoding='utf-8')
        shutil.copy2(file_path, orig_dir / f"{report_id}_{Path(file_path).name}")

        print(f"  ✅ 预处理完成。ID: {drug_id} | {report_id}")
        return {
            "status": "ready",
            "report_id": report_id,
            "drug_id": drug_id,
            "drug_name": detected_drug,
            "analysis_dir": str(ana_dir),
            "info_lib_dir": str(info_dir),
            "all_text": text,
            "md_path": str(md_path)
        }

    # ─────────────────────────────────────────────────────────────
    # 一键保存结果 (v1.6.3 新增)
    # ─────────────────────────────────────────────────────────────
    def save_results(self, report_id: str, drug_name: str, analysis_dir: str, info_lib_dir: str, 
                     analysis_table_md: str, summary_md: str, issues_md: str, final_json_obj: Dict):
        """一次性将分析结果同步到双库的所有位置"""
        p_ana = Path(analysis_dir)
        p_info = Path(info_lib_dir)
        p_ana.mkdir(parents=True, exist_ok=True)
        p_info.mkdir(parents=True, exist_ok=True)
        
        date_str = datetime.now().strftime("%Y%m%d")
        suffix = f"{drug_name}_{final_json_obj['report_meta']['report_type']}_{final_json_obj['report_meta']['indication']}_{date_str}.md"
        
        # 1. 写入 3 个 MD 文件到分析目录
        (p_ana / f"📋 数据结论分析表_{suffix}").write_text(analysis_table_md, encoding='utf-8')
        (p_ana / f"📄 简要汇总_{suffix}").write_text(summary_md, encoding='utf-8')
        (p_ana / f"⚠️ 问题清单_{suffix}").write_text(issues_md, encoding='utf-8')
        
        # 2. 写入结构化 JSON 到两个库
        json_str = json.dumps(final_json_obj, ensure_ascii=False, indent=2)
        (p_ana / f"📊 结构化数据_{drug_name}_{date_str}.json").write_text(json_str, encoding='utf-8')
        (p_info / f"report_{report_id}_v1.json").write_text(json_str, encoding='utf-8')
        
        print(f"  🚀 [v1.6.3] 5个分析文件已同步持久化到双库。")
        return True

def main():
    import argparse
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")
    
    # 预处理
    p = sub.add_parser("analyze")
    p.add_argument("file")
    p.add_argument("-d", "--drug")
    
    # 保存结果
    s = sub.add_parser("save")
    s.add_argument("--report-id", required=True)
    s.add_argument("--drug-name", required=True)
    s.add_argument("--ana-dir", required=True)
    s.add_argument("--info-dir", required=True)
    s.add_argument("--table-md", required=True)
    s.add_argument("--summary-md", required=True)
    s.add_argument("--issues-md", required=True)
    s.add_argument("--json-data", required=True) # 传入 JSON 字符串

    args = parser.parse_args()
    analyzer = ReportAnalyzer()
    
    if args.cmd == "analyze":
        res = analyzer.analyze_report(args.file, drug_name=args.drug)
        print(json.dumps(res, ensure_ascii=False))
    elif args.cmd == "save":
        try:
            json_obj = json.loads(args.json_data)
            analyzer.save_results(args.report_id, args.drug_name, args.ana_dir, args.info_dir,
                                 args.table_md, args.summary_md, args.issues_md, json_obj)
        except Exception as e:
            print(f"Error saving: {e}")

if __name__ == "__main__":
    main()
