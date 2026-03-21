#!/usr/bin/env python3
"""
药品研究报告分析核心处理器
功能：读取报告文件 → 调用LLM分析 → 按结构保存到两个库
输出：
  - 药品报告分析库：报告原文 + 中间md + 分析结果md + 结构化json
  - 药品数据信息库：drug_info.json + retrieval_tags.json + metadata.json + reports/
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
    """药品研究报告分析器"""
    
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
        """从PDF提取文本"""
        text_content = {}
        page_count = 0
        
        try:
            import pdfplumber
            
            with pdfplumber.open(file_path) as pdf:
                page_count = len(pdf.pages)
                for i, page in enumerate(pdf.pages):
                    page_num = i + 1
                    text = page.extract_text()
                    if text and len(text.strip()) > 50:
                        text_content[page_num] = text
                    else:
                        # 尝试提取表格
                        tables = page.extract_tables()
                        if tables:
                            text_content[page_num] = f"[扫描页-含{len(tables)}个表格]"
                        else:
                            text_content[page_num] = "[扫描页-需OCR]"
                            
        except Exception as e:
            return f"[PDF读取失败: {str(e)}]", {"error": str(e)}
        
        full_text = "\n\n---PAGE---\n\n".join(
            f"[第{page}页]\n{content}" for page, content in sorted(text_content.items())
        )
        
        return full_text, {"page_count": page_count, "text_pages": len(text_content)}
    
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
            
            # 添加表格信息
            if tables:
                full_text += "\n\n[文档包含表格]"
                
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
        """保存中间markdown文件"""
        original_name = Path(file_path).stem
        md_path = output_dir / f"{original_name}.md"
        
        # 格式化内容
        formatted_content = f"""# 原始报告内容提取
# 文件: {Path(file_path).name}
# 提取时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

---

{text_content}

---

*本文件为自动提取的中间内容，可能包含OCR识别结果，请核对准确性*
"""
        
        md_path.write_text(formatted_content, encoding='utf-8')
        return md_path
    
    # 跳过目录名列表
    SKIP_DIRS = ['文档', 'Documents', '工作', '药品', '报告', 'reports', 'files', 'data', 'download', 'Downloads']
    
    def extract_drug_from_path(self, file_path: str) -> Dict:
        """方式1：从目录结构识别药品名称"""
        path = Path(file_path)
        parts = path.parts
        
        # 从路径中提取有意义的目录名
        for part in reversed(parts[:-1]):  # 排除文件名本身
            part_clean = part.strip()
            
            # 跳过常见目录名
            if part_clean in self.SKIP_DIRS:
                continue
            
            # 跳过以点开头的目录
            if part_clean.startswith('.'):
                continue
            
            # 跳过日期格式目录
            if re.match(r'^\d{4,}$', part_clean):
                continue
            if re.match(r'^\d{2,4}[-_]\d{2,4}$', part_clean):
                continue
            if re.match(r'^\d{8}$', part_clean):
                continue
            
            # 跳过单字母
            if len(part_clean) <= 1:
                continue
            
            return {"drug_name": part_clean, "source": "目录结构"}
        
        return {"drug_name": "", "source": "目录结构"}
    
    # 报告类型关键词映射
    REPORT_TYPE_KEYWORDS = {
        "药物经济学评价": "药物经济学报告",
        "药物经济学": "药物经济学报告",
        "统计报告": "统计报告",
        "统计分析": "统计报告",
        "真实世界": "真实世界研究",
        "临床研究": "临床研究",
        "临床试验": "临床试验",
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
        """方式2：从文件名提取药品名称"""
        name_without_ext = Path(filename).stem
        
        # 先识别报告类型
        report_type = "未知"
        for keyword, report_type_name in self.REPORT_TYPE_KEYWORDS.items():
            if keyword in name_without_ext:
                report_type = report_type_name
                break
        
        # 尝试提取药品名（在报告类型之前的内容）
        drug_name = name_without_ext
        
        # 移除常见前缀
        prefixes_to_remove = [
            r'^\d+[\.\-_]',  # 数字前缀 如 2.
            r'^附件\d+[\：:]',  # 附件前缀
        ]
        for prefix in prefixes_to_remove:
            drug_name = re.sub(prefix, '', drug_name)
        
        # 尝试在报告类型之前截取
        for keyword in self.REPORT_TYPE_KEYWORDS.keys():
            pattern = f'^(.+?){keyword}'
            match = re.match(pattern, name_without_ext)
            if match:
                drug_name = match.group(1).strip()
                # 清理末尾的连接词
                drug_name = re.sub(r'[-_]+$', '', drug_name)
                break
        
        # 排除纯数字
        if re.match(r'^\d+$', drug_name):
            drug_name = name_without_ext
        
        return {
            "drug_name": drug_name,
            "report_type": report_type,
            "source": "文件名"
        }
    
    def extract_drug_from_content(self, text_content: str) -> Dict:
        """方式3：从文件内容中提取药品名称"""
        # 取前3000字符用于识别
        sample_text = text_content[:3000]
        
        # 常见药品名模式（从内容中查找）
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
                    return {
                        "drug_name": candidate,
                        "indication": "",
                        "confidence": "中",
                        "source": "文件内容"
                    }
        
        return {"drug_name": "", "indication": "", "confidence": "低", "source": "文件内容"}
    
    def resolve_drug_name(self, file_path: str, text_content: str, filename: str) -> Dict:
        """综合三种方式识别药品名称，交叉核对
        优先级：文件名 > 文件内容 > 目录结构
        """
        results = {}
        
        # 方式1：目录结构识别
        path_result = self.extract_drug_from_path(file_path)
        results['目录结构'] = path_result
        
        # 方式2：文件名提取
        filename_result = self.extract_drug_from_filename(filename)
        results['文件名'] = filename_result
        
        # 方式3：文件内容提取
        content_result = self.extract_drug_from_content(text_content)
        results['文件内容'] = content_result
        
        # 优先级决策：文件名 > 文件内容 > 目录结构
        final_drug = ""
        indication = ""
        confidence = "低"
        
        if filename_result.get('drug_name'):
            final_drug = filename_result['drug_name']
            confidence = "高"
            source = "文件名"
        elif content_result.get('drug_name'):
            final_drug = content_result['drug_name']
            indication = content_result.get('indication', '')
            confidence = content_result.get('confidence', '中')
            source = "文件内容"
        elif path_result.get('drug_name'):
            final_drug = path_result['drug_name']
            confidence = "中"
            source = "目录结构"
        else:
            final_drug = "未知"
        
        return {
            "drug_name": final_drug,
            "indication": indication,
            "confidence": confidence,
            "source": source,
            "all_results": results
        }
    

    def call_llm_analyze(self, text_content: str, report_info: Dict) -> Dict:
        """调用LLM进行分析 - 使用OpenClaw Gateway API"""
        
        # 构建分析Prompt
        prompt = f"""请分析以下药品研究报告，输出结构化的分析结果。

