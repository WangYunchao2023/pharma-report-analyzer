#!/usr/bin/env python3
"""
药品研究报告分析核心处理器 (v1.9.0)
功能：全格式提取 → 全局ID注册 → 信息资产沉淀 → 双库同步
说明：致力于构建用于撰写申报资料和文章的结构化“信息库”。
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
REGISTRY_FILE = DRUG_INFO_DIR / ".registry.json"

class RegistryManager:
    """全局 ID 注册管理器"""
    @staticmethod
    def get_next_drug_id(drug_name: str) -> str:
        DRUG_INFO_DIR.mkdir(parents=True, exist_ok=True)
        registry = {}
        if REGISTRY_FILE.exists():
            try: registry = json.loads(REGISTRY_FILE.read_text(encoding='utf-8'))
            except: pass
        if drug_name in registry: return registry[drug_name]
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
    """药品研究报告信息库建设工具 v1.9.0"""

    def __init__(self):
        self.DRUG_ALIAS_MAP = {
            "丽珠参芪注射液": "参芪扶正注射液",
            "丽珠参芪": "参芪扶正注射液",
            "参芪扶正": "参芪扶正注射液",
            "参芪扶正注射液": "参芪扶正注射液",
        }

    def normalize_drug_name(self, name: str) -> str:
        if not name or name == "未知": return name
        return self.DRUG_ALIAS_MAP.get(name.strip(), name.strip())

    def generate_report_id(self, file_path: str) -> str:
        date_str = datetime.now().strftime("%Y%m%d")
        fname_hash = hashlib.md5(Path(file_path).stem.encode('utf-8')).hexdigest()[:4]
        return f"RPT_{date_str}_{fname_hash}"

    # ─────────────────────────────────────────────────────────────
    # 核心提取逻辑 (自包含)
    # ─────────────────────────────────────────────────────────────
    def extract_text_from_file(self, file_path: str) -> str:
        ext = Path(file_path).suffix.lower()
        if ext == '.pdf': return self._extract_pdf(file_path)
        if ext in ['.docx', '.doc']: return self._extract_docx(file_path)
        if ext in ['.xlsx', '.xls']: return self._extract_xlsx(file_path)
        if ext in ['.txt', '.md']:
            for enc in ['utf-8', 'gbk']:
                try: return Path(file_path).read_text(encoding=enc)
                except: continue
        return f"[不支持格式: {ext}]"

    def _extract_pdf(self, file_path: str) -> str:
        res = []
        try:
            import pdfplumber
            with pdfplumber.open(file_path) as pdf:
                for i, page in enumerate(pdf.pages):
                    txt = page.extract_text() or ""
                    res.append(f"## 第{i+1}页 内容\n\n{txt}")
            return "\n\n---\n\n".join(res)
        except Exception as e: return f"[PDF读取失败: {e}]"

    def _extract_docx(self, file_path: str) -> str:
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
            return full_text
        except Exception as e: return f"[Word读取失败: {e}]"

    def _extract_xlsx(self, file_path: str) -> str:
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
            return "\n".join(res)
        except Exception as e: return f"[Excel读取失败: {e}]"

    # ─────────────────────────────────────────────────────────────
    # 全局库维护与分析流程
    # ─────────────────────────────────────────────────────────────
    def update_global_library(self, drug_name: str, drug_id: str, report_info: Dict):
        drug_path = DRUG_INFO_DIR / drug_name
        drug_path.mkdir(parents=True, exist_ok=True)
        # 维护 drug_info.json
        info_file = drug_path / "drug_info.json"
        data = {"drug_id": drug_id, "drug_name": drug_name, "total_reports": 0, "indications": []}
        if info_file.exists():
            try: data = json.loads(info_file.read_text(encoding='utf-8'))
            except: pass
        data["total_reports"] += 1
        if report_info['indication'] not in data["indications"]: data["indications"].append(report_info['indication'])
        info_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        # 初始化 retrieval_tags.json
        tag_file = drug_path / "retrieval_tags.json"
        if not tag_file.exists(): tag_file.write_text(json.dumps({"disease_areas": [], "therapeutic_areas": [], "keywords": []}, ensure_ascii=False, indent=2), encoding='utf-8')
        # 维护 metadata.json
        meta_file = drug_path / "metadata.json"
        meta_data = {"created_at": datetime.now().strftime("%Y-%m-%d"), "history": []}
        if meta_file.exists():
            try: meta_data = json.loads(meta_file.read_text(encoding='utf-8'))
            except: pass
        meta_data["history"].append({"date": datetime.now().strftime("%Y%m%d"), "report_id": report_info['report_id']})
        meta_file.write_text(json.dumps(meta_data, ensure_ascii=False, indent=2), encoding='utf-8')

    def analyze_report(self, file_path: str, drug_name: str = None, report_type: str = None, 
                       indication: str = None, tag: str = "未知", extra: str = "无") -> Dict:
        file_path = Path(file_path).resolve()
        text = self.extract_text_from_file(str(file_path))
        
        detected_drug = drug_name or self.normalize_drug_name(re.sub(r'^\d+[\.\-_]', '', file_path.stem).split('_')[0])
        drug_id = RegistryManager.get_next_drug_id(detected_drug)
        report_id = self.generate_report_id(str(file_path))
        report_date = datetime.now().strftime("%Y%m%d")
        
        report_info = {'report_id': report_id, 'drug_name': detected_drug, 'report_type': report_type or "研究报告", 
                       'indication': indication or "未知", 'tag': tag, 'extra': extra, 'report_date': report_date}

        self.update_global_library(detected_drug, drug_id, report_info)

        ana_base = REPORT_ANALYSIS_DIR / detected_drug
        orig_dir = ana_base / "报告原文"
        res_dir = ana_base / f"{report_id}_{report_info['report_type']}_{report_info['indication']}_{report_date}"
        for d in [orig_dir, res_dir]: d.mkdir(parents=True, exist_ok=True)

        fname_base = f"{report_id}_{report_info['report_type']}_{tag}_{extra}_{report_date}"
        shutil.copy2(file_path, orig_dir / f"{fname_base}{file_path.suffix}")
        (orig_dir / f"{fname_base}.md").write_text(f"# 提取文本\n# 溯源: {file_path.name}\n---\n{text}", encoding='utf-8')

        info_dir = DRUG_INFO_DIR / detected_drug / "reports" / report_id
        info_dir.mkdir(parents=True, exist_ok=True)

        return {"status": "ready", "report_id": report_id, "drug_name": detected_drug, "analysis_dir": str(res_dir), 
                "info_lib_dir": str(info_dir), "all_text": text, "report_info": report_info}

    def save_results(self, report_id: str, drug_name: str, ana_dir: str, info_dir: str, 
                     data_mapping_md: str, summary_md: str, issues_md: str, final_json_obj: Dict):
        """同步持久化分析结果到双库"""
        p_ana, p_info = Path(ana_dir), Path(info_dir)
        p_ana.mkdir(parents=True, exist_ok=True)
        p_info.mkdir(parents=True, exist_ok=True)
        
        (p_ana / "📋 数据结论逻辑关系表.md").write_text(data_mapping_md.replace('\\n','\n'), encoding='utf-8')
        (p_ana / "📄 简要汇总.md").write_text(summary_md.replace('\\n','\n'), encoding='utf-8')
        (p_ana / "⚠️ 问题清单.md").write_text(issues_md.replace('\\n','\n'), encoding='utf-8')
        (p_info / f"report_{report_id}_v1.json").write_text(json.dumps(final_json_obj, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f"  🚀 [v1.9.0] 医药信息资产已存入双库。")
        return True

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("analyze")
    p.add_argument("file"); p.add_argument("-d", "--drug"); p.add_argument("-t", "--type"); p.add_argument("-i", "--ind"); p.add_argument("--tag", default="未知"); p.add_argument("--extra", default="无")
    s = sub.add_parser("save")
    s.add_argument("--report-id", required=True); s.add_argument("--drug-name", required=True); s.add_argument("--ana-dir", required=True); s.add_argument("--info-dir", required=True); s.add_argument("--data-md", required=True); s.add_argument("--summary-md", required=True); s.add_argument("--issues-md", required=True); s.add_argument("--json-data", required=True)
    args = parser.parse_args()
    a = ReportAnalyzer()
    if args.cmd == "analyze": print(json.dumps(a.analyze_report(args.file, args.drug, args.type, args.ind, args.tag, args.extra), ensure_ascii=False))
    elif args.cmd == "save": a.save_results(args.report_id, args.drug_name, args.ana_dir, args.info_dir, args.data_md, args.summary_md, args.issues_md, json.loads(args.json_data))
