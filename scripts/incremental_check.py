#!/usr/bin/env python3
"""
增量更新检测脚本
功能：检测待分析报告是否与现有数据重复，支持自动增量更新
核心逻辑：
- 正文相同时：不覆盖，不新增
- 正文不同时：自动创建新版本
"""

import os
import sys
import json
import hashlib
from pathlib import Path
from datetime import datetime

# 数据信息库路径
DRUG_DB_BASE = Path.home() / "Documents" / "工作" / "药品数据信息库"

def calculate_file_md5(file_path):
    """计算文件的MD5值"""
    md5_hash = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            md5_hash.update(chunk)
    return md5_hash.hexdigest()

def extract_text_from_pdf(pdf_path):
    """提取PDF正文内容（排除注释/批注）"""
    try:
        import pdfplumber
    except ImportError:
        print("请安装pdfplumber: pip install pdfplumber")
        return None
    
    try:
        all_text = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    all_text.append(text.strip())
        
        # 合并所有文本，去除多余空白
        combined = '\n'.join(all_text)
        # 标准化空白字符
        import re
        combined = re.sub(r'\s+', ' ', combined)
        return combined.strip()
    except Exception as e:
        print(f"[警告] PDF文本提取失败: {e}")
        return None

def extract_text_from_docx(docx_path):
    """提取Word正文内容"""
    try:
        import docx
    except ImportError:
        print("请安装python-docx: pip install python-docx")
        return None
    
    try:
        doc = docx.Document(docx_path)
        all_paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        
        import re
        combined = '\n'.join(all_paragraphs)
        combined = re.sub(r'\s+', ' ', combined)
        return combined.strip()
    except Exception as e:
        print(f"[警告] Word文本提取失败: {e}")
        return None

def extract_text_from_file(file_path):
    """提取文件正文内容"""
    ext = os.path.splitext(file_path)[1].lower()
    
    if ext == '.pdf':
        return extract_text_from_pdf(file_path)
    elif ext in ['.docx', '.doc']:
        return extract_text_from_docx(file_path)
    elif ext in ['.txt', '.md']:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            import re
            text = f.read()
            return re.sub(r'\s+', ' ', text).strip()
    else:
        print(f"[警告] 不支持的文件类型: {ext}")
        return None