## 报告基本信息
- 药品名称: {report_info.get('drug_name', '未知')}
- 报告类型: {report_info.get('report_type', '未知')}
- 适应症: {report_info.get('indication', '未知')}

## 报告内容
{text_content[:12000]}

## 输出要求
请直接输出JSON格式，不要其他内容：
{{
  "report_meta": {{"drug_name": "", "report_type": "", "indication": "", "applicant": "", "report_date": "", "source": ""}},
  "data_points": [{{"data_id": "DATA_001", "title": "", "original_content": "", "data_type": "", "source_location": ""}}],
  "conclusions": [{{"conc_id": "CONC_001", "title": "", "original_conclusion": "", "llm_analysis": "", "support_level": "强支持/弱支持/不支持/证据不足", "related_data": []}}],
  "issues": [{{"issue_id": "ISSUE_001", "title": "", "severity": "一般/提示/严重", "issue_type": "", "description": "", "suggestion": ""}}],
  "summary": ""
}}"""
        
        # 通过OpenClaw Gateway API调用LLM
        try:
            import requests
            import re
            import json
            
            gateway_url = os.environ.get('OPENCLAW_GATEWAY_URL', 'http://localhost:18789')
            
            # 调用chat接口
            response = requests.post(
                f"{gateway_url}/api/chat",
                json={
                    "message": prompt,
                    "model": "minimax-portal/MiniMax-M2.5"
                },
                timeout=180
            )
            
            if response.status_code == 200:
                result = response.json()
                # 尝试解析JSON响应
                content = result.get('content', '') or result.get('message', '')
                json_match = re.search(r'\{[\s\S]*\}', content)
                if json_match:
                    return json.loads(json_match.group())
        except Exception as e:
            print(f"    ⚠️ LLM API调用失败: {e}")
        
        # 返回默认结构
        return {
            "report_meta": {
                "drug_name": report_info.get('drug_name', '未知'),
                "report_type": report_info.get('report_type', '未知'),
                "indication": report_info.get('indication', '未知'),
                "applicant": "待提取",
                "report_date": datetime.now().strftime('%Y%m%d'),
                "source": "待填写"
            },
            "data_points": [],
            "conclusions": [],
            "issues": [],
            "summary": "请在分析报告中补充完整信息"
        }
    
    def create_analysis_markdown(self, analysis_result: Dict, report_info: Dict) -> Tuple[str, str, str]:
        """创建分析markdown文件"""
        
        # 1. 数据结论分析表
        analysis_md = f"""# 📋 数据结论分析表
