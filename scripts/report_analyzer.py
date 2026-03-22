#!/usr/bin/env python3
"""
药品研究报告分析核心处理器 (v1.7.0)
功能：文本提取 → 全局ID注册 → 深度溯源 → 结构化结果持久化
说明：完全对齐 2026-03-22 20:34 提出的新目录结构和逻辑分析要求。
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
    """药品研究报告核心处理器 v1.7.0"""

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
    # 全局库维护 (drug_info, retrieval_tags, metadata)
    # ─────────────────────────────────────────────────────────────
    def update_global_library(self, drug_name: str, drug_id: str, report_info: Dict):
        drug_path = DRUG_INFO_DIR / drug_name
        drug_path.mkdir(parents=True, exist_ok=True)
        
        # 1. drug_info.json
        info_file = drug_path / "drug_info.json"
        info_data = {"drug_id": drug_id, "drug_name": drug_name, "total_reports": 0, "indications": []}
        if info_file.exists():
            try: info_data = json.loads(info_file.read_text(encoding='utf-8'))
            except: pass
        info_data["total_reports"] += 1
        if report_info['indication'] not in info_data["indications"]:
            info_data["indications"].append(report_info['indication'])
        info_file.write_text(json.dumps(info_data, ensure_ascii=False, indent=2), encoding='utf-8')

        # 2. retrieval_tags.json (初始化)
        tag_file = drug_path / "retrieval_tags.json"
        if not tag_file.exists():
            tags = {"disease_areas": [], "therapeutic_areas": [], "keywords": []}
            tag_file.write_text(json.dumps(tags, ensure_ascii=False, indent=2), encoding='utf-8')

        # 3. metadata.json (维护更新历史)
        meta_file = drug_path / "metadata.json"
        meta_data = {"created_at": datetime.now().strftime("%Y-%m-%d"), "history": []}
        if meta_file.exists():
            try: meta_data = json.loads(meta_file.read_text(encoding='utf-8'))
            except: pass
        meta_data["history"].append({"date": datetime.now().strftime("%Y%m%d"), "report_id": report_info['report_id']})
        meta_file.write_text(json.dumps(meta_data, ensure_ascii=False, indent=2), encoding='utf-8')

    # ─────────────────────────────────────────────────────────────
    # 预处理 (scripts/report_analyzer.py analyze)
    # ─────────────────────────────────────────────────────────────
    def analyze_report(self, file_path: str, drug_name: str = None, report_type: str = None, 
                       indication: str = None, tag: str = "未知", extra: str = "无") -> Dict:
        file_path = Path(file_path).resolve()
        from scripts.report_analyzer import ReportAnalyzer as OldAnalyzer # 复用提取逻辑
        old = OldAnalyzer()
        text, _ = old.extract_text_from_file(str(file_path))
        
        # 识别药名
        detected_drug = drug_name or self.normalize_drug_name(re.sub(r'^\d+[\.\-_]', '', file_path.stem).split('_')[0])
        drug_id = RegistryManager.get_next_drug_id(detected_drug)
        report_id = self.generate_report_id(str(file_path))
        report_date = datetime.now().strftime("%Y%m%d")
        
        report_info = {
            'report_id': report_id,
            'drug_name': detected_drug,
            'report_type': report_type or "研究报告",
            'indication': indication or "未知",
            'tag': tag,
            'extra': extra,
            'report_date': report_date
        }

        # 更新全局库
        self.update_global_library(detected_drug, drug_id, report_info)

        # 1. 报告分析目录
        ana_base = REPORT_ANALYSIS_DIR / detected_drug
        orig_dir = ana_base / "报告原文"
        res_dir_name = f"{report_id}_{report_info['report_type']}_{report_info['indication']}_{report_date}"
        res_dir = ana_base / res_dir_name
        for d in [orig_dir, res_dir]: d.mkdir(parents=True, exist_ok=True)

        # 2. 原始文件命名规范
        fname_base = f"{report_id}_{report_info['report_type']}_{tag}_{extra}_{report_date}"
        dest_pdf = orig_dir / f"{fname_base}{file_path.suffix}"
        dest_md = orig_dir / f"{fname_base}.md"
        
        shutil.copy2(file_path, dest_pdf)
        dest_md.write_text(f"# 原始提取文本\n# 溯源文件: {file_path.name}\n---\n{text}", encoding='utf-8')

        # 3. 数据信息库目录
        info_dir = DRUG_INFO_DIR / detected_drug / "reports" / report_id
        info_dir.mkdir(parents=True, exist_ok=True)

        return {
            "status": "ready",
            "report_id": report_id,
            "drug_name": detected_drug,
            "analysis_dir": str(res_dir),
            "info_lib_dir": str(info_dir),
            "all_text": text,
            "report_info": report_info
        }

    # ─────────────────────────────────────────────────────────────
    # 一键持久化 (scripts/report_analyzer.py save)
    # ─────────────────────────────────────────────────────────────
    def save_results(self, report_id: str, drug_name: str, ana_dir: str, info_dir: str, 
                     logic_table_md: str, summary_md: str, issues_md: str, final_json_obj: Dict):
        p_ana = Path(ana_dir)
        p_info = Path(info_dir)
        
        # 1. 写入分析目录
        (p_ana / "📋 数据结论逻辑关系表.md").write_text(logic_table_md.replace('\\n','\n'), encoding='utf-8')
        (p_ana / "📄 简要汇总.md").write_text(summary_md.replace('\\n','\n'), encoding='utf-8')
        (p_ana / "⚠️ 问题清单.md").write_text(issues_md.replace('\\n','\n'), encoding='utf-8')
        
        # 2. 写入数据信息库 (report_{id}_v1.json)
        json_str = json.dumps(final_json_obj, ensure_ascii=False, indent=2)
        (p_info / f"report_{report_id}_v1.json").write_text(json_str, encoding='utf-8')
        
        print(f"  🚀 [v1.7.0] 双库结构化数据已同步落地。")
        return True

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("analyze")
    p.add_argument("file")
    p.add_argument("-d", "--drug")
    p.add_argument("-t", "--type")
    p.add_argument("-i", "--ind")
    p.add_argument("--tag", default="未知")
    p.add_argument("--extra", default="无")
    
    s = sub.add_parser("save")
    s.add_argument("--report-id", required=True); s.add_argument("--drug-name", required=True)
    s.add_argument("--ana-dir", required=True); s.add_argument("--info-dir", required=True)
    s.add_argument("--logic-md", required=True); s.add_argument("--summary-md", required=True)
    s.add_argument("--issues-md", required=True); s.add_argument("--json-data", required=True)

    args = parser.parse_args()
    a = ReportAnalyzer()
    if args.cmd == "analyze":
        print(json.dumps(a.analyze_report(args.file, args.drug, args.type, args.ind, args.tag, args.extra), ensure_ascii=False))
    elif args.cmd == "save":
        a.save_results(args.report_id, args.drug_name, args.ana_dir, args.info_dir, 
                       args.logic_md, args.summary_md, args.issues_md, json.loads(args.json_data))