def load_drug_info(drug_name):
    """加载药品基础信息"""
    drug_dir = DRUG_DB_BASE / drug_name
    info_file = drug_dir / "drug_info.json"
    
    if info_file.exists():
        with open(info_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None

def load_metadata(drug_name):
    """加载元数据"""
    drug_dir = DRUG_DB_BASE / drug_name
    meta_file = drug_dir / "metadata.json"
    
    if meta_file.exists():
        with open(meta_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None

def check_drug_exists(drug_name):
    """检查药品是否已存在"""
    drug_dir = DRUG_DB_BASE / drug_name
    return drug_dir.exists() and drug_dir.is_dir()

def check_report_exists(drug_name, report_key):
    """检查特定报告是否已存在"""
    if not check_drug_exists(drug_name):
        return None
    
    metadata = load_metadata(drug_name)
    if not metadata or 'report_list' not in metadata:
        return None
    
    for report in metadata.get('report_list', []):
        if (report.get('drug_name') == report_key.get('drug_name') and
            report.get('applicant') == report_key.get('applicant') and
            report.get('report_type') == report_key.get('report_type') and
            report.get('indication') == report_key.get('indication')):
            return report
    
    return None

def get_existing_text_md5(drug_name, report_id):
    """获取现有报告的正文字符串MD5"""
    reports_dir = DRUG_DB_BASE / drug_name / "reports" / report_id
    
    if not reports_dir.exists():
        return None
    
    json_files = sorted(reports_dir.glob("report_*.json"), reverse=True)
    if not json_files:
        return None
    
    try:
        with open(json_files[0], 'r', encoding='utf-8') as f:
            existing_data = json.load(f)
        return existing_data.get('metadata', {}).get('source_text_md5')
    except:
        return None

def calculate_next_version(existing_versions):
    """自动计算下一版本号"""
    if not existing_versions:
        return "v1"
    
    version_nums = []
    for v in existing_versions:
        if v.startswith('v'):
            try:
                version_nums.append(int(v[1:]))
            except:
                pass
    
    if not version_nums:
        return "v1"
    
    return f"v{max(version_nums) + 1}"

def get_next_report_id():
    """获取下一个report_id"""
    max_seq = 0
    
    if DRUG_DB_BASE.exists():
        for drug_dir in DRUG_DB_BASE.iterdir():
            if drug_dir.is_dir():
                meta_file = drug_dir / "metadata.json"
                if meta_file.exists():
                    try:
                        with open(meta_file, 'r', encoding='utf-8') as f:
                            meta = json.load(f)
                            for report in meta.get('report_list', []):
                                rid = report.get('report_id', '')
                                if rid.startswith('RPT_'):
                                    try:
                                        seq = int(rid.split('_')[-1])
                                        max_seq = max(max_seq, seq)
                                    except:
                                        pass
                    except:
                        pass
    
    today = datetime.now().strftime("%Y%m%d")
    return f"RPT_{today}_{max_seq + 1:03d}"

def detect_incremental_update(drug_name, report_key, file_path=None):
    """
    增量更新检测主函数
    
    核心逻辑：
    - MD5相同 → same_report（跳过）
    - MD5不同 → 正文比对
      - 正文相同 → same_report（跳过）
      - 正文不同 → new_version（自动创建新版本）
    """
    print(f"[检测] 药品: {drug_name}")
    
    # 1. 检查药品是否存在
    if not check_drug_exists(drug_name):
        print(f"[结果] 新药品")
        return {
            "action": "new_drug",
            "drug_name": drug_name,
            "message": f"药品'{drug_name}'为新药品，将创建新记录"
        }
    
    drug_info = load_drug_info(drug_name)
    drug_id = drug_info.get('drug_id') if drug_info else None
    
    # 2. 检查报告是否存在
    existing_report = check_report_exists(drug_name, report_key)
    
    if not existing_report:
        print(f"[结果] 新报告")
        return {
            "action": "new_report",
            "drug_id": drug_id,
            "drug_name": drug_name,
            "message": f"药品'{drug_name}'已存在，新增报告"
        }
    
    # 3. 报告已存在
    report_id = existing_report.get('report_id')
    existing_versions = existing_report.get('analysis_versions', [])
    
    print(f"[结果] 报告已存在: {report_id}, 当前版本: {existing_versions}")
    
    # 4. 如果没有文件路径，无法比对，视为需要新版本分析
    if not file_path or not os.path.exists(file_path):
        new_version = calculate_next_version(existing_versions)
        return {
            "action": "new_version",
            "drug_id": drug_id,
            "drug_name": drug_name,
            "report_id": report_id,
            "existing_versions": existing_versions,
            "new_version": new_version,
            "message": f"无法比对内容，自动创建新版本 {new_version}"
        }
    
    # 5. MD5比对
    new_file_md5 = calculate_file_md5(file_path)
    
    print(f"[比对] 文件MD5: {new_file_md5[:16]}...")
    
    # 6. 正文内容比对（更精确的判断）
    print(f"[比对] 提取正文内容...")
    new_text = extract_text_from_file(file_path)
    
    if new_text is None:
        # 无法提取正文，使用MD5结果
        print(f"[警告] 无法提取正文，使用MD5比对")
        new_version = calculate_next_version(existing_versions)
        return {
            "action": "new_version",
            "drug_id": drug_id,
            "drug_name": drug_name,
            "report_id": report_id,
            "existing_versions": existing_versions,
            "new_version": new_version,
            "message": f"正文提取失败，创建新版本 {new_version}"
        }
    
    new_text_md5 = hashlib.md5(new_text.encode('utf-8')).hexdigest()
    existing_text_md5 = get_existing_text_md5(drug_name, report_id)
    
    print(f"[比对] 正文MD5: {new_text_md5[:16]}...")
    
    # 7. 判断逻辑
    if existing_text_md5 and new_text_md5 == existing_text_md5:
        # 正文完全相同
        print(f"[结果] 正文相同，跳过分析")
        return {
            "action": "same_report",
            "drug_id": drug_id,
            "drug_name": drug_name,
            "report_id": report_id,
            "existing_versions": existing_versions,
            "message": f"正文内容相同，无需重复分析"
        }
    else:
        # 正文不同
        new_version = calculate_next_version(existing_versions)
        print(f"[结果] 正文不同，自动创建新版本: {new_version}")
        
        return {
            "action": "new_version",
            "drug_id": drug_id,
            "drug_name": drug_name,
            "report_id": report_id,
            "existing_versions": existing_versions,
            "new_version": new_version,
            "new_text_md5": new_text_md5,
            "message": f"正文内容已更新，自动创建新版本 {new_version}"
        }

def main():
    """命令行入口"""
    if len(sys.argv) < 5:
        print("用法: python incremental_check.py <药品名称> <申请人> <报告类型> <适应症> [文件路径]")
        print("示例: python incremental_check.py 阿达木单抗 信达生物 临床III期试验报告 类风湿性关节炎 /path/to/report.pdf")
        sys.exit(1)
    
    drug_name = sys.argv[1]
    applicant = sys.argv[2]
    report_type = sys.argv[3]
    indication = sys.argv[4]
    file_path = sys.argv[5] if len(sys.argv) > 5 else None
    
    report_key = {
        "drug_name": drug_name,
        "applicant": applicant,
        "report_type": report_type,
        "indication": indication
    }
    
    result = detect_incremental_update(drug_name, report_key, file_path)
    
    print("\n" + "="*50)
    print("检测结果:")
    print(f"  操作: {result['action']}")
    print(f"  消息: {result['message']}")
    if 'drug_id' in result:
        print(f"  药品ID: {result.get('drug_id')}")
    if 'report_id' in result:
        print(f"  报告ID: {result.get('report_id')}")
    if 'new_version' in result:
        print(f"  新版本: {result.get('new_version')}")
    print("="*50)
    
    # 输出JSON格式
    print("\n[JSON输出]")
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