# {report_info.get('drug_name', '')} {report_info.get('report_type', '')} 数据-结论逻辑分析
# 适应症：{report_info.get('indication', '')} | 分析日期：{datetime.now().strftime('%Y%m%d')}

---

## 报告基本信息
| 字段 | 内容 |
|------|------|
| 药品名称/代号 | {report_info.get('drug_name', '')} |
| 报告类型 | {report_info.get('report_type', '')} |
| 适应症/适应领域 | {report_info.get('indication', '')} |
| 申请人/企业 | {report_info.get('applicant', '待填写')} |
| 报告来源 | {report_info.get('source', '待填写')} |
| 报告日期 | {report_info.get('report_date', '待填写')} |
| 分析日期 | {datetime.now().strftime('%Y-%m-%d')} |
| 分析版本 | v1 |

---

## 数据点 - 结论 逻辑分析
"""
        
        # 添加数据点
        for dp in analysis_result.get('data_points', []):
            analysis_md += f"""
### {dp.get('data_id', '')}：{dp.get('title', '')}

| 字段 | 内容 |
|------|------|
| **原始内容** | {dp.get('original_content', '')[:200]}... |
| **数据类型** | {dp.get('data_type', '')} |
| **原报告位置** | {dp.get('source_location', '')} |
| **索引标记** | [{dp.get('data_id', '')}] |

"""
        
        # 添加结论
        for conc in analysis_result.get('conclusions', []):
            analysis_md += f"""
### {conc.get('conc_id', '')}：{conc.get('title', '')}

#### ① 原报告结论及分析过程
> {conc.get('original_conclusion', '无')}

#### ② LLM自主分析结论
> {conc.get('llm_analysis', '无')}

**支持度评估**：{conc.get('support_level', '证据不足')}

"""
        
        # 2. 简要汇总
        summary_md = f"""# 📄 简要汇总
# {report_info.get('drug_name', '')} {report_info.get('report_type', '')}
# 适应症：{report_info.get('indication', '')} | 分析日期：{datetime.now().strftime('%Y%m%d')}

---

{analysis_result.get('summary', '无')}

---

## 关键数据点

"""
        for dp in analysis_result.get('data_points', [])[:5]:  # 限制5个
            summary_md += f"- {dp.get('title', '')}: {dp.get('original_content', '')[:100]}...\n"
        
        # 3. 问题清单
        issues_md = f"""# ⚠️ 问题清单
# {report_info.get('drug_name', '')} {report_info.get('report_type', '')}
# 适应症：{report_info.get('indication', '')} | 分析日期：{datetime.now().strftime('%Y%m%d')}

---
"""
        
        if not analysis_result.get('issues'):
            issues_md += "\n未发现重大问题\n"
        else:
            for issue in analysis_result.get('issues', []):
                issues_md += f"""
### {issue.get('issue_id', '')}：{issue.get('title', '')}

| 字段 | 内容 |
|------|------|
| **严重程度** | {issue.get('severity', '')} |
| **类型** | {issue.get('issue_type', '')} |
| **描述** | {issue.get('description', '')} |
| **涉及数据** | {', '.join(issue.get('related_data', []))} |
| **建议** | {issue.get('suggestion', '')} |

"""
        
        return analysis_md, summary_md, issues_md
    
    def save_drug_info_library(self, report_info: Dict, analysis_result: Dict, report_id: str):
        """保存到药品数据信息库"""
        drug_name = report_info.get('drug_name', '未知药品')
        drug_dir = DRUG_INFO_DIR / drug_name
        reports_dir = drug_dir / "reports" / report_id
        
        # 创建目录
        drug_dir.mkdir(parents=True, exist_ok=True)
        reports_dir.mkdir(parents=True, exist_ok=True)
        
        # 1. drug_info.json (更新)
        drug_info_path = drug_dir / "drug_info.json"
        existing_drug_info = {}
        if drug_info_path.exists():
            existing_drug_info = json.loads(drug_info_path.read_text(encoding='utf-8'))
        
        # 更新药品信息
        drug_info = {
            "drug_name": report_info.get('drug_name', drug_name),
            "target": analysis_result.get('report_meta', {}).get('target', ''),
            "indications": list(set([
                report_info.get('indication', ''),
                existing_drug_info.get('indications', [''])[0] if existing_drug_info.get('indications') else ''
            ])),
            "manufacturer": report_info.get('applicant', ''),
            "last_updated": datetime.now().isoformat()
        }
        drug_info_path.write_text(json.dumps(drug_info, ensure_ascii=False, indent=2), encoding='utf-8')
        
        # 2. retrieval_tags.json (更新)
        tags_path = drug_dir / "retrieval_tags.json"
        existing_tags = {}
        if tags_path.exists():
            existing_tags = json.loads(tags_path.read_text(encoding='utf-8'))
        
        # 合并标签
        tags = set(existing_tags.get('keywords', []))
        for dp in analysis_result.get('data_points', []):
            tags.add(dp.get('title', ''))
        
        retrieval_tags = {
            "keywords": list(tags),
            "regulatory_tags": existing_tags.get('regulatory_tags', []),
            "last_updated": datetime.now().isoformat()
        }
        tags_path.write_text(json.dumps(retrieval_tags, ensure_ascii=False, indent=2), encoding='utf-8')
        
        # 3. metadata.json (更新)
        meta_path = drug_dir / "metadata.json"
        existing_meta = {}
        if meta_path.exists():
            existing_meta = json.loads(meta_path.read_text(encoding='utf-8'))
        
        metadata = {
            "drug_name": drug_name,
            "total_reports": existing_meta.get('total_reports', 0) + 1,
            "report_ids": list(set(existing_meta.get('report_ids', []) + [report_id])),
            "last_updated": datetime.now().isoformat()
        }
        meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        
        # 4. 报告结构化数据
        report_json = {
            "report_id": report_id,
            "version": "v1",
            "analysis_date": datetime.now().isoformat(),
            **analysis_result
        }
        report_json_path = reports_dir / f"report_{report_id}_v1.json"
        report_json_path.write_text(json.dumps(report_json, ensure_ascii=False, indent=2), encoding='utf-8')
        
        print(f"✅ 已保存到数据信息库: {drug_dir}")
    
    def analyze_report(self, file_path: str, drug_name: str = None, report_type: str = None, indication: str = None):
        """分析报告主流程"""
        
        print(f"\n📄 开始分析: {file_path}")
        
        filename = Path(file_path).name
        
        # 1. 先提取文本内容（用于自动识别药品）
        print("  📑 提取文本内容...")
        text_content, file_info = self.extract_text_from_file(file_path)
        
        # 2. 自动识别药品名称（如果用户没指定）
        if not drug_name:
            print("  🔍 自动识别药品名称...")
            drug_result = self.resolve_drug_name(file_path, text_content, filename)
            drug_name = drug_result.get('drug_name', '未知')
            indication = indication or drug_result.get('indication', '未知')
            confidence = drug_result.get('confidence', '低')
            source = drug_result.get('source', '文件名')
            print(f"    识别结果: {drug_name} (置信度:{confidence}, 来源:{source})")
            
            # 如果有多种来源且不一致，打印详细信息
            all_results = drug_result.get('all_results', {})
            if len([k for k in all_results.keys() if all_results.get(k, {}).get('drug_name')]) > 1:
                print("    📊 多来源识别详情:")
                for src, res in all_results.items():
                    if res.get('drug_name'):
                        print(f"      - {src}: {res.get('drug_name')}")
        
        # 3. 解析报告类型（从文件名）
        filename_info = self.extract_drug_from_filename(filename)
        
        report_info = {
            'drug_name': drug_name,
            'report_type': report_type or filename_info.get('report_type', '未知'),
            'indication': indication,
            'source_file': filename,
            'report_date': datetime.now().strftime('%Y%m%d')
        }
        
        # 2. 生成报告ID
        report_id = self.generate_report_id(report_info['drug_name'], report_info['report_type'], file_path)
        
        # 3. 创建输出目录
        # 药品报告分析库
        analysis_dir = REPORT_ANALYSIS_DIR / report_info['drug_name'] / f"{report_id}_{report_info['report_type']}_{report_info['indication']}_{datetime.now().strftime('%Y%m%d')}"
        original_dir = REPORT_ANALYSIS_DIR / report_info['drug_name'] / "报告原文"
        analysis_dir.mkdir(parents=True, exist_ok=True)
        original_dir.mkdir(parents=True, exist_ok=True)
        
        # 4. 提取文本
        print("  📑 提取文本内容...")
        text_content, file_info = self.extract_text_from_file(file_path)
        
        # 5. 保存原始文件副本
        dest_file = original_dir / f"{report_id}_{filename}"
        shutil.copy2(file_path, dest_file)
        print(f"  📄 已保存原始文件: {dest_file.name}")
        
        # 6. 保存中间markdown
        md_path = self.save_intermediate_markdown(file_path, text_content, original_dir)
        print(f"  📝 已保存中间文件: {md_path.name}")
        
        # 7. 调用LLM分析
        print("  🤖 调用LLM分析...")
        full_prompt = f"""请分析以下药品研究报告。

## 报告信息
- 药品: {report_info['drug_name']}
- 类型: {report_info['report_type']}
- 适应症: {report_info['indication']}

## 内容
{text_content[:20000]}

请输出JSON格式的分析结果，包含:
1. report_meta: 报告基本信息
2. data_points: 关键数据点列表
3. conclusions: 结论列表(含支持度评估)
4. issues: 问题列表
5. summary: 简要汇总
"""
        
        # 调用LLM获取分析结果
        analysis_result = self.call_llm_analyze(text_content, report_info)
        
        # 8. 创建分析markdown文件
        print("  📊 生成分析文件...")
        analysis_md, summary_md, issues_md = self.create_analysis_markdown(analysis_result, report_info)
        
        # 保存分析文件
        analysis_md_path = analysis_dir / f"📋 数据结论分析表_{report_info['drug_name']}_{report_info['report_type']}_{report_info['indication']}_{datetime.now().strftime('%Y%m%d')}.md"
        summary_md_path = analysis_dir / f"📄 简要汇总_{report_info['drug_name']}_{report_info['report_type']}_{report_info['indication']}_{datetime.now().strftime('%Y%m%d')}.md"
        issues_md_path = analysis_dir / f"⚠️ 问题清单_{report_info['drug_name']}_{report_info['report_type']}_{report_info['indication']}_{datetime.now().strftime('%Y%m%d')}.md"
        
        analysis_md_path.write_text(analysis_md, encoding='utf-8')
        summary_md_path.write_text(summary_md, encoding='utf-8')
        issues_md_path.write_text(issues_md, encoding='utf-8')
        
        print(f"  ✅ 已保存分析文件到: {analysis_dir}")
        
        # 9. 保存结构化JSON到分析目录
        json_path = analysis_dir / f"📊 结构化数据_{report_info['drug_name']}_{report_info['report_type']}_{report_info['indication']}_{datetime.now().strftime('%Y%m%d')}.json"
        json_data = {
            "report_id": report_id,
            "version": "v1",
            "analysis_date": datetime.now().isoformat(),
            **analysis_result
        }
        json_path.write_text(json.dumps(json_data, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f"  ✅ 已保存结构化JSON: {json_path.name}")
        
        # 10. 保存到药品数据信息库
        print("  🗄️ 同步到数据信息库...")
        self.save_drug_info_library(report_info, analysis_result, report_id)
        
        print(f"\n🎉 分析完成! 报告ID: {report_id}")
        
        return {
            "report_id": report_id,
            "analysis_dir": str(analysis_dir),
            "json_path": str(json_path)
        }


def analyze_folder(folder_path: str, drug_name: str = None):
    """批量分析文件夹中的报告"""
    analyzer = ReportAnalyzer()
    
    folder = Path(folder_path)
    if not folder.exists():
        print(f"❌ 文件夹不存在: {folder_path}")
        return
    
    # 遍历支持的文件
    files = []
    for ext in SUPPORTED_EXTENSIONS:
        files.extend(folder.rglob(f"*{ext}"))
    
    print(f"📁 发现 {len(files)} 个文件")
    
    results = []
    for file_path in files:
        try:
            result = analyzer.analyze_report(str(file_path), drug_name=drug_name)
            results.append(result)
        except Exception as e:
            print(f"❌ 分析失败 {file_path}: {e}")
    
    print(f"\n✨ 批量分析完成! 成功 {len(results)} 个文件")
    return results


def main():
    """主入口"""
    import argparse
    
    parser = argparse.ArgumentParser(description='药品研究报告分析器')
    parser.add_argument('file', nargs='?', help='报告文件路径')
    parser.add_argument('--folder', '-f', help='批量分析文件夹')
    parser.add_argument('--drug', '-d', help='药品名称')
    parser.add_argument('--type', '-t', help='报告类型')
    parser.add_argument('--indication', '-i', help='适应症')
    
    args = parser.parse_args()
    
    if args.folder:
        analyze_folder(args.folder, args.drug)
    elif args.file:
        analyzer = ReportAnalyzer()
        analyzer.analyze_report(args.file, args.drug, args.type, args.indication)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
